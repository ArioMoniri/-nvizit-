"""C-MED re-ask ruling (owner-approved for v1.0.1): a red flag, or a red-flag gate (an item whose «yes»
opens a red flag; complaint gates only, ``retold_gates``: kardiyoloji's chest pain), answered «Hayır» that
the words of a later reply state plainly is asked again once (``Fact.retold``,
``SessionEngine._flag_retold``).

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
* History items (the pregnancy above all, diabetes, dialysis, sickle cell, a recent chemotherapy) are never
  asked again from words, whatever opens from them (medical gate: complaint gates only).
* With no words nothing changes: pinned against the base commit's states (``flag_retold_base.json``).
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine, previsit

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
        if state.question is None:
            raise AssertionError(f"{stop} never asked")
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
    # The same words again: let go, never refused (the booth's turn never fails on it); never a third ask.
    _retold(log, fact_id="r2")
    again = ENGINE.replay(log.events)
    assert not [r for r in again.rejected_events if r["seq"] == log.events[-1]["seq"]]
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


def _pregnancy(retold: bool) -> Log:
    """kadin_dogum: «Hayır» to the pregnancy, then a reply saying it ("hamileyim"): the reader's told fact,
    and (``retold``) the re-ask reader's fact beside it, as the booth writes them in one event."""
    log = _to("kadin_dogum", "pregnancy")
    facts: list[dict[str, Any]] = [
        {"fact_id": "p1", "item_id": "pregnancy", "value": "yes", "spans": [{"start": 0, "end": 9}]}
    ]
    if retold:
        facts.append(
            {
                "fact_id": "p2",
                "item_id": "pregnancy",
                "value": "yes",
                "spans": [{"start": 0, "end": 9}],
                "flag_check": True,
                "retold": True,
            }
        )
    return log.add("facts_extracted", origin="reply", facts=facts, yellow_review=[], text_ref=REPLY)


