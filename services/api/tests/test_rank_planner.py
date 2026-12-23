"""Background rank plan (ONVIZIT_RANK_PLANNER=on): the ranker.v2-style differential is computed after
each step, cached per session event version, and used at question time without a model call."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for, make_settings
from tests.stubs import network
from tests.test_narrative_first import at_narrative, fact, presented_payloads, safe_value, say

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
SECRET = "gizli hipotez"


@pytest.fixture
async def make_real_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    created = []

    def factory(**overrides: Any):
        registry = protocols.PackRegistry.load(PACKS)
        net = network(issuer, inference)
        app = create_app(
            make_settings(db_url, tmp_path, packs_dir=str(PACKS), **{"decision_model": False, **overrides}),
            engine=protocols.SessionEngine(registry),
            registry=registry,
            http_client=net,
            telemetry=False,
        )
        created.append((app, net))
        return app

    yield factory
    for app, net in created:
        await app.state.services.rank_plans.close()
        await app.state.services.db_engine.dispose()
        await net.aclose()


async def to_first_question(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid = await at_narrative(client, staff_headers)
    inference.extract_facts = [fact("pain_present", "yes")]
    state = (await say(client, sid, text="Başım çok ağrıyor.", done=True)).json()
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    state = (await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})).json()
    assert state["screen"] == "question"
    return sid, state


async def answer(client, sid: str, state: dict[str, Any], ts: str) -> dict[str, Any]:
    q = state["question"]
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": ts},
    )
    assert r.status_code == 200, r.text
    return r.json()


async def answer_until_plan(
    app, client, sid: str, state: dict[str, Any], inference
) -> tuple[dict[str, Any], dict[str, Any], int, int]:
    """Answer (each plan run drained first) until a question comes from the cached plan: (state, its
    ``question_presented`` payload, ranker calls before and after that answer)."""
    for n in range(15):
        await app.state.services.rank_plans.drain()
        ranks = count(inference, "/internal/rank")
        state = await answer(client, sid, state, f"p{n}")
        payload = (await presented_payloads(app, sid))[-1]
        if payload["chosen_by"] == "ranker_plan":
            return state, payload, ranks, count(inference, "/internal/rank")
        assert state["screen"] == "question", "no question came from the plan"
    raise AssertionError("no question came from the plan")


def count(inference, path: str) -> int:
    return sum(1 for p in inference.paths() if p == path)


async def test_planner_is_off_by_default(make_real_app, staff_headers, inference):
    app = make_real_app()
    async with client_for(app) as client:
        sid, state = await to_first_question(client, staff_headers, inference)
        await answer(client, sid, state, "a1")
        await app.state.services.rank_plans.drain()
    assert count(inference, "/internal/rank/plan") == 0
    assert (await presented_payloads(app, sid))[-1]["chosen_by"] == "ranker"


async def test_plan_is_used_at_question_time_without_a_model_call(
    make_real_app, staff_headers, inference, caplog
):
    app = make_real_app(rank_planner=True)
    planner = app.state.services.rank_plans
    with caplog.at_level(logging.DEBUG):
        async with client_for(app) as client:
            sid, state = await to_first_question(client, staff_headers, inference)
            await planner.drain()
            # Started after the narrative ended and after the check, each keyed to its version.
            assert count(inference, "/internal/rank/plan") >= 1
            plan_body = [b for p, b in inference.calls if p == "/internal/rank/plan"][-1]
            assert plan_body["deadline_ms"] == 15000
            asked = state["question"]["item_id"]
            assert asked in plan_body["context"]["asked"]  # the presented question is not re-planned
            assert "Başım" not in json.dumps(plan_body, ensure_ascii=False)  # no free text
            # Issue #424: a plan orders only the block the rules' order is in, so the first block it
            # scores items of may come a few answers later; that step makes no ranker call.
            state, payload, ranks_before, ranks_after = await answer_until_plan(
                app, client, sid, state, inference
            )
            # The pick came from the cached plan: no ranker call on the deadline path.
            assert ranks_after == ranks_before
            assert payload["chosen_by"] == "ranker_plan"
            assert payload["item_id"] == state["question"]["item_id"]
            # Pack revision 11 (the DDx is never shown): the stored reasoning names the plan only, never
            # its hypotheses or scores (P15 replays from the plan's sequence).
            reasoning = payload["ranker_reasoning"]
            assert set(reasoning) == {"source", "plan_seq"} and reasoning["source"] == "plan"
            assert SECRET not in json.dumps(await presented_payloads(app, sid), ensure_ascii=False)
            # The hypotheses never reach the patient, the summary, logs or metrics.
            assert SECRET not in json.dumps(state, ensure_ascii=False)
            assert SECRET not in (await client.get(f"/api/v1/sessions/{sid}/state")).text
            assert SECRET not in (await client.get(f"/api/v1/sessions/{sid}/summary")).text
            assert SECRET not in (await client.get("/metrics")).text
            await planner.drain()
    assert SECRET not in caplog.text


async def test_without_a_ready_plan_the_live_ranker_then_static_order_decide(
    make_real_app, staff_headers, inference
):
    app = make_real_app(rank_planner=True)
    inference.rank_plan_status = 503
    async with client_for(app) as client:
        sid, state = await to_first_question(client, staff_headers, inference)
        await app.state.services.rank_plans.drain()
        state = await answer(client, sid, state, "a1")
        assert (await presented_payloads(app, sid))[-1]["chosen_by"] == "ranker"
        inference.rank_status = 503
        await app.state.services.rank_plans.drain()
        state = await answer(client, sid, state, "a2")
        payload = (await presented_payloads(app, sid))[-1]
        assert payload["chosen_by"] == "static" and "ranker_reasoning" not in payload


async def test_a_plan_still_running_is_not_awaited(make_real_app, staff_headers, inference):
    app = make_real_app(rank_planner=True)
    inference.rank_plan_delay_s = 5.0
    async with client_for(app) as client:
        sid, state = await to_first_question(client, staff_headers, inference)
        await answer(client, sid, state, "a1")
        assert (await presented_payloads(app, sid))[-1]["chosen_by"] == "ranker"
        assert app.state.services.rank_plans.busy(uuid.UUID(sid))
        await app.state.services.rank_plans.close()


async def test_a_restart_means_no_plan_and_replay_is_unchanged(make_real_app, staff_headers, inference):
    app = make_real_app(rank_planner=True)
    async with client_for(app) as client:
        sid, state = await to_first_question(client, staff_headers, inference)
        await app.state.services.rank_plans.drain()
        state, _, _, _ = await answer_until_plan(app, client, sid, state, inference)
        before = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        cookies = dict(client.cookies)
    assert (await presented_payloads(app, sid))[-1]["chosen_by"] == "ranker_plan"
    # A second process (a restart): empty cache, same log. The recorded pick replays as it was (P15);
    # nothing is recomputed, and the next question goes to the live ranker.
    other = make_real_app(rank_planner=True)
    async with client_for(other) as client:
        client.cookies.update(cookies)
        assert (await client.get(f"/api/v1/sessions/{sid}/state")).json() == before
        from onvizit_api.booth_service import BoothService

        booth = BoothService(other.state.services)
        async with other.state.services.sessionmaker() as db:
            loaded = await booth.load(db, uuid.UUID(sid))
            again = booth.replay(loaded.events)
        assert again == loaded.state
        ranks = count(inference, "/internal/rank")
        await answer(client, sid, before, "a2")
        payload = (await presented_payloads(other, sid))[-1]
        # No plan in this process; a model pick is the live ranker's (issue #424: only inside the block,
        # so the rules may choose instead).
        assert payload["chosen_by"] != "ranker_plan"
        if payload["chosen_by"] == "ranker":
            assert count(inference, "/internal/rank") == ranks + 1
        await other.state.services.rank_plans.drain()


def test_plan_applies_to_the_current_or_previous_step_only():
    from onvizit_api.rank_planner import Plan, plan_applies

    class Event:
        def __init__(self, seq: int, type_: str, hash_: str) -> None:
            self.seq, self.type, self.hash = seq, type_, hash_

    events = [
        Event(1, "session_started", "h1"),
        Event(2, "question_presented", "h2"),
        Event(3, "answer_recorded", "h3"),
    ]
    scores = [
        {"item_id": "a", "value": 0.5, "discriminates": [0]},
        {"item_id": "b", "value": 0.2, "discriminates": []},
    ]

    def plan(seq: int, hash_: str) -> Plan:
        return Plan(seq=seq, hash=hash_, run_id="r", hypotheses=["x"], scores=scores)

    assert plan_applies(plan(3, "h3"), events, ["a"])  # current version
    assert plan_applies(plan(2, "h2"), events, ["a", "b", "c"])  # made after the last question
    assert not plan_applies(plan(2, "h2"), events, ["a", "c"])  # b gated out by the answer
    assert not plan_applies(plan(1, "h1"), events, ["a", "b"])  # older than the last question
    assert not plan_applies(plan(2, "other"), events, ["a", "b"])  # a different history
    assert not plan_applies(plan(4, "h4"), events, ["a", "b"])  # from the future (rolled back)


async def test_planner_keeps_the_newest_plan_and_cancels_superseded_runs():
    from onvizit_api.rank_planner import Plan, RankPlanner

    planner = RankPlanner(max_sessions=2)
    sid = uuid.uuid4()
    gate = asyncio.Event()

    async def slow() -> Plan:
        await gate.wait()
        return Plan(seq=1, hash="h1", run_id="r1", hypotheses=["x"], scores=[])

    async def fast() -> Plan:
        return Plan(seq=2, hash="h2", run_id="r2", hypotheses=["y"], scores=[])

    planner.start(sid, slow, timeout_s=5)
    first = planner._tasks[sid]
    planner.start(sid, fast, timeout_s=5)
    await planner.drain()
    assert first.cancelled() and planner.get(sid).seq == 2

    async def boom() -> Plan:
        raise RuntimeError("upstream said: gizli hipotez")

    planner.start(sid, boom, timeout_s=5)
    await planner.drain()
    assert planner.get(sid).seq == 2  # a failure keeps nothing new

    async def hang() -> Plan:
        await asyncio.sleep(5)
        raise AssertionError

    planner.start(sid, hang, timeout_s=0.05)
    await planner.drain()
    assert not planner.busy(sid)
    for _ in range(3):
        other = uuid.uuid4()
        planner.start(other, fast, timeout_s=5)
        await planner.drain()
    assert planner.get(sid) is None  # bounded: the oldest session's plan was evicted
    planner.forget(other)
    assert planner.get(other) is None


async def test_a_ranker_switched_off_is_never_called_and_the_static_order_decides(
    make_real_app, staff_headers, inference, caplog
):
    """On the pod the ranker lane is off by design (its 0.8 s deadline is shorter than the pod model's
    answers). The api reads that from the speech service's lane list once a minute and then calls neither
    the ranker nor its plan; before, it called it at every step and logged 21 http_5xx per visit."""
    inference.ranker_enabled = False
    app = make_real_app(rank_planner=True)
    with caplog.at_level(logging.INFO, logger="onvizit.api"):
        async with client_for(app) as client:
            sid, state = await to_first_question(client, staff_headers, inference)
            for n in range(3):
                state = await answer(client, sid, state, f"a{n}")
                await app.state.services.rank_plans.drain()
    assert count(inference, "/internal/rank") == 0 and count(inference, "/internal/rank/plan") == 0
    assert {p["chosen_by"] for p in (await presented_payloads(app, sid))[1:]} <= {
        "static",
        "site_pending",
        "ddx",
    }
    assert inference.models_calls == 1, "the lane list is read once, not per step"
    assert "http_5xx" not in caplog.text and "outcome=error" not in caplog.text


async def test_a_deliberate_lane_disabled_answer_is_not_an_error():
    """Should a call still reach a lane that is off (a lane list older than the switch), its 503
    ``lane_disabled`` is the outcome ``disabled``, logged at INFO, never http_5xx."""
    import httpx as _httpx

    from onvizit_api.inference import InferenceClient

    def handler(request: _httpx.Request) -> _httpx.Response:
        return _httpx.Response(503, json={"error": {"code": "lane_disabled", "retryable": False}})

    client = InferenceClient(
        "http://inference.test", "t", _httpx.AsyncClient(transport=_httpx.MockTransport(handler))
    )
    res = await client.rank(uuid.uuid4(), ["a", "b"], {})
    assert res.ok is False and res.outcome == "disabled"
