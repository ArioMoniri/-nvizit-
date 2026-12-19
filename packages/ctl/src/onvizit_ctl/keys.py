"""Key files and the secrets file on the pod.

Keys are made on the machine and never leave it except as a passphrase-wrapped copy for the owner's
safe (``keys export``): without that copy a lost disk means every stored recording and sealed value is
unreadable. Nothing here prints, logs or returns a key or a secret; callers get names and codes.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import secrets as random
import stat
from pathlib import Path

from onvizit_ctl import config
from onvizit_ctl.config import Bootstrap, ConfigError

# PKCS#8 wrapping of a 32-byte Ed25519 seed (RFC 8410): the fixed prefix, then the seed.
_ED25519_PKCS8_PREFIX = bytes.fromhex("302e020100300506032b657004220420")
EXPORT_FORMAT = "onvizit-keys/1"
MIN_PASSPHRASE = 12
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}


def _create_exclusive(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)
    os.chmod(path, mode)


def _ed25519_pem(seed: bytes) -> bytes:
    body = base64.encodebytes(_ED25519_PKCS8_PREFIX + seed).replace(b"\n", b"")
    return b"-----BEGIN PRIVATE KEY-----\n" + body + b"\n-----END PRIVATE KEY-----\n"


def init(cfg: Bootstrap) -> list[str]:
    """Creates what is missing: the key-encryption key, the signing key and the internal tokens.

    An existing key or secret is never replaced. Returns the settings whose file or entry was created.
    """
    made: list[str] = []
    for setting, path, make in (
        ("keys.kek_file", cfg.kek_file, lambda: random.token_bytes(32)),
        ("keys.signing_key", cfg.signing_key, lambda: _ed25519_pem(random.token_bytes(32))),
    ):
        if not os.path.lexists(path):
            _create_exclusive(path, make(), 0o400)
            made.append(setting)
    present = config.read_secrets(cfg) if os.path.lexists(cfg.secrets_file) else {}
    missing = [n for n in (config.TOKEN_API, config.TOKEN_INFERENCE) if not present.get(n)]
    if missing:
        _write_secrets(cfg, {**present, **{name: random.token_urlsafe(32) for name in missing}})
        made.append("secrets.file")
    return made


def check(cfg: Bootstrap) -> list[tuple[str, str]]:
    """Problems with the key files as (setting, code); empty when both can be used by the services."""
    problems: list[tuple[str, str]] = []
    for setting, path in (("keys.kek_file", cfg.kek_file), ("keys.signing_key", cfg.signing_key)):
        try:
            info = os.lstat(path)
        except OSError:
            problems.append((setting, "key_file_missing"))
            continue
        if not stat.S_ISREG(info.st_mode):
            problems.append((setting, "key_file_kind"))  # a link or a folder is refused by the services
        elif info.st_uid != os.geteuid():
            problems.append((setting, "key_file_owner"))
        elif stat.S_IMODE(info.st_mode) & 0o177:
            problems.append((setting, "key_file_mode"))  # must be 0400 or 0600
    return problems


def _write_secrets(cfg: Bootstrap, values: dict[str, str]) -> None:
    path = cfg.secrets_file
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with contextlib.suppress(FileNotFoundError):
        tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("".join(f"{name}={values[name]}\n" for name in config.SECRET_NAMES if name in values))
    os.replace(tmp, path)


def set_secret(cfg: Bootstrap, name: str, value: str) -> None:
    """Sets one entry of the secrets file; the other entries stay as they are."""
    if name not in config.SECRET_NAMES:
        raise ConfigError(
            f"{name} is not a secret this file holds; choose one of {', '.join(config.SECRET_NAMES)}"
        )
    if not value:
        raise ConfigError(f"{name}: the value is empty")
    if "\n" in value or "\r" in value:
        raise ConfigError(f"{name}: the value must be one line")
    present = config.read_secrets(cfg) if os.path.lexists(cfg.secrets_file) else {}
    _write_secrets(cfg, {**present, name: value})


def _wrap_key(passphrase: str, salt: bytes) -> bytes:
    return hashlib.scrypt(passphrase.encode(), salt=salt, dklen=32, maxmem=2**27, **_SCRYPT)


def export(cfg: Bootstrap, dest: Path, passphrase: str) -> None:
    """Writes both keys to ``dest``, sealed with a key derived from ``passphrase`` (scrypt, AES-256-GCM)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if len(passphrase) < MIN_PASSPHRASE:
        raise ConfigError(f"the passphrase must be at least {MIN_PASSPHRASE} characters")
    problems = check(cfg)
    if problems:
        raise ConfigError(f"{problems[0][0]}: {problems[0][1]}; nothing was exported")
    plain = json.dumps(
        {
            "kek.bin": base64.b64encode(cfg.kek_file.read_bytes()).decode(),
            "signing.pem": base64.b64encode(cfg.signing_key.read_bytes()).decode(),
        }
    ).encode()
    salt, nonce = random.token_bytes(16), random.token_bytes(12)
    sealed = AESGCM(_wrap_key(passphrase, salt)).encrypt(nonce, plain, EXPORT_FORMAT.encode())
    doc = {
        "format": EXPORT_FORMAT,
        "kdf": {"name": "scrypt", **_SCRYPT},
        "salt": base64.b64encode(salt).decode(),
        "nonce": base64.b64encode(nonce).decode(),
        "ciphertext": base64.b64encode(sealed).decode(),
    }
    try:
        _create_exclusive(Path(dest), (json.dumps(doc, indent=1) + "\n").encode(), 0o600)
    except FileExistsError:
        raise ConfigError("the export file already exists; choose a new name") from None


def read_export(path: Path, passphrase: str) -> dict[str, bytes]:
    """Opens an export made by :func:`export` (used when a pod is rebuilt from the owner's copy)."""
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
        if doc["format"] != EXPORT_FORMAT:
            raise ValueError
        salt, nonce, sealed = (base64.b64decode(doc[k]) for k in ("salt", "nonce", "ciphertext"))
    except (OSError, ValueError, KeyError, TypeError):
        raise ConfigError("the file is not a key export of this tool") from None
    try:
        plain = AESGCM(_wrap_key(passphrase, salt)).decrypt(nonce, sealed, EXPORT_FORMAT.encode())
    except InvalidTag:
        raise ConfigError("the passphrase does not open this export") from None
    return {name: base64.b64decode(value) for name, value in json.loads(plain).items()}
