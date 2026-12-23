"""``onvizitctl kiosk list|add|remove``: the kiosks' SSH keys in the pod account's ``authorized_keys``.

A kiosk reaches the booth through an SSH tunnel to ``127.0.0.1:<access.booth_loopback_port>`` (8080) and
opens ``http://localhost:8080``: a secure context in every browser, so the microphone works and no
certificate is trusted anywhere (docs/handoff/kiosk-access.md). Each kiosk has its own key, written on
one line that allows that forward and nothing else::

    restrict,port-forwarding,permitopen="127.0.0.1:8080",command="/bin/false" <key> onvizit-kiosk:<name>

``restrict`` turns off the shell, the PTY, agent and X11 forwarding and the user's rc file;
``port-forwarding`` turns local forwards back on and ``permitopen`` limits them to the booth's loopback
listener (never the admin panel); ``command="/bin/false"`` ends a login with the key at once. The comment
``onvizit-kiosk:<name>`` marks the lines this command manages; every other line of the file is kept as
it is.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path

from onvizit_ctl.config import ConfigError

MARK = "onvizit-kiosk:"
_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")
#: Key types OpenSSH accepts for a user key today; DSA is gone.
KEY_TYPES = (
    "ssh-ed25519",
    "ecdsa-sha2-nistp256",
    "ecdsa-sha2-nistp384",
    "ecdsa-sha2-nistp521",
    "ssh-rsa",
    "sk-ssh-ed25519@openssh.com",
    "sk-ecdsa-sha2-nistp256@openssh.com",
)


@dataclass(frozen=True)
class Kiosk:
    name: str
    key_type: str
    fingerprint: str  # SHA256:..., as ssh-keygen -l shows it
    permitopen: str


def default_file() -> Path:
    """``~/.ssh/authorized_keys`` of the account running the command. Through the machine's
    ``onvizitctl`` that is the service account (its home is ``<prefix>/var``), which the kiosks then
    log in as."""
    return Path(os.path.expanduser("~")) / ".ssh" / "authorized_keys"


def check_name(name: str) -> str:
    if not _NAME.match(name):
        raise ConfigError("kiosk name: 1 to 32 of a-z, 0-9 and -, such as kiosk-3 (no person's name)")
    return name


def parse_public_key(line: str) -> tuple[str, str]:
    """``(type, base64)`` of a public key line as ``ssh-keygen`` writes it (``type base64 [comment]``).
    A line with options of its own is refused: the options are this command's to write."""
    parts = line.strip().split()
    if len(parts) < 2 or parts[0] not in KEY_TYPES:
        raise ConfigError(
            "--pubkey: one public key line as the kiosk printed it (ssh-ed25519 AAAA... name); "
            "never the private key, and no options in front"
        )
    key_type, blob = parts[0], parts[1]
    try:
        raw = base64.b64decode(blob, validate=True)
        (length,) = struct.unpack(">I", raw[:4])
        embedded = raw[4 : 4 + length].decode("ascii")
    except (binascii.Error, struct.error, UnicodeDecodeError):
        raise ConfigError("--pubkey: the key is not valid base64 of an SSH public key") from None
    if embedded != key_type or len(raw) <= 4 + length:
        raise ConfigError("--pubkey: the key's data does not match its type")
    return key_type, blob


def fingerprint(blob: str) -> str:
    digest = hashlib.sha256(base64.b64decode(blob)).digest()
    return "SHA256:" + base64.b64encode(digest).decode("ascii").rstrip("=")


def authorized_line(name: str, public_key: str, port: int) -> str:
    """The restricted ``authorized_keys`` line of one kiosk."""
    key_type, blob = parse_public_key(public_key)
    options = f'restrict,port-forwarding,permitopen="127.0.0.1:{port}",command="/bin/false"'
    return f"{options} {key_type} {blob} {MARK}{check_name(name)}"


_OURS = re.compile(
    r"^(?P<options>\S+)\s+(?P<type>\S+)\s+(?P<blob>[A-Za-z0-9+/=]+)\s+"
    + re.escape(MARK)
    + r"(?P<name>\S+)\s*$"
)


def _parse(line: str) -> Kiosk | None:
    match = _OURS.match(line)
    if not match:
        return None
    opens = re.findall(r'permitopen="([^"]+)"', match["options"])
    return Kiosk(match["name"], match["type"], fingerprint(match["blob"]), ",".join(opens))


def _read(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []


def _owner(path: Path) -> tuple[int, int]:
    """Who the file belongs to: its own owner, else that of the nearest folder above it that exists
    (root writing another account's ``~/.ssh`` must leave it that account's, or sshd ignores it)."""
    for candidate in (path, *path.parents):
        try:
            found = candidate.stat()
        except FileNotFoundError:
            continue
        return found.st_uid, found.st_gid
    return os.getuid(), os.getgid()


def _write(path: Path, lines: list[str]) -> None:
    """Replaces the file atomically, owner-only (sshd's StrictModes), creating ``~/.ssh`` if needed."""
    uid, gid = _owner(path)
    if not path.parent.exists():
        path.parent.mkdir(mode=0o700, parents=True)
        if os.geteuid() == 0:
            os.chown(path.parent, uid, gid)
    tmp = path.with_name(path.name + ".onvizit.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("".join(f"{line}\n" for line in lines))
    os.chmod(tmp, 0o600)
    if os.geteuid() == 0:
        os.chown(tmp, uid, gid)
    os.replace(tmp, path)


def kiosks(path: Path) -> list[Kiosk]:
    return [k for k in map(_parse, _read(path)) if k is not None]


def add(path: Path, name: str, public_key: str, port: int) -> str:
    """Adds the kiosk's line and returns it. A name or a key already in the file is refused."""
    if not port:
        raise ConfigError(
            "access.booth_loopback_port is 0: the booth's tunnel listener is off; set it (8080) first"
        )
    line = authorized_line(name, public_key, port)
    blob = line.split()[2]
    lines = _read(path)
    for existing in lines:
        found = _parse(existing)
        if found is not None and found.name == name:
            raise ConfigError(f"kiosk {name}: already added; `onvizitctl kiosk remove {name}` first")
        if blob in existing.split():
            raise ConfigError("this key is in the file already (one key per kiosk, one kiosk per key)")
    _write(path, [*lines, line])
    return line


def remove(path: Path, name: str) -> bool:
    """Takes the kiosk's line out; False when there was none."""
    check_name(name)
    lines = _read(path)
    kept = [line for line in lines if (k := _parse(line)) is None or k.name != name]
    if len(kept) == len(lines):
        return False
    _write(path, kept)
    return True
