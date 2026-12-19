"""Object storage: S3 API (boto3) in cloud deployments, a filesystem backend for dev/tests, and the same
folder with every object sealed (envelope encryption) for the on-prem profile."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Protocol

from cryptography.exceptions import InvalidTag
from onvizit_obs import SafeError

from onvizit_api.crypto import KeyProvider, Sealed, open_sealed, seal

logger = logging.getLogger(__name__)

#: Beside each sealed object: nonce, wrapped data key, key id and content type (nothing secret).
SIDECAR_SUFFIX = ".envelope.json"
_AAD_PREFIX = b"onvizit-object\x00"


class ObjectStorage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None:
        """Remove the object; a missing key is not an error."""
        ...


def _safe_key(key: str) -> str:
    parts = key.split("/")
    if not key or key.startswith("/") or "\x00" in key or any(p in ("", ".", "..") for p in parts):
        raise ValueError("invalid object key")
    return key


class FilesystemStorage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self.root / _safe_key(key)
        await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)

    async def get(self, key: str) -> bytes:
        return await asyncio.to_thread((self.root / _safe_key(key)).read_bytes)

    async def delete(self, key: str) -> None:
        await asyncio.to_thread((self.root / _safe_key(key)).unlink, missing_ok=True)


def _integrity_error() -> SafeError:
    # Says nothing about the object: keys carry session and record ids.
    return SafeError("storage_integrity", "Kayıt okunamadı.", status_code=500)


def _write_private(path: Path, data: bytes) -> Path:
    """``data`` in a new owner-only file beside ``path``, flushed to disk; the caller renames it."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return Path(tmp)


class EncryptedFilesystemStorage:
    """A folder of sealed objects: ``<key>`` holds AES-256-GCM ciphertext under a per-object data key,
    ``<key>.envelope.json`` the nonce and the data key wrapped by the key provider.

    The object key is bound into the seal, so files copied to another key do not open. Files are
    owner-only (0600 in 0700 folders) and are written to a temporary file and renamed, so a reader never
    sees half an object. The two renames are not one step: a crash between them leaves an object that
    fails closed (``storage_integrity``), never one that opens wrongly.
    """

    def __init__(self, root: Path, provider: KeyProvider) -> None:
        self.root = Path(root)
        self._provider = provider

    def _paths(self, key: str) -> tuple[Path, Path]:
        if _safe_key(key).endswith(SIDECAR_SUFFIX):
            raise ValueError("invalid object key")
        path = self.root / key
        return path, path.with_name(path.name + SIDECAR_SUFFIX)

    def _mkdirs(self, folder: Path) -> None:
        missing = []
        while not folder.is_dir():
            missing.append(folder)
            folder = folder.parent
        for d in reversed(missing):
            d.mkdir(mode=0o700, exist_ok=True)
            d.chmod(0o700)  # mkdir's mode is cut by the umask; make it exact

    def _write(self, path: Path, side: Path, ciphertext: bytes, envelope: bytes) -> None:
        self._mkdirs(path.parent)
        tmp_data = tmp_side = None
        try:
            tmp_data = _write_private(path, ciphertext)
            tmp_side = _write_private(side, envelope)
            os.replace(tmp_data, path)
            tmp_data = None
            os.replace(tmp_side, side)
            tmp_side = None
        finally:
            for tmp in (tmp_data, tmp_side):
                if tmp is not None:
                    tmp.unlink(missing_ok=True)

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        path, side = self._paths(key)
        sealed = await seal(self._provider, data, _AAD_PREFIX + key.encode())
        envelope = json.dumps(
            {
                "v": 1,
                "nonce": base64.b64encode(sealed.nonce).decode(),
                "wrapped_key": sealed.wrapped_key,
                "key_id": sealed.key_id,
                "content_type": content_type,
            }
        ).encode()
        await asyncio.to_thread(self._write, path, side, sealed.ciphertext, envelope)

    async def get(self, key: str) -> bytes:
        path, side = self._paths(key)
        ciphertext = await asyncio.to_thread(path.read_bytes)  # FileNotFoundError, like the plain folder
        try:
            doc = json.loads(await asyncio.to_thread(side.read_bytes))
            sealed = Sealed(
                ciphertext, base64.b64decode(doc["nonce"], validate=True), doc["wrapped_key"], doc["key_id"]
            )
            return await open_sealed(self._provider, sealed, _AAD_PREFIX + key.encode())
        except (OSError, ValueError, KeyError, TypeError, binascii.Error, InvalidTag) as exc:
            logger.warning("storage_integrity type=%s", type(exc).__name__)
            raise _integrity_error() from None

    async def delete(self, key: str) -> None:
        path, side = self._paths(key)
        await asyncio.to_thread(path.unlink, missing_ok=True)
        await asyncio.to_thread(side.unlink, missing_ok=True)


class S3Storage:
    def __init__(self, client: Any, bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=_safe_key(key),
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )

    async def get(self, key: str) -> bytes:
        resp = await asyncio.to_thread(self._client.get_object, Bucket=self._bucket, Key=_safe_key(key))
        return resp["Body"].read()

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self._client.delete_object, Bucket=self._bucket, Key=_safe_key(key))
