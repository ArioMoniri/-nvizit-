"""C-MED rule 8030730655 (#271, v1.0.1): «Bitir» through the API (POST /finish-early reason ``bitir`` /
``bitir_now``). The five tests C-MED named before merge, and the staff line. The engine side is
packages/protocols/tests/test_bitir.py."""

from __future__ import annotations

from typing import Any

from onvizit_protocols import bitir

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say

STORY = "iki haftadır öksürüyorum"
LINE = "Erken bitirildi: {n} güvenlik sorusu sorulmadı — yüz yüze sorun."


async def _at_question(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
    state = await say(client, sid, text=STORY, done=True)
    assert state["screen"] == "question", state["screen"]
    assert state["can_finish_early"] is True
    return sid, state


async def _finish(client, sid: str, reason: str) -> Any:
    return await client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": reason})


async def _answer(client, sid: str, q: dict[str, Any], value: Any, k: int) -> dict[str, Any]:
    body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"b{k}"}
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _staff(client, sid: str, staff_headers) -> dict[str, Any]:
    r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    return r.json()


def _no_hayir_for(staff: dict[str, Any], items: set[str]) -> None:
    for section in staff["sections"]:
        for row in section["items"]:
            if row.get("item_id") in items:
                assert row.get("status") != "answered" and "Hayır" not in str(row.get("value_tr")), row


async def test_red_then_bitir_stays_red_with_its_alert(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await _at_question(client, staff_headers)
        state = await _answer(client, sid, state["question"], "yes", 1)
        assert state["triage"]["level"] == "RED" and state["red"], state["triage"]
        assert state["can_finish_early"] is False
        r = await _finish(client, sid, bitir.REASON)
        assert r.status_code == 409, r.text
        after = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert after["triage"]["level"] == "RED" and after["red"] == state["red"]
        assert after.get("bitir") is None


async def test_bitir_offers_the_due_red_flags_and_yes_is_red(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await _at_question(client, staff_headers)
        r = await _finish(client, sid, bitir.REASON)
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] == "question"
        assert state["bitir"]["phase"] == "safety" and state["bitir"]["due"] >= 3, state["bitir"]
        assert state["question"]["allow_skip"] is True
        assert state["can_finish_early"] is True  # the second tap
        state = await _answer(client, sid, state["question"], "yes", 1)
        assert state["triage"]["level"] == "RED", state["triage"]
        assert state["screen"] in ("red", "red_core") and state.get("bitir") is None


async def test_second_bitir_ends_unasked_with_the_staff_line_not_red(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await _at_question(client, staff_headers)
        state = (await _finish(client, sid, bitir.REASON)).json()
        due = state["bitir"]["due"]
        state = await _answer(client, sid, state["question"], redflag.safe_value(state["question"]), 1)
        r = await _finish(client, sid, bitir.REASON)  # the second tap inside the batch
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] != "question" and state["triage"]["level"] != "RED"
        unasked = state["bitir"]["unasked"]
        assert state["bitir"]["phase"] == "ended" and len(unasked) == due - 1, state["bitir"]
        staff = await _staff(client, sid, staff_headers)
        prompts = staff["handoff"]["prompts"]
        assert prompts[0]["code"] == "finished_early", prompts
        assert prompts[0]["text_tr"] == LINE.format(n=len(unasked))
        assert len(prompts[0]["labels_tr"]) == len(unasked) and all(prompts[0]["labels_tr"])
        assert any(p["code"] == "story_unapproved" for p in prompts)
        _no_hayir_for(staff, set(unasked))


async def test_a_told_symptom_survives_bitir(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await _at_question(client, staff_headers)
        state = (await _finish(client, sid, bitir.REASON_NOW)).json()
        assert state["screen"] == "confirm", state["screen"]  # the end check of what was told
        told = {p["item_id"] for p in state["pending_confirmations"]}
        assert "cough_present" in told, state["pending_confirmations"]


async def test_nothing_unasked_reads_as_no(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await _at_question(client, staff_headers)
        state = (await _finish(client, sid, bitir.REASON_NOW)).json()
        unasked = set(state["bitir"]["unasked"])
        assert len(unasked) >= 3
        assert not unasked & set(state.get("answers") or {})
        staff = await _staff(client, sid, staff_headers)
        _no_hayir_for(staff, unasked)
        assert staff["handoff"]["prompts"][0]["text_tr"] == LINE.format(n=len(unasked))
