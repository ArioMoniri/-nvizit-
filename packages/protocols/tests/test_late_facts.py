"""Sim review r6, R6-M1: a story turn the model could not read (the GPU was still warming or down) is
read again once the AI is back. Its facts come as ``facts_extracted`` with ``origin="late"``: told and
unconfirmed like any story fact (P2), never over an item already answered, skipped or told, and
replayed from the log alone (P15)."""

from __future__ import annotations

from typing import Any

import pytest
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine


@pytest.fixture
def engine(registry: PackRegistry) -> SessionEngine:
    return SessionEngine(registry)


def _fact(fid: str, item: str, value: Any) -> dict[str, Any]:
    return {"fact_id": fid, "item_id": item, "value": value, "spans": [{"start": 0, "end": 4}]}


def _value(engine: SessionEngine, item_id: str) -> Any:
    item = engine.registry.pack("test_kardiyo").items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind in ("single_choice", "multi_choice"):
        code = item.options[0].code
        return code if item.kind == "single_choice" else [code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "evet"


def _rules_only() -> Log:
    """Turn t1 told while the GPU warmed: the rules filled the complaint at once, no model run."""
    log = Log()
    log.add("session_started", department_booked="test_kardiyo", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="test_kardiyo")
    log.add("ai_wait_started", reason="warming", eta_s=500)
    log.add("narrative_submitted", text_ref="t1", source="voice", max_turns=3, time_cap_s=180)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="voice",
        skipped="ai_warming",
        facts=[_fact("c1", "chief_complaint", "ref:words")],
    )
    return log


def test_rules_facts_of_a_turn_told_during_the_wait_count_at_once(engine: SessionEngine) -> None:
    log = _rules_only()
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    # The wait still holds the narrative open, but the rules fact is already told (and pending).
    assert state.screen == "narrative" and state.narrative["turns"] == 1
    assert [f["item_id"] for f in state.pending_confirmations] == ["chief_complaint"]
    log.add("ai_wait_ended", reason="max_wait")
    assert engine.replay(log.events).screen == "question"


def test_late_facts_are_pending_story_facts_citing_their_turn(engine: SessionEngine) -> None:
    log = _rules_only()
    log.add("ai_wait_ended", reason="ready")
    log.add(
        "facts_extracted",
        origin="late",
        text_ref="t1",
        source="voice",
        facts=[_fact("m1", "palpitations", "yes")],
    )
    state = engine.replay(log.events)
    assert state.rejected_events == []
    # The narrative turn count is unchanged: no new turn, the same turn read again.
    assert state.screen == "narrative" and state.narrative["turns"] == 1
    late = next(f for f in state.pending_confirmations if f["item_id"] == "palpitations")
    assert late["origin"] == "narrative" and late["confidence"] == "needs_check"
    assert state.answers == {} and state.triage["level"] == "GREEN"  # P2
    log.add("narrative_finished", reason="patient_done")
    log.add("fact_decided", fact_id="m1", decision="confirm")
    answer = engine.replay(log.events).answers["palpitations"]
    assert answer["source"] == "narrative"
    assert answer["evidence"] == [{"kind": "audio_segment", "ref": "t1#0-4"}]


def test_late_facts_in_the_questions_are_deferred_not_asked(engine: SessionEngine) -> None:
    log = _rules_only()
    log.add("ai_wait_ended", reason="max_wait")
    log.add("narrative_finished", reason="patient_done")
    log.answer("severe_bleeding", "no")
    log.add("facts_extracted", origin="late", text_ref="t1", facts=[_fact("m1", "allergies", "Penisilin")])
    state = engine.replay(log.events)
    assert state.rejected_events == [] and state.screen == "question"
    assert "allergies" in state.deferred and "allergies" not in state.eligible
    assert "allergies" not in state.answers


def test_late_facts_never_overwrite_what_the_patient_answered_or_told(engine: SessionEngine) -> None:
    log = _rules_only()
    log.add("narrative_submitted", text_ref="t2", source="typed")
    log.add("facts_extracted", text_ref="t2", facts=[_fact("p1", "palpitations", "yes")])
    log.add("ai_wait_ended", reason="max_wait")
    log.add("narrative_finished", reason="patient_done")
    log.answer("severe_bleeding", "no")
    log.add("fact_decided", fact_id="p1", decision="confirm")
    log.add("question_presented", item_id="severity", chosen_by="static")
    log.add(
        "facts_extracted",
        origin="late",
        text_ref="t1",
        facts=[
            _fact("x1", "chief_complaint", "başka bir şikayet"),  # pending story fact (rules)
            _fact("x2", "palpitations", "no"),  # confirmed by the patient
            _fact("x3", "severe_bleeding", "yes"),  # answered
            _fact("x4", "severity", 7),  # the question on screen
            _fact("x5", "no_such_item", "yes"),
        ],
    )
    state = engine.replay(log.events)
    reasons = [r["reason"] for r in state.rejected_events]
    assert reasons == ["item_told", "item_covered", "item_covered", "item_presented", "fact_dropped"]
    assert state.answers["palpitations"]["value"] == "yes"
    assert state.answers["severe_bleeding"]["value"] == "no"
    complaint = next(f for f in state.pending_confirmations if f["item_id"] == "chief_complaint")
    assert complaint["fact_id"] == "c1" and complaint["value"] == "ref:words"


