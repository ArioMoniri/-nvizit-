"""The admin panel's monitoring without a monitoring server: per-minute rollups the api writes itself.

The pod runs no Prometheus or Grafana. Once a minute (``metrics_rollup_interval_s``) the api adds one row per
metric and series to ``metric_rollup`` (migration 0027) from what it already has:

- its own Prometheus counters and histograms (the change since the last round): visits started, sessions
  completed or dropped, red values latched, the answer-to-next-question time, lane call errors and the 5xx
  of its own routes;
- the outbound calls of both services (:mod:`onvizit_api.endpoint_calls`): each endpoint's error rate and
  health (the share of its calls that succeeded);
- two tables: the model pool's usage rows (``usage_event``, line ``model``: the model latency of each lane,
  read again for the last :data:`RESCAN_MIN` minutes because the rows arrive in batches) and the media render
  queue (``media_job``, sampled).

Every value is a count or a duration: no session, visit, text or person is named, and no label carries more
than a lane, a route template, an endpoint name or an outcome. Rows older than ``metrics_retention_days``
are deleted. :func:`series` reads a metric back at a chosen step for ``/admin/v1/metrics/series``.

Kinds: ``count`` (``n`` events), ``ratio`` (``total`` of ``n``: errors of calls, successes of calls),
``gauge`` (``n`` samples summing to ``total``; read as their mean) and ``latency`` (``n`` observations,
``total`` milliseconds and ``hist`` counts over :data:`LAT_BOUNDS_MS`; read as p50 and p95).
"""

from __future__ import annotations

import asyncio
import logging
import math
import threading
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from onvizit_obs import SafeError
from onvizit_obs.endpoints import Call, calling
from prometheus_client import REGISTRY, CollectorRegistry
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import endpoint_calls

logger = logging.getLogger("onvizit.api.metric_rollup")

BUCKET_S = 60
#: Upper bounds (ms) of the latency buckets; one more bucket counts what is above the last.
LAT_BOUNDS_MS = (25, 50, 100, 200, 400, 800, 1600, 3200, 6400, 12800, 25600, 60000)
HIST_LEN = len(LAT_BOUNDS_MS) + 1
#: The model lanes of the latency chart (the model pool's job names).
LANES = ("extraction", "planner", "judge", "story", "note")
#: The endpoints of the health chart.
HEALTH_ENDPOINTS = ("model", "stt", "tts", "appointments")
#: Steps a series can be read at (seconds).
STEPS = (60, 300, 900, 3600, 21600, 86400)
AUTO_POINTS = 400
MAX_POINTS = 2000
MAX_RANGE = timedelta(days=366)
DEFAULT_RANGE = timedelta(hours=24)
#: Model usage minutes read again on every round (the inference service posts its rows in batches).
RESCAN_MIN = 15
RETENTION_EVERY_S = 3600.0
#: Dynamic series (errors) shown at most, the worst first.
TOP_SERIES = 12
#: Routes of this process that are never counted (probes and scrapes).
QUIET_ROUTES = ("/healthz", "/metrics", "/readyz", "/livez")


@dataclass(frozen=True)
class Metric:
    id: str
    kind: str
    unit: str
    #: The fixed series, always returned (empty: whatever was recorded).
    series: tuple[str, ...] = ()


METRICS: dict[str, Metric] = {
    m.id: m
    for m in (
        Metric("visits", "count", "visits", ("started",)),
        Metric("completion", "count", "sessions", ("completed", "dropped")),
        Metric("lane_latency", "latency", "ms", LANES),
        Metric("answer_next", "latency", "ms", ("all",)),
        Metric("errors", "ratio", "ratio"),
        Metric("red", "count", "visits", ("red",)),
        Metric("endpoint_health", "ratio", "ratio", HEALTH_ENDPOINTS),
        Metric("media_queue", "gauge", "jobs", ("queued", "running")),
        # Issue 396: the booth's hearing prompts per kind and kiosk (hearing_events), series "<kind>|<kiosk>".
        Metric("hearing", "count", "prompts"),
    )
}

#: ``onvizit_sessions_completed{outcome}`` -> series of ``completion`` (red is its own metric).
COMPLETION = {"completed": "completed", "withdrawn": "dropped", "abandoned": "dropped"}


# ---------------------------------------------------------------- accumulation


