"""The admin panel's conversation traces ("Görüşme izleri", RB-50, contract section 16).

``platform_operator`` only. A trace is named by its random id and its day; it holds de-identified text only
(:mod:`onvizit_api.traces`). The list filters by day, department, red and what went wrong (unread replies,
re-asks, premise denials, model errors); the summary names the items most often unread or re-asked; one
trace opens as its timeline; a filtered batch downloads as JSON Lines. Opening a trace and every download
are audited; nothing here changes a trace (the retention job is the only way one goes).
"""

from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from onvizit_obs import SafeError
from sqlalchemy import Boolean, Integer, cast, func, select, text

from onvizit_api import audit, traces
from onvizit_api.deps import admin_principal, services, tx
from onvizit_api.models import ConversationTrace, ConversationTraceEvent

router = APIRouter(prefix="/admin/v1/traces", tags=["admin"])

READERS = ("platform_operator",)
PAGE_DEFAULT, PAGE_MAX = 50, 200
EXPORT_MAX = 1000
SUMMARY_TOP = 10
#: The "went wrong" filters: each keeps the traces whose count is above zero.
FLAGS = {
    "unread": ConversationTrace.unread,
    "reasks": ConversationTrace.reasks,
    "premise_denials": ConversationTrace.premise_denials,
    "model_errors": ConversationTrace.model_errors,
}
_FIELDS = ("started_on", "department", "language", "red", "closed", "end_reason", *traces.COUNTS)


def _bad() -> SafeError:
    return SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422)


def _missing() -> SafeError:
    return SafeError("not_found", "Bulunamadı.", status_code=404)


def _flag(raw: Any) -> bool | None:
    if raw in (None, ""):
        return None
    if str(raw).lower() in ("true", "1", "yes"):
        return True
    if str(raw).lower() in ("false", "0", "no"):
        return False
    raise _bad()


def _filters(q: Any) -> list[Any]:
    """``from``/``to`` (ISO days, both inclusive), ``department``, ``red`` and the :data:`FLAGS`."""
    where: list[Any] = []
    try:
        if q.get("from"):
            where.append(ConversationTrace.started_on >= dt.date.fromisoformat(str(q["from"])))
        if q.get("to"):
            where.append(ConversationTrace.started_on <= dt.date.fromisoformat(str(q["to"])))
    except ValueError:
        raise _bad() from None
    if q.get("department"):
        where.append(ConversationTrace.department == str(q["department"])[:64])
    red = _flag(q.get("red"))
    if red is not None:
        where.append(ConversationTrace.red.is_(red))
    for name, column in FLAGS.items():
        if _flag(q.get(name)):
            where.append(column > 0)
    return where


def _header(row: ConversationTrace) -> dict[str, Any]:
    out: dict[str, Any] = {"trace_id": str(row.id)}
    for name in _FIELDS:
        value = getattr(row, name)
        out[name] = value.isoformat() if isinstance(value, dt.date) else value
    out["open"] = row.group_hash is not None
    return out


def _event(e: ConversationTraceEvent) -> dict[str, Any]:
    return {
        "seq": e.seq,
        "kind": e.kind,
        "t_ms": e.t_ms,
        "item_id": e.item_id,
        "wording_id": e.wording_id,
        "speaker": e.speaker,
        "data": e.data,
    }


async def _settings(request: Request) -> tuple[bool, int | None]:
    live = services(request).live
    if live is None:
        return False, None
    values = await live.get()
    return bool(values["traces.enabled"]), int(values["traces.retention_days"])


async def _audit(db: Any, who: Any, action: str, target: str, **details: Any) -> None:
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=action,
        target_type="conversation_trace",
        target_id=target,
        details={"roles": sorted(who.roles), **details},
    )


@router.get("")
async def trace_list(request: Request, response: Response) -> dict[str, Any]:
    """Traces newest first with their counts, the departments seen, the switch and the retention period."""
    await admin_principal(request, *READERS)
    q = request.query_params
    try:
        offset = max(0, int(q.get("offset", "0")))
        limit = min(PAGE_MAX, max(1, int(q.get("limit", str(PAGE_DEFAULT)))))
    except ValueError:
        raise _bad() from None
    where = _filters(q)
    on, days = await _settings(request)
    async with tx(request) as db:
        total = (
            await db.execute(select(func.count()).select_from(ConversationTrace).where(*where))
        ).scalar_one()
        rows = (
            await db.execute(
                select(ConversationTrace)
                .where(*where)
                .order_by(ConversationTrace.started_on.desc(), ConversationTrace.id)
                .offset(offset)
                .limit(limit)
            )
        ).scalars()
        items = [_header(r) for r in rows]
        departments = (
            await db.execute(
                select(ConversationTrace.department)
                .where(ConversationTrace.department.is_not(None))
                .distinct()
                .order_by(ConversationTrace.department)
            )
        ).scalars()
        departments = list(departments)
    response.headers["Cache-Control"] = "no-store"
    return {
        "items": items,
        "total": total,
        "offset": offset,
        "limit": limit,
        "enabled": on,
        "retention_days": days,
        "departments": departments,
    }


