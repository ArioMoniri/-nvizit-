"""C-MED re-ask ruling (owner-approved for v1.0.1): a red flag, or a red-flag gate (an item whose «yes»
opens a red flag, ``red_flag_gates``: kardiyoloji's chest pain), answered «Hayır» that the words of a later
reply state plainly is asked again once (``Fact.retold``, ``SessionEngine._flag_retold``).

* noroloji: the speech flag answered «Hayır», then "kolum uyuştu, konuşamıyorum" with the "Hayır" to the
  allergy question: the «Hayır» is taken back and the flag is asked next with its signed told wording;
  «Evet» is RED through the normal answer path; staff keep the original «Hayır», the words and the re-ask's
  own answer.
* A second «Hayır» stands: never asked a third time, triage unchanged, no told-then-denied mark.
* Only in the question phase: never at RED (a flow-2 red mark too), on the told facts' screen, once the end
  check began, after finishing early; only over the patient's own «Hayır» (not a list's denial, a relative's
  answer or an edit); never over the question on screen. The words are kept for staff all the same.
* A re-ask left unanswered (card rejected, finished early, safety-only, left) gives the «Hayır» back: the item
  keeps an answer, is never asked a third time, and the entry says why.
* With no words nothing changes: pinned against the base commit's states (``flag_retold_base.json``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine

ENGINE = SessionEngine(REG)
SPEECH = "sudden_speech_difficulty"
REPLY = "vault:reply-1"
BASE = Path(__file__).parent / "data" / "flag_retold_base.json"


def _value(item: Any) -> Any:
    if item.kind == "yes_no":
        return "no"
    if item.kind == "free_text":
        return "yok"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.id == "age_years":
        return 40
    return 6 if item.kind == "scale" else 3


def _to(dept: str, stop: str, flow: int | None = None, **started: Any) -> Log:
    """Every question answered «Hayır» (or a plain value) until ``stop`` is asked, then ``stop`` «Hayır»."""
    pack = REG.pack(dept)
    log = Log()
    log.add("session_started", department_booked=dept, language="tr", **({"flow": flow} if flow else {}))
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", **started)
    log.add("facts_extracted", facts=[], yellow_review=[])
    for _ in range(60):
        state = ENGINE.replay(log.events)
        assert not state.rejected_events
        item_id = state.question["item_id"]
        log.answer(item_id, _value(pack.items[item_id]))
        if item_id == stop:
            return log
    raise AssertionError(f"{stop} never asked")


def _retold(log: Log, item_id: str = SPEECH, fact_id: str = "r1", retold: bool = True) -> Log:
    fact: dict[str, Any] = {
        "fact_id": fact_id,
        "item_id": item_id,
        "value": "yes",
        "spans": [{"start": 9, "end": 23}],
        "flag_check": True,
    }
    if retold:
        fact["retold"] = True
    return log.add("facts_extracted", origin="reply", facts=[fact], yellow_review=[], text_ref=REPLY)


def _noroloji(flow: int | None = None) -> Log:
    log = _to("noroloji", "allergies", flow)
    assert ENGINE.replay(log.events).answers[SPEECH]["value"] == "no"
    return log


def _rest(log: Log, dept: str = "noroloji", never: str | None = None) -> Any:
    """Answer every question left; ``never`` is never asked again. The last state."""
    for _ in range(60):
        state = ENGINE.replay(log.events)
        if state.question is None:
            return state
        assert state.question["item_id"] != never
        log.answer(state.question["item_id"], _value(REG.pack(dept).items[state.question["item_id"]]))
    raise AssertionError("never finished")


def _entry(state: Any, item_id: str = SPEECH) -> dict[str, Any]:
    [entry] = [e for e in state.retold_flags if e["item_id"] == item_id]
    return entry


def test_a_denied_flag_retold_is_asked_next_with_its_signed_told_wording() -> None:
    log = _retold(_noroloji())
    state = ENGINE.replay(log.events)
    assert not state.rejected_events
    assert SPEECH not in state.answers  # the «Hayır» is taken back (the event stays in the log)
    question = state.question
    assert question["item_id"] == SPEECH
    item = REG.pack("noroloji").items[SPEECH]
    assert question["text_tr"] == item.text_tr
    # The told red flag's signed confirmation (pack revision 33), word for word: no new wording.
    assert question["confirm_tr"] == REG.pack("noroloji").clips[f"item:{SPEECH}:told"].text_tr
    assert question["told"]["value"] == "yes"
    assert state.red is None and state.triage["level"] != "RED"  # P2: the told yes alone is no triage
    assert [f["item_id"] for f in state.pending_confirmations] == [SPEECH]


def test_yes_to_the_re_ask_is_red_and_staff_keep_all_three() -> None:
    log = _retold(_noroloji())
    denied_seq = next(
        e["seq"] for e in log.events if e["type"] == "answer_recorded" and e["item_id"] == SPEECH
    )
    log.answer(SPEECH, "yes")
    state = ENGINE.replay(log.events)
    assert state.red is not None and state.triage["level"] == "RED"
    assert "r_speech_difficulty" in state.triage["rules_fired"]
    [mark] = state.retold_flags
    assert mark["item_id"] == SPEECH
    assert mark["denied"]["value"] == "no"
    assert mark["denied"]["evidence"] == [{"kind": "answer", "ref": f"event:{denied_seq}"}]
    assert mark["said"]["text_ref"] == REPLY and mark["said"]["spans"] == [{"start": 9, "end": 23}]
    assert mark["answer"]["value"] == "yes"
    assert mark["answer"]["evidence"] == [{"kind": "answer", "ref": f"event:{log.events[-1]['seq']}"}]
    # The original answer stays in the log.
    assert any(e["seq"] == denied_seq and e["value"] == "no" for e in log.events)


def test_a_second_no_is_final_never_a_third_ask_and_triage_unchanged() -> None:
    before = ENGINE.replay(_noroloji().events)
    log = _retold(_noroloji())
    log.answer(SPEECH, "no")
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no"
    assert state.red is None and state.triage == before.triage
    assert state.told_denied_marks == []  # a flag still «Hayır» changes nothing
    entry = _entry(state)
    assert entry["status"] == "answered" and entry["answer"]["value"] == "no"
    # The same words again: dropped as before, the flag is not asked a third time.
    _retold(log, fact_id="r2")
    again = ENGINE.replay(log.events)
    assert again.rejected_events[-1]["reason"] == "item_covered"
    assert again.question["item_id"] != SPEECH
    assert len(again.retold_flags) == 1


def test_the_re_ask_answer_is_kept_as_given_in_flow_2() -> None:
    log = _retold(_noroloji(flow=2))
    log.answer(SPEECH, "yes")
    log.answer(SPEECH, "no")  # a later change of the current answer
    state = ENGINE.replay(log.events)
    entry = _entry(state)
    assert entry["answer"]["value"] == "yes" and entry["current"]["value"] == "no"


def test_a_flag_still_denied_with_no_words_is_never_asked_again() -> None:
    assert _rest(_noroloji(), never=SPEECH).retold_flags == []


def _scenarios() -> dict[str, Log]:
    """Logs with no retold words, replayed by the base commit (5b4c96cf3) into ``flag_retold_base.json``."""
    legacy = _retold(_noroloji(), retold=False)  # an older reply flag fact over the answer, no ``retold``
    flow2 = _noroloji(flow=2)
    _rest(flow2)
    listed = _noroloji()
    listed.add("question_presented", item_id="chronic_illness", chosen_by="static")
    listed.add("answer_recorded", item_id="chronic_illness", value="no", list_denied="chronic_illness_list")
    return {
        "noroloji": _noroloji(),
        "legacy_reply_fact": legacy,
        "kardiyoloji_chest_no": _to("kardiyoloji", "chest_pain_present"),
        "flow2_whole_visit": flow2,
        "list_denied": listed,
    }


def _comparable(state: Any) -> dict[str, Any]:
    out = json.loads(state.model_dump_json())
    out.pop("retold_flags", None)  # the new field (empty with no words)
    return out


def test_no_words_the_state_is_the_base_commits() -> None:
    base = json.loads(BASE.read_text(encoding="utf-8"))
    logs = _scenarios()
    assert sorted(base) == sorted(logs)
    for name, log in logs.items():
        state = ENGINE.replay(log.events)
        assert state.retold_flags == [], name
        assert _comparable(state) == base[name], name


def test_never_on_the_told_facts_screen_but_the_words_are_kept() -> None:
    """The edit path's screen: the questions are done, the told facts wait (``confirm``)."""
    log = Log()
    log.add("session_started", department_booked="noroloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="noroloji")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add(
        "facts_extracted",
        facts=[{"fact_id": "s1", "item_id": "vision_change", "value": "yes", "spans": []}],
        yellow_review=[],
    )
    state = _rest(log)
    assert state.screen == "confirm" and not state.final_check and state.answers[SPEECH]["value"] == "no"
    _retold(log)
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no" and state.screen == "confirm"
    entry = _entry(state)
    assert entry["status"] == "not_reasked" and entry["reason"] == "not_question_phase"
    assert [f["item_id"] for f in state.pending_confirmations] == ["vision_change"]
    # Once the end check began: the words kept, nothing asked (the ruling's own guard, not the event's).
    log.add("fact_decided", fact_id="s1", decision="confirm")
    _retold(log, "sudden_one_side_weakness", fact_id="r2")
    state = ENGINE.replay(log.events)
    assert state.final_check and not [r for r in state.rejected_events if r["seq"] == log.events[-1]["seq"]]
    weak = _entry(state, "sudden_one_side_weakness")
    assert weak["status"] == "not_reasked" and weak["reason"] == "end_check"
    assert state.answers["sudden_one_side_weakness"]["value"] == "no"


