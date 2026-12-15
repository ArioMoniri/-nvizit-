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
    "cp_cold_sweat",
    "cp_breathless",
    "cp_crescendo",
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
    app = gate_app(ai_max_wait_s=600)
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
        # Pack revision 11 (the DDx is never shown): the trace keeps the model and the table reference
        # only, for replay (P15); no hypothesis, score or diagnosis name is stored.
        trace = presented[-1]["decision_trace"]
        assert set(trace) == {"model", "table"} and trace["model"] == "decision.v1"
        assert trace["table"].startswith("kardiyoloji@")
        assert "stable_angina" not in str(await events(app, sid))
        # The hidden differential never reaches the patient.
        assert "stable_angina" not in str(state) and "decision_trace" not in str(state)


@pytest.mark.parametrize("model_on", [True, False])
async def test_a_red_flag_typed_during_the_wait_is_handled_at_once(
    gate_app, staff_headers, inference, model_on
):
    # The alerts are a safety function: they work with the decision model off too.
    app = gate_app(decision_model=model_on, ai_max_wait_s=600)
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
        # The wait is over and the GPU still warms: the rules-only turn can still be read (r7 C2).
        assert state["ai"] == {"state": "warming", "eta_s": 300, "late_read": "pending"}


async def test_the_wait_ends_after_the_maximum(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=1)
    inference.gpu_state, inference.gpu_eta_s = "launching", 1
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

    app = gate_app(ai_max_wait_s=600)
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


# ---------------------------------------------------------------- cold start (sim review r6, R6-M1)


def test_the_default_wait_is_short_and_compose_agrees():
    """R6-M1: the patient never stands at a stalled story for minutes (live: 15 min at 900 s)."""
    import re

    from onvizit_api.config import Settings

    default = Settings.model_fields["ai_max_wait_s"].default
    assert 60 <= default <= 90
    compose = (Path(__file__).resolve().parents[3] / "infra" / "compose" / "apps.yml").read_text()
    [found] = re.findall(r"ONVIZIT_AI_MAX_WAIT_S: \$\{ONVIZIT_AI_MAX_WAIT_S:-(\d+)\}", compose)
    assert int(found) == default


async def test_rules_fill_a_turn_told_during_the_wait_at_once(gate_app, staff_headers, inference):
    """R6-M1: the deterministic fills run on a story turn at once, even while the booth waits for
    the GPU: the rules-level facts are in the log before the AI is back (or if it never is)."""
    app = gate_app(ai_max_wait_s=600)
    inference.gpu_state, inference.gpu_eta_s = "launching", 400
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        state = await say(client, sid, text=OWNER_STORY)
        assert state["screen"] == "narrative" and state["ai"]["state"] == "warming"
        assert "/internal/extract" not in inference.paths()
        [(_, extracted)] = await events(app, sid, "facts_extracted")
        assert extracted["skipped"] == "ai_warming" and extracted["run_id"] is None
        told = {f["item_id"]: f for f in extracted["facts"]}
        assert told["onset"]["value"] == "months" and told["onset"]["filled_by"] == "narrative_text"
        assert {"chief_complaint", "chest_pain_present"} <= set(told)
        # Told, never answered (P2): pending for the patient's check, and the model still owes a read.
        assert "onset" in {c["item_id"] for c in state["narrative"]["covered"]}
        assert state["narrative"]["queued"] == 1


async def test_story_turns_the_model_missed_are_read_again_once_the_gpu_is_ready(
    gate_app, staff_headers, inference
):
    """R6-M1 (the live session): the wait ran out while the GPU warmed, the story turns were read by
    the rules only, and the booth re-asked everything. Once the GPU is ready, before the end check,
    the turns are read again: new facts are told and unconfirmed, nothing answered is overwritten,
    and the re-read is in the log (P15)."""
    from onvizit_api import eventstore
    from onvizit_api.booth_service import BoothService

    app = gate_app(ai_max_wait_s=1)
    inference.gpu_state, inference.gpu_eta_s = "launching", 1
    inference.extract_status = 503  # the extraction lane is down while the GPU warms
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await say(client, sid, text=OWNER_STORY)
        await asyncio.sleep(1.1)
        state = await state_of(client, sid)
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "max_wait" and state["screen"] == "narrative"
        state = await say(client, sid, text="Bir de son zamanlarda çok yoruluyorum.", done=True)
        assert state["screen"] == "question"
        skipped = [p["skipped"] for _, p in await events(app, sid, "facts_extracted")]
        # r9 C4: after the wait, with the GPU still warming, the rules read the turn and no lane
        # call is made (it could not answer yet); the model owes both turns a read.
        assert skipped == ["ai_warming", "ai_warming"]
        assert state["question"]["item_id"] == "chest_pain_present"
        before = len(inference.paths())

        # The GPU comes up while the patient answers.
        inference.gpu_state, inference.extract_status = "ready", 200
        inference.extract_facts = [
            fact("palpitations", "yes"),
            fact("leg_swelling", "yes"),
            fact("chest_pain_present", "no"),  # answered by the patient: never overwritten
            fact("onset", "days"),  # told (the rules' fact): never replaced
        ]
        state = await answer(client, sid, "chest_pain_present", "yes", "a1")
        assert state["ai"] == {"state": "ready", "eta_s": 0}
        assert inference.paths()[before:].count("/internal/extract") == 2  # both turns, once each
        late = [p for _, p in await events(app, sid, "facts_extracted") if p.get("origin") == "late"]
        assert [p["text_ref"] for p in late] == [
            p["text_ref"] for _, p in await events(app, sid, "narrative_submitted")
        ]
        assert all(p["run_id"] for p in late)
        assert {f["item_id"] for f in late[0]["facts"]} == {"palpitations", "leg_swelling"}
        assert late[1]["facts"] == []  # the second read found nothing new
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert pending["palpitations"]["origin"] == "narrative"
        assert pending["onset"]["value"] == "months"
        # Pack revision 17 (sign-off item 2): a told leg swelling opens the breathing-at-rest red flag in
        # cardiology, so it is checked directly (urgent), no longer deferred to the end check.
        assert "palpitations" in state["deferred"] and "leg_swelling" not in state["deferred"]
        assert state["question"]["item_id"] != "palpitations"
        async with app.state.services.sessionmaker() as db:
            stored = await eventstore.load(db, uuid.UUID(sid))
        booth = BoothService(app.state.services)
        # P2: told, not confirmed: nothing reaches the answers.
        answers = booth.replay(stored).answers
        assert answers["chest_pain_present"]["value"] == "yes"
        assert "palpitations" not in answers and "leg_swelling" not in answers
        # P15: the stored log replays to the same state.
        assert booth.replay(stored) == booth.replay(list(reversed(stored)))
        assert {f["item_id"] for f in booth.replay(stored).pending_confirmations} >= {
            "palpitations",
            "leg_swelling",
        }

        # Read once: later requests do not call the model again for these turns.
        q = state["question"]["item_id"]
        calls = inference.paths().count("/internal/extract")
        await state_of(client, sid)
        await answer(client, sid, q, _any_value(state["question"]), "a2")
        assert inference.paths().count("/internal/extract") == calls


