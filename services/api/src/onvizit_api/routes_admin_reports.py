"""The admin panel's line reports ("Satır bildirimleri", RB-57, contract section 16.1).

``platform_operator`` only. A report names the line (item, wording, clip or live, speaker, language), when it
was sent (the full time), from which booth screen and build and with which pack (migration 0029), the trace it
came from and a de-identified note; never a session, a visit or an identity. The list filters by category,
speaker, clip or live, language, day and whether it was handled; the admin marks a report handled (audited).

``/lines`` groups the same filters by line (``line_key``): how many reports, how many still open, the reasons,
the first and last time, the latest notes and the question's label from the catalogue; a whole line is marked
handled at once (one audit row). The question catalogue (RB-45) is where the line's clip is made again.
"""

from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from onvizit_obs import SafeError
from sqlalchemy import func, select, update

from onvizit_api import audit, traces
from onvizit_api.canonical import iso, utcnow
from onvizit_api.deps import admin_principal, services, tx
from onvizit_api.models import LineReport

router = APIRouter(prefix="/admin/v1/line-reports", tags=["admin"])

READERS = ("platform_operator",)
PAGE_DEFAULT, PAGE_MAX = 50, 200
#: The latest notes shown with a line.
LINE_NOTES = 3
_LINE_KEY = r"^[0-9a-f]{32}$"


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
        "reported_at": iso(r.reported_at),
        "screen": r.screen,
        "app_version": r.app_version,
        "kit_version": r.kit_version,
        "line_key": r.line_key,
    }


def _label(request: Request, department: str | None, item_id: str | None) -> str | None:
    """The question's Turkish label from the catalogue (signed wording, never a patient's), when known."""
    found = services(request).catalogue
    if not department or not item_id or found is None or not found.enabled:
        return None
    try:
        item = found.pack(department).items.get(item_id)
    except Exception:  # an unknown department, or a registry without packs: the line is shown by its id
        return None
    return str(item.label_tr) if item is not None and getattr(item, "label_tr", None) else None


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
                .order_by(LineReport.reported_at.desc(), LineReport.id)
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


@router.get("/lines")
async def report_lines(request: Request, response: Response) -> dict[str, Any]:
    """The reports grouped by line, the line most reported first (then the latest): the count, the open
    count, the reasons, the first and last time and the latest notes; the same filters as the list."""
    await admin_principal(request, *READERS)
    q = request.query_params
    try:
        offset = max(0, int(q.get("offset", "0")))
        limit = min(PAGE_MAX, max(1, int(q.get("limit", str(PAGE_DEFAULT)))))
    except ValueError:
        raise _bad() from None
    where = _filters(q)
    n = func.count().label("n")
    last = func.max(LineReport.reported_at).label("last_at")
    async with tx(request) as db:
        total = (
            await db.execute(select(func.count(func.distinct(LineReport.line_key))).where(*where))
        ).scalar_one()
        groups = (
            await db.execute(
                select(
                    LineReport.line_key,
                    n,
                    func.count().filter(LineReport.handled_at.is_(None)).label("open"),
                    func.min(LineReport.reported_at).label("first_at"),
                    last,
                )
                .where(*where)
                .group_by(LineReport.line_key)
                .order_by(n.desc(), last.desc(), LineReport.line_key)
                .offset(offset)
                .limit(limit)
            )
        ).all()
        keys = [g.line_key for g in groups]
        rows = (
            (
                await db.execute(
                    select(LineReport)
                    .where(*where, LineReport.line_key.in_(keys))
                    .order_by(LineReport.reported_at.desc(), LineReport.id)
                )
            )
            .scalars()
            .all()
            if keys
            else []
        )
    by_key: dict[str, list[LineReport]] = {}
    for r in rows:
        by_key.setdefault(r.line_key, []).append(r)
    items = []
    for g in groups:
        reports = by_key.get(g.line_key, [])
        latest = reports[0] if reports else None
        categories: dict[str, int] = {}
        speakers: dict[str, int] = {}
        for r in reports:
            categories[r.category] = categories.get(r.category, 0) + 1
            if r.speaker:
                speakers[r.speaker] = speakers.get(r.speaker, 0) + 1
        items.append(
            {
                "line_key": g.line_key,
                "count": g.n,
                "open": g.open,
                "first_at": iso(g.first_at),
                "last_at": iso(g.last_at),
                "categories": categories,
                "department": latest.department if latest else None,
                "item_id": latest.item_id if latest else None,
                "label": _label(request, latest.department, latest.item_id) if latest else None,
                "wording_id": latest.wording_id if latest else None,
                "clip_id": latest.clip_id if latest else None,
                "live": latest.live if latest else False,
                "language": latest.language if latest else None,
                "speaker": max(speakers, key=lambda s: speakers[s]) if speakers else None,
                "screens": sorted({r.screen for r in reports if r.screen}),
                "app_versions": sorted({r.app_version for r in reports if r.app_version}),
                "kit_versions": sorted({r.kit_version for r in reports if r.kit_version}),
                "notes": [
                    {"at": iso(r.reported_at), "category": r.category, "note": r.note}
                    for r in reports
                    if r.note
                ][:LINE_NOTES],
                "trace_ids": [str(r.trace_id) for r in reports if r.trace_id][:LINE_NOTES],
            }
        )
    response.headers["Cache-Control"] = "no-store"
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.post("/lines/{key}/handled")
async def line_handled(key: str, request: Request, body: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    """Mark every report of one line handled (``{"handled": true}``) or open again (``false``); one audit
    row with the number of reports changed."""
    who = await admin_principal(request, *READERS)
    if not isinstance(body, dict) or not isinstance(body.get("handled"), bool):
        raise _bad()
    if not re.match(_LINE_KEY, key):
        raise SafeError("not_found", "Bulunamadı.", status_code=404)
    handled = body["handled"]
    async with tx(request) as db:
        changed = await db.execute(
            update(LineReport)
            .where(
                LineReport.line_key == key,
                LineReport.handled_at.is_(None) if handled else LineReport.handled_at.is_not(None),
            )
            .values(handled_at=utcnow() if handled else None, handled_by=who.sub if handled else None)
        )
        n = int(changed.rowcount or 0)  # type: ignore[attr-defined]
        exists = (
            await db.execute(select(func.count()).select_from(LineReport).where(LineReport.line_key == key))
        ).scalar_one()
        if not exists:
            raise SafeError("not_found", "Bulunamadı.", status_code=404)
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="line_report.line_handled" if handled else "line_report.line_reopened",
            target_type="line_report_line",
            target_id=key,
            details={"roles": sorted(who.roles), "reports": n},
        )
        open_n = (
            await db.execute(
                select(func.count())
                .select_from(LineReport)
                .where(LineReport.line_key == key, LineReport.handled_at.is_(None))
            )
        ).scalar_one()
    return {"line_key": key, "changed": n, "count": exists, "open": open_n}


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
