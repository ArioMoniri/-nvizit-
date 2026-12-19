"""Whether a data folder sits on an encrypted block device (Linux dm-crypt / LUKS), for the health view.

The on-prem profile keeps recordings and research files in folders and the pre-visit row in plain
database columns; both rely on disk encryption on the pod. This only reads the kernel's own description
(``/proc/self/mountinfo`` and ``/sys/dev/block``); it never guesses: anything it cannot follow is
``unknown``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

DiskEncryption = Literal["encrypted", "not_encrypted", "unknown"]

#: Filesystems that encrypt by themselves, whatever the device below.
_ENCRYPTING_FS = frozenset({"ecryptfs", "fuse.gocryptfs", "fuse.encfs", "fuse.cryfs"})
_MAX_DEPTH = 8


def _unescape(field: str) -> str:
    # mountinfo writes space, tab, newline and backslash as octal escapes.
    for code, char in (("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\")):
        field = field.replace(code, char)
    return field


def _mount_of(path: str, mountinfo: str) -> tuple[str, str] | None:
    """(major:minor, filesystem type) of the mount holding ``path``: the longest mount point above it."""
    best: tuple[int, str, str] | None = None
    for line in mountinfo.splitlines():
        left, sep, right = line.partition(" - ")
        fields, tail = left.split(), right.split()
        if not sep or len(fields) < 5 or not tail:
            continue
        point = _unescape(fields[4]).rstrip("/") or "/"
        if path == point or point == "/" or path.startswith(point + "/"):
            if best is None or len(point) >= best[0]:  # later lines win: they are mounted on top
                best = (len(point), fields[2], tail[0])
    return (best[1], best[2]) if best else None


def _device_encrypted(dev: str, sys: Path, depth: int = 0) -> bool | None:
    node = sys / "dev" / "block" / dev
    if depth > _MAX_DEPTH or not node.is_dir():
        return None
    uuid = node / "dm" / "uuid"  # present on device-mapper devices only
    if uuid.is_file() and uuid.read_text(encoding="ascii", errors="replace").startswith("CRYPT-"):
        return True
    slaves = node / "slaves"
    below: list[bool | None] = []
    if slaves.is_dir():
        for slave in sorted(slaves.iterdir()):
            try:
                lower = (slave / "dev").read_text(encoding="ascii").strip()
            except OSError:
                below.append(None)
                continue
            below.append(_device_encrypted(lower, sys, depth + 1))
    if not below:
        return False
    if all(b is True for b in below):
        return True
    return None if any(b is None for b in below) else False


def data_dir_encryption(
    path: str | Path, *, proc: str | Path = "/proc", sys: str | Path = "/sys"
) -> DiskEncryption:
    try:
        mountinfo = (Path(proc) / "self" / "mountinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "unknown"
    found = _mount_of(os.path.realpath(path), mountinfo)
    if found is None:
        return "unknown"
    dev, fstype = found
    if fstype in _ENCRYPTING_FS:
        return "encrypted"
    try:
        state = _device_encrypted(dev, Path(sys))
    except OSError:  # a /sys entry this user may not read
        return "unknown"
    if state is None:
        return "unknown"
    return "encrypted" if state else "not_encrypted"
