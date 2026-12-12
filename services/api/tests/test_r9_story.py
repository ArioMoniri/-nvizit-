# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""Sim review round 9 (2026-12-12) over the API with the real engine and content/packs.

C4: a cold GPU whose ready estimate is beyond the maximum wait never holds the patient at the story
screen. M5: a reply's number for the answered item is not read as the body weight. M7: a "no" to the
regular-medicine question for a medicine taken now and then keeps the medicine as a note for staff.
Every fill is a pending told fact the patient checks at the end (P2), written into the log (P15).
"""

from __future__ import annotations

import asyncio

import pytest

from tests.conftest import client_for
from tests.test_decision_gate import at_narrative, events, gate_app, say, state_of  # noqa: F401
from tests.test_r8_story import answer_until, pending, rules_only  # noqa: F401 (fixture)
from tests.test_r8_story import at_narrative as at_dept_narrative
from tests.test_r8_story import say as tell

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


# ---------------------------------------------------------------- C4: no wait past the maximum


async def test_c4_an_eta_beyond_the_maximum_never_starts_a_wait(gate_app, staff_headers, inference):
    app = gate_app()  # the default maximum (90 s)
    inference.gpu_state, inference.gpu_eta_s = "launching", 500  # a cold GPU: minutes away
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await state_of(client, sid)
        state = await say(client, sid, text="Göğsüm ağrıyor.", done=True)
        assert state["screen"] == "question"
        assert await events(app, sid, "ai_wait_started") == []
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "eta_over_max" and ended["eta_s"] == 500
        # The model still owes a read of the story once the GPU is ready: not a plain hold.
        assert state["ai"].get("late_read") == "pending"
        # Later polls never start a wait either (one decision per session).
        inference.gpu_eta_s = 30
        await state_of(client, sid)
        assert await events(app, sid, "ai_wait_started") == []


async def test_c4_the_maximum_is_checked_on_a_plain_state_poll(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=1)
    inference.gpu_state, inference.gpu_eta_s = "launching", 1
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        await state_of(client, sid)  # the wait starts at the story screen, before anything is said
        assert len(await events(app, sid, "ai_wait_started")) == 1
        await asyncio.sleep(1.1)
        await state_of(client, sid)  # no story turn: the poll alone ends it
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "max_wait"


# ---------------------------------------------------------------- M5 / M7: reply facts


async def test_m5_the_weight_lost_is_not_the_body_weight(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_dept_narrative(client, staff_headers, "dahiliye")
        state = await tell(client, sid, "son iki ayda kilo verdim, iştahım yok", done=True)
        asked: list[str] = []
        state = await answer_until(client, sid, state, "weight_loss_kg", 6, "6 kilo verdim", asked)
    assert "weight_kg" not in pending(state)
    assert "weight_kg" not in (state.get("answers") or {})


async def test_m7_an_occasional_painkiller_is_kept_for_staff(gate_app, staff_headers, rules_only):
    app = gate_app(ai_max_wait_s=0)
    async with client_for(app) as client:
        sid = await at_dept_narrative(client, staff_headers, "dahiliye")
        state = await tell(client, sid, "çok halsizim, yorgunum", done=True)
        asked: list[str] = []
        state = await answer_until(
            client, sid, state, "current_medicines", "no", "yok, ağrı kesici içiyom arada", asked
        )
        replies = [p for _, p in await events(app, sid, "facts_extracted") if p.get("origin") == "reply"]
        recorded = {p["item_id"]: p["value"] for _, p in await events(app, sid, "answer_recorded")}
    assert recorded["current_medicines"] == "no" and "medicine_list" not in recorded
    told = pending(state)
    assert told["medicine_list"]["value"].startswith("Ara sıra:")
    assert "ağrı kesici" in told["medicine_list"]["value"]
    # P2: told, never answered; the list is checked at the end, not asked.
    # No PHI in the log: the note is vaulted like any free text.
    notes = [f for p in replies for f in p["facts"] if f["item_id"] == "medicine_list"]
    assert notes and notes[0]["value"].startswith("txt_")
