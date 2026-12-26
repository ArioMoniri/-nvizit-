"""The admin panel's monitoring on PostgreSQL: the per-minute rollups the api writes itself (counters,
outbound calls, the model pool's usage rows, the media queue), ``/admin/v1/metrics/series`` reading them
back, and the endpoint drill-down ``/admin/v1/endpoints/calls`` with its filters. A planted identity number,
phone number and name never reach a stored row or an answer."""

from __future__ import annotations

import json
import time
import uuid
from contextlib import aclosing
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest
from onvizit_obs.endpoints import Call, CallDetail, shape_of

from onvizit_api import endpoint_calls, metric_rollup
from onvizit_api.metrics import (
    ANSWER_NEXT_QUESTION,
    INFERENCE_CALLS,
    PREVISIT_RED,
    SESSIONS_COMPLETED_TOTAL,
    SESSIONS_STARTED_TOTAL,
)
from tests.conftest import client_for
from tests.test_admin_accounts import _operator
from tests.test_local_auth import _onprem_app

pytestmark = pytest.mark.integration

CANARY_TC = "10000000146"
CANARY_PHONE = "05321234567"
CANARY_NAME = "Ayşe Yılmazcanary"
CANARIES = (CANARY_TC, CANARY_PHONE, CANARY_NAME, "Yılmazcanary")


def _clean(text: str) -> None:
    for canary in CANARIES:
        assert canary not in text, canary


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


async def _seed_tables(dsn: str, now: float) -> None:
    conn = await asyncpg.connect(dsn)
    at = datetime.fromtimestamp(now, UTC)
    try:
        for purpose, ms in (("extraction", 120), ("extraction", 900), ("judge", 3000), ("other", 5)):
            await conn.execute(
                "INSERT INTO usage_event (line, outcome, latency_ms, purpose, at)"
                " VALUES ('model', 'ok', $1, $2, $3)",
                ms,
                purpose,
                at,
            )
        for status in ("queued", "queued", "running", "done"):
            await conn.execute(
                "INSERT INTO media_job (id, kind, provider, paid, status, items, item_count,"
                " done_count, failed_count, characters, requested_by, requested_role, created_at,"
                " upgrade)"
                " VALUES ($1, 'voice', 'on_prem', false, $2, '[]'::jsonb, 1, 0, 0, 1, 'a',"
                " 'platform_operator',"
                " $3, false)",
                uuid.uuid4(),
                status,
                at,
            )
    finally:
        await conn.close()


def _remote_calls(now: float) -> list[dict[str, object]]:
    """What the speech and model service reports, one call made to look as bad as possible: every value is
    checked again by the api."""
    return [
        {
            "endpoint": "model",
            "ts": now - 5,
            "route": "POST /v1/responses",
            "status": "200",
            "ok": True,
            "ms": 850,
            "method": "POST",
            "query": None,
            "bytes": 2048,
            "retries": 0,
            "caller": "extraction",
            "error_code": None,
            "error_shape": None,
            "request_shape": {"model": "text", "input": "text"},
        },
        {
            "endpoint": "stt",
            "ts": now - 4,
            "route": f"POST /transcribe/{CANARY_TC}",
            "status": "503",
            "ok": False,
            "ms": 40,
            "method": "POST",
            "query": f"tc={CANARY_TC}&name={CANARY_NAME}",
            "bytes": 120,
            "retries": 2,
            "caller": CANARY_NAME,
            "error_code": f"no {CANARY_NAME}",
            "error_shape": {"error": CANARY_NAME, CANARY_PHONE: "text"},
            "request_shape": {"text": CANARY_NAME},
        },
    ]


