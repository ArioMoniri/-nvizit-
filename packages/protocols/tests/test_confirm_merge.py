"""The end check over several story facts for one item (sim review 2026-12-11, C1 and M1).

A multi-turn story often mentions the same item more than once (three complaint fragments,
"ağrı var" twice and then "şimdi ağrı yok"). The patient must see one fact per item, and a batch
that decides every listed fact must always go through.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine

DEPT = "genel"


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _fact(fid: str, item: str, value: Any, start: int = 0, end: int = 4) -> dict[str, Any]:
    return {"fact_id": fid, "item_id": item, "value": value, "spans": [{"start": start, "end": end}]}


def _story(*turns: list[dict[str, Any]]) -> Log:
    log = Log()
    log.add("session_started", department_booked=DEPT, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=DEPT)
    for n, facts in enumerate(turns, start=1):
        limits = {"max_turns": 4, "time_cap_s": 600} if n == 1 else {}
        log.add("narrative_submitted", text_ref=f"t{n}", source="typed", **limits)
        log.add("facts_extracted", text_ref=f"t{n}", source="typed", facts=facts)
    log.add("narrative_finished")
    return log


def _value(engine: SessionEngine, item_id: str) -> Any:
    item = engine.registry.pack(DEPT).items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind in ("single_choice", "multi_choice"):
        code = item.options[0].code
        return code if item.kind == "single_choice" else [code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "evet"


def _answer_all(engine: SessionEngine, log: Log) -> EngineState:
    state = engine.replay(log.events)
    for _ in range(80):
        if state.screen != "question":
            return state
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, _value(engine, item))
        state = engine.replay(log.events)
    raise AssertionError("the questions never ended")


THREE_TURNS = (
    [_fact("c1", "chief_complaint", "belim ağrıyor"), _fact("p1", "pain_present", "yes")],
    [_fact("c2", "chief_complaint", "sağ bacağa vuruyor"), _fact("p2", "pain_present", "yes")],
    [_fact("c3", "chief_complaint", "ayak da uyuşuyor"), _fact("p3", "pain_present", "no")],
)


def test_one_fact_per_item_reaches_the_end_check(engine: SessionEngine) -> None:
    log = _story(*THREE_TURNS)
    state = _answer_all(engine, log)
    assert state.screen == "confirm"
    by_item = {f["item_id"]: f for f in state.pending_confirmations}
    assert [f["item_id"] for f in state.pending_confirmations].count("chief_complaint") == 1
    assert [f["item_id"] for f in state.pending_confirmations].count("pain_present") == 1
    # Free text fragments are joined in the order they were told.
    assert by_item["chief_complaint"]["value"] == "belim ağrıyor, sağ bacağa vuruyor, ayak da uyuşuyor"
    assert by_item["chief_complaint"]["fact_id"] == "c1"
    # M1: a later "şimdi ağrı yok" never overrides a yes told earlier; the disagreement is flagged.
    assert by_item["pain_present"]["value"] == "yes" and by_item["pain_present"]["conflict"] is True
    assert by_item["chief_complaint"]["conflict"] is False
    assert state.answers == {} or "pain_present" not in state.answers  # P2: still pending


def test_confirm_all_over_merged_facts_reaches_the_summary(engine: SessionEngine) -> None:
    log = _story(*THREE_TURNS)
    state = _answer_all(engine, log)
    # The patient UI decides every fact it was shown; also older clients that still list the
    # merged fragments (a decision on a merged fact is a recorded no-op, never a rejection).
    for fid in [f["fact_id"] for f in state.pending_confirmations] + ["c2", "c3", "p2", "p3"]:
        log.add("fact_decided", fact_id=fid, decision="confirm")
    state = engine.replay(log.events)
    assert state.rejected_events == []
    # The confirmed "yes" opens the pain questions (one extra pass), then the flow ends.
    state = _answer_all(engine, log)
    assert state.screen == "summary" and state.stop
    complaint = state.answers["chief_complaint"]
    assert complaint["value"] == "belim ağrıyor, sağ bacağa vuruyor, ayak da uyuşuyor"
    # Every fragment is evidence of the one confirmed value.
    assert [e["ref"] for e in complaint["evidence"]] == ["t1#0-4", "t2#0-4", "t3#0-4"]
    assert state.answers["pain_present"]["value"] == "yes"
    assert engine.replay(log.events) == state  # P15


def test_decision_on_a_superseded_fact_is_a_no_op(engine: SessionEngine) -> None:
    """A fact whose item was answered (or confirmed through another fact) is superseded: a decision
    on it is recorded and changes nothing; it is never a rejection that sinks the batch."""
    log = _story([_fact("b", "severe_bleeding", "no"), _fact("c", "chief_complaint", "öksürük")])
    state = engine.replay(log.events)
    assert state.question is not None and state.question["item_id"] == "severe_bleeding"
    log.answer("severe_bleeding", "no")  # urgent: asked directly, the story fact is superseded
    state = _answer_all(engine, log)
    assert [f["fact_id"] for f in state.pending_confirmations] == ["c"]
    log.add("fact_decided", fact_id="b", decision="confirm")
    log.add("fact_decided", fact_id="c", decision="confirm")
    state = engine.replay(log.events)
    assert state.rejected_events == []
    assert state.answers["severe_bleeding"]["source"] == "answer"
    assert state.screen == "summary"
    # A second decision on a fact already decided is still refused.
    log.add("fact_decided", fact_id="c", decision="reject")
    assert engine.replay(log.events).rejected_events[-1]["reason"] == "unknown_fact"


def test_reject_then_confirm_of_the_same_item_never_fails(engine: SessionEngine) -> None:
    log = _story(*THREE_TURNS)
    state = _answer_all(engine, log)
    decisions = {"c1": "reject", "p1": "confirm"}
    for f in state.pending_confirmations:
        log.add("fact_decided", fact_id=f["fact_id"], decision=decisions.get(f["fact_id"], "confirm"))
    state = engine.replay(log.events)
    assert state.rejected_events == []
    assert "chief_complaint" not in state.answers  # rejected: asked once more
    assert state.screen == "question" and state.question is not None
    assert state.question["item_id"] == "chief_complaint"


@pytest.mark.parametrize(
    ("values", "kept", "conflict"),
    [
        (["yes", "yes", "no"], "yes", True),  # "şimdi ağrı yok" after two yes
        (["no", "yes"], "yes", True),  # a yes told later is the symptom mentioned
        (["no", "no"], "no", False),
        (["unknown", "no"], "no", False),  # a definite value beats "bilmiyorum"
    ],
)
def test_conflicting_yes_no_story_facts_keep_the_yes(
    engine: SessionEngine, values: list[str], kept: str, conflict: bool
) -> None:
    turns = [[_fact(f"p{n}", "pain_present", v)] for n, v in enumerate(values, start=1)]
    state = engine.replay(_story(*turns).events)
    facts = [f for f in state.pending_confirmations if f["item_id"] == "pain_present"]
    assert len(facts) == 1 and facts[0]["fact_id"] == "p1"
    assert facts[0]["value"] == kept and facts[0]["conflict"] is conflict


def test_multi_choice_story_facts_are_united_and_single_choice_keeps_the_first(
    engine: SessionEngine,
) -> None:
    state = engine.replay(
        _story(
            [_fact("s1", "pain_sites", ["gogus"]), _fact("o1", "onset", "months")],
            [_fact("s2", "pain_sites", ["sol_kol", "gogus"]), _fact("o2", "onset", "today")],
        ).events
    )
    by_item = {f["item_id"]: f for f in state.pending_confirmations}
    assert by_item["pain_sites"]["value"] == ["gogus", "sol_kol"]
    assert by_item["pain_sites"]["conflict"] is False
    assert by_item["onset"]["value"] == "months" and by_item["onset"]["conflict"] is True


def test_covered_lists_each_item_once(engine: SessionEngine) -> None:
    state = engine.replay(_story(*THREE_TURNS).events)
    covered = [c["item_id"] for c in state.narrative["covered"]]
    assert covered == ["chief_complaint", "pain_present"]


def test_story_red_flag_is_covered_as_will_ask(engine: SessionEngine) -> None:
    """m4: an urgent item told in the story is still asked directly, so it is not "pending"."""
    log = Log()
    log.add("session_started", department_booked=DEPT, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=DEPT)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=600)
    log.add(
        "facts_extracted",
        facts=[_fact("b", "severe_bleeding", "yes"), _fact("c", "chief_complaint", "kanama")],
    )
    state = engine.replay(log.events)
    status = {c["item_id"]: c["status"] for c in state.narrative["covered"]}
    assert status == {"severe_bleeding": "will_ask", "chief_complaint": "pending"}


def test_an_onset_edit_records_the_derived_values_its_words_state(engine: SessionEngine) -> None:
    """C2: an end-check edit of the onset ("2 ay önce") fills its derived unit and amount, as the
    same words would as an answer; related values on other decisions are dropped."""
    log = _story([_fact("o", "onset", "few_days"), _fact("c", "chief_complaint", "öksürük")])
    _answer_all(engine, log)
    log.add(
        "fact_decided",
        fact_id="o",
        decision="edit",
        value="months",
        related=[{"item_id": "onset_unit", "value": "ay"}, {"item_id": "onset_amount", "value": 2}],
    )
    log.add(
        "fact_decided",
        fact_id="c",
        decision="confirm",
        related=[{"item_id": "onset_amount", "value": 9}],
    )
    state = engine.replay(log.events)
    assert state.answers["onset"]["value"] == "months"
    assert state.answers["onset_unit"]["value"] == "ay" and state.answers["onset_amount"]["value"] == 2
    assert state.answers["onset_amount"]["source"] == "narrative_edit"
    assert state.rejected_events[-1]["reason"] == "related_dropped"
