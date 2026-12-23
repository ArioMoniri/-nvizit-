"""The pod's own health (``onvizitctl health``) as alerts for the admin panel.

On the pod nobody watches the server's terminal, so the findings of ``onvizitctl health`` (disk space,
backups, the clock, certificates, a process down, a migration pending) also reach the admin panel.
:class:`PodHealth` runs ``onvizitctl --config <bootstrap> health --json`` (the same release's
environment) every :data:`REFRESH_S` seconds, keeps the last report in ``var/run/health.json`` and in
memory, and :func:`alerts` turns each warn/fail check into one alert with a kind the panel groups by;
:func:`jobs` lists the retention rounds' last runs (``retention.*``) whatever their status.

The report holds names, codes, numbers and short notes only, never an address, a path or a secret
(``onvizit_ctl.health``); :func:`alerts` passes on no more than that. The cloud deployment has no
bootstrap file: there the refresher is off and the route answers ``configured: false``.
"""

from __future__ import annotations

import asyncio
import contextlib
import datetime as dt
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

logger = logging.getLogger("onvizit.pod_health")

#: How often the report is renewed (``onvizitctl health`` runs the content self-checks: not cheap).
REFRESH_S = 900.0
#: A report older than this is shown as stale: the refresher stopped or the check hangs.
STALE_S = 3 * REFRESH_S
#: The longest one ``onvizitctl health`` may take.
RUN_TIMEOUT_S = 300.0

#: Check name (or its prefix) -> the alert's kind, which the panel names and groups by.
KINDS: tuple[tuple[str, str], ...] = (
    ("disk", "disk"),
    ("backup", "backup"),
    ("host_clock", "clock"),
    ("clock_offset", "clock"),
    ("certificate.", "certificate"),
    ("tls", "certificate"),
    ("process.", "service_down"),
    ("endpoint.", "endpoint"),
    ("resources", "resources"),
    ("retention.", "retention"),
)
#: Database codes that mean the migrations of the installed release have not all run.
MIGRATION_CODES = frozenset({"not_migrated", "schema_differs"})
#: Detail fields an alert may carry: numbers and closed codes, never free text beyond the note.
DETAIL_FIELDS = (
    "days_left", "free_percent", "skew_s", "offset_s", "age_h", "reason", "revision", "expected",
    "last_ok_at", "hours_since", "interval_s",
)  # fmt: skip
#: The retention rounds' fields the panel lists for every job, whatever its status.
JOB_FIELDS = ("last_ok_at", "last_run_at", "hours_since", "interval_s", "outcome", "deleted", "reason")


def kind_of(check: dict[str, Any]) -> str:
    name = str(check.get("name", ""))
    if name == "database":
        return "migration_pending" if check.get("code") in MIGRATION_CODES else "service_down"
    for prefix, kind in KINDS:
        if name == prefix or (prefix.endswith(".") and name.startswith(prefix)):
            return kind
    return "other"


def alerts(report: dict[str, Any]) -> list[dict[str, Any]]:
    """One alert per check that is ``warn`` or ``fail``: failing and required ones first."""
    out = []
    for check in report.get("checks") or []:
        if not isinstance(check, dict) or check.get("status") not in ("warn", "fail"):
            continue
        detail = check.get("detail") if isinstance(check.get("detail"), dict) else {}
        alert: dict[str, Any] = {
            "kind": kind_of(check),
            "check": str(check.get("name", ""))[:64],
            "status": check["status"],
            "required": bool(check.get("required")),
            "code": str(check.get("code", ""))[:64],
        }
        note = detail.get("note")
        if isinstance(note, str) and note:
            alert["note"] = note[:400]
        for key in DETAIL_FIELDS:
            value = detail.get(key)
            if isinstance(value, (int, float, str)) and not isinstance(value, bool):
                alert[key] = value if not isinstance(value, str) else value[:120]
        out.append(alert)
    rank = {"fail": 0, "warn": 1}
    out.sort(key=lambda a: (rank[a["status"]], not a["required"], a["kind"], a["check"]))
    return out


