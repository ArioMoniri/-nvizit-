"""Sim review round 16 (C1, M1) through the API: with the model lane empty, the booth's keyword fallback
never answers a red flag or a yes/no about a time window (the reply is asked again), and a yes/no read
from a duration against the question's threshold keeps the patient's words as a note. Quoted replies
are the simulated patients' own, as typed."""

from __future__ import annotations

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import OPEN, reply, start_visit, to_question
from tests.test_confirm_redflag import safe_value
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


async def start_at(app, client, sid: str, state: dict, item_id: str) -> None:
    """Answer safely until ``item_id`` is eligible, then present it (the booth's own event, through its
    service: the test seam), so the next question on screen is ``item_id``."""
    import uuid

    from onvizit_api.booth_service import BoothService

    booth = BoothService(app.state.services)
    for n in range(60):
        async with app.state.services.sessionmaker() as db:
            loaded = await booth.load(db, uuid.UUID(sid))
            if item_id in loaded.state.eligible:
                await booth.append(
                    db, loaded, "question_presented", {"item_id": item_id, "chosen_by": "static"}
                )
                await db.commit()
                return
        assert state["screen"] == "question", (item_id, state["screen"])
        q = state["question"]
        value = OPEN.get(q["item_id"], safe_value(q))
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"s{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    raise AssertionError(f"{item_id} never eligible")


async def test_m1_a_threshold_answer_keeps_the_words(make_app, staff_headers, inference):
    """Issue #424: the item is not reached in the rules order before the T2 budget ends (ortopedi's
    optional morning stiffness; only the test ranker's cross-block pick reached it); the test now starts at
    the item: answered safely until it is eligible, then presented, so the reading is tested as before."""
    words = "biraz tutuk oluyo ama 10 dk sonra aciliyo"  # P3, as typed
    app = make_app()
    async with client_for(app) as client:
        sid, state = await start_visit(client, staff_headers, inference, "ortopedi")
        await start_at(app, client, sid, state, "morning_stiffness")
        now = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert now["screen"] == "question" and now["question"]["item_id"] == "morning_stiffness", now[
            "screen"
        ]
        got = await _interpret(client, sid, "morning_stiffness", words)
        assert [(c["code"], c["confidence"]) for c in got["candidates"]] == [("no", "needs_check")]
        await reply(client, sid, "morning_stiffness", "no", words, "t1")
        items = items_of(await summary(client, sid))
        assert "note" in [e["kind"] for e in items["morning_stiffness"]["evidence"]]
