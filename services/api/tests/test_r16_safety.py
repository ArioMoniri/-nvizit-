"""Sim review round 16 (C1, M1) through the API: with the model lane empty, the booth's keyword fallback
never answers a red flag or a yes/no about a time window (the reply is asked again), and a yes/no read
from a duration against the question's threshold keeps the patient's words as a note. Quoted replies
are the simulated patients' own, as typed."""

from __future__ import annotations

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply, to_question
from tests.test_r8_summary import items_of, summary

make_app = redflag.make_app


async def _interpret(client, sid: str, item_id: str, text: str) -> dict:
    r = await client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


async def test_c1_the_keyword_fallback_never_answers_a_red_flag(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        # Pack revision 15 (item 4): the bleeding red flag is asked in hematoloji without a context.
        sid, _ = await to_question(client, staff_headers, inference, "severe_bleeding", dept="hematoloji")
        got = await _interpret(client, sid, "severe_bleeding", "yorgun var ama kafa iyi")  # P8's words
        assert got["candidates"] == [] and got["source"] == "none"


async def test_c1_a_time_window_question_is_never_a_keyword_no(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "fever")
        got = await _interpret(
            client, sid, "fever", "geçen hafta boğazım ağrıyınca biraz vardı şimdi yok"
        )  # P6
        assert "no" not in [c["code"] for c in got["candidates"]]
        assert all(c["confidence"] == "needs_check" for c in got["candidates"])


async def test_m1_a_threshold_answer_keeps_the_words(make_app, staff_headers, inference):
    words = "biraz tutuk oluyo ama 10 dk sonra aciliyo"  # P3, as typed
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "morning_stiffness", "ortopedi")
        got = await _interpret(client, sid, "morning_stiffness", words)
        assert [(c["code"], c["confidence"]) for c in got["candidates"]] == [("no", "needs_check")]
        await reply(client, sid, "morning_stiffness", "no", words, "t1")
        items = items_of(await summary(client, sid))
        assert "note" in [e["kind"] for e in items["morning_stiffness"]["evidence"]]