def jobs(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Every ``retention.*`` check of the report, whatever its status: the job, when it last ran without
    an error and how it ended (``onvizit_ctl.health.check_job``)."""
    out = []
    for check in report.get("checks") or []:
        if not isinstance(check, dict) or not str(check.get("name", "")).startswith("retention."):
            continue
        detail = check.get("detail") if isinstance(check.get("detail"), dict) else {}
        job: dict[str, Any] = {
            "job": str(check["name"]).removeprefix("retention.")[:40],
            "status": str(check.get("status", ""))[:16],
            "code": str(check.get("code", ""))[:64],
        }
        for key in JOB_FIELDS:
            value = detail.get(key)
            if isinstance(value, (int, float, str)) and not isinstance(value, bool):
                job[key] = value if not isinstance(value, str) else value[:64]
        out.append(job)
    return sorted(out, key=lambda j: j["job"])


def _age_s(report: dict[str, Any], now: dt.datetime) -> float | None:
    try:
        at = dt.datetime.strptime(str(report.get("generated_at")), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=dt.UTC
        )
    except ValueError:
        return None
    return (now - at).total_seconds()


class PodHealth:
    """Keeps the last ``onvizitctl health`` report of this pod."""

    def __init__(self, bootstrap_file: str, report_file: str, *, interval_s: float = REFRESH_S) -> None:
        self.bootstrap = bootstrap_file
        self.path = Path(report_file) if report_file else None
        self.interval_s = interval_s
        self.report: dict[str, Any] | None = None
        self.last_error = ""
        if self.path is not None:
            with contextlib.suppress(OSError, ValueError):
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                self.report = loaded if isinstance(loaded, dict) else None

    @property
    def configured(self) -> bool:
        return bool(self.bootstrap)

    def command(self) -> list[str]:
        return [sys.executable, "-m", "onvizit_ctl", "--config", self.bootstrap, "health", "--json"]

    async def refresh(self) -> bool:
        """One run of ``onvizitctl health``; True when a report came back (any status)."""
        if not self.configured:
            return False
        try:
            proc = await asyncio.create_subprocess_exec(
                *self.command(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                env={k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "LANG", "TZ")},
            )
            out, _ = await asyncio.wait_for(proc.communicate(), RUN_TIMEOUT_S)
            report = json.loads(out or b"{}")
        except (OSError, ValueError, TimeoutError) as exc:
            self.last_error = type(exc).__name__
            logger.warning("pod_health_failed reason=%s", self.last_error)
            return False
        if not isinstance(report, dict) or "checks" not in report:
            self.last_error = "no_report"
            return False
        self.report, self.last_error = report, ""
        if self.path is not None:
            with contextlib.suppress(OSError):
                tmp = self.path.with_name(f".{self.path.name}.tmp")
                tmp.write_text(json.dumps(report), encoding="utf-8")
                os.chmod(tmp, 0o600)
                os.replace(tmp, self.path)
        return True

    async def run(self) -> None:
        while True:
            await self.refresh()
            await asyncio.sleep(self.interval_s)

    def view(self, now: dt.datetime | None = None) -> dict[str, Any]:
        """The admin panel's answer: the report's status, when it was made, and its alerts."""
        if not self.configured:
            return {"configured": False, "alerts": []}
        if self.report is None:
            return {"configured": True, "status": "unknown", "stale": True, "alerts": [],
                    "error": self.last_error or "pending"}  # fmt: skip
        age = _age_s(self.report, now or dt.datetime.now(dt.UTC))
        return {
            "configured": True,
            "status": self.report.get("status", "unknown"),
            "phase": self.report.get("phase"),
            "generated_at": self.report.get("generated_at"),
            "stale": age is None or age > STALE_S,
            "alerts": alerts(self.report),
            "jobs": jobs(self.report),
        }
