"""The persisted history behind "Bağlantılar" (the redesign's 24 hourly bars, last success and outage start
that survive a restart, and the outage log "Olay kaydı").

Both services keep their endpoint telemetry in memory (:mod:`onvizit_obs.endpoints`); a restart would
start it empty. The api writes it down: every minute, and whenever the page is read, each endpoint's
calls per clock hour of the current process run (``boot``) go to ``endpoint_hourly`` (a run's counts only
grow, so an hour is kept as the larger of what is stored and what the process says; the runs of one hour
add up), its last success and error and since when it has failed to ``endpoint_state``, and a failure
longer than :data:`INCIDENT_AFTER_S` to ``endpoint_incident`` until the next success.

Read back, a row gets ``hours`` (24 clock hours, oldest first; an hour with no call has zero counts, the
grey bar), the 24 hour counts and error share from the store, the persisted last success and outage start,
and ``history_since`` (when the store first saw the endpoint) so the panel can say "kayıt başladığından
beri" instead of "son 24 sa" while it holds less than a day. Counts, times and closed codes only.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api.canonical import iso, utcnow
from onvizit_api.models import EndpointHourly, EndpointIncident, EndpointState

logger = logging.getLogger(__name__)

HOURS = 24
KEEP = timedelta(days=7)
#: A failure this long with no success in between is an outage of the log (the banner's five minutes).
INCIDENT_AFTER_S = 300
INTERVAL_S = 60.0
COUNTS = ("ok", "bad", "client_error", "disabled")


def key(row: dict[str, Any]) -> str:
    return f"{row.get('service', 'api')}:{row['endpoint']}"[:48]


def _at(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _later(a: datetime | None, b: datetime | None) -> datetime | None:
    return max((x for x in (a, b) if x is not None), default=None)


def _hour(now: datetime) -> datetime:
    return now.replace(minute=0, second=0, microsecond=0)


def _code(value: Any) -> str | None:
    return str(value)[:16] if value else None


async def record(db: AsyncSession, rows: list[dict[str, Any]], boots: dict[str, str], now: datetime) -> None:
    """Write what the processes say now (``boots``: the run of each service)."""
    keys = [key(r) for r in rows]
    stored = {
        s.endpoint: s
        for s in (await db.execute(select(EndpointState).where(EndpointState.endpoint.in_(keys)))).scalars()
    }
    for row, name in zip(rows, keys, strict=True):
        boot = boots.get(str(row.get("service", "api")))
        for bucket in (row.get("hourly") or []) if boot else []:
            hour = _at(bucket.get("hour"))
            if hour is None or hour < now - timedelta(hours=HOURS):
                continue
            values = {c: max(0, int(bucket.get(c) or 0)) for c in COUNTS}
            stmt = insert(EndpointHourly).values(endpoint=name, hour=hour, boot=boot[:32], **values)
            await db.execute(
                stmt.on_conflict_do_update(
                    index_elements=[EndpointHourly.endpoint, EndpointHourly.hour, EndpointHourly.boot],
                    set_={c: func.greatest(getattr(EndpointHourly, c), stmt.excluded[c]) for c in COUNTS},
                )
            )
        await _state(db, row, name, stored.get(name), now)
    await db.execute(delete(EndpointHourly).where(EndpointHourly.hour < now - KEEP))


async def _state(
    db: AsyncSession, row: dict[str, Any], name: str, old: EndpointState | None, now: datetime
) -> None:
    mem_ok, mem_err = _at(row.get("last_success_at")), _at(row.get("last_error_at"))
    mem_down = _at(row.get("down_since"))
    last_ok = _later(old.last_success_at if old else None, mem_ok)
    old_down = old.down_since if old else None
    if mem_down is not None:
        # Failing now; an earlier start from before a restart stands while no success came after it.
        still = old_down is not None and (last_ok is None or last_ok < old_down)
        down, code = (old_down, old.down_code) if still and old else (mem_down, _code(row.get("down_code")))
    elif old_down is not None and (last_ok is None or last_ok < old_down):
        down, code = old_down, old.down_code if old else None  # no call since the restart: still out
    else:
        down, code = None, None
    err_at, err_code = (old.last_error_at, old.last_error_code) if old else (None, None)
    if mem_err is not None and (err_at is None or mem_err >= err_at):
        err_at, err_code = mem_err, _code(row.get("last_error_code"))
    if old is None:
        db.add(
            EndpointState(
                endpoint=name,
                last_success_at=last_ok,
                last_error_at=err_at,
                last_error_code=err_code,
                down_since=down,
                down_code=code,
                first_seen_at=now,
                updated_at=now,
            )
        )
    else:
        old.last_success_at, old.last_error_at, old.last_error_code = last_ok, err_at, err_code
        old.down_since, old.down_code, old.updated_at = down, code, now
    deliberate = bool((row.get("availability") or {}).get("mode"))
    open_one = (
        await db.execute(
            select(EndpointIncident).where(
                EndpointIncident.endpoint == name, EndpointIncident.ended_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if down is not None and not deliberate and (now - down).total_seconds() >= INCIDENT_AFTER_S:
        if open_one is None:
            db.add(EndpointIncident(endpoint=name, started_at=down, code=code))
    elif open_one is not None and down is None:
        await db.execute(
            update(EndpointIncident)
            .where(EndpointIncident.id == open_one.id)
            .values(ended_at=last_ok if last_ok and last_ok >= open_one.started_at else now)
        )
    await db.flush()


async def view(db: AsyncSession, rows: list[dict[str, Any]], now: datetime) -> None:
    """Put the stored history on the rows (in place)."""
    keys = [key(r) for r in rows]
    first = _hour(now) - timedelta(hours=HOURS - 1)
    states = {
        s.endpoint: s
        for s in (await db.execute(select(EndpointState).where(EndpointState.endpoint.in_(keys)))).scalars()
    }
    sums = (
        await db.execute(
            select(
                EndpointHourly.endpoint,
                EndpointHourly.hour,
                *(func.sum(getattr(EndpointHourly, c)).label(c) for c in COUNTS),
            )
            .where(EndpointHourly.endpoint.in_(keys), EndpointHourly.hour >= first)
            .group_by(EndpointHourly.endpoint, EndpointHourly.hour)
        )
    ).all()
    hourly: dict[str, dict[datetime, dict[str, int]]] = {}
    for r in sums:
        counts = {c: int(getattr(r, c) or 0) for c in COUNTS}
        hourly.setdefault(r.endpoint, {})[r.hour.astimezone(UTC)] = counts
    for row, name in zip(rows, keys, strict=True):
        per_hour = hourly.get(name, {})
        hours = []
        for i in range(HOURS):
            at = first + timedelta(hours=i)
            hours.append({"hour": iso(at), **per_hour.get(at, dict.fromkeys(COUNTS, 0))})
        row["hours"] = hours
        row.pop("hourly", None)
        if per_hour:
            ok = sum(h["ok"] for h in hours)
            bad = sum(h["bad"] for h in hours)
            row["calls_24h"] = ok + bad + sum(h["disabled"] for h in hours)
            row["error_rate_24h"] = round(bad / (ok + bad), 4) if ok + bad else None
            row["client_errors_24h"] = sum(h["client_error"] for h in hours)
            row["server_errors_24h"] = bad - row["client_errors_24h"]
        state = states.get(name)
        if state is None:
            continue
        row["history_since"] = iso(state.first_seen_at)
        if state.last_success_at is not None:
            row["last_success_at"] = iso(state.last_success_at)
        if state.last_error_at is not None:
            row["last_error_at"], row["last_error_code"] = iso(state.last_error_at), state.last_error_code
        if state.down_since is not None:
            if _at(row.get("down_since")) != state.down_since:  # started before this process's run
                row["down_for_s"] = max(0, int((now - state.down_since).total_seconds()))
            row["down_since"] = iso(state.down_since)
            row["down_code"] = state.down_code or row.get("down_code")
        elif row.get("state") != "down":
            row["down_since"] = row["down_for_s"] = None


async def incidents(db: AsyncSession, limit: int = 50) -> list[dict[str, Any]]:
    """The outage log, newest first: endpoint (``service:endpoint``), start, end (None: still out), code."""
    newest = select(EndpointIncident).order_by(EndpointIncident.started_at.desc()).limit(limit)
    found = await db.execute(newest)
    out = []
    for i in found.scalars():
        service, _, endpoint = i.endpoint.partition(":")
        out.append(
            {
                "service": service,
                "endpoint": endpoint,
                "started_at": iso(i.started_at),
                "ended_at": iso(i.ended_at) if i.ended_at else None,
                "code": i.code,
            }
        )
    return out


async def merge(
    sessionmaker: async_sessionmaker[AsyncSession],
    rows: list[dict[str, Any]],
    boots: dict[str, str],
    now: datetime | None = None,
) -> None:
    """Record, then read back onto ``rows``. The page stands without the store: on a database error the
    rows keep the processes' own numbers (the panel labels them "yeniden başlatmadan beri")."""
    now = now or utcnow()
    try:
        async with sessionmaker() as db, db.begin():
            await record(db, rows, boots, now)
            await view(db, rows, now)
    except Exception:  # noqa: BLE001 - history is a help; the live numbers stand without it
        logger.warning("endpoint_history_unavailable")
        for row in rows:
            row.pop("hourly", None)


async def run(collect: Callable[[], Awaitable[Any]], interval_s: float = INTERVAL_S) -> None:
    """Every ``interval_s``: collect (which merges), so the history grows while nobody reads the page."""
    while True:
        await asyncio.sleep(interval_s)
        try:
            await collect()
        except Exception:  # noqa: BLE001 - the next round tries again
            logger.info("endpoint_history_round_failed")
