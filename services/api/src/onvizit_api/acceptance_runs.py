"""Issue 396, "Test ve kabul": the stored ``onvizitctl acceptance`` and ``drill`` runs, and the test devices.

:func:`clean` keeps only the closed shape of an ``onvizit.acceptance_run/1`` document: the kind, the kit
(a release version), the phase, two times and the rows (a check's name, pass/fail and a closed code). Free
text is refused, so no T.C. number, person, wording or answer can be stored. The table's row names are the
check names ``onvizitctl`` prints ("process.api", "interview kabul-1", "eval extraction", "drill model").
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.models import AcceptanceRun, BoothDevice

SCHEMA = "onvizit.acceptance_run/1"
KINDS = ("acceptance", "drill")
PHASES = ("", "commissioning", "production")
MAX_ROWS = 200
#: Shown on the page; the rest stay in the table.
RECENT = 20
_NAME = re.compile(r"^[a-z0-9][a-z0-9 ._:/-]{0,63}$")
_CODE = re.compile(r"^[a-z0-9_.:/-]{0,64}$")
_KIT = re.compile(r"^[0-9A-Za-z._+-]{0,64}$")
_DIGITS = re.compile(r"\d{6,}")


def _time(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError("a time is an ISO 8601 string")
    out = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return out if out.tzinfo else out.replace(tzinfo=UTC)


def clean(doc: Any) -> dict[str, Any]:
    """The run of ``doc`` in the stored shape; ValueError on anything else (a long run of digits included:
    a T.C. number never ends up in a row's name or code)."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError(f"expected a {SCHEMA} document")
    kind, kit, phase = doc.get("kind"), str(doc.get("kit") or ""), str(doc.get("phase") or "")
    if kind not in KINDS or not _KIT.match(kit) or phase not in PHASES:
        raise ValueError("a run has a known kind, a version-like kit and a known phase")
    raw = doc.get("rows")
    if not isinstance(raw, list) or not raw or len(raw) > MAX_ROWS:
        raise ValueError(f"a run has 1 to {MAX_ROWS} rows")
    rows = []
    for r in raw:
        if not isinstance(r, dict) or not isinstance(r.get("ok"), bool):
            raise ValueError("a row is a name, ok and a code")
        name, code = str(r.get("name") or ""), str(r.get("code") or "")
        if not _NAME.match(name) or not _CODE.match(code) or _DIGITS.search(name + " " + code):
            raise ValueError("a row's name and code are short closed words")
        rows.append({"name": name, "ok": r["ok"], "code": code})
    return {
        "kind": kind,
        "kit": kit,
        "phase": phase,
        "passed": all(r["ok"] for r in rows),
        "rows": rows,
        "started_at": _time(doc.get("started_at")),
        "finished_at": _time(doc.get("finished_at")) or datetime.now(UTC),
    }


async def record(db: AsyncSession, doc: Any) -> AcceptanceRun:
    run = AcceptanceRun(id=uuid.uuid4(), **clean(doc))
    db.add(run)
    await db.flush()
    return run


def view(run: AcceptanceRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "kind": run.kind,
        "kit": run.kit,
        "phase": run.phase,
        "passed": run.passed,
        "rows": run.rows,
        "failed": sum(not r.get("ok") for r in run.rows),
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat(),
    }


async def recent(db: AsyncSession, limit: int = RECENT) -> list[dict[str, Any]]:
    found = await db.execute(select(AcceptanceRun).order_by(AcceptanceRun.finished_at.desc()).limit(limit))
    return [view(r) for r in found.scalars()]


def device_view(d: BoothDevice) -> dict[str, Any]:
    """An enrolled kiosk: its label and dates; never its token."""
    return {
        "id": str(d.id),
        "label": d.label,
        "test": d.is_test,
        "enrolled_at": d.enrolled_at.isoformat(),
        "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None,
        "revoked": d.revoked_at is not None,
    }


async def devices(db: AsyncSession) -> list[dict[str, Any]]:
    found = await db.execute(select(BoothDevice).order_by(BoothDevice.is_test.desc(), BoothDevice.label))
    return [device_view(d) for d in found.scalars()]


async def mark_test(db: AsyncSession, device_id: str, test: bool) -> BoothDevice | None:
    try:
        key = uuid.UUID(device_id)
    except ValueError:
        return None
    device = await db.get(BoothDevice, key, with_for_update=True)
    if device is not None:
        device.is_test = test
    return device
