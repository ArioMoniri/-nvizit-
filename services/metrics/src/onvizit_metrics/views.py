"""Assembles each ops endpoint's `data` from upstream sources. Absent upstream data stays absent."""

from __future__ import annotations

import asyncio
import json
import math
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from . import stats
from .catalogue import Catalogue
from .config import Settings
from .timeutil import Window, iso, today_window, window
from .upstream import Internal, Loki, Prometheus, Sample, Series, Tempo, UpstreamError, fetch_build_info

LANES = ("ranker", "planner", "extraction", "summary", "stt", "tts")
USAGE_WINDOWS = ("1h", "24h", "7d")
FUNNEL_STEPS = ("link_opened", "consent", "narrative", "core", "explore", "review", "approved")
PROPERTY_IDS = tuple(f"P{i}" for i in range(1, 16))

EVENT_TEXT_TR = {
    "intake_completed": "Önvizit tamamlandı",
    "red_triggered": "KIRMIZI tetiklendi",
    "staff_alerted": "Personel uyarıldı",
    "ranker_fallback": "Sıralayıcı statik sıraya döndü",
    "pack_promoted": "İçerik paketi yayına alındı",
    "model_updated": "Model ayarı güncellendi",
    "gpu_warm": "GPU başlatıldı",
    "gpu_terminated": "GPU kapatıldı",
    "alert_firing": "Alarm tetiklendi",
    "alert_resolved": "Alarm kapandı",
    "action_requested": "Dört göz onayı istendi",
    "action_approved": "Dört göz onayı verildi",
    "account_disabled": "Hesap hareketsizlik nedeniyle kapatıldı",
}
_EVENT_LEVELS = {"info", "warning", "alarm"}
_ID_VALUE = re.compile(r"^[A-Za-z0-9_.:@\-]{1,128}$")
_SAFE_KEY = re.compile(
    r"(^|_)(id|ids|code|codes|hash|at|ms|lane|status|outcome|schema_valid|version|kind|count|grade|level|department|reason|decision)$"
)


@dataclass
class Context:
    settings: Settings
    catalogue: Catalogue
    prom: Prometheus
    loki: Loki
    tempo: Tempo
    api: Internal
    inference: Internal
    http: httpx.AsyncClient
    now: Callable[[], datetime]

    def window(self, name: str) -> Window:
        return window(name, self.now(), self.settings.timezone)


def envelope(source: str, data: Any, updated_at: datetime) -> dict:
    return {"source": source, "updated_at": iso(updated_at), "data": data}


def _pts(series: list[Series]) -> list[dict]:
    return [{"t": iso(t), "value": v} for s in series[:1] for t, v in s.points]


def _first(samples: list[Sample]) -> float | None:
    return samples[0].value if samples else None


def _buckets(samples: list[Sample]) -> list[tuple[float, float]]:
    out = []
    for s in samples:
        if s.value is None or "le" not in s.labels:
            continue
        out.append((math.inf if s.labels["le"] == "+Inf" else float(s.labels["le"]), s.value))
    return out


def _hist(samples: list[Sample]) -> dict:
    b = _buckets(samples)
    q = stats.histogram_quantiles(b, [0.5, 0.95, 0.99]) if b else {0.5: None, 0.95: None, 0.99: None}
    return {
        "bins": stats.histogram_bins(b) if b and b[-1][1] > 0 else [],
        "p50": q[0.5],
        "p95": q[0.95],
        "p99": q[0.99],
    }


def sanitize_record(value: Any) -> Any:
    """Keep only ids, codes, hashes, timestamps and enums. Free text never leaves the server."""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if not isinstance(k, str):
                continue
            if isinstance(v, (dict, list)):
                cleaned = sanitize_record(v)
                if cleaned not in ({}, []):
                    out[k] = cleaned
            elif _SAFE_KEY.search(k):
                safe = _safe_scalar(v)
                if safe is not None:
                    out[k] = safe
        return out
    if isinstance(value, list):
        return [
            c
            for c in (sanitize_record(v) if isinstance(v, (dict, list)) else _safe_scalar(v) for v in value)
            if c not in (None, {}, [])
        ]
    return _safe_scalar(value)


