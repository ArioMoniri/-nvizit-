"""Clip object storage: S3 (production) or a local directory (dev/compose).

Each clip also records the fingerprint of the voice that rendered it (``Voice.fingerprint``): S3
object metadata ``voice-fingerprint``, or a ``<sha>.voice`` sidecar file on the filesystem. A clip
without one (rendered before fingerprints existed) reads as ``None``, i.e. unknown settings.

Clips rendered on demand by ``POST /tts`` are *session clips*: their text can come from a patient's
session (the "Dinle" read-back), so they are marked (S3 metadata ``clip-kind: session``, or a
``<sha>.session`` sidecar file), served uncached and deleted by ``purge_session_clips`` after the
retention period. Pre-rendered static clips (clipbuild) carry no mark and are never purged.

A clip's letter timing (``voice/alignment.py``) is kept next to it as ``<prefix><sha>.align.json``: written
with the clip when the provider returns it, or by ``voice/align_clips.py`` in the bundle build, and deleted
with the clip (a session clip's file goes when the clip goes).

A clip's *master* (owner decision 110, ``voice/quality.py``) is kept next to it under
``<prefix>masters/<sha>.<master sha256 prefix>.<ext>``: content-addressed, so writing a new master never
touches the old one, which is removed only once the new pair has verified.
"""

from __future__ import annotations

import asyncio
import os
import re
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

SHA_RE = re.compile(r"^[0-9a-f]{64}$")
FINGERPRINT_META = "voice-fingerprint"
KIND_META = "clip-kind"
SESSION_KIND = "session"
STATIC_CACHE = "public, max-age=31536000, immutable"
SESSION_CACHE = "private, no-store"


_MASTER_RE = re.compile(r"^masters/[0-9a-f]{64}\.[0-9a-f]{16}\.(mp3|wav)$")


def master_object_key(prefix: str, name: str) -> str:
    if not _MASTER_RE.match(name):
        raise ValueError("bad master name")
    return f"{prefix}{name}"


def object_key(prefix: str, sha: str) -> str:
    if not SHA_RE.match(sha):
        raise ValueError("clip key must be a lowercase sha256 hex digest")
    return f"{prefix}{sha}.mp3"


ALIGN_SUFFIX = ".align.json"


def alignment_key(prefix: str, sha: str) -> str:
    """Where a clip's letter timing is kept: ``<prefix><sha>.align.json``."""
    if not SHA_RE.match(sha):
        raise ValueError("clip key must be a lowercase sha256 hex digest")
    return f"{prefix}{sha}{ALIGN_SUFFIX}"


class ClipStore(Protocol):
    prefix: str

    async def get(self, sha: str) -> bytes | None: ...

    async def put(
        self, sha: str, data: bytes, fingerprint: str | None = None, *, session: bool = False
    ) -> str: ...

    async def exists(self, sha: str) -> bool: ...

    async def is_session(self, sha: str) -> bool:
        """True for a clip rendered on demand (session text), False for a static or missing clip."""
        ...

    async def session_clips_before(self, cutoff: datetime) -> list[str]:
        """Keys of session clips last written before ``cutoff``."""
        ...

    async def delete(self, sha: str) -> None: ...

    async def list_clips(self) -> list[str]:
        """Sha of every clip object under the prefix (static and session alike)."""
        ...

    async def fingerprint(self, sha: str) -> str | None:
        """Voice fingerprint of the stored clip; None when there is no clip or it has none."""
        ...

    async def put_master(self, name: str, data: bytes) -> str: ...

    async def get_master(self, name: str) -> bytes | None: ...

    async def delete_master(self, name: str) -> None: ...

    async def list_masters(self, sha: str) -> list[str]:
        """Names of the masters kept for clip ``sha``."""
        ...

    async def put_alignment(self, sha: str, data: bytes) -> None:
        """Keep the letter timing of clip ``sha`` (``<sha>.align.json``)."""
        ...

    async def get_alignment(self, sha: str) -> bytes | None:
        """The letter timing of clip ``sha``; None when it has none."""
        ...