def _scenarios() -> dict[str, Log]:
    """Logs with no retold words, replayed by the base (the kit 5b4c96cf3 merged into combined3 0d1ff075e)
    into ``flag_retold_base.json``."""
    legacy = _retold(_noroloji(), retold=False)  # an older reply flag fact over the answer, no ``retold``
    flow2 = _noroloji(flow=2)
    _rest(flow2)
    listed = _noroloji()
    listed.add("question_presented", item_id="chronic_illness", chosen_by="static")
    listed.add("answer_recorded", item_id="chronic_illness", value="no", list_denied="chronic_illness_list")
    return {
        "pregnancy_then_words": _pregnancy(retold=False),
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
        assert "retold_flags" not in json.loads(state.model_dump_json()), name  # omitted when empty
        assert _comparable(state) == base[name], name


def test_pregnancy_words_leave_the_state_as_the_base_commits() -> None:
    """Medical gate: the pregnancy keeps its own path. «Hayır», then "hamileyim" with the re-ask reader's
    fact beside the reader's own: the state is the base commit's for the reader's fact alone (no take-back,
    no re-ask, the same answers and questions); only the words are kept as data (reason ``history``)."""
    base = json.loads(BASE.read_text(encoding="utf-8"))["pregnancy_then_words"]
    state = ENGINE.replay(_pregnancy(retold=True).events)
    assert _comparable(state) == base
    entry = _entry(state, "pregnancy")
    assert (entry["status"], entry["reason"]) == ("not_reasked", "history")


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


def test_a_list_denial_the_patient_gave_is_re_asked() -> None:
    """Medical gate ruling (changed from "not taken back"): a list's denial («hiçbiri») the patient gave is
    their own «Hayır»: it is taken back and asked again."""
    log = _noroloji()
    log.add("answer_recorded", item_id=SPEECH, value="no", list_denied="chronic_illness_list")
    state = ENGINE.replay(_retold(log).events)
    assert SPEECH not in state.answers and state.question["item_id"] == SPEECH
    assert _entry(state)["status"] == "reasked"


def test_a_companions_answer_is_re_asked() -> None:
    """Medical gate ruling (changed from "not taken back"; proxy = patient): a companion's «Hayır» on a
    proxy visit is the patient's own: it is taken back and asked again."""
    log = _to("noroloji", "allergies", informant="proxy")
    state = ENGINE.replay(_retold(log).events)
    assert SPEECH not in state.answers and state.question["item_id"] == SPEECH
    assert _entry(state)["status"] == "reasked"


def test_a_list_denial_during_the_re_ask_is_not_its_answer() -> None:
    """Verifier: "answered" is the patient's answer to the re-ask itself; a list's denial setting the item
    to «Hayır» meanwhile stands, but the re-ask was never answered (no «Yeniden soruldu; yanıt»)."""
    log = _retold(_noroloji())
    log.add("answer_recorded", item_id=SPEECH, value="no", list_denied="chronic_illness_list")
    state = ENGINE.replay(log.events)
    entry = _entry(state)
    assert state.answers[SPEECH]["value"] == "no"
    assert (entry["status"], entry["reason"]) == ("unanswered", "answered_otherwise")
    assert entry["answer"]["value"] == "no"  # gate ruling: the patient's own answer, for the staff line


def test_a_confirmed_told_fact_is_not_the_re_asks_answer() -> None:
    log = _retold(_noroloji())
    log.add("fact_decided", fact_id="r1", decision="confirm")
    state = ENGINE.replay(log.events)
    entry = _entry(state)
    assert (entry["status"], entry["reason"]) == ("unanswered", "answered_otherwise")
    assert entry["answer"]["value"] == "yes" and state.red is not None  # today's RED path


@pytest.mark.parametrize(("value", "red"), [("no", False), ("yes", True)])
def test_the_patients_own_edit_of_the_told_card_is_their_answer_for_the_line(value: str, red: bool) -> None:
    """Owner ruling: the patient editing the told card on the confirm screen (``fact_decided`` edit, source
    ``narrative_edit``) is their own answer: the line takes it («Hayır»; «Evet» → the RED path)."""
    log = _retold(_noroloji())
    log.add("fact_decided", fact_id="r1", decision="edit", value=value)
    state = ENGINE.replay(log.events)
    entry = _entry(state)
    assert state.answers[SPEECH]["source"] == "narrative_edit"
    assert (entry["status"], entry["reason"]) == ("unanswered", "answered_otherwise")
    assert entry["answer"]["value"] == value and entry["answer"]["source"] == "narrative_edit"
    assert (state.red is not None) is red


def test_a_summary_edit_is_the_patients_own_answer_for_the_line() -> None:
    """Gate ruling on 8dc34bb33 (was ``test_a_summary_edit_is_not_the_patients_own_answer_for_the_line``): an
    answer from a summary edit (``summary_edited``, source ``edit``) is own: the line takes it («Hayır»)."""
    log = _retold(_noroloji())
    log.add("summary_edited", item_id=SPEECH, value="no")
    state = ENGINE.replay(log.events)
    entry = _entry(state)
    assert state.answers[SPEECH]["source"] == "edit"
    assert (entry["status"], entry["reason"]) == ("unanswered", "answered_otherwise")
    assert entry["answer"]["value"] == "no" and entry["answer"]["source"] == "edit"


def test_red_arising_during_a_pending_re_ask_keeps_the_words() -> None:
    """Flow 1: RED decided while the re-ask waits: its own reason (``red``), the «Hayır» given back, the
    words kept for staff (never recorded as "left" at the close)."""
    log = _retold(_noroloji())
    log.answer("sudden_one_side_weakness", "yes")
    state = ENGINE.replay(log.events)
    assert state.red is not None
    entry = _entry(state)
    assert (entry["status"], entry["reason"]) == ("unanswered", "red")
    assert entry["said"]["text_ref"] == REPLY and state.answers[SPEECH]["value"] == "no"
    log.add("session_closed")
    assert _entry(ENGINE.replay(log.events))["reason"] == "red"


def test_an_own_card_edit_no_is_re_asked() -> None:
    """Gate ruling on 8dc34bb33 (was ``test_an_edited_value_is_not_taken_back``): a «Hayır» the patient set by
    editing the told card on the confirm screen (``narrative_edit``) is their own: their words then take it
    back and the flag is asked again with its signed told text (never «"Hayır" yanıtı hastadan gelmedi»)."""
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
    log.answer("allergies", _value(REG.pack("noroloji").items["allergies"]))
    log = _retold(log)
    state = ENGINE.replay(log.events)
    assert SPEECH not in state.answers and _entry(state)["status"] == "reasked"
    assert state.question["item_id"] == SPEECH
    assert state.question["confirm_tr"] == REG.pack("noroloji").clips[f"item:{SPEECH}:told"].text_tr


def test_a_summary_edit_no_is_re_asked() -> None:
    """Gate ruling on 8dc34bb33: a «Hayır» set by a summary edit (``summary_edited``, source ``edit``: a
    correction or the premise check in the question phase) is the patient's own: re-asked."""
    log = _noroloji()
    log.add("summary_edited", item_id=SPEECH, value="no")
    assert ENGINE.replay(log.events).answers[SPEECH]["source"] == "edit"
    log = _retold(log)
    state = ENGINE.replay(log.events)
    assert SPEECH not in state.answers and _entry(state)["status"] == "reasked"
    assert state.question["item_id"] == SPEECH


def test_a_parents_summary_edit_no_is_re_asked() -> None:
    """Gate ruling on 8dc34bb33 (proxy = patient): a parent's correction (``summary_edited`` with the parent
    as answerer, the edit path the parent check uses) is own: the gate is asked again. On the booth the
    parent check itself is on the summary screen, after the question phase, so no re-ask follows it there."""
    gate = "child_fever"
    log = Log()
    log.add("session_started", department_booked="pediatri", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="pediatri")
    log.add("answerer_set", answerer="parent", reason="start")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.answer(gate, "yes")
    log.add("summary_edited", item_id=gate, value="no")
    before = ENGINE.replay(log.events).answers[gate]
    assert (before["source"], before["by"]) == ("edit", "parent")
    state = ENGINE.replay(_retold(log, gate).events)
    assert gate not in state.answers and _entry(state, gate)["status"] == "reasked"
    assert state.question["item_id"] == gate


def test_only_a_non_booth_answer_is_not_own() -> None:
    """Gate rulings on 8dc34bb33: re-asking and the line use one own-source set (every source the booth
    writes); ``not_own_answer`` is left only for a source not written from the booth. Every source the
    engine records is listed here, so a new one must be placed on one side."""
    from onvizit_protocols import engine as eng
    from onvizit_protocols.engine import RETOLD_OWN_SOURCES, _Acc

    src = Path(eng.__file__).read_text(encoding="utf-8")
    calls = re.findall(r"self\._(?:record|related_values)\(((?:[^()]|\([^()]*\))*)\)", src)
    recorded = {m.group(1) for c in calls if (m := re.search(r'"([a-z_]+)"\s*$', c.strip()))}
    assert recorded == {"answer", "narrative", "narrative_edit", "edit", "appointment"}
    assert RETOLD_OWN_SOURCES == {"answer", "narrative", "narrative_edit", "edit"}
    assert recorded - RETOLD_OWN_SOURCES == {"appointment"}  # IdentityVerified (flow 2): not the booth
    for source in sorted(recorded):
        acc = _Acc()
        acc.extraction_done = True
        acc.answers = {SPEECH: {"value": "no", "source": source, "evidence": []}}
        eligible = SessionEngine._retold_open(acc, SPEECH) is None
        acc.answers[SPEECH] = {"value": "no", "source": source, "evidence": []}
        acc.retold = {
            SPEECH: {"status": "reasked", "said": {"fact_id": "x"}, "denied": {"value": "no"}, "answer": None}
        }
        SessionEngine._settle_retold(acc)
        kept = acc.retold[SPEECH].get("answer") is not None
        assert eligible == kept == (source in RETOLD_OWN_SOURCES), source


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


#: The background gates the medical gate named (excluded by the section rule, not by this list).
HISTORY = {"pregnancy", "diabetes", "on_dialysis", "sickle_cell", "recent_chemotherapy"}


def _history_gates() -> list[tuple[str, str]]:
    from onvizit_protocols.engine import red_flag_gates, retold_gates

    return [
        (d.code, i)
        for d in REG.departments()
        for i in sorted(red_flag_gates(REG.pack(d.code)) - retold_gates(REG.pack(d.code)))
        if not REG.pack(d.code).items[i].red_flag
    ]


def test_only_complaint_gates_are_re_asked() -> None:
    """The rule is the pack's own section of each item (``COMPLAINT_SECTIONS``); every history item the
    medical gate named is a red-flag gate by the code definition and is left out by it."""
    from onvizit_protocols.engine import COMPLAINT_SECTIONS, red_flag_gates, retold_gates

    found: set[str] = set()
    for dept in REG.departments():
        pack = REG.pack(dept.code)
        assert all(pack.items[i].section in COMPLAINT_SECTIONS for i in retold_gates(pack)), dept.code
        assert retold_gates(pack) <= red_flag_gates(pack)
        found |= {i for i in red_flag_gates(pack) if i in HISTORY}
        assert not retold_gates(pack) & HISTORY, dept.code
    assert found == HISTORY
    assert "chest_pain_present" in retold_gates(REG.pack("kardiyoloji"))


def test_history_items_are_never_asked_again_even_with_words() -> None:
    """«Hayır» to the pregnancy (and to each history gate the visit reaches), then words saying it: the
    «Hayır» stands, nothing is asked again and nothing is kept as a retold entry (the pregnancy keeps its
    own path)."""
    reached = set()
    for dept, item_id in _history_gates():
        try:
            log = _to(dept, item_id)
        except AssertionError:
            continue  # not asked on this path (opened only by a «yes»); covered by the rule above
        before = ENGINE.replay(log.events).question
        state = ENGINE.replay(_retold(log, item_id).events)
        assert state.answers[item_id]["value"] == "no", (dept, item_id)
        assert state.question == before, (dept, item_id)
        entry = _entry(state, item_id)  # medical gate: the words kept as data, reason ``history``
        assert (entry["status"], entry["reason"], entry["said"]["text_ref"]) == (
            "not_reasked",
            "history",
            REPLY,
        )
        reached.add(item_id)
    assert {"pregnancy", "diabetes", "sickle_cell"} <= reached


@pytest.mark.parametrize("gate", ["child_belly_pain", "child_fever"])
def test_pediatri_gates_are_re_asked_on_a_parents_visit(gate: str) -> None:
    """Gate ruling (proxy = patient): pediatri's complaint gates, answered «Hayır» by the parent (the normal
    case there), then described in the parent's words: taken back and asked again."""
    log = Log()
    log.add("session_started", department_booked="pediatri", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="pediatri")
    log.add("answerer_set", answerer="parent", reason="start")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.answer(gate, "no")
    assert ENGINE.replay(log.events).answers[gate]["by"] == "parent"
    state = ENGINE.replay(_retold(log, gate).events)
    assert gate in retold_gates_of("pediatri")
    assert gate not in state.answers and state.question["item_id"] == gate
    assert _entry(state, gate)["status"] == "reasked"


def retold_gates_of(dept: str) -> frozenset[str]:
    from onvizit_protocols.engine import retold_gates

    return frozenset(retold_gates(REG.pack(dept)))


def test_a_gate_confirmed_on_its_told_card_gives_evet_for_the_line() -> None:
    """Verifier pass 3: a re-asked gate (not a red flag) confirmed on its told card instead of answered:
    ``answered_otherwise`` with the patient's «Evet» kept for the line; the red flags it opens come next."""
    gate = "chest_pain_present"
    log = _retold(_to("kardiyoloji", gate), gate)
    log.add("fact_decided", fact_id="r1", decision="confirm")
    state = ENGINE.replay(log.events)
    entry = _entry(state, gate)
    assert (entry["status"], entry["reason"], entry["answer"]["value"]) == (
        "unanswered",
        "answered_otherwise",
        "yes",
    )
    assert REG.pack("kardiyoloji").items[state.question["item_id"]].red_flag


def _derived_speech_pack() -> Any:
    """noroloji with the speech flag made derived from the allergies answer (no signed pack has a derived
    item that is a red flag or a gate: this is the only way to reach the rule)."""
    pack = REG.pack("noroloji")
    fake = copy.copy(pack)
    items = dict(pack.items)
    items[SPEECH] = items[SPEECH].model_copy(update={"derived_from": "allergies"})
    object.__setattr__(fake, "items", items)
    return fake


def test_a_derived_no_is_own_only_when_every_input_is_from_the_booth() -> None:
    """Medical gate rulings (renamed from ``test_a_derived_no_is_own_only_when_every_input_is_the_patients``
    by the ruling on 8dc34bb33): a «Hayır» derived from answers may be taken back only when every input
    answer is own (any booth source, a summary edit included); a non-booth input (the appointment) makes it
    ``not_own_answer`` (not asked again; the line «"Hayır" yanıtı hastadan gelmedi»)."""
    from onvizit_protocols.engine import _Acc

    fake = _derived_speech_pack()
    acc = _Acc()
    acc.extraction_done = True
    own = {"value": "no", "source": "answer", "evidence": []}
    acc.answers = {SPEECH: own, "allergies": own}
    assert SessionEngine._retold_open(acc, SPEECH, fake) is None  # own inputs: re-askable
    acc.answers["allergies"] = {"value": "no", "source": "edit", "evidence": []}
    assert SessionEngine._retold_open(acc, SPEECH, fake) is None  # a summary edit: own
    acc.answers["allergies"] = {"value": "no", "source": "appointment", "evidence": []}
    assert SessionEngine._retold_open(acc, SPEECH, fake) == "not_own_answer"
    [line] = previsit.retold_lines(
        [
            {
                "item_id": SPEECH,
                "words": "w",
                "status": "not_reasked",
                "reason": "not_own_answer",
                "answer": None,
            }
        ]
    )
    assert line["text_tr"].endswith("Yeniden sorulmadı («Hayır» yanıtı hastadan gelmedi).")


def test_a_derived_items_words_are_dropped_before_the_re_ask() -> None:
    """Why no derived «Hayır» is re-asked today: a reply fact for a derived item is dropped
    (``derived_item``) before the re-ask path, in every pack."""

    class Reg:
        def __getattr__(self, name: str) -> Any:
            return getattr(REG, name)

        def pack(self, dept: str) -> Any:
            return _derived_speech_pack() if dept == "noroloji" else REG.pack(dept)

    state = SessionEngine(Reg()).replay(_retold(_noroloji()).events)
    assert [r["reason"] for r in state.rejected_events][-1:] == ["derived_item"]
    assert state.retold_flags == []
