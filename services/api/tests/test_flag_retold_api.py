"""C-MED re-ask ruling (owner-approved for v1.0.1) over the API with the real engine and content/packs, the
model stubbed (rules only): a red flag answered «Hayır» that the words of a later reply state plainly is
asked again once with its signed wording; «Evet» is RED through the normal answer path; a second «Hayır»
stands and is never asked a third time; staff see the original «Hayır», the words and the new answer.

* noroloji: «kitap okuyordum, konuşamıyorum» typed with the «Hayır» to the allergy question. The signed
  alert rows read the speech flag ("konusamiyor"); the filler tells nothing (the two-flag reply
  «kolum uyuştu, konuşamıyorum» of the lexicon proposal is pinned in test_flag_retold_numbness_api.py).
* kardiyoloji: «göğsüm sıkışıyor» after «Hayır» to the chest pain (a red-flag gate, owner ruling): asked
  again with its signed question; dahiliye asks the chest pain only after a told cough.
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
#: Neutral filler beside the speech flag (C-MED ruling on the lexicon proposal: «kolum uyuştu» now tells the
#: one-sided numbness flag too). "kitap okuyordum" hits no alert, hypothesis or deny cue of any table and
#: no story rule of any department.
WORDS = "Hayır. kitap okuyordum, konuşamıyorum"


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


async def test_kardiyoloji_chest_pain_gate_retold_is_asked_again(make_app, staff_headers, inference):
    """Owner ruling (C-MED): a red-flag gate is re-asked too. «Hayır» to the chest pain, then «göğsüm
    sıkışıyor» (read by the story's own cue reader): asked again with its signed question; «Evet» opens the
    chest-pain red flags exactly as an «Evet» at first does."""
    app = make_app()
    gate = "chest_pain_present"
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        inference.extract_facts = []
        state = await say(client, sid, text="halsizim", done=True)
        state = await to_question(client, sid, state, gate, "c")
        state = await reply(client, sid, gate, "no", "hayır", "w0")
        q = state["question"]
        state = await reply(client, sid, q["item_id"], safe_value(q), "Hayır, ama göğsüm sıkışıyor", "w1")
        pack = app.state.services.registry.pack("kardiyoloji")
        assert state["question"]["item_id"] == gate
        assert state["question"]["text_tr"] == pack.items[gate].text_tr
        assert gate not in (await engine_state(app, sid)).answers  # the «Hayır» taken back; kept in the log
        [told] = retold_facts(await events(app, sid))
        assert told["item_id"] == gate
        state = await reply(client, sid, gate, "yes", "evet", "w2")
        assert pack.items[state["question"]["item_id"]].red_flag
        summary = await staff_summary(client, sid, staff_headers)
        [entry] = summary["retold_flags"]
        assert (
            entry["gate"] is True and entry["answer_tr"] == "Evet" and "göğsüm sıkışıyor" in entry["words_tr"]
        )


async def test_dahiliye_chest_pain_not_asked_so_nothing_to_take_back(make_app, staff_headers, inference):
    """dahiliye asks the chest pain only once a cough is told (``t_cough_breathing``): with no «Hayır» to it
    the words take nothing back and nothing is re-asked (the dahiliye re-ask itself is pinned in the engine,
    ``test_gate_item_retold_is_asked_again_dahiliye``)."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        inference.extract_facts = []
        state = await say(client, sid, text="halsizim", done=True)
        state = await to_question(client, sid, state, "allergies", "c")
        assert "chest_pain_present" not in (await engine_state(app, sid)).answers
        state = await reply(client, sid, "allergies", "no", "Hayır, ama göğsüm sıkışıyor", "w1")
        assert retold_facts(await events(app, sid)) == []


async def test_words_kept_without_a_re_ask_still_alert_the_staff_in_flow_1(
    make_app, staff_headers, inference
):
    """Medical gate: staff learning of the words never depends on another answer. The questions are done
    (the told facts' screen); the patient edits a told card with words describing the speech flag they
    answered «Hayır»: nothing is asked again (``not_question_phase``), the words are kept, and the signed
    story red-flag alert fires at once (``story_red_flag_alerted``)."""
    from tests.test_confirm_redflag import answer_all, confirm, fact

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = [fact("dizziness", "yes")]
        state = await say(client, sid, text="başım dönüyor", done=True)
        state = await answer_all(client, sid, state, "q")
        assert state["screen"] == "confirm"
        assert (await engine_state(app, sid)).answers[SPEECH]["value"] == "no"
        dizzy = next(f for f in state["pending_confirmations"] if f["item_id"] == "dizziness")
        r = await confirm(
            client,
            sid,
            [{"fact_id": dizzy["fact_id"], "decision": "edit", "value": {"text": "Hayır, konuşamıyorum"}}],
        )
        assert r.status_code == 200, r.text
        now = await engine_state(app, sid)
        [entry] = now.retold_flags
        assert (entry["item_id"], entry["status"], entry["reason"]) == (
            SPEECH,
            "not_reasked",
            "not_question_phase",
        )
        assert now.answers[SPEECH]["value"] == "no"
        alerts = [e for e in await events(app, sid) if e.type == "story_red_flag_alerted"]
        assert [a.payload["item_id"] for a in alerts] == [SPEECH]


async def test_a_retold_fact_the_engine_does_not_take_never_fails_the_turn(
    make_app, staff_headers, inference, monkeypatch
):
    """Verifier: booth and engine share one check (``retold_candidate``); were they ever to disagree, the
    engine lets the fact go (never a rejection, never ``invalid_transition``): the answer is recorded, the
    turn succeeds, and the reply's words stay in the log (its ``facts_extracted`` event and vaulted text)."""
    from onvizit_api import booth_service

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await noroloji_at_allergies(client, staff_headers, inference)
        state = await reply(client, sid, "allergies", "no", WORDS, "w1")
        state = await reply(client, sid, SPEECH, "no", "hayır", "w2")  # the re-ask answered: done once
        # The booth now believes the flag can be asked again (the engine does not: already re-asked).
        monkeypatch.setattr(booth_service, "retold_candidate", lambda *a, **k: True)
        q = state["question"]
        state = await reply(client, sid, q["item_id"], safe_value(q), WORDS, "w3")  # 200, or reply() fails
        evs = await events(app, sid)
        assert len(retold_facts(evs)) == 2  # the booth wrote it; the words' event is kept
        now = await engine_state(app, sid)
        late = [e.seq for e in evs if e.type == "facts_extracted" and e.payload.get("origin") == "reply"][-1]
        assert not [r for r in now.rejected_events if r["seq"] == late]
        assert now.answers[q["item_id"]] is not None and now.answers[SPEECH]["value"] == "no"
        assert [e["status"] for e in now.retold_flags] == ["answered"]  # once per item, unchanged