def test_never_after_red_in_flow_1() -> None:
    log = _noroloji()
    log.answer("sudden_one_side_weakness", "yes")  # an answer changed to "yes": RED latched
    assert ENGINE.replay(log.events).red is not None
    state = ENGINE.replay(_retold(log).events)
    assert state.answers[SPEECH]["value"] == "no"
    assert _entry(state)["reason"] == "red"


def test_never_after_a_flow_2_red_mark() -> None:
    log = _noroloji(flow=2)
    log.answer("sudden_one_side_weakness", "yes")
    state = ENGINE.replay(log.events)
    assert state.red is None and state.red_marks  # flow 2 records red, never sets ``red``
    state = ENGINE.replay(_retold(log).events)
    assert state.answers[SPEECH]["value"] == "no" and state.question["item_id"] != SPEECH
    entry = _entry(state)
    assert entry["status"] == "not_reasked" and entry["reason"] == "red"
    assert not state.rejected_events  # kept quietly: the API keeps an event the engine does not refuse


def test_a_rejected_card_gives_the_no_back() -> None:
    log = _retold(_noroloji())
    log.add("fact_decided", fact_id="r1", decision="reject")
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no"
    entry = _entry(state)
    assert entry["status"] == "unanswered" and entry["reason"] == "card_rejected"
    _rest(log, never=SPEECH)


