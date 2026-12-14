"""Sim review round 15 (M1, m4) through the API: a confirmed number said beside an episode or as a range
keeps the patient's words as a note (staff see them beside the value), so the episode's numbers are
never lost; a plain number keeps none. Quoted replies are the simulated patients' own, as typed."""

from __future__ import annotations

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply, to_question
from tests.test_r8_summary import items_of, summary

make_app = redflag.make_app


async def test_m1_a_severity_with_an_episode_keeps_the_words(make_app, staff_headers, inference):
    words = "simdi bisey yok, cikarken olsa 6 7 olur"  # P1, as typed
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "severity")
        r = await client.post(f"/api/v1/sessions/{sid}/answers/severity/interpret", json={"text": words})
        assert r.status_code == 200, r.text
        assert all(c["confidence"] == "needs_check" for c in r.json()["candidates"])
        await reply(client, sid, "severity", 0, words, "s1")
        items = items_of(await summary(client, sid))
        assert "note" in [e["kind"] for e in items["severity"]["evidence"]]


async def test_m1_a_plain_severity_keeps_no_note(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "severity")
        await reply(client, sid, "severity", 5, "5", "s1")
        items = items_of(await summary(client, sid))
        assert "note" not in [e["kind"] for e in items["severity"]["evidence"]]
