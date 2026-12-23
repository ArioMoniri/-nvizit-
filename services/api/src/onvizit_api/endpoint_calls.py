"""The recent calls of every endpoint, for the drill-down of the admin panel's "Bağlantılar" page.

``endpoint_call`` (migration 0027) keeps, for 7 days and at most ``endpoint_calls_max_rows`` rows, each
outbound call of the api and of the speech and model service, and each request the api served: method, route
label (ids replaced, :func:`onvizit_obs.endpoints.route_label`), parameter names (values replaced), status,
length, size, retry number, the lane or session step that called, an error code and the *shape* of the
request and error bodies (field names and value kinds). The same redaction as the in-memory telemetry: no
identity number, name, phone number or text is ever written here (the database endpoint, one call per SQL
statement, is not kept one by one).

:func:`query` filters by endpoint, status, route and time and draws each endpoint's timeline.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from onvizit_obs import SafeError
from onvizit_obs.endpoints import (
    HIDDEN,
    Call,
    CallDetail,
    error_code_of,
    query_names,
    route_label,
    safe_name,
)
from sqlalchemy import BigInteger, ColumnElement, Select, cast, extract, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.models import EndpointCall

UNKEPT = frozenset({"database"})
KEEP = timedelta(days=7)
BUFFER_MAX = 50_000
PAGE_DEFAULT, PAGE_MAX = 100, 500
TIMELINE_POINTS = 120
#: Status filters besides an exact status (``503``, ``timeout``).
STATUS_GROUPS = ("ok", "error", "2xx", "3xx", "4xx", "5xx")
_STATUS = re.compile(r"^[a-z0-9_]{1,16}$")
_ROUTE = re.compile(r"^[A-Za-z0-9 _/{}.:-]{1,96}$")
_TIMELINE_STEPS = (60, 300, 900, 3600, 21600, 86400)


def _shape(value: Any) -> Any:
    """A shape from the other service, shaped again: only names and kinds can pass."""
    if isinstance(value, dict):
        return {
            safe_name(k): _shape(v) if isinstance(v, dict) else _kind(v) for k, v in list(value.items())[:32]
        }
    return None if value is None else _kind(value)


_KINDS = re.compile(r"^(text|empty|number|bool|null|other|list\[\d{1,6}\]|object\[\d{1,6}\])$")


def _kind(value: Any) -> str:
    return value if isinstance(value, str) and _KINDS.match(value) else HIDDEN


def _short(value: Any, n: int) -> str | None:
    return value[:n] if isinstance(value, str) and value else None


def parse_remote(items: Any) -> list[tuple[str, Call]]:
    """The calls of ``GET /internal/telemetry?since=`` of the speech and model service. Everything is checked
    again here: a route is relabelled, names and shapes pass :func:`safe_name` and :func:`_shape`."""
    out: list[tuple[str, Call]] = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        endpoint, ts = item.get("endpoint"), item.get("ts")
        if not isinstance(endpoint, str) or not isinstance(ts, int | float) or endpoint in UNKEPT:
            continue
        route = str(item.get("route") or "")
        method, _, path = route.partition(" ")
        code = item.get("error_code")
        retries = item.get("retries")
        detail = CallDetail(
            method=_short(item.get("method"), 8),
            query=query_names(str(item.get("query") or "").replace(HIDDEN, "")),
            bytes=item.get("bytes") if isinstance(item.get("bytes"), int) else None,
            retries=retries if isinstance(retries, int) and 0 <= retries < 100 else 0,
            caller=safe_name(item["caller"]) if isinstance(item.get("caller"), str) else None,
            error_code=error_code_of({"code": code}) if isinstance(code, str) else None,
            error_shape=_shape(item.get("error_shape")),
            request_shape=_shape(item.get("request_shape")),
        )
        status = str(item.get("status") or "error")
        out.append(
            (
                safe_name(endpoint),
                Call(
                    at=float(ts),
                    route=route_label(method or "GET", path or "/"),
                    status=status if _STATUS.match(status) else "error",
                    ms=max(0, int(item.get("ms") or 0)),
                    ok=bool(item.get("ok")),
                    detail=detail,
                ),
            )
        )
    return out


async def last_seen(db: AsyncSession, service: str) -> float | None:
    at = (
        await db.execute(text("SELECT max(at) FROM endpoint_call WHERE service = :s"), {"s": service})
    ).scalar_one()
    return at.timestamp() if at is not None else None


def _row(service: str, endpoint: str, c: Call) -> dict[str, Any]:
    d = c.detail
    return {
        "at": datetime.fromtimestamp(c.at, UTC),
        "service": service[:16],
        "endpoint": endpoint[:32],
        "method": d.method,
        "route": c.route[:96],
        "query": d.query,
        "status": c.status[:16],
        "ok": c.ok,
        "ms": c.ms,
        "bytes": d.bytes,
        "retries": d.retries,
        "caller": d.caller,
        "error_code": d.error_code,
        "error_shape": d.error_shape,
        "request_shape": d.request_shape,
    }


_INSERT = text(
    "INSERT INTO endpoint_call (at, service, endpoint, method, route, query, status, ok, ms, bytes, retries,"
    " caller, error_code, error_shape, request_shape) VALUES (:at, :service, :endpoint, :method, :route,"
    " :query, :status, :ok, :ms, :bytes, :retries, :caller, :error_code,"
    " CAST(:error_shape AS jsonb), CAST(:request_shape AS jsonb))"
)


async def store(db: AsyncSession, calls: Iterable[tuple[str, str, Call]]) -> int:
    rows = [_row(s, e, c) for s, e, c in calls if e not in UNKEPT]
    for r in rows:
        for key in ("error_shape", "request_shape"):
            r[key] = None if r[key] is None else json.dumps(shape_of_stored(r[key]))
    if rows:
        await db.execute(_INSERT, rows)
    return len(rows)


def shape_of_stored(value: Any) -> Any:
    """A shape as it is written: already a shape (:func:`shape_of`); kinds pass, anything else is hidden."""
    return _shape(value) if isinstance(value, dict) else (_kind(value) if value is not None else None)


async def retention(db: AsyncSession, now: float, max_rows: int) -> None:
    cutoff = datetime.fromtimestamp(now, UTC) - KEEP
    await db.execute(text("DELETE FROM endpoint_call WHERE at < :cutoff"), {"cutoff": cutoff})
    await db.execute(
        text(
            "DELETE FROM endpoint_call WHERE id <= ("
            " SELECT id FROM endpoint_call ORDER BY id DESC OFFSET :keep LIMIT 1)"
        ),
        {"keep": max_rows},
    )


# ---------------------------------------------------------------- reading


def _bad() -> SafeError:
    return SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422)


def _status_clause(status: str | None) -> list[ColumnElement[bool]]:
    E = EndpointCall
    if not status:
        return []
    if status == "ok":
        return [E.ok.is_(True)]
    if status == "error":
        return [E.ok.is_(False)]
    if status in ("2xx", "3xx", "4xx", "5xx"):
        return [E.status.like(f"{status[0]}__")]
    if not _STATUS.match(status):
        raise _bad()
    return [E.status == status]


def filters(q: Mapping[str, str], start: datetime, end: datetime) -> list[ColumnElement[bool]]:
    """The conditions of a filter: SQLAlchemy expressions over ``endpoint_call``, every value bound."""
    E = EndpointCall
    where: list[ColumnElement[bool]] = [E.at >= start, E.at < end]
    endpoint = q.get("endpoint")
    if endpoint:
        if safe_name(endpoint) != endpoint:
            raise _bad()
        where.append(E.endpoint == endpoint)
    route = q.get("route")
    if route:
        if not _ROUTE.match(route):
            raise _bad()
        where.append(E.route.ilike("%" + route.replace("%", "").replace("_", r"\_") + "%"))
    return where + _status_clause(q.get("status"))


_COLUMNS = (
    EndpointCall.id,
    EndpointCall.at,
    EndpointCall.service,
    EndpointCall.endpoint,
    EndpointCall.method,
    EndpointCall.route,
    EndpointCall.query,
    EndpointCall.status,
    EndpointCall.ok,
    EndpointCall.ms,
    EndpointCall.bytes,
    EndpointCall.retries,
    EndpointCall.caller,
    EndpointCall.error_code,
    EndpointCall.error_shape,
    EndpointCall.request_shape,
)


def _timeline(where: list[ColumnElement[bool]], step: int) -> Select[Any]:
    """Each ``step`` seconds' calls, errors and p50/p95 (grouped by the first column, as the bucket is
    computed from a bound step)."""
    E = EndpointCall
    bucket = (cast(func.floor(extract("epoch", E.at) / step), BigInteger) * step).label("t")
    first = literal_column("1")
    return (
        select(
            bucket,
            func.count().label("calls"),
            func.count().filter(E.ok.is_(False)).label("errors"),
            func.percentile_cont(0.5).within_group(E.ms).label("p50"),
            func.percentile_cont(0.95).within_group(E.ms).label("p95"),
        )
        .where(*where)
        .group_by(first)
        .order_by(first)
    )


def _iso(at: datetime) -> str:
    return at.astimezone(UTC).isoformat().replace("+00:00", "Z")


async def query(db: AsyncSession, q: Mapping[str, str], start: datetime, end: datetime) -> dict[str, Any]:
    where = filters(q, start, end)
    try:
        limit = min(PAGE_MAX, max(1, int(q.get("limit") or PAGE_DEFAULT)))
        before = int(q["before_id"]) if q.get("before_id") else None
    except ValueError:
        raise _bad() from None
    page_where = where + ([EndpointCall.id < before] if before is not None else [])
    page = select(*_COLUMNS).where(*page_where).order_by(EndpointCall.id.desc()).limit(limit + 1)
    rows = (await db.execute(page)).mappings().all()
    more = len(rows) > limit
    rows = rows[:limit]
    span = (end - start).total_seconds()
    step = next((s for s in _TIMELINE_STEPS if span / s <= TIMELINE_POINTS), _TIMELINE_STEPS[-1])
    timeline = (await db.execute(_timeline(where, step))).all()
    by_t = {int(t): (calls, errors, p50, p95) for t, calls, errors, p50, p95 in timeline}
    first = int(start.timestamp() // step * step)
    points = []
    for t in range(first, int(end.timestamp()) + 1, step):
        calls, errors, p50, p95 = by_t.get(t, (0, 0, None, None))
        points.append(
            {
                "t": datetime.fromtimestamp(t, UTC).isoformat().replace("+00:00", "Z"),
                "calls": int(calls),
                "errors": int(errors),
                "p50_ms": None if p50 is None else round(float(p50)),
                "p95_ms": None if p95 is None else round(float(p95)),
            }
        )
    seen = (
        await db.execute(
            text(
                "SELECT service, endpoint, count(*), count(*) FILTER (WHERE NOT ok) FROM endpoint_call"
                " WHERE at >= :start AND at < :end GROUP BY 1, 2 ORDER BY 2"
            ),
            {"start": start, "end": end},
        )
    ).all()
    return {
        "from": _iso(start),
        "to": _iso(end),
        "filters": {k: q.get(k) or None for k in ("endpoint", "status", "route")},
        "statuses": list(STATUS_GROUPS),
        "endpoints": [
            {"service": s, "endpoint": e, "calls": int(n), "errors": int(b)} for s, e, n, b in seen
        ],
        "calls": [
            {
                "id": r["id"],
                "at": _iso(r["at"]),
                "service": r["service"],
                "endpoint": r["endpoint"],
                "method": r["method"],
                "route": r["route"],
                "query": r["query"],
                "status": r["status"],
                "ok": r["ok"],
                "ms": r["ms"],
                "bytes": r["bytes"],
                "retries": r["retries"],
                "caller": r["caller"],
                "error_code": r["error_code"],
                "error_shape": r["error_shape"],
                "request_shape": r["request_shape"],
            }
            for r in rows
        ],
        "next_before_id": rows[-1]["id"] if more and rows else None,
        "timeline": {"step": step, "points": points},
    }