class Acc:
    """Rows of one round: (bucket epoch seconds, metric, series) -> [n, total, hist]."""

    def __init__(self) -> None:
        self.rows: dict[tuple[int, str, str], list[Any]] = {}

    def _row(self, bucket: int, metric: str, series: str) -> list[Any]:
        key = (bucket, metric, series[:96])
        row = self.rows.get(key)
        if row is None:
            row = self.rows[key] = [0, 0.0, None]
        return row

    def add(self, bucket: int, metric: str, series: str, n: float = 1, total: float = 0.0) -> None:
        row = self._row(bucket, metric, series)
        row[0] += n
        row[1] += total

    def hist(self, bucket: int, metric: str, series: str, counts: list[int], n: int, total_ms: float) -> None:
        row = self._row(bucket, metric, series)
        row[0] += n
        row[1] += total_ms
        row[2] = [a + b for a, b in zip(row[2] or [0] * HIST_LEN, counts, strict=True)]

    def observe(self, bucket: int, metric: str, series: str, ms: float) -> None:
        counts = [0] * HIST_LEN
        counts[bin_of(ms)] = 1
        self.hist(bucket, metric, series, counts, 1, ms)


def bin_of(ms: float) -> int:
    for i, bound in enumerate(LAT_BOUNDS_MS):
        if ms <= bound:
            return i
    return len(LAT_BOUNDS_MS)


def quantile(hist: list[int] | None, q: float) -> float | None:
    """The ``q`` quantile of bucket counts over :data:`LAT_BOUNDS_MS`, linear within its bucket (as
    Prometheus's ``histogram_quantile``); the open top bucket answers its lower edge."""
    if not hist:
        return None
    n = sum(hist)
    if n <= 0:
        return None
    rank = q * n
    seen = 0
    for i, c in enumerate(hist):
        if c <= 0:
            continue
        if seen + c >= rank:
            if i >= len(LAT_BOUNDS_MS):
                return float(LAT_BOUNDS_MS[-1])
            low = 0.0 if i == 0 else float(LAT_BOUNDS_MS[i - 1])
            high = float(LAT_BOUNDS_MS[i])
            return round(low + (high - low) * (rank - seen) / c, 1)
        seen += c
    return float(LAT_BOUNDS_MS[-1])  # pragma: no cover - rank <= n


def minute(ts: float) -> int:
    return int(ts // BUCKET_S * BUCKET_S)


# ---------------------------------------------------------------- the api's own counters


class RegistrySampler:
    """The change of the watched Prometheus samples since the last call (a counter that went down was
    reset: its whole value is the change)."""

    WATCHED = frozenset(
        {
            "onvizit_sessions_started",
            "onvizit_sessions_completed",
            "onvizit_api_previsit_red",
            "onvizit_api_red_triggers",
            "onvizit_api_inference_calls",
            "onvizit_api_answer_next_question_seconds",
            "onvizit_http_requests",
        }
    )

    def __init__(self, registry: CollectorRegistry = REGISTRY) -> None:
        self.registry = registry
        self.prev: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}

    def _now(self) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
        out: dict[tuple[str, tuple[tuple[str, str], ...]], float] = {}
        for family in self.registry.collect():
            if family.name not in self.WATCHED:
                continue
            for s in family.samples:
                if s.name.endswith("_created"):
                    continue
                out[(s.name, tuple(sorted(s.labels.items())))] = float(s.value)
        return out

    def deltas(self) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
        now = self._now()
        out = {}
        for key, value in now.items():
            before = self.prev.get(key, 0.0)
            change = value - before if value >= before else value
            if change:
                out[key] = change
        self.prev = now
        return out


