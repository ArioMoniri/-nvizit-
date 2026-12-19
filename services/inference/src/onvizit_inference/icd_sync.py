"""The ICD tables activated in the admin panel, fetched from services/api and put to use with no restart.

services/api keeps every imported table version and says which one is active (``GET
/internal/icd/active``: the version's name, the sha256 of its manifest and its files). This service
asks every ``runtime_settings_interval_s`` and whenever its status or self-check is called. A version
it does not hold yet is downloaded file by file into a new directory under ``icd_cache_dir``, checked
(the sha256 of every file, the manifest's own sha256, and a full load of the tables) and only then
handed to the lane's :class:`~onvizit_inference.lanes.icd.IcdRuntime`. A download that fails a check
is thrown away and the tables in use stay.

A file name from the answer is used as a file name only when it is a plain name; sizes are bounded.
Nothing here logs a code or a title: the version's name, counts and error classes only.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import shutil
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx
from onvizit_protocols import icd_tables

from onvizit_inference.config import Settings
from onvizit_inference.lanes.icd import IcdRuntime

log = logging.getLogger(__name__)

MAX_FILES = 16
MAX_FILE_BYTES = 128 << 20
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_VERSION = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class IcdSync:
    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient,
        runtime: IcdRuntime,
        *,
        interval_s: float = 15.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.client = client
        self.runtime = runtime
        self.interval_s = interval_s
        self.sleep = sleep
        self._base = settings.api_base_url.rstrip("/") + "/internal/icd"
        self._headers = (
            {"Authorization": f"Bearer {settings.internal_token}"} if settings.internal_token else {}
        )
        self._cache = Path(settings.icd_cache_dir or tempfile.mkdtemp(prefix="onvizit-icd-"))
        self._lock = asyncio.Lock()
        #: (version, manifest sha256) of the tables this process fetched and uses.
        self.current: tuple[str, str] | None = None

    async def _get(self, path: str) -> httpx.Response:
        resp = await self.client.get(self._base + path, headers=self._headers, timeout=30.0)
        resp.raise_for_status()
        return resp

    async def _fetch(self, version: str, digest: str, files: list[Any]) -> Path:
        """The checked directory of a version. Raises ValueError when anything is not as announced."""
        if not 0 < len(files) <= MAX_FILES:
            raise ValueError("files")
        target = self._cache / f"{version}-{digest[:12]}"
        self._cache.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=".fetch-", dir=self._cache))
        try:
            for item in files:
                name, sha = item["name"], item["sha256"]
                if not (isinstance(name, str) and _NAME.match(name) and isinstance(sha, str)):
                    raise ValueError("file name")
                data = (await self._get(f"/files/{version}/{name}")).content
                if len(data) > MAX_FILE_BYTES or hashlib.sha256(data).hexdigest() != sha:
                    raise ValueError("file hash")
                (work / name).write_bytes(data)
            tables = await asyncio.to_thread(icd_tables.load, work)
            if tables.digest != digest:
                raise ValueError("manifest hash")
            if target.exists():
                shutil.rmtree(target)
            work.replace(target)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return target

    def _sweep(self, keep: Path) -> None:
        for path in self._cache.iterdir():
            if path != keep and path.is_dir():
                shutil.rmtree(path, ignore_errors=True)

    async def pull(self) -> bool:
        """One pull. False when the answer could not be used; the tables in use then stay."""
        async with self._lock:
            try:
                body = (await self._get("/active")).json()
                version, digest = body["version_id"], body["manifest_sha256"]
                if version is None:
                    if self.current is not None or self.runtime.version is not None:
                        log.info("icd_tables_none_active")
                    self.current = None
                    self.runtime.use("", None)
                    return True
                if not (isinstance(version, str) and _VERSION.match(version)):
                    raise ValueError("version")
                if not (isinstance(digest, str) and _SHA256.match(digest)):
                    raise ValueError("digest")
                if self.current == (version, digest):
                    return True
                directory = await self._fetch(version, digest, body["files"])
            except (
                httpx.HTTPError,
                ValueError,
                KeyError,
                TypeError,
                OSError,
                icd_tables.IcdTableError,
            ) as exc:
                log.warning("icd_tables_pull_failed", extra={"error": type(exc).__name__})
                return False
            self.runtime.use(str(directory), version)
            self.current = (version, digest)
            await asyncio.to_thread(self._sweep, directory)
            log.info("icd_tables_in_use", extra={"version": version})
            return True

    async def run(self) -> None:
        while True:
            await self.pull()
            await self.sleep(self.interval_s)
