"""The model pool: one limit per endpoint, two priority classes, bounded waits, breaker, usage rows."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

import httpx
import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_devtools.model import ModelStub
from onvizit_devtools.server import StubServer
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.llm import LlmError
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway, ModelRequest
from onvizit_inference.model.base import JOBS, OUTCOMES
from onvizit_inference.model.pool import Breaker, ModelPool, priority_of
from onvizit_inference.registry import OPENAI_RESPONSES, LaneConfig, ResolvedLane, env_lanes
from prometheus_client import generate_latest

from tests.conftest import AUTH, METRICS_AUTH

ENDPOINT = "http://127.0.0.1:8790/v1"
# Synthetic canaries (tools/devtools): a TC-shaped number and a name-like token.
CANARY_NUMBER = IdentityGenerator(seed=1515).tc()
CANARY_WORD = "Zzcanaryname"
USAGE_KEYS = {"line", "purpose", "outcome", "latency_ms", "queue_ms", "tokens_in", "tokens_out", "at"}


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def lane(base_url: str = ENDPOINT, *, name: str = "extraction", timeout_ms: int = 2000) -> ResolvedLane:
    cfg = LaneConfig(name, OPENAI_RESPONSES, base_url, "pod-model", timeout_ms)
    return ResolvedLane(cfg, base_url, "", managed=False)


def onprem(**overrides: Any) -> Settings:
    """The pool settings of the on-prem profile (contract defaults), with a fast backoff."""
    base: dict[str, Any] = {
        "llm_backoff_ms": 1,
        "llm_retries_background": 2,
        "llm_timeout_retry_background": True,
        "llm_background_reserve": 16,
        "llm_queue_timeout_ms_interactive": 1500,
        "llm_queue_timeout_ms_background": 30000,
        "llm_breaker_failures": 5,
        "llm_breaker_open_s": 15,
        "llm_usage_rows": True,
    }
    return Settings(**{**base, **overrides})


def sample(metrics: Metrics, name: str, **labels: str) -> float:
    return metrics.registry.get_sample_value(name, labels) or 0.0


def answer(text: str = "ok", **usage: int) -> httpx.Response:
    return httpx.Response(200, json={"output_text": text, **({"usage": usage} if usage else {})})


# ---------------------------------------------------------------- the pool itself


async def test_in_flight_never_exceeds_the_limit_under_1000_queued_calls():
    pool = ModelPool(max_parallel=7, reserve=2)
    peak = 0

    async def call(i: int) -> None:
        nonlocal peak
        slot = await pool.acquire("background" if i % 3 else "interactive")
        peak = max(peak, pool.in_flight)
        assert pool.in_flight <= 7
        await asyncio.sleep(0)
        pool.release(slot, ok=True)

    await asyncio.gather(*(call(i) for i in range(1000)))
    assert peak == 7
    assert pool.in_flight == 0 and pool.queued == {"interactive": 0, "background": 0}


async def test_background_cannot_take_the_reserved_slots():
    pool = ModelPool(max_parallel=8, reserve=3)
    held = [await pool.acquire("background") for _ in range(5)]
    waiting = [asyncio.create_task(pool.acquire("background")) for _ in range(10)]
    await asyncio.sleep(0.01)
    assert pool.in_flight == 5 and pool.queued["background"] == 10
    assert not any(t.done() for t in waiting)
    # A patient-facing call gets a reserved slot at once, three times over.
    interactive = [await asyncio.wait_for(pool.acquire("interactive"), 0.1) for _ in range(3)]
    assert pool.in_flight == 8
    # An interactive slot given back does not go to background work.
    pool.release(interactive.pop(), ok=True)
    await asyncio.sleep(0.01)
    assert pool.queued["background"] == 10 and pool.in_flight == 7
    # A background slot given back does.
    pool.release(held.pop(), ok=True)
    await asyncio.sleep(0.01)
    assert pool.queued["background"] == 9 and pool.in_flight == 7
    held += [t.result() for t in waiting if t.done()]  # the one that was let in
    for t in waiting:
        t.cancel()
    await asyncio.gather(*waiting, return_exceptions=True)
    for slot in (*held, *interactive):
        pool.release(slot, ok=True)
    assert pool.in_flight == 0 and pool.queued["background"] == 0


async def test_interactive_waiters_are_served_before_background_waiters():
    pool = ModelPool(max_parallel=1, reserve=0)
    first = await pool.acquire("background")
    order: list[str] = []

    async def wait(priority: str) -> None:
        slot = await pool.acquire(priority)
        order.append(priority)
        pool.release(slot, ok=True)

    tasks = [asyncio.create_task(wait(p)) for p in ("background", "background", "interactive")]
    await asyncio.sleep(0.01)
    pool.release(first, ok=True)
    await asyncio.gather(*tasks)
    assert order == ["interactive", "background", "background"]


async def test_resize_applies_live_and_is_clamped():
    pool = ModelPool(max_parallel=1, reserve=0)
    held = [await pool.acquire("interactive")]
    waiting = [asyncio.create_task(pool.acquire("interactive")) for _ in range(5)]
    await asyncio.sleep(0.01)
    assert pool.in_flight == 1
    pool.set_limit(4)  # up: three waiters start at once, with no restart
    await asyncio.sleep(0.01)
    assert pool.in_flight == 4 and pool.queued["interactive"] == 2
    pool.set_limit(2)  # down: nothing is cut off, nothing new starts until calls drain
    held += [t.result() for t in waiting if t.done()]
    for _ in range(3):
        pool.release(held.pop(), ok=True)
    await asyncio.sleep(0.01)
    assert pool.in_flight == 2 and pool.queued["interactive"] == 1
    pool.set_limit(100000)
    assert pool.max_parallel == 256
    pool.set_limit(0)
    assert pool.max_parallel == 1
    for t in waiting:
        t.cancel()
    await asyncio.gather(*waiting, return_exceptions=True)


async def test_the_reserve_never_shuts_background_work_out_entirely():
    pool = ModelPool(max_parallel=1, reserve=16)
    slot = await asyncio.wait_for(pool.acquire("background"), 0.1)
    pool.release(slot, ok=True)
    pool.set_reserve(1000)
    assert pool.reserve == 64


async def test_a_wait_that_is_too_long_ends_with_queue_timeout():
    pool = ModelPool(max_parallel=1, reserve=0, queue_timeout_ms={"interactive": 30, "background": 60})
    slot = await pool.acquire("interactive")
    started = time.perf_counter()
    with pytest.raises(LlmError) as err:
        await pool.acquire("interactive")
    assert err.value.code == "queue_timeout"
    assert 0.02 < time.perf_counter() - started < 0.5
    assert pool.queued["interactive"] == 0 and pool.in_flight == 1
    pool.release(slot, ok=True)
    again = await pool.acquire("background")
    pool.release(again, ok=True)
    assert pool.in_flight == 0


async def test_a_waiter_that_is_cancelled_leaves_the_queue_and_a_held_slot_comes_back():
    pool = ModelPool(max_parallel=1, reserve=0)
    slot = await pool.acquire("interactive")
    waiter = asyncio.create_task(pool.acquire("interactive"))
    await asyncio.sleep(0.01)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert pool.queued["interactive"] == 0
    pool.release(slot, ok=None)
    assert pool.in_flight == 0


async def test_a_waiter_cancelled_in_the_same_step_as_a_release_loses_no_slot():
    # The waiter's future is already cancelled, but its task has not yet run to leave the queue.
    pool = ModelPool(max_parallel=1, reserve=0)
    slot = await pool.acquire("interactive")
    waiter = asyncio.create_task(pool.acquire("interactive"))
    behind = asyncio.create_task(pool.acquire("interactive"))
    await asyncio.sleep(0)
    assert pool.queued["interactive"] == 2
    waiter.cancel()
    pool.release(slot, ok=True)  # must not raise, and must not hand the slot to the cancelled waiter
    with pytest.raises(asyncio.CancelledError):
        await waiter
    held = await asyncio.wait_for(behind, 0.5)  # the slot went to the next live waiter
    assert pool.in_flight == 1 and pool.queued["interactive"] == 0
    pool.release(held, ok=True)
    assert pool.in_flight == 0 and pool.idle
    again = await asyncio.wait_for(pool.acquire("interactive"), 0.5)
    pool.release(again, ok=True)
    assert pool.idle


async def test_a_queue_timeout_in_the_same_step_as_a_release_loses_no_slot():
    pool = ModelPool(max_parallel=1, reserve=0, queue_timeout_ms={"interactive": 50})
    slot = await pool.acquire("interactive")
    waiter = asyncio.create_task(pool.acquire("interactive"))
    await asyncio.sleep(0)
    loop = asyncio.get_running_loop()
    released: list[str] = []

    def release() -> None:
        try:
            pool.release(slot, ok=True)
            released.append("ok")
        except BaseException as exc:
            released.append(type(exc).__name__)

    # Hold the loop past both deadlines, so the queue timeout (50 ms) and the release (60 ms) run
    # in one loop step, the timeout first: the waiter is cancelled but has not left the queue yet.
    loop.call_later(0.03, time.sleep, 0.06)
    loop.call_later(0.06, release)
    with pytest.raises(LlmError) as err:
        await waiter
    assert err.value.code == "queue_timeout"
    assert released == ["ok"]
    assert pool.in_flight == 0 and pool.idle
    again = await asyncio.wait_for(pool.acquire("interactive"), 0.5)
    pool.release(again, ok=True)
    assert pool.idle


def test_breaker_opens_short_circuits_and_half_opens():
    clock = Clock()
    breaker = Breaker(failures=3, open_s=15, clock=clock)
    for _ in range(2):
        assert breaker.enter() is False  # allowed, not a trial
        breaker.record(False)
    breaker.record(True)  # a success in between: the failures were not consecutive
    for _ in range(3):
        breaker.record(False)
    assert breaker.state == "open" and breaker.blocked()
    clock.now += 14.9
    assert breaker.blocked() and breaker.state == "open"
    clock.now += 0.2
    assert breaker.state == "half" and not breaker.blocked()
    assert breaker.enter() is True  # the one trial call
    assert breaker.blocked()  # nobody else while the trial is out
    breaker.record(False, trial=True)
    assert breaker.state == "open" and breaker.blocked()
    clock.now += 15.1
    assert breaker.enter() is True
    breaker.record(None, trial=True)  # the trial was cancelled: the next call is the trial
    assert breaker.state == "half" and not breaker.blocked()
    assert breaker.enter() is True
    breaker.record(True, trial=True)
    assert breaker.state == "closed" and not breaker.blocked()


def test_breaker_can_be_switched_off_and_reconfigured():
    breaker = Breaker(failures=0, open_s=15)
    for _ in range(100):
        breaker.record(False)
    assert breaker.state == "closed"
    breaker.configure(failures=1000, open_s=100000)
    assert (breaker.failures, breaker.open_s) == (50, 300)


def test_jobs_have_a_priority_class():
    assert priority_of("extraction") == "interactive" and priority_of("ranker") == "interactive"
    for job in ("summary", "note", "story", "judge", "icd", "icd_verify"):
        assert priority_of(job) == "background" and job in JOBS
    assert priority_of("something new") == "interactive"


# ---------------------------------------------------------------- through the gateway


async def test_gateway_breaker_opens_and_answers_at_once_then_recovers():
    clock = Clock()
    calls = 0
    status = [503]

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return answer() if status[0] == 200 else httpx.Response(status[0])

    metrics = Metrics()
    rows: list[dict[str, Any]] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gw = ModelGateway(client, onprem(llm_breaker_failures=3), metrics, on_usage=rows.append, clock=clock)
        req = ModelRequest(job="extraction", instructions="I", input="X", retries=0)
        for _ in range(3):
            with pytest.raises(LlmError, match="http_5xx"):
                await gw.complete(lane(), req)
        assert gw.live()["breaker"] == "open" and calls == 3
        assert sample(metrics, "onvizit_inference_model_breaker_open") == 1
        with pytest.raises(LlmError) as err:
            await gw.complete(lane(), req)
        assert err.value.code == "breaker_open" and calls == 3  # no upstream call
        labels = {"lane": "extraction", "outcome": "breaker_open"}
        assert sample(metrics, "onvizit_inference_model_requests_total", **labels) == 1
        clock.now += 15.1
        assert gw.live()["breaker"] == "half"
        status[0] = 200
        assert (await gw.complete(lane(), req)).text == "ok"
        assert gw.live()["breaker"] == "closed" and gw.in_flight == 0
        assert sample(metrics, "onvizit_inference_model_breaker_open") == 0
    assert [r["outcome"] for r in rows] == ["http_5xx"] * 3 + ["breaker_open", "ok"]


async def test_a_4xx_answer_does_not_open_the_breaker_and_endpoints_have_their_own_pool():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503 if request.url.port == 8791 else 404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gw = ModelGateway(client, onprem(llm_breaker_failures=2), Metrics())
        req = ModelRequest(job="extraction", instructions="I", input="X", retries=0)
        for _ in range(4):
            with pytest.raises(LlmError, match="http_4xx"):
                await gw.complete(lane(), req)
        other = lane("http://127.0.0.1:8791/v1")
        for _ in range(2):
            with pytest.raises(LlmError, match="http_5xx"):
                await gw.complete(other, req)
        with pytest.raises(LlmError, match="breaker_open"):
            await gw.complete(other, req)
        with pytest.raises(LlmError, match="http_4xx"):  # the first endpoint is not affected
            await gw.complete(lane(), req)
        assert gw.live()["breaker"] == "open"  # the worst state of any endpoint


async def test_gateway_queue_timeout_code_metric_and_usage_row():
    release = asyncio.Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        await release.wait()
        return answer()

    metrics = Metrics()
    rows: list[dict[str, Any]] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        settings = onprem(llm_max_parallel=1, llm_background_reserve=0, llm_queue_timeout_ms_interactive=100)
        gw = ModelGateway(client, settings, metrics, on_usage=rows.append)
        req = ModelRequest(job="extraction", instructions="I", input="X")
        first = asyncio.create_task(gw.complete(lane(), req))
        await asyncio.sleep(0.01)
        second = asyncio.create_task(gw.complete(lane(), req))
        await asyncio.sleep(0.01)
        assert gw.live() == {
            "in_flight": 1,
            "queue": {"interactive": 1, "background": 0},
            "breaker": "closed",
            "max_parallel": 1,
            "client_errors": {},
            "warnings": [],
            "note_text": {"mode": "on", "paused": 0, "seen": 0},
        }
        assert sample(metrics, "onvizit_inference_model_queue_depth", kind="interactive") == 1
        with pytest.raises(LlmError) as err:
            await second
        assert err.value.code == "queue_timeout"
        release.set()
        assert (await first).text == "ok"
    assert gw.in_flight == 0 and gw.live()["queue"] == {"interactive": 0, "background": 0}
    labels = {"lane": "extraction", "outcome": "queue_timeout"}
    assert sample(metrics, "onvizit_inference_model_requests_total", **labels) == 1
    timed_out = next(r for r in rows if r["outcome"] == "queue_timeout")
    assert timed_out["queue_ms"] >= 90 and timed_out["latency_ms"] is None
    assert len(rows) == 2


async def test_cancellation_releases_the_slot_waiting_or_in_flight():
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        return answer()

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gw = ModelGateway(client, onprem(llm_max_parallel=1, llm_background_reserve=0), Metrics())
        req = ModelRequest(job="extraction", instructions="I", input="X")
        holder = asyncio.create_task(gw.complete(lane(), req))
        waiter = asyncio.create_task(gw.complete(lane(), req))
        await asyncio.sleep(0.02)
        assert gw.in_flight == 1 and gw.live()["queue"]["interactive"] == 1
        waiter.cancel()
        holder.cancel()
        await asyncio.gather(holder, waiter, return_exceptions=True)
        assert gw.in_flight == 0 and gw.live()["queue"]["interactive"] == 0
        assert gw.live()["breaker"] == "closed"  # a cancelled call is no verdict on the endpoint


async def test_a_background_timeout_is_retried_once_an_interactive_one_never():
    calls = {"note": 0, "extraction": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        job = "note" if "note" in _json.loads(request.content)["instructions"] else "extraction"
        calls[job] += 1
        if calls[job] == 1:
            raise httpx.ReadTimeout("slow", request=request)
        return answer()

    metrics = Metrics()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gw = ModelGateway(client, onprem(), metrics)
        with pytest.raises(LlmError, match="timeout"):
            await gw.complete(lane(), ModelRequest(job="extraction", instructions="extraction", input="X"))
        result = await gw.complete(lane(), ModelRequest(job="note", instructions="note", input="X"))
    assert calls == {"note": 2, "extraction": 1}
    assert result.text == "ok" and result.attempts == 2
    assert sample(metrics, "onvizit_inference_model_retries_total", lane="note", reason="timeout") == 1


async def test_one_usage_row_per_call_with_closed_values_and_no_text(caplog):
    caplog.set_level(logging.DEBUG)
    secret = f"{CANARY_WORD} kimlik {CANARY_NUMBER}"
    replies = [
        answer(f'{{"pick": "{CANARY_WORD}"}}', input_tokens=11, output_tokens=5),
        answer(secret),
        httpx.Response(500, text=secret),
        httpx.Response(200, text=secret),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return replies.pop(0)

    metrics = Metrics()
    rows: list[dict[str, Any]] = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gw = ModelGateway(client, onprem(llm_repair=False), metrics, on_usage=rows.append)
        ok = await gw.complete(lane(), ModelRequest(job="note", instructions=secret, input=secret))
        assert ok.input_tokens == 11
        # A job name that is not in the closed set is recorded as "other".
        await gw.complete(lane(), ModelRequest(job=CANARY_WORD.lower(), instructions=secret, input=secret))
        for _ in range(2):
            with pytest.raises(LlmError):
                await gw.complete(
                    lane(), ModelRequest(job="icd", instructions=secret, input=secret, retries=0)
                )
    assert len(rows) == 4
    assert [(r["purpose"], r["outcome"]) for r in rows] == [
        ("note", "ok"),
        ("other", "ok"),
        ("icd", "http_5xx"),
        ("icd", "bad_response"),
    ]
    assert rows[0]["tokens_in"] == 11 and rows[0]["tokens_out"] == 5
    assert rows[1]["tokens_in"] is None and rows[1]["tokens_out"] is None
    for row in rows:
        assert set(row) == USAGE_KEYS
        assert row["line"] == "model" and row["purpose"] in JOBS and row["outcome"] in OUTCOMES
        assert row["queue_ms"] >= 0
    exposition = generate_latest(metrics.registry).decode()
    haystacks = [repr(rows), exposition, caplog.text, *(repr(r.__dict__) for r in caplog.records)]
    for haystack in haystacks:
        assert CANARY_NUMBER not in haystack
        assert CANARY_WORD not in haystack and CANARY_WORD.lower() not in haystack


async def test_usage_rows_are_off_unless_switched_on():
    rows: list[dict[str, Any]] = []
    transport = httpx.MockTransport(lambda r: answer())
    async with httpx.AsyncClient(transport=transport) as client:
        gw = ModelGateway(client, Settings(), Metrics(), on_usage=rows.append)
        await gw.complete(lane(), ModelRequest(job="note", instructions="I", input="X"))
    assert rows == []


# ---------------------------------------------------------------- settings and wiring


def test_cloud_defaults_leave_todays_behaviour_alone(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ONVIZIT_"):
            monkeypatch.delenv(name)
    for settings in (Settings(), load_settings()):
        assert settings.deployment == "cloud"
        assert settings.llm_max_parallel == 64 and settings.llm_background_reserve == 0
        assert settings.llm_queue_timeout_ms_interactive == 0  # wait without a bound, as before
        assert settings.llm_queue_timeout_ms_background == 0
        assert settings.llm_breaker_failures == 0  # breaker off
        assert settings.llm_usage_rows is False
        assert settings.llm_retries_background is None  # background retries like any other call
        assert settings.llm_timeout_retry_background is False
        assert env_lanes(settings)["ranker"].enabled is True


def test_onprem_profile_takes_the_contract_defaults_and_switches_the_ranker_off(monkeypatch):
    monkeypatch.setenv("ONVIZIT_DEPLOYMENT", "onprem")
    settings = load_settings()
    assert settings.llm_max_parallel == 64 and settings.llm_background_reserve == 16
    assert settings.llm_queue_timeout_ms_interactive == 1500
    assert settings.llm_queue_timeout_ms_background == 30000
    assert (settings.llm_breaker_failures, settings.llm_breaker_open_s) == (5, 15)
    assert settings.llm_retries == 1 and settings.llm_retries_background == 2
    assert settings.llm_timeout_retry_background is True
    assert settings.llm_usage_rows is True
    lanes = env_lanes(settings)
    assert lanes["ranker"].enabled is False and lanes["extraction"].enabled is True
    monkeypatch.setenv("ONVIZIT_RANKER_ENABLED", "true")
    monkeypatch.setenv("ONVIZIT_LLM_BACKGROUND_RESERVE", "8")
    monkeypatch.setenv("ONVIZIT_LLM_BREAKER_FAILURES", "0")
    again = load_settings()
    assert env_lanes(again)["ranker"].enabled is True
    assert again.llm_background_reserve == 8 and again.llm_breaker_failures == 0
    monkeypatch.setenv("ONVIZIT_DEPLOYMENT", "somewhere")
    with pytest.raises(ValueError, match="ONVIZIT_DEPLOYMENT"):
        load_settings()


async def test_limits_can_be_changed_while_running():
    transport = httpx.MockTransport(lambda r: answer())
    async with httpx.AsyncClient(transport=transport) as client:
        gw = ModelGateway(client, onprem(), Metrics())
        await gw.complete(lane(), ModelRequest(job="note", instructions="I", input="X"))
        gw.set_max_parallel(256)
        gw.set_background_reserve(32)
        gw.set_queue_timeouts(interactive_ms=200, background_ms=5000)
        gw.set_breaker(failures=9, open_s=30)
        pool = gw.pool(lane())
        assert (pool.max_parallel, pool.reserve) == (256, 32)
        assert pool.queue_timeout_ms == {"interactive": 200, "background": 5000}
        assert (pool.breaker.failures, pool.breaker.open_s) == (9, 30)
        fresh = gw.pool(lane("http://127.0.0.1:8792/v1"))  # a pool made later starts with them too
        assert (fresh.max_parallel, fresh.reserve, fresh.breaker.failures) == (256, 32, 9)
        assert gw.live()["max_parallel"] == 256


def test_live_endpoint_reports_in_flight_queue_and_breaker(make_client):
    client = make_client()
    assert client.get("/internal/models/live").status_code == 401
    seen = client.get("/internal/models/live", headers=METRICS_AUTH)
    assert seen.status_code == 200
    assert seen.json() == {
        "in_flight": 0,
        "queue": {"interactive": 0, "background": 0},
        "breaker": "closed",
        "max_parallel": 64,
        "client_errors": {},
        "warnings": [],
        "note_text": {"mode": "on", "paused": 0, "seen": 0},
    }
    assert client.get("/internal/models/live", headers=AUTH).status_code == 200


# ---------------------------------------------------------------- soak


async def test_soak_256_parallel_with_background_saturated():
    """256 callers against the stand-in model endpoint. ONVIZIT_SOAK_S=60 runs the full soak."""
    seconds = float(os.environ.get("ONVIZIT_SOAK_S", "2"))
    stub = ModelStub()
    stub.faults.latency_s = 0.02
    rows: list[dict[str, Any]] = []
    with StubServer(stub) as server:
        limits = httpx.Limits(max_connections=300, max_keepalive_connections=300)
        async with httpx.AsyncClient(trust_env=False, limits=limits) as client:
            settings = onprem(llm_max_parallel=256, llm_queue_timeout_ms_background=60000)
            gw = ModelGateway(client, settings, Metrics(), on_usage=rows.append)
            target = lane(f"{server.base_url}/v1", timeout_ms=20000)
            deadline = time.monotonic() + seconds
            waits: list[int] = []
            failures: list[str] = []

            async def background() -> None:
                while time.monotonic() < deadline:
                    try:
                        await gw.complete(target, ModelRequest(job="icd", instructions="I", input="X"))
                    except LlmError as exc:
                        failures.append(exc.code)

            async def interactive() -> None:
                while time.monotonic() < deadline:
                    try:
                        result = await gw.complete(
                            target, ModelRequest(job="extraction", instructions="I", input="X")
                        )
                    except LlmError as exc:
                        failures.append(exc.code)
                    else:
                        waits.append(result.queue_ms)
                    await asyncio.sleep(0.01)

            # 480 background callers for 240 background slots: background stays saturated.
            tasks = [asyncio.create_task(background()) for _ in range(480)]
            tasks += [asyncio.create_task(interactive()) for _ in range(16)]
            await asyncio.sleep(min(1.0, seconds / 2))
            mid = gw.live()
            await asyncio.gather(*tasks)
            live = gw.live()
    assert mid["in_flight"] >= 240 and mid["queue"]["background"] > 0  # saturated
    assert live["in_flight"] == 0 and live["queue"] == {"interactive": 0, "background": 0}
    assert failures == []
    stub.assert_ceiling_respected()
    assert stub.stats.peak_in_flight <= 256
    waits.sort()
    p95 = waits[int(0.95 * (len(waits) - 1))]
    assert len(waits) >= 16 and p95 < 50, f"interactive queue wait p95 {p95} ms over {len(waits)} calls"
    assert len(rows) == stub.stats.requests


# ---------------------------------------------------------------- usage rows reach services/api


def test_a_model_call_in_the_service_leaves_one_usage_row_for_the_panel(make_client, router):
    from tests.conftest import API, LLM, chat_response

    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("ok"))
    posted = router.post(f"{API}/internal/usage").mock(return_value=httpx.Response(201, json={}))
    client = make_client(llm_usage_rows=True)
    assert client.post("/internal/probe/extraction", headers=METRICS_AUTH).json()["ok"] is True
    ops = client.app.state.services.ops
    assert asyncio.run(ops.flush_usage()) == 1
    import json as _json

    (row,) = _json.loads(posted.calls[0].request.content)["events"]
    assert set(row) == USAGE_KEYS
    assert (row["line"], row["purpose"], row["outcome"]) == ("model", "extraction", "ok")
    # Off (the cloud default): nothing is buffered.
    quiet = make_client()
    quiet.post("/internal/probe/extraction", headers=METRICS_AUTH)
    assert asyncio.run(quiet.app.state.services.ops.flush_usage()) == 0
