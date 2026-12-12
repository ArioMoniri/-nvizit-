# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""Sim review round 7 (2026-12-12) over the API with the real engine and content/packs.

* R7-M2: the GPU never became ready, so every story ran rules-only and lost the patient's medicines
  (P4: aspirin, a painkiller and metformin on a GI-bleed RED; P1: a blood-pressure pill), history (P7:
  fatigue and weight loss; P1: hypertension) and age (P5). The rules fill now tells them: pending facts
  for the end check (P2), in the turn's own ``facts_extracted`` event (P15), never over a model fact.
* C2 (code part): once the session's wait ended, a still-warming GPU is reported ``warming`` with
  ``late_read: "pending"`` (a late read can still come), no longer ``unavailable``.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from tests.conftest import client_for
from tests.flows import give_consent, start
from tests.test_decision_gate import events, gate_app, state_of  # noqa: F401 (fixture)

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration

TOLD = "Hasta anlattı (doğrulanmadı)"
P4 = "her gün aspirin içiyom bi de diz için ağrı kesici… metformin kullanıyom"
P4_MELENA = "dışkım kömür gibi kapkaraydı"
P1 = "tansiyonum var, tansiyon hapi icerum"
P7 = "çok yorgun olmak… kilo vermek, 6 kilo"
P5 = "4 yaşında, iki gündür öksürüyor"


def fact(item_id: str, value: Any) -> dict[str, Any]:
    return {"item_id": item_id, "value": value, "spans": [{"start": 0, "end": 5}], "label_tr": "x"}


async def at_narrative(client, staff_headers, dept: str) -> str:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.status_code == 200 and r.json()["screen"] == "narrative", r.text
    return sid


async def say(client, sid: str, text: str, done: bool = False) -> dict[str, Any]:
    body = {"source": "typed", "text": text, "done": done}
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def pending(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


def _by_item(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {e["item_id"]: e for e in entries}


async def test_r7_m2_p4_rules_only_medicines_reach_the_red_handoff_as_told(
    gate_app, staff_headers, inference
):
    app = gate_app(decision_model=True, ai_max_wait_s=1000)
    inference.gpu_state, inference.gpu_eta_s = "launching", 900  # never ready (round 7)
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "gastroenteroloji")
        await say(client, sid, P4)
        state = await say(client, sid, P4_MELENA)
        assert state["narrative"]["closed_reason"] == "red_flag"
        assert "/internal/extract" not in inference.paths()
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "blood_vomit_stool", "value": "yes", "mode": "typed", "client_ts": "r7-1"},
        )
        state = r.json()
        assert state["screen"] == "red_core"
        extracted = [p for _, p in await events(app, sid, "facts_extracted")]
    first = {f["item_id"]: f for f in extracted[0]["facts"]}
    assert extracted[0]["skipped"] == "ai_warming"
    assert first["current_medicines"]["value"] == "yes"
    assert first["current_medicines"]["filled_by"] == "narrative_text"
    # The free-text list is vaulted like the complaint: no medicine name in the log (no PHI).
    assert first["medicine_list"]["value"].startswith("txt_") and "aspirin" not in str(extracted).lower()
    handoff = state["red"]["staff_handoff"]
    meds = _by_item(handoff["medicines"])
    listed = meds["medicine_list"]["value_tr"]
    assert listed.startswith(TOLD) and meds["medicine_list"]["status"] == "told_unconfirmed"
    assert all(drug in listed.casefold() for drug in ("aspirin", "ağrı kesici", "metformin"))
    assert meds["current_medicines"]["value_tr"] == f"{TOLD}: Evet"
    # Told, never answered (P2): the triage read nothing of it.
    assert "medicine_list" not in (state.get("answers") or {})


