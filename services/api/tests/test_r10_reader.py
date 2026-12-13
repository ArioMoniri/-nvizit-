"""Sim review round 10 over the API: the allergy reply that names an allergen with its reaction is a
checked yes and a told allergy list (C1), and "dedim ya …" about what the story told is put as the
told-check instead of the same question again (M7)."""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import pending, reply, to_question
from tests.test_confirm_redflag import at_narrative, confirm, confirm_all, safe_value, say
from tests.test_medicine_capture import interpret

pytestmark = pytest.mark.integration
make_app = redflag.make_app


@pytest.mark.parametrize(
    "text",
    ["pamador yiyince ağzım kaşınıyo", "pamidor yiyince dudağım şişiyor", "nikel küpe takınca kızarıyor"],
)
async def test_c1_an_allergen_with_its_reaction_is_a_checked_yes(make_app, staff_headers, inference, text):
    """ "pamador" read as a negated verb made the allergy answer "no" (C1)."""
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergies")
        body = await interpret(client, sid, "allergies", text)
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("yes", "needs_check")]


async def test_c1_the_yes_reply_tells_the_allergy_list(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergies")
        inference.extract_facts = []
        text = "pamador yiyince ağzım kaşınıyo"
        state = await reply(client, sid, "allergies", "yes", text, "c1")
        told = pending(state).get("allergy_list")
        assert told is not None and "pamador" in told["value_tr"].casefold()


async def _at_cold_sweat(client, staff_headers, inference, story: str):
    sid, _ = await at_narrative(client, staff_headers, dept="kardiyoloji")
    inference.extract_facts = []
    state = await say(client, sid, text=story, done=True)
    if state["screen"] == "confirm":
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        state = r.json()
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] != "cp_cold_sweat":
        n += 1
        assert n < 80
        q = state["question"]
        value = "yes" if q["item_id"] == "chest_pain_present" else safe_value(q)  # the module stays open
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"m7{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "question", state["screen"]
    return sid, state


async def test_m7_said_before_about_the_story_is_the_told_check(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await _at_cold_sweat(
            client, staff_headers, inference, "göğsüm sıkışıyor. soğuk soğuk terliyorum"
        )
        label = state["question"]["label_tr"]
        body = await interpret(client, sid, "cp_cold_sweat", "söyledim ya ağrı gelince")
        assert body["abstain"] == "said_before"
        assert body["told_check"] == f"Anlattığınıza göre: {label}: Evet. Doğru mu?"
        [only] = body["candidates"]
        assert only["code"] == "yes" and only["confirm_explicitly"] and only["confidence"] == "needs_check"
        assert "terliyorum" in only["quote"]


async def test_m7_said_before_without_a_told_item_stays_an_abstention(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await _at_cold_sweat(client, staff_headers, inference, "göğsüm sıkışıyor merdiven çıkınca")
        body = await interpret(client, sid, "cp_cold_sweat", "söyledim ya ağrı gelince")
        assert body["abstain"] == "said_before"
        assert body["told_check"] is None and body["candidates"] == []