def from_registry(
    acc: Acc, bucket: int, deltas: Mapping[tuple[str, tuple[tuple[str, str], ...]], float]
) -> None:
    hist_cum: dict[float, float] = {}
    hist_count = hist_sum = 0.0
    for (name, labels), change in deltas.items():
        lab = dict(labels)
        if name == "onvizit_sessions_started_total":
            acc.add(bucket, "visits", "started", change)
        elif name == "onvizit_sessions_completed_total":
            series = COMPLETION.get(lab.get("outcome", ""))
            if series:
                acc.add(bucket, "completion", series, change)
        elif name == "onvizit_api_previsit_red_total":
            if lab.get("outcome") == "latched":
                acc.add(bucket, "red", "red", change)
        elif name == "onvizit_api_red_triggers_total":
            acc.add(bucket, "red", "red", change)
        elif name == "onvizit_api_inference_calls_total":
            outcome = lab.get("outcome", "")
            if outcome != "skipped":
                acc.add(
                    bucket,
                    "errors",
                    f"lane:{lab.get('lane', '')}",
                    change,
                    change if outcome != "ok" else 0.0,
                )
        elif name == "onvizit_http_requests_total":
            route = lab.get("route", "")
            if route == "unmatched" or route.startswith(QUIET_ROUTES):
                continue
            bad = change if lab.get("status_class") == "5xx" else 0.0
            acc.add(bucket, "errors", f"route:{lab.get('method', '')} {route}", change, bad)
        elif name == "onvizit_api_answer_next_question_seconds_bucket":
            le = lab.get("le", "+Inf")
            hist_cum[math.inf if le == "+Inf" else float(le)] = change
        elif name == "onvizit_api_answer_next_question_seconds_count":
            hist_count = change
        elif name == "onvizit_api_answer_next_question_seconds_sum":
            hist_sum = change
    if hist_count > 0:
        bounds = [b / 1000 for b in LAT_BOUNDS_MS] + [math.inf]
        cum = [hist_cum.get(b, 0.0) for b in bounds]
        counts = [int(round(c - (cum[i - 1] if i else 0.0))) for i, c in enumerate(cum)]
        acc.hist(bucket, "answer_next", "all", [max(0, c) for c in counts], int(hist_count), hist_sum * 1000)


def from_calls(acc: Acc, calls: Iterable[tuple[str, str, Call]]) -> None:
    """Outbound calls: each endpoint's error rate and health. The api's own routes are counted from its
    request counter (:func:`from_registry`)."""
    for service, endpoint, call in calls:
        if service == "api" and endpoint == "api":
            continue
        bucket = minute(call.at)
        acc.add(bucket, "errors", f"endpoint:{endpoint}", 1, 0.0 if call.ok else 1.0)
        acc.add(bucket, "endpoint_health", endpoint, 1, 1.0 if call.ok else 0.0)


# ---------------------------------------------------------------- writing


_UPSERT_ADD = text(
    """
INSERT INTO metric_rollup (bucket, metric, series, n, total, hist)
VALUES (:bucket, :metric, :series, :n, :total, :hist)
ON CONFLICT (metric, bucket, series) DO UPDATE SET
    n = metric_rollup.n + EXCLUDED.n,
    total = metric_rollup.total + EXCLUDED.total,
    hist = CASE
        WHEN EXCLUDED.hist IS NULL THEN metric_rollup.hist
        WHEN metric_rollup.hist IS NULL THEN EXCLUDED.hist
        ELSE ARRAY(
            SELECT coalesce(a, 0) + coalesce(b, 0)
              FROM unnest(metric_rollup.hist, EXCLUDED.hist) AS u(a, b)
        )
    END
"""
)
_UPSERT_SET = text(
    """
INSERT INTO metric_rollup (bucket, metric, series, n, total, hist)
VALUES (:bucket, :metric, :series, :n, :total, :hist)
ON CONFLICT (metric, bucket, series) DO UPDATE SET
    n = EXCLUDED.n, total = EXCLUDED.total, hist = EXCLUDED.hist
"""
)


def _params(acc: Acc) -> list[dict[str, Any]]:
    return [
        {
            "bucket": datetime.fromtimestamp(b, UTC),
            "metric": m,
            "series": s,
            "n": int(round(r[0])),
            "total": float(r[1]),
            "hist": r[2],
        }
        for (b, m, s), r in sorted(acc.rows.items())
    ]


async def write_add(db: AsyncSession, acc: Acc) -> int:
    params = _params(acc)
    if params:
        await db.execute(_UPSERT_ADD, params)
    return len(params)


async def model_latency(db: AsyncSession, now: float) -> Acc:
    """The model latency of each lane, per minute, from the model pool's usage rows of the last
    :data:`RESCAN_MIN` minutes (written over: the rows are read whole every time)."""
    since = datetime.fromtimestamp(minute(now) - RESCAN_MIN * BUCKET_S, UTC)
    rows = await db.execute(
        text(
            "SELECT at, purpose, latency_ms FROM usage_event"
            " WHERE line = 'model' AND at >= :since AND latency_ms IS NOT NULL AND purpose = ANY(:lanes)"
        ),
        {"since": since, "lanes": list(LANES)},
    )
    acc = Acc()
    for at, purpose, latency_ms in rows:
        acc.observe(minute(at.timestamp()), "lane_latency", purpose, float(latency_ms))
    return acc


