"""C-MED re-ask ruling over the API with the real engine and content/packs, the model stubbed (rules only): a
red flag answered «Hayır» that the words of a later reply state plainly is asked again once with its signed
wording; «Evet» is RED through the normal answer path; a second «Hayır» stands and is never asked a third
time; staff see the original «Hayır», the words and the new answer.

* noroloji: «kolum uyuştu, konuşamıyorum» typed with the «Hayır» to the allergy question. The signed alert
  rows read the speech flag ("konusamiyor"); "uyuştu" is no signed cue of the weakness flag, so that flag
  is not re-asked (a lexicon decision for the owner).
* kardiyoloji and dahiliye: «göğsüm sıkışıyor» names the chest pain question (``chest_pain_present``),
  which is no red flag in either pack: the ruling does not reach it, nothing is re-asked.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_capture import events

pytestmark = pytest.mark.integration
make_app = redflag.make_app  # the same app fixture (real engine, content/packs)

SPEECH = "sudden_speech_difficulty"
WORDS = "Hayır. kolum uyuştu, konuşamıyorum"


async def to_question(client, sid: str, state: dict[str, Any], target: str, tag: str) -> dict[str, Any]:
    """Answer every question «Hayır» (or a safe value) until ``target`` is on screen."""
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] != target:
        n += 1
        assert n < 80
        q = state["question"]
        body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"{tag}{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "question" and state["question"]["item_id"] == target, state["screen"]
    return state


async def noroloji_at_allergies(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "noroloji")
    inference.extract_facts = []
    state = await say(client, sid, text="başım dönüyor", done=True)
    state = await to_question(client, sid, state, "allergies", "n")
    return sid, state


async def staff_summary(client, sid: str, staff_headers) -> dict[str, Any]:
    r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    return r.json()


async def engine_state(app, sid: str) -> Any:
    """The engine's state over the stored log (answers and triage are not in the patient state)."""
    from onvizit_api import eventstore

    evs = await events(app, sid)
    return app.state.services.engine.replay(
        [e.as_engine_dict() for e in evs if e.type not in eventstore.API_ONLY_EVENTS]
    )


def retold_facts(evs: list[Any]) -> list[dict[str, Any]]:
    return [
        f
        for e in evs
        if e.type == "facts_extracted" and e.payload.get("origin") == "reply"
        for f in e.payload.get("facts") or []
        if f.get("retold")
    ]


async def test_noroloji_denied_flag_retold_is_re_asked_and_yes_is_red(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await noroloji_at_allergies(client, staff_headers, inference)
        assert (await engine_state(app, sid)).answers[SPEECH]["value"] == "no"
        state = await reply(client, sid, "allergies", "no", WORDS, "w1")
        q = state["question"]
        assert q["item_id"] == SPEECH  # asked next
        assert q["told"]["value"] == "yes"
        pack = app.state.services.registry.pack("noroloji")
        # The told red flag's own signed confirmation, word for word (no new wording).
        assert q["confirm_tr"] == pack.clips[f"item:{SPEECH}:told"].text_tr
        now = await engine_state(app, sid)
        assert now.red is None and now.triage["level"] != "RED"  # P2: the told yes alone is no triage
        assert SPEECH not in now.answers  # the «Hayır» taken back; its event stays in the log
        evs = await events(app, sid)
        [told] = retold_facts(evs)
        assert told["item_id"] == SPEECH and told["flag_check"] is True
        # The staff alert of a pending told red flag "yes" (flow 1).
        assert any(e.type == "story_red_flag_alerted" and e.payload.get("item_id") == SPEECH for e in evs)
        await reply(client, sid, SPEECH, "yes", "evet", "w2")
        now = await engine_state(app, sid)
        assert now.red is not None and now.triage["level"] == "RED"
        summary = await staff_summary(client, sid, staff_headers)
        [entry] = summary["retold_flags"]
        assert entry["item_id"] == SPEECH
        assert entry["denied_tr"] == "Hayır" and entry["answer_tr"] == "Evet"
        assert "konuşamıyorum" in entry["words_tr"]
        denied_seq = int(entry["denied_ref"].split(":")[1])
        assert any(
            e.seq == denied_seq and e.type == "answer_recorded" and e.payload["value"] == "no" for e in evs
        )


async def test_a_second_no_is_final_and_the_words_stay_for_staff(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await noroloji_at_allergies(client, staff_headers, inference)
        before = await engine_state(app, sid)
        state = await reply(client, sid, "allergies", "no", WORDS, "w1")
        assert state["question"]["item_id"] == SPEECH
        state = await reply(client, sid, SPEECH, "no", "hayır", "w2")
        now = await engine_state(app, sid)
        assert now.answers[SPEECH]["value"] == "no"
        assert now.triage == before.triage and now.red is None  # a flag still «Hayır» changes nothing
        assert now.told_denied_marks == []
        assert state["screen"] == "question" and state["question"]["item_id"] != SPEECH
        # The same words again: never a third ask.
        q = state["question"]
        state = await reply(client, sid, q["item_id"], safe_value(q), WORDS, "w3")
        assert state["screen"] != "question" or state["question"]["item_id"] != SPEECH
        evs = await events(app, sid)
        assert len(retold_facts(evs)) == 1
        summary = await staff_summary(client, sid, staff_headers)
        [entry] = summary["retold_flags"]
        assert entry["denied_tr"] == "Hayır" and entry["answer_tr"] == "Hayır"
        assert "konuşamıyorum" in entry["words_tr"]
        rows = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        assert "konuşamıyorum" in (rows["allergies"].get("residue_tr") or "")  # the reply's words


async def test_no_words_nothing_is_re_asked(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await noroloji_at_allergies(client, staff_headers, inference)
        state = await reply(client, sid, "allergies", "no", "hayır", "w1")
        n = 0
        while state["screen"] == "question":
            n += 1
            assert n < 60
            q = state["question"]
            assert q["item_id"] != SPEECH  # a flag still denied is never asked again
            body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"x{n}"}
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert retold_facts(await events(app, sid)) == []
        assert (await staff_summary(client, sid, staff_headers))["retold_flags"] == []


@pytest.mark.parametrize("dept", ["kardiyoloji", "dahiliye"])
async def test_gate_item_retold_is_not_yet_reasked_known_gap(make_app, staff_headers, inference, dept):
    """KNOWN GAP (the owner has not ruled on gate items). «göğsüm sıkışıyor» names ``chest_pain_present``,
    no red flag in either pack (kardiyoloji asks it always, as the gate of its chest-pain red flags; dahiliye
    only once a cough is told). The ruling covers red flags only, so nothing is re-asked yet and no retold
    fact is written (a medical decision for the owner)."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        inference.extract_facts = []
        state = await say(client, sid, text="halsizim", done=True)
        target = "chest_pain_present" if dept == "kardiyoloji" else "allergies"
        state = await to_question(client, sid, state, target, "c")
        if dept == "kardiyoloji":
            state = await reply(client, sid, target, "no", "hayır", "w0")
        else:
            assert "chest_pain_present" not in (await engine_state(app, sid)).answers  # not in the path
        q = state["question"]
        state = await reply(client, sid, q["item_id"], safe_value(q), "Hayır, ama göğsüm sıkışıyor", "w1")
        chest = ((await engine_state(app, sid)).answers.get("chest_pain_present") or {}).get("value")
        assert chest == ("no" if dept == "kardiyoloji" else None)
        assert state["screen"] != "question" or state["question"]["item_id"] != "chest_pain_present"
        assert retold_facts(await events(app, sid)) == []
