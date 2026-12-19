"""Key material from files on disk (on-prem profile: there is no secrets server).

A key file must be a regular file (not a symbolic link), owned by the user the service runs as, and
readable by nobody else (mode 0400 or 0600). Errors name the setting, never the path or the content.
"""

from __future__ import annotations

import base64
import binascii
import os
import stat

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

_MAX_BYTES = 16 * 1024


class KeyFileError(ValueError):
    """A key file that may not be used; the message names the setting only."""


def read_key_file(path: str, setting: str, *, strict: bool = True) -> bytes:
    """The file's bytes. ``strict`` (staging and production) enforces owner and mode."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as exc:
        raise KeyFileError(f"{setting}: key file is missing, unreadable or a symbolic link") from exc
    try:
        st = os.fstat(fd)  # the opened file itself: no window between the check and the read
        if not stat.S_ISREG(st.st_mode):
            raise KeyFileError(f"{setting}: key file must be a regular file")
        if strict and st.st_uid != os.geteuid():
            raise KeyFileError(f"{setting}: key file must be owned by the user the service runs as")
        if strict and stat.S_IMODE(st.st_mode) & 0o177:
            raise KeyFileError(f"{setting}: key file must have mode 0400 or 0600")
        data = os.read(fd, _MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > _MAX_BYTES:
        raise KeyFileError(f"{setting}: key file is too large to be a key")
    return data


def read_kek(path: str, setting: str = "ONVIZIT_LOCAL_KEK_FILE", *, strict: bool = True) -> bytes:
    """32 bytes: raw, or base64 text of 32 bytes."""
    data = read_key_file(path, setting, strict=strict)
    if len(data) == 32:
        return data
    try:
        decoded = base64.b64decode(data.strip(), validate=True)
    except (binascii.Error, ValueError):
        decoded = b""
    if len(decoded) != 32:
        raise KeyFileError(f"{setting}: key file must hold 32 bytes (raw or base64)")
    return decoded


def read_signing_seed(
    path: str, setting: str = "ONVIZIT_LOCAL_SIGNING_KEY_FILE", *, strict: bool = True
) -> bytes:
    """Ed25519 private key: an unencrypted PKCS#8 PEM file, or the 32-byte seed (raw or base64)."""
    data = read_key_file(path, setting, strict=strict)
    if data.lstrip().startswith(b"-----BEGIN"):
        try:
            key = load_pem_private_key(data, password=None)
        except (ValueError, TypeError):
            raise KeyFileError(f"{setting}: key file is not an unencrypted PEM private key") from None
        if not isinstance(key, Ed25519PrivateKey):
            raise KeyFileError(f"{setting}: key file must hold an Ed25519 key")
        return key.private_bytes_raw()
    if len(data) == 32:
        return data
    try:
        decoded = base64.b64decode(data.strip(), validate=True)
    except (binascii.Error, ValueError):
        decoded = b""
    if len(decoded) != 32:
        raise KeyFileError(f"{setting}: key file must hold an Ed25519 key (PEM or 32-byte seed)")
    return decoded