async def media_queue(db: AsyncSession, acc: Acc, bucket: int) -> None:
    """One sample of the media render queue: jobs waiting and running."""
    found = dict(
        (
            await db.execute(
                text(
                    "SELECT status, count(*) FROM media_job"
                    " WHERE status IN ('queued', 'running') GROUP BY status"
                )
            )
        ).all()
    )
    for status in ("queued", "running"):
        acc.add(bucket, "media_queue", status, 1, float(found.get(status, 0)))


class Rollup:
    """The api's monitoring writer: :meth:`round` once a minute (:meth:`run`), and the buffer of calls the
    endpoint telemetry hands it (:meth:`hear`)."""

    def __init__(self, services: Any, registry: CollectorRegistry = REGISTRY, clock: Any = time.time) -> None:
        self.services = services
        self.sampler = RegistrySampler(registry)
        self.clock = clock
        self._lock = threading.Lock()
        self._calls: list[tuple[str, str, Call]] = []
        self._inference_since: float | None = None
        self._retention_at = 0.0

    def hear(self, endpoint: str, call: Call, service: str = "api") -> None:
        """A call of this process (an endpoint telemetry listener)."""
        if endpoint in endpoint_calls.UNKEPT:
            return
        with self._lock:
            if len(self._calls) < endpoint_calls.BUFFER_MAX:
                self._calls.append((service, endpoint, call))

    def drain(self) -> list[tuple[str, str, Call]]:
        with self._lock:
            calls, self._calls = self._calls, []
        return calls

    async def _inference_calls(self, db: AsyncSession) -> list[tuple[str, str, Call]]:
        """The speech and model service's calls since the last round (its ``/internal/telemetry``)."""
        svc = self.services
        if self._inference_since is None:
            self._inference_since = (
                await endpoint_calls.last_seen(db, "inference") or self.clock() - 2 * BUCKET_S
            )
        since = self._inference_since
        with calling("monitoring"):
            answer = await svc.inference.admin("GET", f"/internal/telemetry?since={since:.6f}", timeout=5.0)
        if answer is None or answer[0] != 200 or not isinstance(answer[1], dict):
            return []
        found = endpoint_calls.parse_remote(answer[1].get("calls"))
        if found:
            self._inference_since = max(c.at for _, c in found)
        return [("inference", e, c) for e, c in found]

    async def round(self, now: float | None = None) -> dict[str, int]:
        """One round: counters, calls, model latency, the media queue; then retention when due."""
        now = self.clock() if now is None else now
        bucket = minute(now)
        acc = Acc()
        from_registry(acc, bucket, self.sampler.deltas())
        calls = self.drain()
        sm = self.services.sessionmaker
        async with sm() as db, db.begin():
            try:
                calls += await self._inference_calls(db)
            except Exception as exc:  # noqa: BLE001 - the inference service may be down; the rest goes on
                logger.info("rollup_inference_calls_failed error=%s", type(exc).__name__)
            from_calls(acc, calls)
            await media_queue(db, acc, bucket)
            written = await write_add(db, acc)
            latency = _params(await model_latency(db, now))
            if latency:
                await db.execute(_UPSERT_SET, latency)
            stored = await endpoint_calls.store(db, calls)
            if now - self._retention_at >= RETENTION_EVERY_S:
                self._retention_at = now
                await self.retention(db, now)
        return {"rows": written + len(latency), "calls": stored}

    async def retention(self, db: AsyncSession, now: float) -> None:
        s = self.services.settings
        cutoff = datetime.fromtimestamp(now, UTC) - timedelta(days=s.metrics_retention_days)
        await db.execute(text("DELETE FROM metric_rollup WHERE bucket < :cutoff"), {"cutoff": cutoff})
        await endpoint_calls.retention(db, now, s.endpoint_calls_max_rows)

    async def run(self) -> None:
        interval = float(self.services.settings.metrics_rollup_interval_s)
        while True:
            await asyncio.sleep(interval - (self.clock() % interval))
            try:
                await self.round()
            except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
                logger.warning("metric_rollup_round_failed error=%s", type(exc).__name__)


# ---------------------------------------------------------------- reading


def _bad(code: str = "invalid_filter") -> SafeError:
    return SafeError(code, "Geçersiz süzgeç.", status_code=422)


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise _bad() from None
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def time_range(
    q: Mapping[str, str], now: datetime, default: timedelta = DEFAULT_RANGE
) -> tuple[datetime, datetime]:
    end = parse_time(q.get("to")) or now
    start = parse_time(q.get("from")) or end - default
    if start >= end or end - start > MAX_RANGE:
        raise _bad()
    return start, end


