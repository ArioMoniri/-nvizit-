"""The admin panel's line reports ("Satır bildirimleri", RB-57, contract section 16.1).

``platform_operator`` only. A report names the line (item, wording, clip or live, speaker, language), the
trace it came from and a de-identified note; never a session, a visit or an identity. The list filters by
category, speaker, clip or live, language, day and whether it was handled; the admin marks a report handled
(audited). The question catalogue (RB-45) is where the line's clip is made again.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from onvizit_obs import SafeError
from sqlalchemy import func, select

from onvizit_api import audit, traces
from onvizit_api.canonical import iso, utcnow
from onvizit_api.deps import admin_principal, tx
from onvizit_api.models import LineReport

router = APIRouter(prefix="/admin/v1/line-reports", tags=["admin"])

READERS = ("platform_operator",)
PAGE_DEFAULT, PAGE_MAX = 50, 200


def _bad() -> SafeError:
    return SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422)


def _filters(q: Any) -> list[Any]:
    where: list[Any] = []
    try:
        if q.get("from"):
            where.append(LineReport.reported_on >= dt.date.fromisoformat(str(q["from"])))
        if q.get("to"):
            where.append(LineReport.reported_on <= dt.date.fromisoformat(str(q["to"])))
    except ValueError:
        raise _bad() from None
    if q.get("category"):
        if q["category"] not in traces.REPORT_CATEGORIES:
            raise _bad()
        where.append(LineReport.category == q["category"])
    if q.get("speaker"):
        where.append(LineReport.speaker == str(q["speaker"])[:8])
    if q.get("language"):
        where.append(LineReport.language == str(q["language"])[:8])
    if q.get("clip") in ("live", "clip"):
        where.append(LineReport.live.is_(q["clip"] == "live"))
    elif q.get("clip"):
        where.append(LineReport.clip_id == str(q["clip"])[:64])
    if q.get("handled") in ("true", "false"):
        handled = LineReport.handled_at.is_not(None)
        where.append(handled if q["handled"] == "true" else ~handled)
    return where


def _view(r: LineReport) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "trace_id": str(r.trace_id) if r.trace_id else None,
        "reported_on": r.reported_on.isoformat(),
        "category": r.category,
        "department": r.department,
        "item_id": r.item_id,
        "wording_id": r.wording_id,
        "clip_id": r.clip_id,
        "live": r.live,
        "speaker": r.speaker,
        "language": r.language,
        "note": r.note,
        "handled_at": iso(r.handled_at) if r.handled_at else None,
        "handled_by": r.handled_by,
    }


@router.get("")
async def report_list(request: Request, response: Response) -> dict[str, Any]:
    """Reports newest first, with the counts per category over the same filters."""
    await admin_principal(request, *READERS)
    q = request.query_params
    try:
        offset = max(0, int(q.get("offset", "0")))
        limit = min(PAGE_MAX, max(1, int(q.get("limit", str(PAGE_DEFAULT)))))
    except ValueError:
        raise _bad() from None
    where = _filters(q)
    async with tx(request) as db:
        total = (await db.execute(select(func.count()).select_from(LineReport).where(*where))).scalar_one()
        rows = (
            await db.execute(
                select(LineReport)
                .where(*where)
                .order_by(LineReport.reported_on.desc(), LineReport.id)
                .offset(offset)
                .limit(limit)
            )
        ).scalars()
        items = [_view(r) for r in rows]
        per = await db.execute(
            select(LineReport.category, func.count()).where(*where).group_by(LineReport.category)
        )
        counts = {category: n for category, n in per.all()}
    response.headers["Cache-Control"] = "no-store"
    return {"items": items, "total": total, "offset": offset, "limit": limit, "counts": counts}


@router.post("/{report_id}/handled")
async def report_handled(
    report_id: str, request: Request, body: Annotated[dict[str, Any], Body()]
) -> dict[str, Any]:
    """Mark a report handled (``{"handled": true}``) or open again (``false``); audited."""
    who = await admin_principal(request, *READERS)
    if not isinstance(body, dict) or not isinstance(body.get("handled"), bool):
        raise _bad()
    try:
        rid = uuid.UUID(report_id)
    except ValueError:
        raise SafeError("not_found", "Bulunamadı.", status_code=404) from None
    async with tx(request) as db:
        row = await db.get(LineReport, rid, with_for_update=True)
        if row is None:
            raise SafeError("not_found", "Bulunamadı.", status_code=404)
        row.handled_at, row.handled_by = (utcnow(), who.sub) if body["handled"] else (None, None)
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="line_report.handled" if body["handled"] else "line_report.reopened",
            target_type="line_report",
            target_id=str(row.id),
            details={"roles": sorted(who.roles), "category": row.category},
        )
        out = _view(row)
    return out
