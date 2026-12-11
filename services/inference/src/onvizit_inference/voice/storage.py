"""Clip object storage: S3 (production) or a local directory (dev/compose).

Each clip also records the fingerprint of the voice that rendered it (``Voice.fingerprint``): S3
object metadata ``voice-fingerprint``, or a ``<sha>.voice`` sidecar file on the filesystem. A clip
without one (rendered before fingerprints existed) reads as ``None``, i.e. unknown settings.
"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Protocol

SHA_RE = re.compile(r"^[0-9a-f]{64}$")
FINGERPRINT_META = "voice-fingerprint"


def object_key(prefix: str, sha: str) -> str:
    if not SHA_RE.match(sha):
        raise ValueError("clip key must be a lowercase sha256 hex digest")
    return f"{prefix}{sha}.mp3"


class ClipStore(Protocol):
    prefix: str

    async def get(self, sha: str) -> bytes | None: ...

    async def put(self, sha: str, data: bytes, fingerprint: str | None = None) -> str: ...

    async def exists(self, sha: str) -> bool: ...

    async def fingerprint(self, sha: str) -> str | None:
        """Voice fingerprint of the stored clip; None when there is no clip or it has none."""
        ...


class FsClipStore:
    def __init__(self, root: str | Path, prefix: str = "clips/") -> None:
        self.root = Path(root)
        self.prefix = prefix

    def _path(self, sha: str) -> Path:
        return self.root / object_key(self.prefix, sha)

    async def get(self, sha: str) -> bytes | None:
        path = self._path(sha)
        return path.read_bytes() if path.is_file() else None

    async def exists(self, sha: str) -> bool:
        return self._path(sha).is_file()

    async def fingerprint(self, sha: str) -> str | None:
        path = self._path(sha)
        sidecar = path.with_suffix(".voice")
        if not path.is_file() or not sidecar.is_file():
            return None
        return sidecar.read_text(encoding="utf-8").strip() or None

    async def put(self, sha: str, data: bytes, fingerprint: str | None = None) -> str:
        path = self._path(sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write(path, data)
        sidecar = path.with_suffix(".voice")
        if fingerprint:
            self._write(sidecar, fingerprint.encode("utf-8"))
        else:
            sidecar.unlink(missing_ok=True)
        return object_key(self.prefix, sha)

    @staticmethod
    def _write(path: Path, data: bytes) -> None:
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".clip.")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)


class S3ClipStore:
    def __init__(self, client: Any, bucket: str, prefix: str = "clips/") -> None:
        self.client = client
        self.bucket = bucket
        self.prefix = prefix

    async def get(self, sha: str) -> bytes | None:
        key = object_key(self.prefix, sha)

        def _get() -> bytes | None:
            try:
                return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            except self.client.exceptions.NoSuchKey:
                return None

        return await asyncio.to_thread(_get)

    async def _head(self, sha: str) -> dict[str, Any] | None:
        key = object_key(self.prefix, sha)

        def _head() -> dict[str, Any] | None:
            try:
                return dict(self.client.head_object(Bucket=self.bucket, Key=key) or {})
            except self.client.exceptions.ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                    return None
                raise

        return await asyncio.to_thread(_head)

    async def exists(self, sha: str) -> bool:
        return await self._head(sha) is not None

    async def fingerprint(self, sha: str) -> str | None:
        head = await self._head(sha)
        if head is None:
            return None
        return (head.get("Metadata") or {}).get(FINGERPRINT_META) or None

    async def put(self, sha: str, data: bytes, fingerprint: str | None = None) -> str:
        key = object_key(self.prefix, sha)
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType="audio/mpeg",
            CacheControl="public, max-age=31536000, immutable",
            Metadata={FINGERPRINT_META: fingerprint} if fingerprint else {},
        )
        return key