def _top(flag: str, where: list[Any]) -> Any:
    count = func.count().label("n")
    return (
        select(ConversationTraceEvent.item_id, count)
        .join(ConversationTrace, ConversationTrace.id == ConversationTraceEvent.trace_id)
        .where(
            *where,
            ConversationTraceEvent.kind.in_(("reply", "side_question")),
            ConversationTraceEvent.item_id.is_not(None),
            cast(ConversationTraceEvent.data[flag].astext, Boolean).is_(True),
        )
        .group_by(ConversationTraceEvent.item_id)
        .order_by(count.desc(), ConversationTraceEvent.item_id)
        .limit(SUMMARY_TOP)
    )


@router.get("/summary")
async def trace_summary(request: Request, response: Response) -> dict[str, Any]:
    """Over the filtered traces: how many, their summed counts, and the items most often unread, re-asked
    and premise-denied."""
    await admin_principal(request, *READERS)
    where = _filters(request.query_params)
    async with tx(request) as db:
        sums = (
            await db.execute(
                select(
                    func.count(),
                    func.count().filter(ConversationTrace.red.is_(True)),
                    *(
                        func.coalesce(func.sum(cast(getattr(ConversationTrace, c), Integer)), 0)
                        for c in traces.COUNTS
                    ),
                ).where(*where)
            )
        ).one()
        tops = {}
        for name, flag in (
            ("most_unread", "unread"),
            ("most_reasked", "reask"),
            ("most_premise_denied", "premise_denied"),
        ):
            tops[name] = [{"item_id": i, "n": n} for i, n in (await db.execute(_top(flag, where))).all()]
    response.headers["Cache-Control"] = "no-store"
    return {
        "traces": sums[0],
        "red": sums[1],
        "counts": dict(zip(traces.COUNTS, sums[2:], strict=True)),
        **tops,
    }


#: RB-57: one latency per event: a model call's own (route ``model:<lane>``) or a booth measurement.
_DAYS = text(
    """
WITH x AS (
  SELECT t.started_on AS day, t.id AS trace_id, e.item_id, e.wording_id, e.speaker,
         CASE WHEN e.kind = 'model_call' THEN 'model:' || (e.data->>'lane')
              ELSE e.data->>'route' END AS route,
         CASE WHEN e.kind = 'model_call' THEN (e.data->>'latency_ms')::int
              ELSE (e.data->>'ms')::int END AS ms
  FROM conversation_trace_event e JOIN conversation_trace t ON t.id = e.trace_id
  WHERE e.kind IN ('model_call', 'timing') AND t.started_on BETWEEN :lo AND :hi
)
SELECT day, route, count(*) AS n,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY ms)) AS p50,
       round(percentile_cont(0.95) WITHIN GROUP (ORDER BY ms)) AS p95, max(ms) AS max
FROM x WHERE ms IS NOT NULL AND route IS NOT NULL GROUP BY day, route ORDER BY day DESC, route
"""
)
_SLOWEST = text(
    """
WITH x AS (
  SELECT t.started_on AS day, t.id AS trace_id, e.item_id, e.wording_id, e.speaker,
         CASE WHEN e.kind = 'model_call' THEN 'model:' || (e.data->>'lane')
              ELSE e.data->>'route' END AS route,
         CASE WHEN e.kind = 'model_call' THEN (e.data->>'latency_ms')::int
              ELSE (e.data->>'ms')::int END AS ms
  FROM conversation_trace_event e JOIN conversation_trace t ON t.id = e.trace_id
  WHERE e.kind IN ('model_call', 'timing') AND t.started_on BETWEEN :lo AND :hi
)
SELECT day, route, ms, item_id, wording_id, speaker, trace_id FROM x
WHERE ms IS NOT NULL AND route IS NOT NULL ORDER BY ms DESC LIMIT :top
"""
)