def pick_step(start: datetime, end: datetime, asked: str | None, points: int = AUTO_POINTS) -> int:
    span = (end - start).total_seconds()
    if asked:
        try:
            step = int(asked)
        except ValueError:
            raise _bad() from None
        if step not in STEPS or span / step > MAX_POINTS:
            raise _bad()
        return step
    return next((s for s in STEPS if span / s <= points), STEPS[-1])


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


def _value(kind: str, n: float, total: float) -> float | None:
    if kind == "count":
        return float(n)
    if n <= 0:
        return None
    return round(total / n, 4)


async def series(
    db: AsyncSession, metric_id: str, start: datetime, end: datetime, step: int, only: list[str] | None = None
) -> dict[str, Any]:
    metric = METRICS.get(metric_id)
    if metric is None:
        raise SafeError("unknown_metric", "Böyle bir ölçü yok.", status_code=404)
    first = int(start.timestamp() // step * step)
    last = int(end.timestamp())
    args = {"metric": metric.id, "start": datetime.fromtimestamp(first, UTC), "end": end, "step": step}
    sums = (
        await db.execute(
            text(
                "SELECT floor(extract(epoch FROM bucket) / :step)::bigint * :step AS t, series,"
                " sum(n) AS n, sum(total) AS total FROM metric_rollup"
                " WHERE metric = :metric AND bucket >= :start AND bucket < :end GROUP BY 1, 2"
            ),
            args,
        )
    ).all()
    hists: dict[tuple[int, str], list[int]] = {}
    if metric.kind == "latency":
        for t, s, i, c in await db.execute(
            text(
                "SELECT floor(extract(epoch FROM r.bucket) / :step)::bigint * :step AS t,"
                " r.series, u.i, sum(u.h)"
                " FROM metric_rollup r, unnest(r.hist) WITH ORDINALITY AS u(h, i)"
                " WHERE r.metric = :metric AND r.bucket >= :start AND r.bucket < :end GROUP BY 1, 2, 3"
            ),
            args,
        ):
            hists.setdefault((int(t), s), [0] * HIST_LEN)[int(i) - 1] = int(c)
    cells: dict[str, dict[int, tuple[float, float]]] = {}
    for t, s, n, total in sums:
        cells.setdefault(s, {})[int(t)] = (float(n or 0), float(total or 0))
    names = list(metric.series)
    if not names:
        # Dynamic series: the worst first (most errors, then most calls).
        ranked = sorted(
            cells,
            key=lambda s: (-sum(v[1] for v in cells[s].values()), -sum(v[0] for v in cells[s].values()), s),
        )
        names = ranked[:TOP_SERIES]
    if only:
        names = [s for s in names if s in only] + [s for s in only if s not in names and s in cells]
    times = list(range(first, last + 1, step)) if first <= last else []
    out: list[dict[str, Any]] = []
    for s in names:
        row = cells.get(s, {})
        n_all = sum(v[0] for v in row.values())
        total_all = sum(v[1] for v in row.values())
        if metric.kind == "latency":
            whole = [0] * HIST_LEN
            for t in times:
                for i, c in enumerate(hists.get((t, s), [])):
                    whole[i] += c
            for stat, q in (("p50", 0.5), ("p95", 0.95)):
                out.append(
                    {
                        "key": f"{s}:{stat}",
                        "series": s,
                        "stat": stat,
                        "n": int(n_all),
                        "summary": quantile(whole, q),
                        "points": [{"t": _iso(t), "value": quantile(hists.get((t, s)), q)} for t in times],
                    }
                )
            continue
        out.append(
            {
                "key": s,
                "series": s,
                "stat": "sum" if metric.kind == "count" else "mean",
                "n": int(n_all),
                "summary": _value(metric.kind, n_all, total_all),
                "points": [
                    {"t": _iso(t), "value": _value(metric.kind, *row.get(t, (0.0, 0.0)))} for t in times
                ],
            }
        )
    return {
        "metric": metric.id,
        "kind": metric.kind,
        "unit": metric.unit,
        "from": _iso(start.timestamp()),
        "to": _iso(end.timestamp()),
        "step": step,
        "bucket_s": BUCKET_S,
        "series": out,
    }


def catalog() -> list[dict[str, Any]]:
    return [{"id": m.id, "kind": m.kind, "unit": m.unit, "series": list(m.series)} for m in METRICS.values()]