def test_finishing_early_during_the_re_ask_gives_the_no_back() -> None:
    log = _retold(_noroloji())
    log.add("finish_early_requested")
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no" and SPEECH not in {
        f["item_id"] for f in state.pending_confirmations
    }
    entry = _entry(state)
    assert entry["status"] == "unanswered" and entry["reason"] == "finished_early"
    assert entry["said"]["text_ref"] == REPLY  # the words stay for staff
    assert state.question is None or state.question["item_id"] != SPEECH


def test_the_safety_only_path_during_the_re_ask_gives_the_no_back() -> None:
    from onvizit_protocols.engine import DECLINED_REASON

    log = _retold(_noroloji())
    log.add("finish_early_requested", reason=DECLINED_REASON)
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no"
    assert _entry(state)["reason"] == "safety_only"


def test_leaving_during_the_re_ask_gives_the_no_back() -> None:
    log = _retold(_noroloji())
    log.add("session_closed")
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no"
    assert _entry(state)["reason"] == "left"


def test_a_list_denial_is_not_taken_back() -> None:
    log = _noroloji()
    log.add("answer_recorded", item_id=SPEECH, value="no", list_denied="chronic_illness_list")
    state = ENGINE.replay(_retold(log).events)
    assert state.answers[SPEECH]["value"] == "no"
    assert _entry(state)["reason"] == "not_own_answer"