def _safe_scalar(v: Any) -> Any:
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str) and _ID_VALUE.match(v):
        return v
    return None


# --- overview -----------------------------------------------------------------------------------------------


async def overview(ctx: Context, range_name: str) -> dict:
    w = ctx.window(range_name)
    cat = ctx.catalogue
    weeks = ctx.settings.band_weeks
    hist_start = w.start - timedelta(days=7 * weeks)
    intakes_q = cat.expr("intakes_completed", step=w.step_expr)
    (intakes, modes, heat, qtime, total, by_dept, active, prev_dept) = await asyncio.gather(
        ctx.prom.query_range(intakes_q, hist_start, w.end, w.step_s),
        ctx.prom.query_range(cat.expr("sessions_by_mode", step=w.step_expr), w.start, w.end, w.step_s),
        ctx.prom.query_range(cat.expr("turn_latency_p95", step="1h"), w.start, w.end, 3600),
        ctx.prom.query(cat.expr("question_time_buckets", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("intakes_completed_total", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("intakes_by_department", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("active_sessions")),
        ctx.prom.query(cat.expr("intakes_by_department", range=w.range_expr), w.start),
    )
    series = dict(intakes[0].points) if intakes else {}
    band = stats.anomaly_band(series, w.timestamps(), weeks=weeks, k=ctx.settings.band_k)
    expected = [p["expected"] for p in band if p["expected"] is not None]
    usual = sum(expected) if expected else None
    observed = [(p["t"], p["value"]) for p in band if p["value"] is not None]

    forecast: list[dict] = []
    if w.name == "day" and len(observed) >= 3:
        cum, acc = [], 0.0
        for t, v in observed:
            acc += v
            cum.append((t, acc))
        tz = ctx.settings.timezone
        midnight = (ctx.now().astimezone(tz) + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        future = list(range(int(w.end.timestamp()) + w.step_s, int(midnight.timestamp()) + 1, w.step_s))
        fc = stats.linear_forecast([t for t, _ in cum], [v for _, v in cum], future)
        forecast = [
            {
                "t": iso(p["t"]),
                "value": max(0.0, p["value"]),
                "lower": max(0.0, p["lower"]),
                "upper": max(0.0, p["upper"]),
            }
            for p in fc
        ]

    by_mode: dict[int, dict[str, float]] = defaultdict(dict)
    for s in modes:
        mode = s.labels.get("mode", "unknown")
        for t, v in s.points:
            by_mode[t][mode] = v
    heatmap = []
    tz = ctx.settings.timezone
    for s in heat[:1]:
        for t, v in s.points:
            local = datetime.fromtimestamp(t, tz=UTC).astimezone(tz)
            heatmap.append({"day": local.date().isoformat(), "hour": local.hour, "p95_ms": v * 1000})

    departments = sorted(s.labels["department"] for s in by_dept if "department" in s.labels and s.value)
    previous = {s.labels.get("department"): s.value for s in prev_dept}
    by_department = [
        {
            "department": s.labels["department"],
            "count": s.value,
            "previous": previous.get(s.labels["department"]),
        }
        for s in sorted(by_dept, key=lambda s: -(s.value or 0))
        if "department" in s.labels and s.value
    ]
    per_day = ctx.catalogue.targets.get("intakes_per_day")
    target = None if per_day is None else per_day * max(1, round(w.range_s / 86400))
    return {
        "range": w.name,
        "start": iso(w.start),
        "end": iso(w.end),
        "step_s": w.step_s,
        "completed": {"now": _first(total), "usual": usual, "target": target},
        "departments": departments,
        "by_department": by_department,
        "active_sessions": _first(active),
        "intakes": [{**p, "t": iso(p["t"])} for p in band],
        "forecast": forecast,
        "sessions_by_mode": [{"t": iso(t), **vals} for t, vals in sorted(by_mode.items())],
        "turn_latency_heatmap": heatmap,
        "question_time": _hist(qtime),
    }


# --- events -----------------------------------------------------------------------------------------------


async def events(ctx: Context, limit: int, topic: str | None) -> list[dict]:
    end = ctx.now()
    entries = await ctx.loki.query_range(
        ctx.catalogue.logs["ops_events"], end - timedelta(hours=24), end, limit * 3
    )
    out = []
    for ts_ns, labels, line in entries:
        try:
            body = json.loads(line)
        except ValueError:
            continue
        if not isinstance(body, dict):
            continue
        event = body.get("ops_event")
        if not isinstance(event, str) or not _ID_VALUE.match(event):
            continue
        if topic and body.get("topic") != topic:
            continue
        level = body.get("level") if body.get("level") in _EVENT_LEVELS else "info"
        dept = body.get("department")
        out.append(
            {
                "at": iso(ts_ns / 1e9),
                "event": event,
                "level": level,
                "text_tr": EVENT_TEXT_TR.get(event),
                "department": dept if isinstance(dept, str) and _ID_VALUE.match(dept) else None,
                "service": labels.get("service"),
                "ref": sanitize_record(
                    {k: body[k] for k in ("session_id", "run_id", "action_id", "trace_id") if k in body}
                ),
            }
        )
        if len(out) >= limit:
            break
    return out


# --- monitors and SLOs -------------------------------------------------------------------------------------


_ALERT_STATE = {"inactive": "ok", "pending": "warning", "firing": "alarm"}


def _slo_key(labels: dict[str, str]) -> str | None:
    service, name = labels.get("service"), labels.get("slo")
    return f"{service}/{name}" if service and name else None


def _burn(error: float | None, allowed: float) -> float | None:
    return None if error is None or allowed <= 0 else error / allowed


def _slo_state(budget_left: float | None, burn_1h: float | None) -> str:
    if budget_left is None:
        return "unknown"
    if budget_left <= 0 or (burn_1h is not None and burn_1h >= 14.4):
        return "alarm"
    if budget_left < 0.25 or (burn_1h is not None and burn_1h >= 6):
        return "warning"
    return "ok"


async def slo_table(ctx: Context) -> list[dict]:
    cat = ctx.catalogue
    objective, err28, err1h, err6h, budget = await asyncio.gather(
        ctx.prom.query(cat.expr("slo_objective")),
        ctx.prom.query(cat.expr("slo_error_28d")),
        ctx.prom.query(cat.expr("slo_error_1h")),
        ctx.prom.query(cat.expr("slo_error_6h")),
        ctx.prom.query(cat.expr("slo_budget")),
    )

    def by_key(samples: list[Sample]) -> dict[str, float | None]:
        return {k: s.value for s in samples if (k := _slo_key(s.labels))}

    e28, e1, e6, b = by_key(err28), by_key(err1h), by_key(err6h), by_key(budget)
    rows = []
    for s in sorted(objective, key=lambda s: _slo_key(s.labels) or ""):
        key = _slo_key(s.labels)
        if key is None or s.value is None:
            continue
        allowed = 1 - s.value
        budget_left = b.get(key)
        rows.append(
            {
                "id": key,
                "service": s.labels["service"],
                "slo": s.labels["slo"],
                "objective": s.value,
                "value": None if e28.get(key) is None else 1 - e28[key],
                "error_budget_left": budget_left,
                "burn_rate_1h": _burn(e1.get(key), allowed),
                "burn_rate_6h": _burn(e6.get(key), allowed),
                "state": _slo_state(budget_left, _burn(e1.get(key), allowed)),
            }
        )
    return rows


async def monitors(ctx: Context) -> list[dict]:
    end = ctx.now()
    start = end - timedelta(hours=24)
    rules, slos, slo_series = await asyncio.gather(
        ctx.prom.rules(),
        slo_table(ctx),
        ctx.prom.query_range(ctx.catalogue.expr("slo_good_series", window="1h"), start, end, 900),
    )
    series_by = {_slo_key(s.labels): s for s in slo_series}

    def slo_monitor(row: dict) -> dict:
        s = series_by.get(row["id"])
        return {
            "id": f"slo:{row['id']}",
            "name": row["id"],
            "kind": "slo",
            "threshold": f">= {row['objective'] * 100:.2f}%",
            "value": row["value"],
            "state": row["state"],
            "series": [{"t": iso(t), "value": v} for t, v in (s.points if s else [])],
        }

    async def alert_monitor(rule: dict) -> dict:
        name = str(rule.get("name", ""))
        labels = rule.get("labels", {}) or {}
        state = _ALERT_STATE.get(rule.get("state", ""), "unknown")
        if state == "alarm" and labels.get("severity") not in ("page", "critical"):
            state = "warning"
        safe_name = name if _ID_VALUE.match(name) else "invalid"
        series = await ctx.prom.query_range(
            ctx.catalogue.expr("alert_firing", alertname=safe_name), start, end, 900
        )
        annotations = rule.get("annotations", {}) or {}
        return {
            "id": f"alert:{name}",
            "name": name,
            "kind": "alert",
            "summary": annotations.get("summary"),
            "severity": labels.get("severity"),
            "threshold": rule.get("query", ""),
            "value": float(len(rule.get("alerts", []) or [])),
            "state": state,
            "series": _pts(series),
        }

    alerts = await asyncio.gather(*[alert_monitor(r) for r in rules])
    return [slo_monitor(r) for r in slos] + list(alerts)


async def slo(ctx: Context, range_name: str) -> dict:
    w = ctx.window(range_name)
    cat = ctx.catalogue
    sli_window = "1h" if w.step_s <= 3600 else "1d"
    (
        table,
        series,
        rtf,
        rtf_series,
        lanes_now,
        lanes_series,
        fb,
        fb_series,
        fb_reason,
        traces,
    ) = await asyncio.gather(
        slo_table(ctx),
        ctx.prom.query_range(cat.expr("slo_good_series", window=sli_window), w.start, w.end, w.step_s),
        ctx.prom.query(cat.expr("stt_rtf_buckets", range=w.range_expr), w.end),
        ctx.prom.query_range(cat.expr("stt_rtf_p95", step=w.step_expr), w.start, w.end, w.step_s),
        ctx.prom.query(cat.expr("lane_latency_p95_now", range=w.range_expr), w.end),
        ctx.prom.query_range(cat.expr("lane_latency_p95", step=w.step_expr), w.start, w.end, w.step_s),
        ctx.prom.query(cat.expr("ranker_fallback_rate", step=w.range_expr), w.end),
        ctx.prom.query_range(cat.expr("ranker_fallback_rate", step=w.step_expr), w.start, w.end, w.step_s),
        ctx.prom.query(cat.expr("ranker_fallback_by_reason", range=w.range_expr), w.end),
        ctx.tempo.search(cat.traces["slow_lane_calls"], w.start, w.end, 10),
    )
    focal_id = ctx.settings.focal_slo or cat.focal_slo
    focal = next((row for row in table if row["id"] == focal_id), None)
    focal_series = next((s for s in series if _slo_key(s.labels) == focal_id), None)
    pts = focal_series.points if focal_series else []
    forecast = []
    if len(pts) >= 3:
        horizon = [pts[-1][0] + i * w.step_s for i in range(1, 7)]
        forecast = [
            {
                "t": iso(p["t"]),
                "value": min(1.0, p["value"]),
                "lower": p["lower"],
                "upper": min(1.0, p["upper"]),
            }
            for p in stats.linear_forecast([t for t, _ in pts], [v for _, v in pts], horizon)
        ]
    lane_series = {s.labels.get("lane"): s for s in lanes_series}
    budget_ms = cat.targets["ranker_latency_budget_ms"]
    lanes = []
    for s in sorted(lanes_now, key=lambda s: s.labels.get("lane", "")):
        lane = s.labels.get("lane")
        if lane is None:
            continue
        ls = lane_series.get(lane)
        lanes.append(
            {
                "lane": lane,
                "p95_ms": None if s.value is None else s.value * 1000,
                "budget_ms": budget_ms if lane == "ranker" else None,
                "series": [{"t": iso(t), "value": v * 1000} for t, v in (ls.points if ls else [])],
            }
        )
    rtf_hist = _hist(rtf)
    return {
        "range": w.name,
        "focal": None
        if focal is None
        else {**focal, "series": [{"t": iso(t), "value": v} for t, v in pts], "forecast": forecast},
        "focal_id": focal_id,
        "slos": table,
        "stt_rtf": {
            "p50": rtf_hist["p50"],
            "p95": rtf_hist["p95"],
            "target_max": cat.targets["stt_real_time_factor_max"],
            "series": _pts(rtf_series),
        },
        "lanes": lanes,
        "ranker_fallback": {
            "rate": _first(fb),
            "series": _pts(fb_series),
            "by_reason": [
                {"reason": s.labels.get("result", "unknown"), "count": s.value} for s in fb_reason if s.value
            ],
        },
        "slow_traces": [
            {
                "trace_id": t.get("traceID"),
                "root": t.get("rootTraceName"),
                "service": t.get("rootServiceName"),
                "duration_ms": t.get("durationMs"),
                "start": iso(int(t["startTimeUnixNano"]) / 1e9) if t.get("startTimeUnixNano") else None,
            }
            for t in traces
            if t.get("traceID")
        ],
    }


# --- load / funnel / fatigue ------------------------------------------------------------------------------


async def load(ctx: Context, range_name: str) -> dict:
    w = ctx.window(range_name)
    samples = await ctx.prom.query(ctx.catalogue.expr("intake_duration_buckets", range=w.range_expr), w.end)
    grouped: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for s in samples:
        key = (s.labels.get("department", "unknown"), s.labels.get("mode", "all"))
        grouped[key].extend(_buckets([s]))
    rows = []
    for (dept, mode), buckets in sorted(grouped.items()):
        buckets.sort()
        count = buckets[-1][1] if buckets else 0
        if not count:
            continue
        q = stats.histogram_quantiles(buckets, [0.5, 0.9])
        rows.append({"department": dept, "mode": mode, "count": count, "median_s": q[0.5], "p90_s": q[0.9]})
    return {"range": w.name, "completion": rows}


_SCREEN_STEP = {
    "consent": "consent",
    "narrative": "narrative",
    "question": "core",
    "explore": "explore",
    "summary": "review",
    "done": "approved",
}


async def funnel(ctx: Context, range_name: str) -> dict:
    w = ctx.window(range_name)
    cat = ctx.catalogue
    started, screens, started_by, completed_by, early = await asyncio.gather(
        ctx.prom.query(cat.expr("sessions_started_total", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("screen_transitions", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("started_by_department", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("intakes_by_department", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("finish_early_total", range=w.range_expr), w.end),
    )
    counts: dict[str, float | None] = {"link_opened": _first(started)}
    for s in screens:
        step = _SCREEN_STEP.get(s.labels.get("screen", ""))
        if step:
            counts[step] = s.value
    steps = [{"step": st, "count": counts[st]} for st in FUNNEL_STEPS if counts.get(st) is not None]
    done = {s.labels.get("department"): s.value for s in completed_by}
    rows = [
        {
            "department": s.labels.get("department", "unknown"),
            "opened": s.value,
            "approved": done.get(s.labels.get("department")),
            "completion_rate": stats.ratio(done.get(s.labels.get("department")), s.value),
        }
        for s in sorted(started_by, key=lambda s: s.labels.get("department", ""))
        if s.value
    ]
    return {"range": w.name, "steps": steps, "by_department": rows, "finish_early": _first(early)}


async def fatigue(ctx: Context, range_name: str, user_token: str) -> dict:
    w = ctx.window(range_name)
    body = await ctx.api.get(
        "/internal/ops/fatigue", params={"start": iso(w.start), "end": iso(w.end)}, user_token=user_token
    )
    body = body if isinstance(body, dict) else {}
    return {
        "range": w.name,
        "per_turn": [r for r in body.get("per_turn", []) if isinstance(r, dict)],
        "finish_early": body.get("finish_early"),
        "where": [r for r in body.get("where", []) if isinstance(r, dict)],
        "value_per_minute": [r for r in body.get("value_per_minute", []) if isinstance(r, dict)],
    }


# --- safety -----------------------------------------------------------------------------------------------


def _properties(build: Any) -> dict | None:
    if not isinstance(build, dict):
        return None
    results = {p.get("id"): p for p in build.get("properties", []) if isinstance(p, dict)}
    props = []
    for pid in PROPERTY_IDS:
        p = results.get(pid)
        status = p.get("status") if p and p.get("status") in ("pass", "fail") else "unknown"
        props.append({"id": pid, "status": status, "run_url": p.get("run_url") if p else None})
    return {
        "build_id": build.get("build_id"),
        "commit": build.get("commit"),
        "deployed_at": build.get("deployed_at"),
        "properties": props,
    }


async def safety(ctx: Context, range_name: str, user_token: str) -> dict:
    w = ctx.window(range_name)
    today = today_window(ctx.now(), ctx.settings.timezone)
    proj, coverage, build = await asyncio.gather(
        ctx.api.get(
            "/internal/ops/safety",
            params={"start": iso(w.start), "end": iso(w.end), "today_start": iso(today.start)},
            user_token=user_token,
        ),
        ctx.prom.query(ctx.catalogue.expr("red_flag_coverage_by_department")),
        fetch_build_info(ctx.http, ctx.settings.build_info_url),
    )
    proj = proj if isinstance(proj, dict) else {}
    cov = [{"department": s.labels.get("department", "unknown"), "coverage": s.value} for s in coverage]
    gate = None if not cov else all(c["coverage"] is not None and c["coverage"] >= 1.0 for c in cov)
    return {
        "range": w.name,
        "red_events_today": sanitize_record(proj.get("red_events_today", [])),
        # Pack revision 13: the staff pre-alert for an unconfirmed story red flag (ids and codes only here).
        "story_red_flags_today": sanitize_record(proj.get("story_red_flags_today", [])),
        "under_triage": sanitize_record(proj.get("under_triage", [])),
        "agreement": sanitize_record(proj.get("agreement", [])),
        "red_flag_coverage": {
            "by_department": cov,
            "gate_passed": gate,
            "target": ctx.catalogue.targets["red_flag_coverage"],
        },
        "build": _properties(build),
    }


# --- MEDLOG -----------------------------------------------------------------------------------------------


async def medlog(
    ctx: Context, range_name: str, lane: str | None, run_id: str | None, user_token: str
) -> dict:
    w = ctx.window(range_name)
    cat = ctx.catalogue
    records, results, confirm = await asyncio.gather(
        ctx.prom.query(cat.expr("medlog_by_lane", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("lane_results", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("patient_confirmations", range=w.range_expr), w.end),
    )
    record = None
    if run_id:
        record = sanitize_record(await ctx.api.get(f"/internal/medlog/{run_id}", user_token=user_token))
    outcomes: dict[str, dict[str, float]] = defaultdict(dict)
    for s in results:
        if s.value:
            outcomes[s.labels.get("lane", "unknown")][s.labels.get("result", "unknown")] = s.value
    lanes = []
    for s in sorted(records, key=lambda s: s.labels.get("lane", "")):
        ln = s.labels.get("lane", "unknown")
        if (lane and ln != lane) or not s.value:
            continue
        mix = outcomes.get(ln, {})
        total = sum(mix.values())
        lanes.append(
            {
                "lane": ln,
                "calls": s.value,
                "schema_valid_rate": None if not total else 1 - mix.get("rejected", 0.0) / total,
                "outcomes": [{"outcome": k, "count": v} for k, v in sorted(mix.items())],
            }
        )

    def rates(samples: list[Sample], key: str) -> dict:
        counts = {s.labels.get(key, "unknown"): s.value or 0.0 for s in samples}
        total = sum(counts.values()) if counts else None
        return {"total": total, "rates": {k: stats.ratio(v, total) for k, v in sorted(counts.items())}}

    return {
        "range": w.name,
        "lanes": lanes,
        "patient_confirmations": rates(confirm, "result"),
        "record": record,
    }


# --- packs / voice / models / gpu / access ----------------------------------------------------------------


async def packs(ctx: Context, user_token: str) -> list[dict]:
    body = await ctx.api.get("/internal/ops/packs", user_token=user_token)
    return [p for p in body if isinstance(p, dict)] if isinstance(body, list) else []


async def pack_diff(ctx: Context, pack_id: str, user_token: str) -> dict | None:
    return await ctx.api.get(f"/internal/ops/packs/{pack_id}/diff", user_token=user_token)


async def voice(ctx: Context, range_name: str, user_token: str) -> dict:
    w = ctx.window(range_name)
    cat = ctx.catalogue
    cache, mismatches, latency, confidence, evaluation, jobs = await asyncio.gather(
        ctx.prom.query(cat.expr("tts_cache", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("clip_mismatches", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("stt_latency_buckets", range=w.range_expr), w.end),
        ctx.prom.query(cat.expr("stt_confidence_buckets", range=w.range_expr), w.end),
        ctx.api.get("/internal/ops/voice/evals/hb-c10", user_token=user_token),
        ctx.api.get("/internal/ops/voice/build-jobs", user_token=user_token),
    )
    hits = {s.labels.get("cache", "unknown"): s.value or 0.0 for s in cache}
    return {
        "range": w.name,
        "clips": {
            "coverage": stats.ratio(hits.get("hit"), sum(hits.values()) if hits else None),
            "requests": sum(hits.values()) if hits else None,
            "hash_mismatches": _first(mismatches),
        },
        "stt_latency": _hist(latency),
        "stt_confidence": _hist(confidence),
        "hb_c10": evaluation if isinstance(evaluation, dict) and evaluation else None,
        "build_jobs": [j for j in jobs if isinstance(j, dict)] if isinstance(jobs, list) else [],
    }


def _data(body: Any) -> Any:
    """``data`` of a services/api envelope (``{"source", "updated_at", "data"}``)."""
    return body.get("data") if isinstance(body, dict) and "data" in body else None


async def models(ctx: Context, user_token: str) -> dict:
    """Configured model lines (registered by services/inference from its real configuration, with
    operator overrides) and their calls/errors/p95 over 1 h / 24 h / 7 d from Postgres (MEDLOG and
    usage records), so the numbers survive restarts. Hosts only, never an endpoint URL."""
    data = _data(await ctx.api.get("/internal/ops/model-lines", user_token=user_token)) or {}
    lines = []
    for entry in data.get("lines") or []:
        if not isinstance(entry, dict) or entry.get("lane") not in LANES:
            continue
        usage = entry.get("usage") if isinstance(entry.get("usage"), dict) else {}
        lines.append(
            {
                "lane": entry["lane"],
                "provider": entry.get("provider"),
                "endpoint_host": entry.get("endpoint_host"),
                "model": entry.get("model"),
                "timeout_ms": entry.get("timeout_ms"),
                "enabled": entry.get("enabled"),
                "source": entry.get("source"),
                "status": entry.get("status"),
                "last_used_at": entry.get("last_used_at"),
                "usage": {
                    w: {
                        "calls": (usage.get(w) or {}).get("calls"),
                        "errors": (usage.get(w) or {}).get("errors"),
                        "p95_ms": (usage.get(w) or {}).get("p95_ms"),
                    }
                    for w in USAGE_WINDOWS
                },
            }
        )
    return {"lines": lines, "reset": data.get("reset")}


GPU_STATUS_KEYS = (
    "state",
    "since",
    "instance_type",
    "region",
    "hourly_cents",
    "last_used_at",
    "idle_terminate_at",
    "schedule",
    "schedule_source",
    "idle_minutes",
    "daily_cost_cap_cents",
    "cost_cap_reached",
    "cap_reached",
)


async def gpu(ctx: Context, user_token: str | None = None) -> dict:
    """Live controller status from inference; hours and cost from the Postgres ledger (survives a GPU
    shutdown, restarts and the host stopping); the panel policy and the stats baseline."""
    today = today_window(ctx.now(), ctx.settings.timezone)
    range_expr = f"{max(60, int((ctx.now() - today.start).total_seconds()) + 3600)}s"
    status, ledger, degraded = await asyncio.gather(
        ctx.inference.get("/internal/gpu/status"),
        ctx.api.get("/internal/ops/gpu/usage", user_token=user_token),
        ctx.prom.query(ctx.catalogue.expr("degraded_total", range=range_expr)),
    )
    status = status if isinstance(status, dict) else {}
    led = _data(ledger) or {}
    day = led.get("today") or {}
    week = led.get("last_7d") or {}
    total = led.get("since_reset") or {}
    return {
        "status": {k: status.get(k) for k in GPU_STATUS_KEYS} if status else None,
        "today_hours": day.get("hours"),
        "today_cost_usd": day.get("cost_usd"),
        "week_hours": week.get("hours"),
        "week_cost_usd": week.get("cost_usd"),
        "total_hours": total.get("hours"),
        "total_cost_usd": total.get("cost_usd"),
        "usd_per_hour": led.get("usd_per_hour"),
        "policy": led.get("policy"),
        "reset": led.get("reset"),
        "degraded_today": _first(degraded),
    }


async def elevenlabs(ctx: Context, user_token: str) -> dict:
    """ElevenLabs character usage vs. limit, tier and reset date (read live by inference with the
    server's key) and our own synthesised characters/clips per day (Postgres)."""
    usage = _data(await ctx.api.get("/internal/ops/voice/usage", user_token=user_token)) or {}
    subscription, error = None, None
    try:
        sub = await ctx.inference.get("/internal/voice/subscription")
        subscription = (
            {k: sub.get(k) for k in ("tier", "status", "character_count", "character_limit", "next_reset_at")}
            if isinstance(sub, dict) and sub
            else None
        )
    except UpstreamError as exc:
        error = exc.code
    return {
        "subscription": subscription,
        "subscription_error": error,
        "by_day": usage.get("by_day") or [],
        "total_characters": usage.get("total_characters"),
        "total_clips": usage.get("total_clips"),
        "days": usage.get("days"),
        "reset": usage.get("reset"),
    }


async def secrets(ctx: Context, user_token: str) -> dict:
    """Provider key status: set / not set, version, time, fingerprint, who. Never a key."""
    data = _data(await ctx.api.get("/internal/ops/secrets", user_token=user_token)) or {}
    keys = ("provider", "set", "version", "updated_at", "fingerprint", "set_by", "error")
    return {
        "providers": [{k: p.get(k) for k in keys} for p in data.get("providers") or [] if isinstance(p, dict)]
    }


async def stats_resets(ctx: Context, user_token: str) -> dict:
    return _data(await ctx.api.get("/internal/ops/stats/resets", user_token=user_token)) or {}


async def research(ctx: Context, user_token: str) -> dict | None:
    """The research corpus monitor (services/api research_corpus): counts, metadata, consent check."""
    body = await ctx.api.get_checked("/internal/ops/research", user_token=user_token)
    data = body.get("data") if isinstance(body, dict) else None
    return data if isinstance(data, dict) else None


async def access(ctx: Context, user_token: str) -> dict:
    body = await ctx.api.get("/internal/ops/access", user_token=user_token)
    body = body if isinstance(body, dict) else {}
    return {
        "realms": [r for r in body.get("realms", []) if isinstance(r, dict)],
        "inactivity_days": body.get("inactivity_days"),
    }


async def pending_actions(ctx: Context, user_token: str) -> list[dict]:
    body = await ctx.api.get("/internal/ops/actions/pending", user_token=user_token)
    return [a for a in body if isinstance(a, dict)] if isinstance(body, list) else []


def parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


__all__ = ["Context", "UpstreamError", "envelope"]
