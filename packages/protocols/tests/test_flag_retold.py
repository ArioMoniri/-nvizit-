"""C-MED re-ask ruling (draft, held for the owner): a red flag answered «Hayır» that the words of a later
reply state plainly is asked again once (``Fact.retold``, ``SessionEngine._flag_retold``).

* noroloji: the speech flag answered «Hayır», then "kolum uyuştu, konuşamıyorum" with the "Hayır" to the
  allergy question: the «Hayır» is taken back and the flag is asked next with its signed told wording;
  «Evet» is RED through the normal answer path; staff state keeps the original «Hayır», the words and the
  new answer.
* A second «Hayır» stands: never asked a third time, triage unchanged, no told-then-denied mark.
* With no words (or an older log without ``retold``), nothing changes: the state equals the old behaviour.
* Never after RED, never once the end check began; never a flag still pending or not answered «Hayır»;
  never an item that is no red flag (kardiyoloji's chest pain).
"""

from __future__ import annotations

from typing import Any

from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine

ENGINE = SessionEngine(REG)
SPEECH = "sudden_speech_difficulty"
REPLY = "vault:reply-1"


class _OldEngine(SessionEngine):
    """The behaviour before the ruling: a re-told red flag over an answer is dropped (``item_covered``)."""

    @staticmethod
    def _flag_retold(*_: Any, **__: Any) -> bool:
        return False


OLD = _OldEngine(REG)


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


def _to(dept: str, stop: str) -> Log:
    """Every question answered «Hayır» (or a plain value) until ``stop`` is asked, then ``stop`` «Hayır»."""
    pack = REG.pack(dept)
    log = Log().start(dept)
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


def _noroloji() -> Log:
    log = _to("noroloji", "allergies")
    assert ENGINE.replay(log.events).answers[SPEECH]["value"] == "no"
    return log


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
    base = _noroloji()
    before = ENGINE.replay(base.events)
    log = _retold(_noroloji())
    log.answer(SPEECH, "no")
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no"
    assert state.red is None and state.triage == before.triage
    assert state.told_denied_marks == []  # a flag still «Hayır» changes nothing
    assert state.retold_flags[0]["answer"]["value"] == "no"  # staff still see the words and both answers
    # The same words again: dropped as before, the flag is not asked a third time.
    _retold(log, fact_id="r2")
    again = ENGINE.replay(log.events)
    assert again.rejected_events[-1]["reason"] == "item_covered"
    assert again.question["item_id"] != SPEECH
    assert len(again.retold_flags) == 1


def test_a_flag_still_denied_with_no_words_is_never_asked_again() -> None:
    log = _noroloji()
    for _ in range(40):
        state = ENGINE.replay(log.events)
        if state.question is None:
            break
        assert state.question["item_id"] != SPEECH
        log.answer(state.question["item_id"], _value(REG.pack("noroloji").items[state.question["item_id"]]))
    assert ENGINE.replay(log.events).retold_flags == []


def test_no_words_the_state_is_the_old_behaviour() -> None:
    plain = _noroloji()
    assert ENGINE.replay(plain.events).model_dump() == OLD.replay(plain.events).model_dump()
    # An older log (a reply flag fact over the answer, without ``retold``) is dropped as before.
    legacy = _retold(_noroloji(), retold=False)
    new, old = ENGINE.replay(legacy.events), OLD.replay(legacy.events)
    assert new.rejected_events[-1]["reason"] == "item_covered"
    assert new.model_dump() == old.model_dump()


def test_the_old_behaviour_drops_the_retold_fact() -> None:
    """The pin's own check: without the take-back the words are lost (``item_covered``)."""
    log = _retold(_noroloji())
    old = OLD.replay(log.events)
    assert old.rejected_events[-1]["reason"] == "item_covered"
    assert old.question["item_id"] != SPEECH


def test_never_once_the_end_check_began() -> None:
    log = Log()
    log.add("session_started", department_booked="noroloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="noroloji")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    told = {"fact_id": "s1", "item_id": "vision_change", "value": "yes", "spans": []}
    log.add("facts_extracted", facts=[told], yellow_review=[])
    for _ in range(50):
        state = ENGINE.replay(log.events)
        if state.question is None:
            break
        log.answer(state.question["item_id"], _value(REG.pack("noroloji").items[state.question["item_id"]]))
    assert state.screen == "confirm" and state.answers[SPEECH]["value"] == "no"
    log.add("fact_decided", fact_id="s1", decision="confirm")
    assert ENGINE.replay(log.events).final_check
    _retold(log)
    state = ENGINE.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "final_check_started"
    assert state.answers[SPEECH]["value"] == "no" and state.retold_flags == []


def test_never_after_red() -> None:
    log = _noroloji()
    log.answer("sudden_one_side_weakness", "yes")  # an answer changed to "yes": RED latched
    state = ENGINE.replay(log.events)
    assert state.red is not None
    _retold(log)
    state = ENGINE.replay(log.events)
    assert state.answers[SPEECH]["value"] == "no" and state.retold_flags == []


def test_gate_item_retold_is_not_yet_reasked_known_gap_kardiyoloji() -> None:
    """KNOWN GAP (the owner has not ruled on gate items). kardiyoloji: «göğsüm sıkışıyor» is
    ``chest_pain_present``, no red flag (a red-flag gate): the ruling does not reach it yet; a fact for it
    over the «Hayır» is dropped as before."""
    item = REG.pack("kardiyoloji").items["chest_pain_present"]
    assert not item.red_flag
    log = _to("kardiyoloji", "chest_pain_present")
    _retold(log, "chest_pain_present")
    state = ENGINE.replay(log.events)
    assert state.answers["chest_pain_present"]["value"] == "no"
    assert state.rejected_events[-1]["reason"] == "item_covered"
    assert state.retold_flags == []
