"""GPU readiness gate (the booth waits for the AI at the opening narrative) and the decision model
choosing the questions, with the real protocol engine and packs."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
OWNER_STORY = "göğsümde yokuş çıkarken sıkışma oluyor, birkaç aydır, dinlenince geçiyor"
CARDIAC_FOLLOW_UPS = {
    "cp_rest_20min",
    "cp_sweat_breath",
    "cp_radiation",
    "cp_character",
    "exertional_dyspnea",
}


@pytest.fixture
async def gate_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    created = []

    def factory(**overrides: Any):
        registry = protocols.PackRegistry.load(PACKS)
        net = network(issuer, inference)
        app = create_app(
            make_settings(db_url, tmp_path, packs_dir=str(PACKS), **overrides),
            engine=protocols.SessionEngine(registry),
            registry=registry,
            http_client=net,
            telemetry=False,
        )
        app.state.test_inference = inference
        created.append((app, net))
        return app

    yield factory
    for app, net in created:
        await app.state.services.rank_plans.close()
        await app.state.services.db_engine.dispose()
        await net.aclose()


def fact(item_id: str, value: Any) -> dict[str, Any]:
    return {"item_id": item_id, "value": value, "spans": [{"start": 0, "end": 5}], "label_tr": "x"}


async def at_narrative(client, staff_headers, scopes: list[str] | None = None) -> str:
    sid = await start(client, staff_headers, booked_department="kardiyoloji")
    await give_consent(client, sid, scopes)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    assert r.status_code == 200, r.text
    return sid


async def say(client, sid: str, **body: Any) -> Any:
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", **body})
    assert r.status_code == 200, r.text
    return r.json()


async def state_of(client, sid: str) -> dict[str, Any]:
    r = await client.get(f"/api/v1/sessions/{sid}/state")
    assert r.status_code == 200, r.text
    return r.json()


async def events(app, sid: str, type_: str | None = None) -> list[tuple[str, dict[str, Any]]]:
    from onvizit_api.models import Event

    async with app.state.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.type, Event.payload).where(Event.session_id == uuid.UUID(sid)).order_by(Event.seq)
        )
        return [(t, p) for t, p in rows.all() if type_ is None or t == type_]


async def answer(client, sid: str, item_id: str, value: Any, ts: str) -> dict[str, Any]:
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": item_id, "value": value, "mode": "typed", "client_ts": ts},
    )
    assert r.status_code == 200, r.text
    return r.json()


async def settle_background() -> None:
    for _ in range(5):
        await asyncio.sleep(0)


# ---------------------------------------------------------------- warming early


async def test_opening_a_session_warms_the_gpu(gate_app, staff_headers, inference):
    inference.gpu_state = "cold"
    async with client_for(gate_app()) as client:
        await start(client, staff_headers)
        await settle_background()
    assert inference.gpu_warms == 1 and inference.gpu_state == "launching"


async def test_booth_warm_is_a_staff_action_without_patient_data(gate_app, staff_headers, inference):
    inference.gpu_state, inference.gpu_eta_s = "cold", None
    async with client_for(gate_app(ai_warm_interval_s=60.0)) as client:
        assert (await client.post("/api/v1/booth/warm")).status_code == 401
        r = await client.post("/api/v1/booth/warm", headers=staff_headers)
        assert r.status_code == 202
        assert r.json() == {"ai": {"state": "warming", "eta_s": 510}}
        # Idempotent and throttled: a second call does not reach inference again.
        r = await client.post("/api/v1/booth/warm", headers=staff_headers)
        assert r.status_code == 202 and inference.gpu_warms == 1
    assert all(path != "/internal/gpu/warm" for path, _ in inference.calls)


async def test_state_reports_the_ai_readiness(gate_app, staff_headers, inference):
    async with client_for(gate_app()) as client:
        sid = await start(client, staff_headers)
        assert (await state_of(client, sid))["ai"] == {"state": "ready", "eta_s": 0}
        inference.gpu_state, inference.gpu_eta_s = "loading", 120
        assert (await state_of(client, sid))["ai"] == {"state": "warming", "eta_s": 120}
        inference.gpu_state, inference.gpu_cap_reached = "cold", True
        assert (await state_of(client, sid))["ai"] == {"state": "unavailable", "eta_s": None}
        inference.gpu_cap_reached, inference.gpu_last_error = False, "instance_failed_to_boot"
        assert (await state_of(client, sid))["ai"]["state"] == "unavailable"
        inference.gpu_status_reachable = False
        assert (await state_of(client, sid))["ai"]["state"] == "unavailable"
        inference.gpu_status_reachable, inference.gpu_enabled = True, False
        assert (await state_of(client, sid))["ai"]["state"] == "ready"  # fixed endpoint: no cold start


async def test_status_is_cached_between_polls(gate_app, staff_headers, inference):
    async with client_for(gate_app(ai_status_cache_s=30.0)) as client:
        sid = await start(client, staff_headers)
        calls = inference.gpu_status_calls
        for _ in range(3):
            await state_of(client, sid)
        assert inference.gpu_status_calls - calls <= 1


# ---------------------------------------------------------------- the wait


async def test_the_booth_waits_keeps_the_story_and_extracts_it_when_ready(gate_app, staff_headers, inference):
    app = gate_app()
    inference.gpu_state, inference.gpu_eta_s = "launching", 400
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        state = await state_of(client, sid)
        assert state["screen"] == "narrative" and state["ai"] == {"state": "warming", "eta_s": 400}
        [(_, started)] = await events(app, sid, "ai_wait_started")
        assert started == {"reason": "warming", "eta_s": 400}
        inference.extract_facts = [fact("chest_pain_present", "yes"), fact("cp_trigger", "exertion")]
        state = await say(client, sid, text=OWNER_STORY, done=True)
        # Waiting: nothing extracted yet, the turn is kept, the interview stays at the narrative.
        assert state["screen"] == "narrative" and state["narrative"]["queued"] == 1
        assert "/internal/extract" not in inference.paths()
        state = await state_of(client, sid)
        assert state["screen"] == "narrative" and state["ai"]["state"] == "warming"
        inference.gpu_state = "ready"
        state = await state_of(client, sid)
        assert state["ai"] == {"state": "ready", "eta_s": 0}
        assert inference.paths().count("/internal/extract") == 1
        assert state["narrative"]["queued"] == 0 and state["narrative"]["closed_reason"] == "patient_done"
        assert state["screen"] == "question"
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "ready" and isinstance(ended["waited_s"], int)
        # The onset said in the story ("birkaç aydır") is filled, never asked.
        assert "onset" in state["deferred"]
        onset = next(f for f in state["pending_confirmations"] if f["item_id"] == "onset")
        assert onset["value"] == "months"
        # Decision model: the red flag the story mentions first, then exertional chest pain follow-ups.
        assert state["question"]["item_id"] == "chest_pain_present"
        state = await answer(client, sid, "chest_pain_present", "yes", "a1")
        assert state["question"]["item_id"] in CARDIAC_FOLLOW_UPS
        presented = [p for _, p in await events(app, sid, "question_presented")]
        assert [p["chosen_by"] for p in presented] == ["decision_model", "decision_model"]
        trace = presented[-1]["decision_trace"]
        assert trace["model"] == "decision.v1" and trace["pick"] == state["question"]["item_id"]
        assert trace["table"].startswith("kardiyoloji@") and len(trace["top"]) == 3
        assert trace["top"][0][0] == "stable_angina"
        assert set(trace["eig"]) >= {state["question"]["item_id"]}
        # The hidden differential never reaches the patient.
        assert "stable_angina" not in str(state) and "decision_trace" not in str(state)


@pytest.mark.parametrize("model_on", [True, False])
async def test_a_red_flag_typed_during_the_wait_is_handled_at_once(
    gate_app, staff_headers, inference, model_on
):
    # The alerts are a safety function: they work with the decision model off too.
    app = gate_app(decision_model=model_on)
    inference.gpu_state, inference.gpu_eta_s = "loading", 300
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await state_of(client, sid)
        state = await say(client, sid, text="Göğsüm sıkışıyor, soğuk soğuk terliyorum")
        assert state["screen"] == "question"
        assert state["question"]["item_id"] == "chest_pain_present"
        assert state["narrative"]["closed_reason"] == "red_flag"
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "red_flag"
        assert state["ai"]["state"] == "unavailable"  # the wait is over; the GPU is still warming


async def test_the_wait_ends_after_the_maximum(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=1)
    inference.gpu_state, inference.gpu_eta_s = "launching", 500
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        state = await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        assert state["screen"] == "narrative"
        await asyncio.sleep(1.1)
        state = await state_of(client, sid)
        assert state["screen"] == "question"
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "max_wait"
        # One wait per session: later polls never start another.
        await state_of(client, sid)
        assert len(await events(app, sid, "ai_wait_started")) == 1


async def test_staff_can_end_the_wait_and_it_is_audited(gate_app, staff_headers, inference, raw_dsn):
    import asyncpg

    app = gate_app()
    inference.gpu_state, inference.gpu_eta_s = "launching", 500
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await say(client, sid, text="Çarpıntım oluyor.", done=True)
        r = await client.post(f"/api/v1/sessions/{sid}/ai-wait/skip")
        assert r.status_code == 401
        r = await client.post(f"/api/v1/sessions/{sid}/ai-wait/skip", headers=staff_headers)
        assert r.status_code == 200 and r.json()["screen"] == "question"
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "staff_override"
        # Idempotent: nothing left to skip.
        r = await client.post(f"/api/v1/sessions/{sid}/ai-wait/skip", headers=staff_headers)
        assert r.status_code == 200 and len(await events(app, sid, "ai_wait_ended")) == 1
    conn = await asyncpg.connect(raw_dsn)
    try:
        rows = await conn.fetch(
            "SELECT action, actor_sub FROM audit_log WHERE action='session.ai_wait_skipped'"
        )
    finally:
        await conn.close()
    assert [(r["action"], r["actor_sub"]) for r in rows] == [("session.ai_wait_skipped", "staff-1")]


async def test_unavailable_ai_or_no_ai_consent_means_no_wait(gate_app, staff_headers, inference):
    from onvizit_api.consent import HEALTH_DATA

    app = gate_app()
    inference.gpu_state, inference.gpu_cap_reached = "cold", True
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        state = await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        assert state["screen"] == "question" and state["ai"]["state"] == "unavailable"
        assert await events(app, sid, "ai_wait_started") == []
        inference.gpu_state, inference.gpu_cap_reached = "launching", False
        sid = await at_narrative(client, staff_headers, scopes=[HEALTH_DATA])
        state = await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        assert state["screen"] == "question" and state["ai"] == {"state": "unavailable", "eta_s": None}
        assert await events(app, sid, "ai_wait_started") == []


async def test_a_wait_turned_off_never_starts(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=0)
    inference.gpu_state = "launching"
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        state = await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        assert state["screen"] == "question"
        assert await events(app, sid, "ai_wait_started") == []


# ---------------------------------------------------------------- decision model


async def test_decision_model_off_keeps_the_previous_order(gate_app, staff_headers, inference):
    app = gate_app(decision_model=False)
    inference.rank_status = 500
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        presented = [p for _, p in await events(app, sid, "question_presented")]
        assert presented and presented[0]["chosen_by"] == "static"
        assert "decision_trace" not in presented[0]


async def test_planner_hypotheses_boost_known_hypotheses_only(gate_app, staff_headers, inference):
    app = gate_app(rank_planner=True)
    inference.rank_plan_hypotheses = ["stable angina", "something unknown"]
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chest_pain_present", "yes")]
        await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        await app.state.services.rank_plans.drain()
        state = await answer(client, sid, "chest_pain_present", "yes", "p1")
        assert state["screen"] == "question"
        presented = [p for _, p in await events(app, sid, "question_presented")]
        assert presented[-1]["chosen_by"] == "decision_model"
        assert presented[-1]["decision_trace"]["top"][0][0] == "stable_angina"