async def test_r7_m2_p1_hypertension_and_the_pill_are_told(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=0)
    inference.extract_facts = []  # the lane read nothing
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        await say(client, sid, "karnım ağrıyor")
        state = await say(client, sid, P1, done=True)
    told = pending(state)
    assert told["hypertension"] == "yes" and told["current_medicines"] == "yes"
    assert "medicine_list" in told
    assert state["question"]["item_id"] not in {"hypertension", "current_medicines", "medicine_list"}


async def test_r7_m2_p7_fatigue_and_weight_loss_are_not_asked_again(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=0)
    inference.extract_facts = []
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, P7, done=True)
        told = pending(state)
        assert told["fatigue"] == "yes" and told["weight_loss"] == "yes"
        asked = []
        n = 0
        while state["screen"] == "question" and n < 60:
            n += 1
            q = state["question"]
            asked.append(q["item_id"])
            value: Any = {"yes_no": "no", "single_choice": None, "multi_choice": None}.get(q["kind"], None)
            if q["kind"] == "single_choice":
                value = q["options"][0]["code"]
            elif q["kind"] == "multi_choice":
                value = [q["options"][0]["code"]]
            elif q["kind"] in ("number", "scale"):
                value = q.get("min") if q.get("min") is not None else 1
            elif q["kind"] == "free_text":
                value = "Ek bilgim yok."
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"r7-{n}"},
            )
            assert r.status_code == 200, r.text
            state = r.json()
    assert "fatigue" not in asked and "weight_loss" not in asked


async def test_r7_m2_p5_age_is_told_in_pediatrics(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=0)
    inference.extract_facts = []
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "pediatri")
        state = await say(client, sid, P5, done=True)
    assert pending(state)["age_years"] == 4


async def test_r7_m2_rules_never_override_a_model_fact(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=0)
    inference.extract_facts = [fact("medicine_list", "aspirin"), fact("age_years", 70)]
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        await say(client, sid, "ben 68 yaşındayım. " + P4, done=True)
        extracted = [p for _, p in await events(app, sid, "facts_extracted")]
    facts = extracted[0]["facts"]
    lists = [f for f in facts if f["item_id"] == "medicine_list"]
    ages = [f for f in facts if f["item_id"] == "age_years"]
    assert len(lists) == 1 and lists[0]["run_id"] is not None  # the model's (merged), no rules copy
    assert len(ages) == 1 and ages[0]["value"] == 70
    # The model-lane merge keeps the named drug said without a medicine word, too (one path).
    assert "metformin" in lists[0]["value"].casefold()


async def test_c2_a_warming_gpu_after_the_wait_reports_a_pending_late_read(
    gate_app, staff_headers, inference
):
    app = gate_app(ai_max_wait_s=1)
    inference.gpu_state, inference.gpu_eta_s = "launching", 1
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "kardiyoloji")
        await say(client, sid, "göğsüm ağrıyor")
        await asyncio.sleep(1.1)
        state = await state_of(client, sid)
        [(_, ended)] = await events(app, sid, "ai_wait_ended")
        assert ended["reason"] == "max_wait"
        # The wait is over, the GPU still warms, and the rules-only turn is still owed a read.
        assert state["ai"] == {"state": "warming", "eta_s": 1, "late_read": "pending"}
        inference.gpu_state = "ready"
        state = await state_of(client, sid)
        assert state["ai"] == {"state": "ready", "eta_s": 0}


async def test_c2_no_story_turn_owed_means_no_late_read(gate_app, staff_headers, inference):
    app = gate_app(ai_max_wait_s=600)
    inference.gpu_state, inference.gpu_eta_s = "launching", 500
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "kardiyoloji")
        assert (await state_of(client, sid))["ai"]["state"] == "warming"  # the wait starts
        r = await client.post(f"/api/v1/sessions/{sid}/ai-wait/skip", headers=staff_headers)
        assert r.status_code == 200
        # Nothing told yet, so nothing for a late read: the booth goes on without the AI.
        assert r.json()["ai"] == {"state": "unavailable", "eta_s": None}