async def test_a_failing_late_read_is_retried_after_a_pause(gate_app, staff_headers, inference):
    from onvizit_api import booth_service

    app = gate_app(ai_max_wait_s=1)
    inference.gpu_state, inference.gpu_eta_s = "launching", 1
    inference.extract_status = 503
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await say(client, sid, text=OWNER_STORY, done=True)
        await asyncio.sleep(1.1)
        state = await state_of(client, sid)
        assert state["screen"] == "question"
        inference.gpu_state = "ready"  # ready, but the lane still fails
        state = await answer(client, sid, state["question"]["item_id"], _any_value(state["question"]), "f1")
        assert inference.paths().count("/internal/extract") == 1
        state = await answer(client, sid, state["question"]["item_id"], _any_value(state["question"]), "f2")
        assert inference.paths().count("/internal/extract") == 1  # paused: no request waits on it
        assert all(p.get("origin") != "late" for _, p in await events(app, sid, "facts_extracted"))
        booth_service._LATE_FAILED.clear()  # the pause is over
        inference.extract_status = 200
        inference.extract_facts = [fact("palpitations", "yes")]
        await answer(client, sid, state["question"]["item_id"], _any_value(state["question"]), "f3")
        late = [p for _, p in await events(app, sid, "facts_extracted") if p.get("origin") == "late"]
        assert len(late) == 1 and [f["item_id"] for f in late[0]["facts"]] == ["palpitations"]


async def test_no_read_again_without_ai_consent_or_after_the_end_check(gate_app, staff_headers, inference):
    from onvizit_api.consent import HEALTH_DATA

    app = gate_app()
    inference.gpu_state, inference.gpu_cap_reached = "cold", True
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, scopes=[HEALTH_DATA])
        await say(client, sid, text=OWNER_STORY, done=True)
        inference.gpu_state, inference.gpu_cap_reached = "ready", False
        inference.extract_facts = [fact("palpitations", "yes")]
        state = await state_of(client, sid)
        await answer(client, sid, state["question"]["item_id"], _any_value(state["question"]), "n1")
        assert "/internal/extract" not in inference.paths()
        assert all(p.get("origin") != "late" for _, p in await events(app, sid, "facts_extracted"))


async def test_the_ai_reads_ready_after_the_wait_ended(gate_app, staff_headers, inference):
    """The review's second claim, checked: once the wait ended, a still-warming GPU reads ``warming``
    with a pending late read (sim review r7 C2, no longer ``unavailable``); a ready GPU reads
    ``ready``."""
    app = gate_app(ai_max_wait_s=1)
    inference.gpu_state, inference.gpu_eta_s = "launching", 1
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        await asyncio.sleep(1.1)
        assert (await state_of(client, sid))["ai"] == {
            "state": "warming",
            "eta_s": 1,
            "late_read": "pending",
        }
        inference.gpu_state = "ready"
        assert (await state_of(client, sid))["ai"] == {"state": "ready", "eta_s": 0}


def _any_value(question: dict[str, Any]) -> Any:
    kind = question.get("kind")
    options = [o["code"] for o in question.get("options") or []]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice" and options:
        return options[0]
    if kind == "multi_choice" and options:
        return [options[0]]
    if kind in ("number", "scale"):
        return question.get("min") or 1
    return "yok"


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
        assert state["question"]["item_id"] in CARDIAC_FOLLOW_UPS
        # The boosted hypothesis stays in memory: the stored trace is the model and table only.
        assert set(presented[-1]["decision_trace"]) == {"model", "table"}
        stored = str(await events(app, sid))
        assert "stable_angina" not in stored and "stable angina" not in stored