def test_a_rejected_story_fact_is_not_offered_again(engine: SessionEngine) -> None:
    log = _rules_only()
    log.add("ai_wait_ended", reason="max_wait")
    log.add("narrative_finished", reason="patient_done")
    log.add("fact_decided", fact_id="c1", decision="reject")
    log.add("facts_extracted", origin="late", text_ref="t1", facts=[_fact("x1", "chief_complaint", "y")])
    state = engine.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "item_told"
    assert state.pending_confirmations == []


def test_a_late_red_flag_is_asked_directly_and_first(engine: SessionEngine) -> None:
    """P6/P9: a red flag the model reads in the story stays urgent: asked, with the told fact shown."""
    log = _rules_only()
    log.add("ai_wait_ended", reason="max_wait")
    log.add("narrative_finished", reason="patient_done")
    log.add("facts_extracted", origin="late", text_ref="t1", facts=[_fact("r1", "severe_bleeding", "yes")])
    state = engine.replay(log.events)
    assert state.rejected_events == [] and state.screen == "question"
    assert state.question is not None and state.question["item_id"] == "severe_bleeding"
    assert "severe_bleeding" not in state.deferred
    assert "severe_bleeding" not in state.answers


def test_no_late_facts_after_the_end_check_or_before_a_story(engine: SessionEngine) -> None:
    early = Log()
    early.add("session_started", department_booked="test_kardiyo", language="tr")
    early.add("consent_given", scopes=["care"], terms_version="v1")
    early.add("department_set", code="test_kardiyo")
    early.add("facts_extracted", origin="late", text_ref="t1", facts=[_fact("a", "palpitations", "yes")])
    assert engine.replay(early.events).rejected_events[-1]["reason"] == "no_narrative"

    log = _rules_only()
    log.add("ai_wait_ended", reason="max_wait")
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    for _ in range(60):
        if state.screen != "question":
            break
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, _value(engine, item))
        state = engine.replay(log.events)
    assert state.screen == "confirm"
    log.add("fact_decided", fact_id="c1", decision="confirm")
    assert engine.replay(log.events).final_check
    log.add("facts_extracted", origin="late", text_ref="t1", facts=[_fact("a", "palpitations", "yes")])
    state = engine.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "final_check_started"
    assert state.pending_confirmations == []


def test_late_facts_replay_identically(engine: SessionEngine) -> None:
    """P15: the re-read is in the log; replaying it gives the same state every time."""
    log = _rules_only()
    log.add("ai_wait_ended", reason="ready")
    log.add(
        "facts_extracted",
        origin="late",
        text_ref="t1",
        run_id="run-1",
        facts=[_fact("m1", "palpitations", "yes"), _fact("m2", "allergies", "Penisilin")],
    )
    log.add("narrative_finished", reason="patient_done")
    first, second = engine.replay(log.events), engine.replay(list(reversed(log.events)))
    assert first == second
    assert {f["fact_id"] for f in first.pending_confirmations} == {"c1", "m1", "m2"}


def test_a_refused_late_fact_leaves_the_others_and_never_answers_a_red_flag(engine: SessionEngine) -> None:
    """Site walkthrough 2026-12-22: each refused fact of a late read names its place in the event (``fact``),
    so the API keeps the others. A red flag the late read told ("no") stays a pending fact asked directly
    (P6/P9), never an answer: no red-flag check closes without the patient's own answer."""
    log = _rules_only()
    log.add("ai_wait_ended", reason="max_wait")
    log.add("narrative_finished", reason="patient_done")
    log.answer("chest_pain_present", "yes")
    log.add(
        "facts_extracted",
        origin="late",
        text_ref="t1",
        facts=[
            _fact("x1", "cp_duration_days", 99999),  # out of the item's range
            _fact("x2", "palpitations", "yes"),
            _fact("x3", "cp_rest_20", "no"),
            _fact("x4", "chest_pain_present", "yes"),  # answered meanwhile
        ],
    )
    seq = log.events[-1]["seq"]
    state = engine.replay(log.events)
    assert state.rejected_events == [
        {"seq": seq, "reason": "fact_dropped", "fact": 0},
        {"seq": seq, "reason": "item_covered", "fact": 3},
    ]
    told = {f["item_id"]: f["value"] for f in state.pending_confirmations}
    assert told == {"chief_complaint": "ref:words", "palpitations": "yes", "cp_rest_20": "no"}
    assert "palpitations" in state.deferred and "palpitations" not in state.answers
    assert "cp_rest_20" not in state.deferred and "cp_rest_20" not in state.answers
    assert engine.static_next(state) == "cp_rest_20"
    # Without the refused facts the same event is taken whole, as the API stores it.
    log.events[-1]["facts"] = [f for n, f in enumerate(log.events[-1]["facts"]) if n not in (0, 3)]
    again = engine.replay(log.events)
    assert again.rejected_events == [] and again.pending_confirmations == state.pending_confirmations
