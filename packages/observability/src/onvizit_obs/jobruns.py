"""The last run of each periodic data job (the retention rounds), for ``onvizitctl health``.

On the pod (``ONVIZIT_JOB_STATE_DIR``, the run folder's ``jobs``) every round of a retention job leaves
one small JSON file, ``<job>.json``: when it last ran, how that run ended, and when it last ran without
an error, with its period, so that a reader knows when the next one was due. ``onvizitctl health``
turns each file into a ``retention.<job>`` check (``onvizit_ctl.health.check_jobs``) and the admin
panel shows it through the pod's health report.

A file holds names, times, closed codes and counts only, never a path, an address or patient data;
the error of a failed run is its exception class name. Writing is best effort: a full disk or a
read-only folder never stops the job itself. With no folder configured (the cloud) nothing is written.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import re
from pathlib import Path
from typing import Any

SCHEMA = "onvizit.jobrun/1"
#: Job names: the file name and the health check's suffix.
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


def _now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class JobRuns:
    """Records the rounds of the periodic jobs in ``folder`` (empty: records nothing)."""

    def __init__(self, folder: str | os.PathLike[str] | None) -> None:
        self.folder = Path(folder) if folder else None

    @property
    def enabled(self) -> bool:
        return self.folder is not None

    def path(self, job: str) -> Path | None:
        if self.folder is None or not _NAME.match(job):
            return None
        return self.folder / f"{job}.json"

    def read(self, job: str) -> dict[str, Any] | None:
        path = self.path(job)
        if path is None:
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _write(self, job: str, doc: dict[str, Any]) -> None:
        path = self.path(job)
        if path is None:
            return
        with contextlib.suppress(OSError):
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps(doc, sort_keys=True), encoding="utf-8")
            os.chmod(tmp, 0o640)
            os.replace(tmp, path)

    def record(
        self,
        job: str,
        *,
        interval_s: float,
        error: BaseException | None = None,
        counts: dict[str, int] | None = None,
    ) -> None:
        """One round of ``job`` ended: without an error (``counts`` of what it removed) or with ``error``."""
        if self.folder is None:
            return
        doc = self.read(job) or {}
        at = _now()
        doc.update(
            schema=SCHEMA,
            job=job,
            scheduled=True,
            interval_s=int(interval_s),
            last_run_at=at,
            last_outcome="failed" if error is not None else "ok",
        )
        doc.pop("reason", None)
        if error is not None:
            doc["last_error"] = type(error).__name__[:64]
        else:
            doc.pop("last_error", None)
            doc["last_ok_at"] = at
            doc["last_counts"] = {str(k)[:32]: int(v) for k, v in (counts or {}).items()}
        self._write(job, doc)

    def not_scheduled(self, job: str, reason: str) -> None:
        """``job`` does not run in this process's configuration (``reason``: a closed code)."""
        if self.folder is None:
            return
        doc = {"schema": SCHEMA, "job": job, "scheduled": False, "reason": reason[:64], "noted_at": _now()}
        self._write(job, doc)