async def test_rollup_round_and_series(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    svc = app.state.services
    rollup = svc.rollup
    assert rollup is not None
    now = time.time()
    await _seed_tables(raw_dsn, now)
    app.state.test_inference.telemetry_calls = _remote_calls(now)
    rollup.sampler.deltas()  # the baseline: what other tests counted before
    SESSIONS_STARTED_TOTAL.labels(department="dahiliye", mode="typed").inc(3)
    SESSIONS_COMPLETED_TOTAL.labels(department="dahiliye", outcome="completed").inc(2)
    SESSIONS_COMPLETED_TOTAL.labels(department="dahiliye", outcome="abandoned").inc()
    PREVISIT_RED.labels(outcome="latched").inc()
    PREVISIT_RED.labels(outcome="refused").inc()
    for seconds in (0.3, 0.3, 0.35, 2.0):
        ANSWER_NEXT_QUESTION.observe(seconds)
    INFERENCE_CALLS.labels(lane="extraction", outcome="ok").inc(4)
    INFERENCE_CALLS.labels(lane="extraction", outcome="deadline").inc()
    INFERENCE_CALLS.labels(lane="extraction", outcome="skipped").inc(7)
    detail = CallDetail(
        method="POST", query="tc=…", caller="lookup", request_shape=shape_of({"tc": CANARY_TC})
    )
    svc.telemetry.record("appointments", "POST /lookup", 200, 80, detail)
    svc.telemetry.record("appointments", "POST /lookup", 503, 30, detail)
    svc.telemetry.record("database", "SQL SELECT", 200, 1)  # one per statement: never kept one by one

    done = await rollup.round(now)
    assert done["calls"] == 4 and done["rows"] > 0

    c, _, _ = await _operator(app, clock)
    async with aclosing(c):

        async def read(metric: str, **params: str) -> dict:
            q = {"metric": metric, "from": _iso(now - 3600), "to": _iso(now + 60), **params}
            r = await c.get("/admin/v1/metrics/series", params=q)
            assert r.status_code == 200, r.text
            assert r.headers["cache-control"] == "no-store"
            return r.json()

        def summary(doc: dict) -> dict[str, object]:
            return {s["key"]: s["summary"] for s in doc["series"]}

        visits = await read("visits", step="60")
        assert visits["kind"] == "count" and visits["step"] == 60
        assert summary(visits) == {"started": 3.0}
        assert sum(p["value"] for p in visits["series"][0]["points"]) == 3.0
        assert summary(await read("completion")) == {"completed": 2.0, "dropped": 1.0}
        assert summary(await read("red")) == {"red": 1.0}
        answer = summary(await read("answer_next"))
        assert 200 < answer["all:p50"] <= 400 and 1600 < answer["all:p95"] <= 3200
        lanes = await read("lane_latency", step="300")
        assert [s["series"] for s in lanes["series"]][::2] == list(metric_rollup.LANES)
        lat = summary(lanes)
        assert 100 < lat["extraction:p50"] <= 800 and lat["planner:p50"] is None
        assert 1600 < lat["judge:p95"] <= 3200
        errors = summary(await read("errors"))
        assert errors["lane:extraction"] == 0.2
        assert errors["endpoint:appointments"] == 0.5 and errors["endpoint:stt"] == 1.0
        health = summary(await read("endpoint_health"))
        assert health == {"model": 1.0, "stt": 0.0, "tts": None, "appointments": 0.5}
        assert summary(await read("media_queue")) == {"queued": 2.0, "running": 1.0}
        only = await read("errors", series="lane:extraction")
        assert [s["key"] for s in only["series"]] == ["lane:extraction"]

        # A second round adds to the same minute; the model latency is read again, not counted twice.
        SESSIONS_STARTED_TOTAL.labels(department="dahiliye", mode="voice").inc()
        await rollup.round(now)
        assert summary(await read("visits"))["started"] == 4.0
        assert (await read("lane_latency"))["series"][0]["n"] == 2

        # Auto step: about 400 points at most.
        wide = (await c.get("/admin/v1/metrics/series", params={"metric": "visits"})).json()
        assert wide["step"] == 300 and len(wide["series"][0]["points"]) <= 400
        catalog = (await c.get("/admin/v1/metrics/catalog")).json()
        assert {m["id"] for m in catalog["metrics"]} == set(metric_rollup.METRICS)
        assert catalog["retention_days"] == 90

        for params, code in (
            ({"metric": "nope"}, 404),
            ({"metric": "visits", "step": "7"}, 422),
            ({"metric": "visits", "from": _iso(now), "to": _iso(now - 60)}, 422),
            ({"metric": "visits", "from": "yesterday"}, 422),
            ({"metric": "visits", "from": _iso(now - 3600), "to": _iso(now), "step": "60"}, 200),
            ({"metric": "visits", "from": _iso(now - 86400 * 30), "to": _iso(now), "step": "60"}, 422),
        ):
            r = await c.get("/admin/v1/metrics/series", params=params)
            assert r.status_code == code, (params, r.text)
    async with client_for(app) as anonymous:
        assert (await anonymous.get("/admin/v1/metrics/series?metric=visits")).status_code == 401
        assert (await anonymous.get("/admin/v1/endpoints/calls")).status_code == 401


async def test_endpoint_calls_filters_redaction_and_retention(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    svc = app.state.services
    now = time.time()
    app.state.test_inference.telemetry_calls = _remote_calls(now)
    detail = CallDetail(
        method="POST",
        query="tc=…&date=…",
        caller="lookup",
        request_shape=shape_of({"tc": CANARY_TC, "date": "x"}),
    )
    svc.telemetry.record("appointments", "POST /lookup", 200, 80, detail)
    svc.telemetry.record(
        "appointments",
        "POST /lookup",
        422,
        30,
        CallDetail(method="POST", error_code="invalid_tc", error_shape=shape_of({"error": {"code": "x"}})),
    )
    c, _, _ = await _operator(app, clock)
    async with aclosing(c):
        # A request this process serves, with a planted name and phone in its body and query.
        await c.post(
            f"/admin/v1/auth/login?phone={CANARY_PHONE}",
            json={"username": CANARY_NAME, "password": CANARY_PHONE},
            headers={"Origin": "http://wrong.invalid"},
        )
        await svc.rollup.round(time.time())

        async def calls(**params: str) -> dict:
            r = await c.get("/admin/v1/endpoints/calls", params=params)
            assert r.status_code == 200, r.text
            _clean(r.text)
            return r.json()

        everything = await calls()
        names = {(e["service"], e["endpoint"]) for e in everything["endpoints"]}
        assert {
            ("api", "appointments"),
            ("inference", "model"),
            ("inference", "stt"),
            ("api", "api"),
        } <= names
        assert all(x["endpoint"] != "database" for x in everything["calls"])
        login = next(x for x in everything["calls"] if x["route"] == "POST /admin/v1/auth/login")
        assert login["service"] == "api" and login["caller"] == "login" and login["query"] == "phone=…"
        assert login["request_shape"] == {"username": "text", "password": "text"}
        assert login["status"] == "403" and login["error_code"] == "origin_mismatch" and login["bytes"] > 0
        stt = next(x for x in everything["calls"] if x["endpoint"] == "stt")
        assert stt["route"] == "POST /transcribe/{id}" and stt["query"] == "tc=…&name=…"
        assert stt["caller"] == "…" and stt["error_code"] is None and stt["retries"] == 2
        assert stt["error_shape"] == {"error": "…", "…": "text"} and stt["request_shape"] == {"text": "…"}

        only = await calls(endpoint="appointments")
        assert {x["endpoint"] for x in only["calls"]} == {"appointments"} and len(only["calls"]) == 2
        assert only["calls"][0]["error_code"] == "invalid_tc"  # newest first
        assert only["filters"] == {"endpoint": "appointments", "status": None, "route": None}
        points = only["timeline"]["points"]
        assert sum(p["calls"] for p in points) == 2 and sum(p["errors"] for p in points) == 1
        assert {x["status"] for x in (await calls(status="error"))["calls"]} >= {"422", "503", "403"}
        assert all(x["ok"] for x in (await calls(status="ok"))["calls"])
        assert {x["status"] for x in (await calls(status="5xx"))["calls"]} == {"503"}
        assert {x["status"] for x in (await calls(status="422"))["calls"]} == {"422"}
        assert {x["route"] for x in (await calls(route="lookup"))["calls"]} == {"POST /lookup"}
        assert (await calls(**{"from": _iso(now + 3600), "to": _iso(now + 7200)}))["calls"] == []
        page = await calls(limit="1")
        assert len(page["calls"]) == 1 and page["next_before_id"] == page["calls"][0]["id"]
        rest = await calls(limit="500", before_id=str(page["next_before_id"]))
        assert page["calls"][0]["id"] not in {x["id"] for x in rest["calls"]}
        for params in ({"status": "DROP TABLE"}, {"endpoint": "a b"}, {"route": "x'; --"}, {"limit": "x"}):
            r = await c.get("/admin/v1/endpoints/calls", params=params)
            assert r.status_code == 422, params

    # Nothing planted reached a row of either table.
    conn = await asyncpg.connect(raw_dsn)
    try:
        rows = await conn.fetch("SELECT * FROM endpoint_call")
        _clean(json.dumps([dict(r) for r in rows], default=str))
        rollups = await conn.fetch("SELECT * FROM metric_rollup")
        _clean(json.dumps([dict(r) for r in rollups], default=str))
        await conn.execute(
            "INSERT INTO endpoint_call (at, service, endpoint, route, status, ok, ms)"
            " VALUES ($1, 'api', 'old', '/', '200', true, 1)",
            datetime.now(UTC) - timedelta(days=8),
        )
        await conn.execute(
            "INSERT INTO metric_rollup (bucket, metric, series, n) VALUES ($1, 'visits', 'started', 9)",
            datetime.now(UTC) - timedelta(days=91),
        )
    finally:
        await conn.close()
    async with svc.sessionmaker() as db, db.begin():
        await svc.rollup.retention(db, time.time())
        await endpoint_calls.retention(db, time.time(), 2)
    conn = await asyncpg.connect(raw_dsn)
    try:
        assert await conn.fetchval("SELECT count(*) FROM endpoint_call WHERE endpoint = 'old'") == 0
        assert await conn.fetchval("SELECT count(*) FROM endpoint_call") == 2
        assert await conn.fetchval("SELECT count(*) FROM metric_rollup WHERE n = 9") == 0
    finally:
        await conn.close()


def test_quantiles_steps_and_registry_deltas():
    assert metric_rollup.quantile(None, 0.5) is None
    assert metric_rollup.quantile([0] * metric_rollup.HIST_LEN, 0.5) is None
    hist = [0] * metric_rollup.HIST_LEN
    hist[metric_rollup.bin_of(150)] = 10  # all in (100, 200]
    assert metric_rollup.quantile(hist, 0.5) == 150.0
    top = [0] * metric_rollup.HIST_LEN
    top[-1] = 3
    assert metric_rollup.quantile(top, 0.95) == float(metric_rollup.LAT_BOUNDS_MS[-1])
    start = datetime(2026, 12, 1, tzinfo=UTC)
    assert metric_rollup.pick_step(start, start + timedelta(hours=1), None) == 60
    assert metric_rollup.pick_step(start, start + timedelta(days=7), None) == 3600
    assert metric_rollup.pick_step(start, start + timedelta(days=30), None) == 21600
    assert metric_rollup.pick_step(start, start + timedelta(days=30), "86400") == 86400

    from prometheus_client import CollectorRegistry, Counter

    registry = CollectorRegistry()
    started = Counter("onvizit_sessions_started", "x", ["department", "mode"], registry=registry)
    sampler = metric_rollup.RegistrySampler(registry)
    started.labels(department="a", mode="typed").inc(2)
    acc = metric_rollup.Acc()
    metric_rollup.from_registry(acc, 0, sampler.deltas())
    assert acc.rows[(0, "visits", "started")][0] == 2
    assert sampler.deltas() == {}  # nothing new
    sampler.prev = {k: v + 10 for k, v in sampler.prev.items()}  # as after a restart: the counter went down
    started.labels(department="a", mode="typed").inc()
    assert list(sampler.deltas().values()) == [3.0]


def test_remote_calls_are_checked_again():
    now = time.time()
    found = endpoint_calls.parse_remote(
        [*_remote_calls(now), {"endpoint": "database", "ts": now}, "x", {"ts": 1}]
    )
    assert [e for e, _ in found] == ["model", "stt"]
    _clean(repr(found))
    call: Call = found[1][1]
    assert call.status == "503" and not call.ok and call.detail.retries == 2
