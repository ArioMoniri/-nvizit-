"""Clip object storage: S3 (production) or a local directory (dev/compose)."""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Protocol

SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def object_key(prefix: str, sha: str) -> str:
    if not SHA_RE.match(sha):
        raise ValueError("clip key must be a lowercase sha256 hex digest")
    return f"{prefix}{sha}.mp3"


class ClipStore(Protocol):
    prefix: str

    async def get(self, sha: str) -> bytes | None: ...

    async def put(self, sha: str, data: bytes) -> str: ...

    async def exists(self, sha: str) -> bool: ...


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

    async def put(self, sha: str, data: bytes) -> str:
        path = self._path(sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".clip.")
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
        return object_key(self.prefix, sha)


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

    async def exists(self, sha: str) -> bool:
        key = object_key(self.prefix, sha)

        def _head() -> bool:
            try:
                self.client.head_object(Bucket=self.bucket, Key=key)
            except self.client.exceptions.ClientError as exc:
                if exc.response.get("Error", {}).get("Code") in {"404", "NoSuchKey", "NotFound"}:
                    return False
                raise
            return True

        return await asyncio.to_thread(_head)

    async def put(self, sha: str, data: bytes) -> str:
        key = object_key(self.prefix, sha)
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType="audio/mpeg",
            CacheControl="public, max-age=31536000, immutable",
        )
        return key
