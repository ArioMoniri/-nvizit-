"""Ops panel control data: configured model lines and their usage, the GPU usage ledger and policy,
ElevenLabs usage from our own records, and stats baselines ("İstatistikleri sıfırla").

Everything here lives in Postgres so the panel's numbers survive a GPU shutdown, a container restart
and the host stopping. A stats reset records a baseline; raw rows (MEDLOG, usage, GPU ledger, audit)
are never deleted. Ids, counts and hosts only: no PHI, no secret, no endpoint URL with credentials.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.canonical import iso
from onvizit_api.ids import uuid7
from onvizit_api.models import (
    GpuCommand,
    GpuPolicy,
    GpuUsage,
    ModelLine,
    ModelRegistryEntry,
    PendingAction,
    StatsReset,
    UsageEvent,
)

STATS_GROUPS = ("models", "gpu", "voice", "funnel")
STATS_GROUP_TR = {"models": "Modeller", "gpu": "GPU", "voice": "Ses (ElevenLabs)", "funnel": "Kabin hunisi"}
GPU_TARGET = "llm_gpu"
TZ = ZoneInfo("Europe/Istanbul")
WINDOWS = {"1h": timedelta(hours=1), "24h": timedelta(hours=24), "7d": timedelta(days=7)}
#: A start/stop command the controller has not picked up within this time is dropped, so a long
#: outage never turns an old "start" into a launch hours later.
COMMAND_TTL = timedelta(minutes=10)
#: Share of failed calls in the last hour above which a line shows as erroring.
ERROR_RATIO_WARN = 0.1
DAY_TR = {"mon": "Pzt", "tue": "Sal", "wed": "Çar", "thu": "Per", "fri": "Cum", "sat": "Cmt", "sun": "Paz"}
DAY_ORDER = tuple(DAY_TR)
EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


def host_only(endpoint: str) -> str:
    """Host (and port) of an endpoint URL; drops scheme, user info, path and query."""
    if "://" not in endpoint:
        return endpoint.split("/", 1)[0].rsplit("@", 1)[-1]
    rest = endpoint.split("://", 1)[1]
    return rest.split("/", 1)[0].split("?", 1)[0].rsplit("@", 1)[-1]


# ---------------------------------------------------------------- baselines


async def baselines(db: AsyncSession) -> dict[str, dict[str, Any] | None]:
    """Latest reset per stats group (None: never reset)."""
    out: dict[str, dict[str, Any] | None] = dict.fromkeys(STATS_GROUPS)
    rows = (
        await db.execute(select(StatsReset).order_by(StatsReset.stats_group, StatsReset.reset_at))
    ).scalars()
    for r in rows:
        out[r.stats_group] = {
            "reset_at": iso(r.reset_at),
            "requested_by": r.requested_by,
            "approved_by": r.approved_by,
        }
    return out


async def baseline_at(db: AsyncSession, group: str) -> datetime | None:
    return (
        await db.execute(select(func.max(StatsReset.reset_at)).where(StatsReset.stats_group == group))
    ).scalar_one_or_none()


def _from(start: datetime, baseline: datetime | None) -> datetime:
    return max(start, baseline) if baseline else start


# ---------------------------------------------------------------- model lines


async def register_lines(db: AsyncSession, lines: Sequence[dict[str, Any]], now: datetime) -> int:
    for line in lines:
        values = {**line, "endpoint_host": host_only(str(line["endpoint_host"])), "reported_at": now}
        stmt = insert(ModelLine).values(**values)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[ModelLine.lane], set_={k: stmt.excluded[k] for k in values if k != "lane"}
            )
        )
    return len(lines)


_MEDLOG_RUNS = text(
    """
    WITH runs AS (
        SELECT lane, run_id, max(created_at) AS at,
               bool_or(stage = 'validated' AND schema_valid IS TRUE) AS ok,
               max(latency_ms) AS latency
        FROM medlog
        WHERE created_at >= :since AND stage IN ('requested', 'validated')
        GROUP BY lane, run_id
    )
    SELECT lane, at, ok, latency FROM runs WHERE at >= :since
    """
)


async def _usage_rows(db: AsyncSession, since: datetime) -> list[tuple[str, datetime, bool, int | None]]:
    """(line, at, ok, latency_ms) per call since ``since``: MEDLOG runs and usage events."""
    medlog_rows = (await db.execute(_MEDLOG_RUNS, {"since": since})).all()
    events = (
        await db.execute(
            select(UsageEvent.line, UsageEvent.at, UsageEvent.outcome, UsageEvent.latency_ms).where(
                UsageEvent.at >= since
            )
        )
    ).all()
    out = [(r.lane, r.at, bool(r.ok), r.latency) for r in medlog_rows]
    out += [(e.line, e.at, e.outcome == "ok", e.latency_ms) for e in events]
    return out


def _p95(values: list[int]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    # Linear interpolation, as Postgres percentile_cont and Prometheus histogram_quantile approximate.
    pos = 0.95 * (len(ordered) - 1)
    low = int(pos)
    high = min(low + 1, len(ordered) - 1)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (pos - low), 1)


async def _last_used(db: AsyncSession, baseline: datetime | None) -> dict[str, datetime]:
    since = baseline or EPOCH
    medlog_last = (
        await db.execute(
            text("SELECT lane, max(created_at) AS at FROM medlog WHERE created_at >= :since GROUP BY lane"),
            {"since": since},
        )
    ).all()
    usage_last = (
        await db.execute(
            select(UsageEvent.line, func.max(UsageEvent.at))
            .where(UsageEvent.at >= since)
            .group_by(UsageEvent.line)
        )
    ).all()
    out = {r.lane: r.at for r in medlog_last}
    for line, at in usage_last:
        out[line] = max(at, out[line]) if line in out else at
    return out


def _status(enabled: bool, h1: dict[str, Any], d1: dict[str, Any]) -> str:
    if not enabled:
        return "disabled"
    if h1["calls"] and h1["errors"] / h1["calls"] > ERROR_RATIO_WARN:
        return "errors"
    return "ok" if d1["calls"] else "idle"


async def lines_view(db: AsyncSession, now: datetime) -> dict[str, Any]:
    """Configured lines (inference config, operator overrides on top) with calls, errors and p95
    latency over 1 h / 24 h / 7 d and the last use, all counted from the "models" baseline."""
    config = {m.lane: m for m in (await db.execute(select(ModelLine))).scalars()}
    overrides = {m.lane: m for m in (await db.execute(select(ModelRegistryEntry))).scalars()}
    baseline = await baseline_at(db, "models")
    rows = await _usage_rows(db, _from(now - WINDOWS["7d"], baseline))
    last = await _last_used(db, baseline)
    lines = []
    for lane in sorted(set(config) | set(overrides)):
        base, over = config.get(lane), overrides.get(lane)
        usage: dict[str, dict[str, Any]] = {}
        for name, span in WINDOWS.items():
            start = _from(now - span, baseline)
            hits = [r for r in rows if r[0] == lane and r[1] >= start]
            usage[name] = {
                "calls": len(hits),
                "errors": sum(1 for r in hits if not r[2]),
                "p95_ms": _p95([r[3] for r in hits if r[3] is not None]),
            }
        enabled = over.enabled if over else bool(base and base.enabled)
        src: Any = over or base
        lines.append(
            {
                "lane": lane,
                "provider": src.provider,
                "endpoint_host": host_only(over.endpoint) if over else base.endpoint_host,  # type: ignore[union-attr]
                "model": src.model,
                "timeout_ms": src.timeout_ms,
                "enabled": enabled,
                "source": "override" if over else "config",
                "registered_at": iso(base.reported_at) if base else None,
                "status": _status(enabled, usage["1h"], usage["24h"]),
                "usage": usage,
                "last_used_at": iso(last[lane]) if lane in last else None,
            }
        )
    return {"lines": lines, "reset": (await baselines(db))["models"]}


# ---------------------------------------------------------------- usage events (TTS)


async def record_usage(db: AsyncSession, events: Sequence[dict[str, Any]]) -> int:
    for e in events:
        db.add(UsageEvent(**e))
    await db.flush()
    return len(events)


async def voice_usage_view(db: AsyncSession, now: datetime, days: int = 30) -> dict[str, Any]:
    """Synthesised characters and clips per local day from our own records, since the "voice"
    baseline (ElevenLabs' own counter is read live by services/inference)."""
    baseline = await baseline_at(db, "voice")
    start_day = (now.astimezone(TZ) - timedelta(days=days - 1)).date()
    start = _from(datetime.combine(start_day, datetime.min.time(), TZ), baseline)
    local_day = func.date(func.timezone("Europe/Istanbul", UsageEvent.at))
    rows = (
        await db.execute(
            select(
                local_day.label("day"),
                func.coalesce(func.sum(UsageEvent.characters).filter(UsageEvent.outcome == "ok"), 0),
                func.count().filter(UsageEvent.outcome == "ok"),
                func.count().filter(UsageEvent.outcome != "ok"),
            )
            .where(UsageEvent.line == "tts", UsageEvent.at >= start)
            .group_by(local_day)
            .order_by(local_day)
        )
    ).all()
    by_day = [
        {"day": d.isoformat(), "characters": int(c), "clips": int(n), "errors": int(err)}
        for d, c, n, err in rows
    ]
    return {
        "by_day": by_day,
        "total_characters": sum(r["characters"] for r in by_day),
        "total_clips": sum(r["clips"] for r in by_day),
        "days": days,
        "reset": (await baselines(db))["voice"],
    }


# ---------------------------------------------------------------- GPU ledger


async def record_gpu_usage(db: AsyncSession, report: dict[str, Any], now: datetime) -> bool:
    """Idempotent: a retried report (same report_id) counts once. True when newly stored."""
    stmt = insert(GpuUsage).values(**report, reported_at=now).on_conflict_do_nothing()
    return bool((await db.execute(stmt)).rowcount)


async def _gpu_sum(db: AsyncSession, *where: Any) -> dict[str, float]:
    runtime, cost = (
        await db.execute(
            select(
                func.coalesce(func.sum(GpuUsage.runtime_s), 0.0),
                func.coalesce(func.sum(GpuUsage.cost_cents), 0.0),
            ).where(*where)
        )
    ).one()
    return {"hours": round(float(runtime) / 3600, 3), "cost_usd": round(float(cost) / 100, 2)}


async def hourly_rate_cents(db: AsyncSession, now: datetime) -> float | None:
    """Observed GPU price (cents/hour) over the last 30 days of the ledger; None before any use."""
    runtime, cost = (
        await db.execute(
            select(func.sum(GpuUsage.runtime_s), func.sum(GpuUsage.cost_cents)).where(
                GpuUsage.reported_at >= now - timedelta(days=30), GpuUsage.runtime_s > 0
            )
        )
    ).one()
    if not runtime:
        return None
    return round(float(cost) / float(runtime) * 3600, 2)


async def gpu_usage_view(db: AsyncSession, now: datetime) -> dict[str, Any]:
    baseline = await baseline_at(db, "gpu")
    since = [GpuUsage.reported_at >= baseline] if baseline else []
    today = now.astimezone(TZ).date()
    rate = await hourly_rate_cents(db, now)
    return {
        "today": await _gpu_sum(db, GpuUsage.day == today, *since),
        "last_7d": await _gpu_sum(db, GpuUsage.day >= today - timedelta(days=6), *since),
        "since_reset": await _gpu_sum(db, *since),
        "usd_per_hour": None if rate is None else round(rate / 100, 2),
        "policy": await gpu_policy_view(db),
        "reset": (await baselines(db))["gpu"],
    }


# ---------------------------------------------------------------- GPU policy and commands


def schedule_spec(schedule: Sequence[dict[str, Any]]) -> str:
    """The controller's schedule string (``mon,tue 08:00-17:30; sat 09:00-13:00``)."""
    rules = []
    for w in schedule:
        days = ",".join(d for d in DAY_ORDER if d in set(w["days"]))
        rules.append(f"{days} {w['start']}-{w['end']}")
    return "; ".join(rules)


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def weekly_hours(schedule: Sequence[dict[str, Any]]) -> float:
    """Hours per week the windows cover (overlapping windows on one day counted once)."""
    total = 0
    for day in DAY_ORDER:
        covered: set[int] = set()
        for w in schedule:
            if day in w["days"]:
                covered.update(range(_minutes(w["start"]), _minutes(w["end"])))
        total += len(covered)
    return round(total / 60, 2)


def _max_day_hours(schedule: Sequence[dict[str, Any]]) -> float:
    best = 0.0
    for day in DAY_ORDER:
        covered: set[int] = set()
        for w in schedule:
            if day in w["days"]:
                covered.update(range(_minutes(w["start"]), _minutes(w["end"])))
        best = max(best, len(covered) / 60)
    return best


async def estimate(db: AsyncSession, payload: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Cost of keeping the GPU warm in the schedule windows, at the observed price. Pre-warm lead
    and on-demand use outside the windows are not included."""
    rate = await hourly_rate_cents(db, now)
    hours = weekly_hours(payload["schedule"])
    usd_hour = None if rate is None else rate / 100
    cap = payload.get("daily_cost_cap_usd")
    per_day = None if usd_hour is None else _max_day_hours(payload["schedule"]) * usd_hour
    if per_day is not None and cap is not None:
        per_day = min(per_day, cap)
    return {
        "hours_per_week": hours,
        "usd_per_hour": None if usd_hour is None else round(usd_hour, 2),
        "usd_per_week": None if usd_hour is None else round(hours * usd_hour, 2),
        "usd_per_day_max": None if per_day is None else round(per_day, 2),
    }


async def gpu_policy_view(db: AsyncSession) -> dict[str, Any]:
    row = await db.get(GpuPolicy, 1)
    if row is None:
        return {
            "schedule": [],
            "idle_minutes": None,
            "daily_cost_cap_usd": None,
            "updated_by": None,
            "updated_at": None,
        }
    return {
        "schedule": row.schedule,
        "idle_minutes": row.idle_minutes,
        "daily_cost_cap_usd": None if row.daily_cost_cap_cents is None else row.daily_cost_cap_cents / 100,
        "updated_by": row.updated_by,
        "updated_at": iso(row.updated_at),
    }


async def controller_policy(db: AsyncSession, now: datetime) -> dict[str, Any]:
    """What the GPU controller applies: null fields mean its own configuration (the default)."""
    row = await db.get(GpuPolicy, 1)
    cmd = (
        await db.execute(
            select(GpuCommand)
            .where(GpuCommand.applied_at.is_(None), GpuCommand.created_at >= now - COMMAND_TTL)
            .order_by(GpuCommand.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return {
        "schedule": schedule_spec(row.schedule) if row and row.schedule else None,
        "idle_minutes": row.idle_minutes if row else None,
        "daily_cost_cap_cents": row.daily_cost_cap_cents if row else None,
        "command": {"id": str(cmd.id), "kind": cmd.kind, "created_at": iso(cmd.created_at)} if cmd else None,
    }


async def mark_command_applied(db: AsyncSession, command_id: uuid.UUID, outcome: str, now: datetime) -> bool:
    cmd = await db.get(GpuCommand, command_id)
    if cmd is None:
        return False
    if cmd.applied_at is None:
        cmd.applied_at, cmd.outcome = now, outcome
    return True


# ---------------------------------------------------------------- four-eyes execution and summaries


class CostCapReachedError(Exception):
    """Today's GPU spend has reached the daily cost cap; a start is refused."""


async def issue_command(db: AsyncSession, kind: str, requested_by: str, now: datetime) -> dict[str, Any]:
    """ "Şimdi başlat" / "Şimdi kapat" by one ops admin (owner decision 2026-12-14: no second approver).
    Supersedes any unapplied command; the GPU controller picks it up on its next policy poll and checks
    the cap again. Returns the command id and the cost figures for the audit record."""
    rate = await hourly_rate_cents(db, now)
    policy = await db.get(GpuPolicy, 1)
    cap_cents = policy.daily_cost_cap_cents if policy else None
    # Real spend today, regardless of any stats reset baseline.
    today = await _gpu_sum(db, GpuUsage.day == now.astimezone(TZ).date())
    if kind == "start" and cap_cents is not None and today["cost_usd"] * 100 >= cap_cents:
        raise CostCapReachedError
    for old in (await db.execute(select(GpuCommand).where(GpuCommand.applied_at.is_(None)))).scalars():
        old.applied_at, old.outcome = now, "superseded"
    command = GpuCommand(id=uuid7(), kind=kind, action_id=None, requested_by=requested_by, created_at=now)
    db.add(command)
    await db.flush()
    return {
        "command_id": str(command.id),
        "kind": kind,
        "estimate": {
            "usd_per_hour": None if rate is None else round(rate / 100, 2),
            "today_cost_usd": today["cost_usd"],
            "daily_cost_cap_usd": None if cap_cents is None else cap_cents / 100,
        },
    }


def _usd(v: Any) -> str:
    return f"${float(v):.2f}"


def summary_tr(kind: str, target: str, payload: dict[str, Any]) -> str | None:
    if kind == "gpu.policy":
        windows = payload.get("schedule") or []
        parts = [
            "; ".join(
                f"{','.join(DAY_TR[d] for d in DAY_ORDER if d in w['days'])} {w['start']}–{w['end']}"
                for w in windows
            )
            or "takvim yok (isteğe bağlı)"
        ]
        if payload.get("idle_minutes") is not None:
            parts.append(f"boşta {payload['idle_minutes']} dk")
        if payload.get("daily_cost_cap_usd") is not None:
            parts.append(f"günlük üst sınır {_usd(payload['daily_cost_cap_usd'])}")
        est = payload.get("estimate") or {}
        if est.get("usd_per_week") is not None:
            parts.append(f"tahmini {_usd(est['usd_per_week'])}/hafta ({est['hours_per_week']} sa)")
        elif windows:
            parts.append(
                f"{est.get('hours_per_week', weekly_hours(windows))} sa/hafta, fiyat henüz gözlenmedi"
            )
        return "GPU takvimi: " + " · ".join(parts)
    if kind == "stats.reset":
        return f"İstatistikleri sıfırla: {STATS_GROUP_TR.get(target, target)}"
    if kind == "secret.rotate":
        return f"API anahtarı: {target} (parmak izi {payload.get('fingerprint')})"
    return None


async def execute(db: AsyncSession, action: PendingAction, approver_sub: str, now: datetime) -> bool:
    """Apply an approved ops-control action. False when ``action.kind`` is not one of ours."""
    p = action.payload
    requester = str(action.requested_by.get("sub"))
    if action.kind == "gpu.policy":
        cap = p.get("daily_cost_cap_usd")
        values = {
            "schedule": p.get("schedule") or [],
            "idle_minutes": p.get("idle_minutes"),
            "daily_cost_cap_cents": None if cap is None else round(float(cap) * 100),
            "action_id": action.id,
            "updated_by": requester,
            "updated_at": now,
        }
        stmt = insert(GpuPolicy).values(id=1, **values)
        await db.execute(stmt.on_conflict_do_update(index_elements=[GpuPolicy.id], set_=values))
    elif action.kind == "stats.reset":
        db.add(
            StatsReset(
                stats_group=action.target,
                reset_at=now,
                requested_by=requester,
                approved_by=approver_sub,
                action_id=action.id,
            )
        )
    else:
        return False
    await db.flush()
    return True