def test_a_relatives_answer_is_not_taken_back() -> None:
    log = _to("noroloji", "allergies", informant="proxy")
    state = ENGINE.replay(_retold(log).events)
    assert state.answers[SPEECH]["value"] == "no"
    assert _entry(state)["reason"] == "not_own_answer"


def test_an_edited_value_is_not_taken_back() -> None:
    """A «Hayır» set by correcting a told fact (``narrative_edit``), not by the question's own answer."""
    log = Log()
    log.add("session_started", department_booked="noroloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="noroloji")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add(
        "facts_extracted",
        facts=[{"fact_id": "s1", "item_id": SPEECH, "value": "yes", "spans": []}],
        yellow_review=[],
    )
    log.add("fact_decided", fact_id="s1", decision="edit", value="no")
    assert ENGINE.replay(log.events).answers[SPEECH]["source"] == "narrative_edit"
    log.answer("allergies", "yok")
    state = ENGINE.replay(_retold(log).events)
    assert state.answers[SPEECH]["value"] == "no"
    assert _entry(state)["reason"] == "not_own_answer"


def test_never_over_the_question_on_screen() -> None:
    log = _noroloji()
    log.add("question_presented", item_id=SPEECH, chosen_by="static")
    state = ENGINE.replay(_retold(log).events)
    assert state.answers[SPEECH]["value"] == "no"
    assert _entry(state)["reason"] == "on_screen"


def test_once_per_item_even_in_one_reply() -> None:
    log = _noroloji()
    facts = [
        {"fact_id": n, "item_id": SPEECH, "value": "yes", "spans": [], "flag_check": True, "retold": True}
        for n in ("r1", "r2")
    ]
    log.add("facts_extracted", origin="reply", facts=facts, yellow_review=[], text_ref=REPLY)
    state = ENGINE.replay(log.events)
    assert len(state.retold_flags) == 1 and len(state.pending_confirmations) == 1


def test_gate_item_retold_is_asked_again_kardiyoloji() -> None:
    """Owner ruling: a red-flag gate is re-asked too. «Hayır» to the chest pain, then «göğsüm sıkışıyor»:
    asked again with its signed question; «Evet» opens the chest-pain red flags as an answered «Evet» does."""
    pack = REG.pack("kardiyoloji")
    item = pack.items["chest_pain_present"]
    assert not item.red_flag
    log = _retold(_to("kardiyoloji", "chest_pain_present"), "chest_pain_present")
    state = ENGINE.replay(log.events)
    assert "chest_pain_present" not in state.answers
    assert state.question["item_id"] == "chest_pain_present"
    assert state.question["text_tr"] == item.text_tr
    assert state.red is None
    log.answer("chest_pain_present", "yes")
    state = ENGINE.replay(log.events)
    assert _entry(state, "chest_pain_present")["answer"]["value"] == "yes"
    assert pack.items[state.question["item_id"]].red_flag  # the chest-pain red flags come next, as today
    # The same answers with «Evet» to the chest pain at first open the same red flags.
    direct = _to("kardiyoloji", "chest_pain_present")
    direct.events[-1]["value"] = "yes"
    assert ENGINE.replay(direct.events).question["item_id"] == state.question["item_id"]


def test_gate_item_retold_is_asked_again_dahiliye() -> None:
    """dahiliye asks the chest pain only once a cough is told (``t_cough_breathing``); there, «Hayır» then
    «göğsüm sıkışıyor» is asked again too, and «Evet» opens the chest-pain red flags."""
    pack = REG.pack("dahiliye")
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add(
        "facts_extracted",
        facts=[{"fact_id": "s1", "item_id": "cough_present", "value": "yes", "spans": []}],
        yellow_review=[],
    )
    for _ in range(40):
        item_id = ENGINE.replay(log.events).question["item_id"]
        log.answer(item_id, "yes" if item_id == "cough_present" else _value(pack.items[item_id]))
        if item_id == "chest_pain_present":
            break
    assert ENGINE.replay(log.events).answers["chest_pain_present"]["value"] == "no"
    state = ENGINE.replay(_retold(log, "chest_pain_present").events)
    assert state.question["item_id"] == "chest_pain_present"
    assert state.question["text_tr"] == pack.items["chest_pain_present"].text_tr
    log.answer("chest_pain_present", "yes")
    assert pack.items[ENGINE.replay(log.events).question["item_id"]].red_flag