class FsClipStore:
    def __init__(self, root: str | Path, prefix: str = "clips/") -> None:
        self.root = Path(root)
        self.prefix = prefix

    def _path(self, sha: str) -> Path:
        return self.root / object_key(self.prefix, sha)

    def _found(self, sha: str) -> Path:
        """Where the clip is read from: under the prefix (what this store writes), else straight in the root.
        The pod's shipped clips (a release's ``media/clips``, a media pack's ``clips``) are flat ``<sha>.mp3``
        files, and ``ONVIZIT_CLIP_FS_ROOT`` names that folder; with the default prefix they would be looked
        for in ``clips/clips/`` and never found."""
        path = self._path(sha)
        if path.is_file() or not self.prefix:
            return path
        flat = self.root / object_key("", sha)
        return flat if flat.is_file() else path

    async def get(self, sha: str) -> bytes | None:
        path = self._found(sha)
        return path.read_bytes() if path.is_file() else None

    async def exists(self, sha: str) -> bool:
        return self._found(sha).is_file()

    async def shipped(self, sha: str) -> bool:
        """A pre-rendered clip of this key is here: one that came with the release or the media pack, or that
        the clip build stored, never one rendered on demand for a session."""
        path = self._found(sha)
        return path.is_file() and not path.with_suffix(".session").is_file()

    async def fingerprint(self, sha: str) -> str | None:
        path = self._path(sha)
        sidecar = path.with_suffix(".voice")
        if not path.is_file() or not sidecar.is_file():
            return None
        return sidecar.read_text(encoding="utf-8").strip() or None

    async def put(
        self, sha: str, data: bytes, fingerprint: str | None = None, *, session: bool = False
    ) -> str:
        path = self._path(sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write(path, data)
        sidecar = path.with_suffix(".voice")
        if fingerprint:
            self._write(sidecar, fingerprint.encode("utf-8"))
        else:
            sidecar.unlink(missing_ok=True)
        mark = path.with_suffix(".session")
        if session:
            self._write(mark, b"")
        else:
            mark.unlink(missing_ok=True)
        return object_key(self.prefix, sha)

    async def is_session(self, sha: str) -> bool:
        path = self._found(sha)
        return path.is_file() and path.with_suffix(".session").is_file()

    async def session_clips_before(self, cutoff: datetime) -> list[str]:
        folder = self.root / self.prefix
        if not folder.is_dir():
            return []
        old: list[str] = []
        for mark in folder.glob("*.session"):
            sha = mark.stem
            clip = mark.with_suffix(".mp3")
            if not SHA_RE.match(sha):
                continue
            if not clip.is_file():
                mark.unlink(missing_ok=True)
                continue
            if datetime.fromtimestamp(clip.stat().st_mtime, UTC) < cutoff:
                old.append(sha)
        return sorted(old)

    async def delete(self, sha: str) -> None:
        path = self._path(sha)
        for p in (path, path.with_suffix(".voice"), path.with_suffix(".session"), self._align(sha)):
            p.unlink(missing_ok=True)

    def _align(self, sha: str) -> Path:
        return self.root / alignment_key(self.prefix, sha)

    async def put_alignment(self, sha: str, data: bytes) -> None:
        path = self._align(sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write(path, data)

    async def get_alignment(self, sha: str) -> bytes | None:
        path = self._align(sha)
        return path.read_bytes() if path.is_file() and self._path(sha).is_file() else None

    async def list_clips(self) -> list[str]:
        folder = self.root / self.prefix
        if not folder.is_dir():
            return []
        return sorted(p.stem for p in folder.glob("*.mp3") if SHA_RE.match(p.stem) and p.is_file())

    async def put_master(self, name: str, data: bytes) -> str:
        path = self.root / master_object_key(self.prefix, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write(path, data)
        return master_object_key(self.prefix, name)

    async def get_master(self, name: str) -> bytes | None:
        path = self.root / master_object_key(self.prefix, name)
        return path.read_bytes() if path.is_file() else None

    async def delete_master(self, name: str) -> None:
        (self.root / master_object_key(self.prefix, name)).unlink(missing_ok=True)

    async def list_masters(self, sha: str) -> list[str]:
        folder = self.root / self.prefix / "masters"
        found = sorted(folder.glob(f"{sha}.*")) if SHA_RE.match(sha) and folder.is_dir() else []
        return [f"masters/{p.name}" for p in found if _MASTER_RE.match(f"masters/{p.name}")]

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

    async def put(
        self, sha: str, data: bytes, fingerprint: str | None = None, *, session: bool = False
    ) -> str:
        key = object_key(self.prefix, sha)
        metadata = {FINGERPRINT_META: fingerprint} if fingerprint else {}
        if session:
            metadata[KIND_META] = SESSION_KIND
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType="audio/mpeg",
            CacheControl=SESSION_CACHE if session else STATIC_CACHE,
            Metadata=metadata,
        )
        return key

    async def is_session(self, sha: str) -> bool:
        head = await self._head(sha)
        return head is not None and (head.get("Metadata") or {}).get(KIND_META) == SESSION_KIND

    async def session_clips_before(self, cutoff: datetime) -> list[str]:
        def _old() -> list[str]:
            found: list[str] = []
            token: str | None = None
            while True:
                extra = {"ContinuationToken": token} if token else {}
                page = self.client.list_objects_v2(Bucket=self.bucket, Prefix=self.prefix, **extra)
                for obj in page.get("Contents") or []:
                    name = str(obj["Key"])[len(self.prefix) :]
                    sha = name.removesuffix(".mp3")
                    if name.endswith(".mp3") and SHA_RE.match(sha) and obj["LastModified"] < cutoff:
                        found.append(sha)
                if not page.get("IsTruncated"):
                    return found
                token = page.get("NextContinuationToken")

        candidates = await asyncio.to_thread(_old)
        return [sha for sha in candidates if await self.is_session(sha)]

    async def delete(self, sha: str) -> None:
        for key in (object_key(self.prefix, sha), alignment_key(self.prefix, sha)):
            await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    async def put_alignment(self, sha: str, data: bytes) -> None:
        session = await self.is_session(sha)
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=alignment_key(self.prefix, sha),
            Body=data,
            ContentType="application/json",
            CacheControl=SESSION_CACHE if session else STATIC_CACHE,
        )

    async def get_alignment(self, sha: str) -> bytes | None:
        key = alignment_key(self.prefix, sha)

        def _get() -> bytes | None:
            try:
                return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            except self.client.exceptions.NoSuchKey:
                return None

        return await asyncio.to_thread(_get)

    async def list_clips(self) -> list[str]:
        def _all() -> list[str]:
            found: list[str] = []
            token: str | None = None
            while True:
                extra = {"ContinuationToken": token} if token else {}
                page = self.client.list_objects_v2(Bucket=self.bucket, Prefix=self.prefix, **extra)
                for obj in page.get("Contents") or []:
                    name = str(obj["Key"])[len(self.prefix) :]
                    sha = name.removesuffix(".mp3")
                    if name.endswith(".mp3") and SHA_RE.match(sha):
                        found.append(sha)
                if not page.get("IsTruncated"):
                    return sorted(found)
                token = page.get("NextContinuationToken")

        return await asyncio.to_thread(_all)

    async def put_master(self, name: str, data: bytes) -> str:
        key = master_object_key(self.prefix, name)
        mime = "audio/mpeg" if name.endswith(".mp3") else "audio/wav"
        await asyncio.to_thread(
            self.client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=mime,
            CacheControl=STATIC_CACHE,
        )
        return key

    async def get_master(self, name: str) -> bytes | None:
        key = master_object_key(self.prefix, name)

        def _get() -> bytes | None:
            try:
                return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
            except self.client.exceptions.NoSuchKey:
                return None

        return await asyncio.to_thread(_get)

    async def delete_master(self, name: str) -> None:
        key = master_object_key(self.prefix, name)
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=key)

    async def list_masters(self, sha: str) -> list[str]:
        if not SHA_RE.match(sha):
            return []
        start = f"{self.prefix}masters/{sha}."

        def _list() -> list[str]:
            page = self.client.list_objects_v2(Bucket=self.bucket, Prefix=start)
            names = [str(o["Key"])[len(self.prefix) :] for o in page.get("Contents") or []]
            return sorted(n for n in names if _MASTER_RE.match(n))

        return await asyncio.to_thread(_list)


async def purge_session_clips(store: ClipStore, retention_days: int, now: datetime | None = None) -> int:
    """Delete session clips older than ``retention_days``; returns how many were deleted. Static clips
    (no session mark) are never touched."""
    cutoff = (now or datetime.now(UTC)) - timedelta(days=retention_days)
    old = await store.session_clips_before(cutoff)
    for sha in old:
        await store.delete(sha)
    return len(old)