@router.get("/latency")
async def trace_latency(request: Request, response: Response) -> dict[str, Any]:
    """RB-57: p50 / p95 per day and route (model lanes, clips, live speech, speech to text) between
    ``from`` and ``to`` (default the last 14 days), and the slowest lines."""
    await admin_principal(request, *READERS)
    q = request.query_params
    try:
        hi = dt.date.fromisoformat(q["to"]) if q.get("to") else dt.date.today()
        lo = dt.date.fromisoformat(q["from"]) if q.get("from") else hi - dt.timedelta(days=13)
    except ValueError:
        raise _bad() from None
    if lo > hi:
        raise _bad()
    async with tx(request) as db:
        days = (await db.execute(_DAYS, {"lo": lo, "hi": hi})).mappings().all()
        slow = (await db.execute(_SLOWEST, {"lo": lo, "hi": hi, "top": SUMMARY_TOP * 2})).mappings().all()
    response.headers["Cache-Control"] = "no-store"
    return {
        "from": lo.isoformat(),
        "to": hi.isoformat(),
        "days": [
            {
                "day": r["day"].isoformat(),
                "route": r["route"],
                "n": r["n"],
                "p50": int(r["p50"]),
                "p95": int(r["p95"]),
                "max": r["max"],
            }
            for r in days
        ],
        "slowest": [
            {
                **{k: r[k] for k in ("route", "ms", "item_id", "wording_id", "speaker")},
                "day": r["day"].isoformat(),
                "trace_id": str(r["trace_id"]),
            }
            for r in slow
        ],
    }


async def _trace(db: Any, trace_id: str) -> ConversationTrace:
    try:
        tid = uuid.UUID(trace_id)
    except ValueError:
        raise _missing() from None
    row = await db.get(ConversationTrace, tid)
    if row is None:
        raise _missing()
    return row


async def _events(db: Any, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    out: dict[uuid.UUID, list[dict[str, Any]]] = {i: [] for i in ids}
    rows = await db.execute(
        select(ConversationTraceEvent)
        .where(ConversationTraceEvent.trace_id.in_(ids))
        .order_by(ConversationTraceEvent.trace_id, ConversationTraceEvent.t_ms, ConversationTraceEvent.seq)
    )
    for e in rows.scalars():
        out[e.trace_id].append(_event(e))
    return out


@router.get("/{trace_id}")
async def trace_open(trace_id: str, request: Request, response: Response) -> dict[str, Any]:
    """One trace with its events in order; audited."""
    who = await admin_principal(request, *READERS)
    async with tx(request) as db:
        row = await _trace(db, trace_id)
        events = (await _events(db, [row.id]))[row.id]
        await _audit(db, who, "traces.viewed", str(row.id), events=len(events))
    response.headers["Cache-Control"] = "no-store"
    return {**_header(row), "events": events}


@router.post("/export")
async def trace_export(request: Request, body: Annotated[dict[str, Any], Body()]) -> Response:
    """The filtered traces (the list's filters, in the body) as JSON Lines, one trace with its events per
    line, at most :data:`EXPORT_MAX`; audited with the number of traces and the filters."""
    who = await admin_principal(request, *READERS)
    if not isinstance(body, dict):
        raise _bad()
    where = _filters(body)
    async with tx(request) as db:
        rows = list(
            (
                await db.execute(
                    select(ConversationTrace)
                    .where(*where)
                    .order_by(ConversationTrace.started_on, ConversationTrace.id)
                    .limit(EXPORT_MAX + 1)
                )
            ).scalars()
        )
        if not rows:
            raise _missing()
        if len(rows) > EXPORT_MAX:
            raise SafeError("too_many_traces", "Bir seferde en çok 1000 iz indirilir.", status_code=422)
        events = await _events(db, [r.id for r in rows])
        lines = [
            json.dumps({"schema": traces.SCHEMA, **_header(r), "events": events[r.id]}, ensure_ascii=False)
            for r in rows
        ]
        kept = {
            k: body[k] for k in ("from", "to", "department", "red", *FLAGS) if body.get(k) not in (None, "")
        }
        await _audit(db, who, "traces.exported", "batch", traces=len(rows), filters=kept)
    name = f"gorusme-izleri-{dt.date.today():%Y%m%d}.jsonl"
    return Response(
        "\n".join(lines) + "\n",
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="{name}"'},
    )
