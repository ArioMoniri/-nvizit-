"""Answers that state other items (live simulation round 2, 2026-12-11: R2-M2, R2-M7).

A multi-choice history answer names conditions that also have their own yes/no item
("Daha önce size bunlardan hangileri söylendi?" → Yüksek tansiyon). The engine turns it into
pending facts for those items (checked at the end, never direct answers: P2), so they are not asked
again; "Hiçbiri" gives pending "no" facts. A pending fact the answer contradicts (diabetes
"Bilmiyorum" from an unrelated reply) is superseded. Deterministic, from the log only (P15).
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _story(dept: str, facts: list[dict[str, Any]] | None = None) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts or [])
    return log


def _value(engine: SessionEngine, dept: str, item_id: str) -> Any:
    item = engine.registry.pack(dept).items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind in ("single_choice", "multi_choice"):
        code = item.options[0].code
        return code if item.kind == "single_choice" else [code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "evet"


def _answer_all(engine: SessionEngine, dept: str, log: Log, **values: Any) -> EngineState:
    state = engine.replay(log.events)
    for _ in range(80):
        if state.screen != "question":
            return state
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, values.get(item, _value(engine, dept, item)))
        state = engine.replay(log.events)
    raise AssertionError("the questions never ended")


def _asked(log: Log) -> list[str]:
    return [e["item_id"] for e in log.events if e["type"] == "question_presented"]


def _pending(state: EngineState) -> dict[str, dict[str, Any]]:
    return {f["item_id"]: f for f in state.pending_confirmations}


def test_heart_history_hypertension_is_a_pending_yes_not_asked_again(engine: SessionEngine) -> None:
    log = _story("kardiyoloji")
    # The ranker may ask the history first (the static order asks the single items first).
    log.answer("heart_history", ["hypertension", "diabetes"])
    state = _answer_all(engine, "kardiyoloji", log)
    asked = _asked(log)
    assert "hypertension" not in asked and "diabetes" not in asked
    assert state.screen == "confirm"
    pending = _pending(state)
    assert pending["hypertension"]["value"] == "yes" and pending["diabetes"]["value"] == "yes"
    assert pending["hypertension"]["origin"] == "implied"
    # P2: pending only, never a direct answer.
    assert "hypertension" not in state.answers and "diabetes" not in state.answers
    for f in state.pending_confirmations:
        log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
    state = engine.replay(log.events)
    seq = next(
        e["seq"] for e in log.events if e["type"] == "answer_recorded" and e["item_id"] == "heart_history"
    )
    assert state.answers["hypertension"]["value"] == "yes"
    assert state.answers["hypertension"]["evidence"] == [{"kind": "answer", "ref": f"event:{seq}"}]
    assert engine.replay(log.events) == state  # P15


def test_none_gives_pending_no_and_supersedes_a_contradicting_pending_fact(engine: SessionEngine) -> None:
    """R2-M2: diabetes "Bilmiyorum" (from the allergy reply) against chronic_conditions "Hiçbiri"."""
    log = _story("dahiliye")
    state = engine.replay(log.events)
    # A reply fact for diabetes is pending (origin "reply").
    log.add(
        "facts_extracted",
        origin="reply",
        text_ref="r1",
        facts=[
            {"fact_id": "d1", "item_id": "diabetes", "value": "unknown", "spans": [{"start": 0, "end": 10}]}
        ],
    )
    state = engine.replay(log.events)
    assert _pending(state)["diabetes"]["value"] == "unknown"
    log.answer("chronic_conditions", ["none"])
    state = _answer_all(engine, "dahiliye", log)
    pending = _pending(state)
    assert pending["diabetes"]["value"] == "no" and pending["diabetes"]["origin"] == "implied"
    assert pending["hypertension"]["value"] == "no"
    assert "d1" not in {f["fact_id"] for f in state.pending_confirmations}
    assert "diabetes" not in _asked(log) and "hypertension" not in _asked(log)


def test_a_yes_told_in_the_story_and_none_answered_is_flagged_as_a_conflict(engine: SessionEngine) -> None:
    log = _story(
        "dahiliye",
        [{"fact_id": "s1", "item_id": "diabetes", "value": "yes", "spans": [{"start": 0, "end": 6}]}],
    )
    log.answer("chronic_conditions", ["none"])
    state = _answer_all(engine, "dahiliye", log)
    diabetes = _pending(state)["diabetes"]
    assert diabetes["value"] == "no" and diabetes["conflict"] is True
    assert "s1" not in {f["fact_id"] for f in state.pending_confirmations}


def test_an_item_already_answered_is_left_alone(engine: SessionEngine) -> None:
    log = _story("dahiliye")
    state = engine.replay(log.events)
    log.answer("hypertension", "no")
    log.answer("chronic_conditions", ["hypertension"])
    state = _answer_all(engine, "dahiliye", log)
    assert state.answers["hypertension"]["value"] == "no"
    assert "hypertension" not in _pending(state)


def test_no_implied_fact_once_the_end_check_began(engine: SessionEngine) -> None:
    """A rejected implied fact puts its source item back once; no new check afterwards."""
    log = _story("kardiyoloji")
    log.answer("heart_history", ["hypertension"])
    state = _answer_all(engine, "kardiyoloji", log)
    for f in state.pending_confirmations:
        log.add("fact_decided", fact_id=f["fact_id"], decision="reject")
    state = _answer_all(engine, "kardiyoloji", log, hypertension="yes")
    assert state.screen == "summary"
    assert state.answers["hypertension"]["value"] == "yes"


def test_an_unknown_answer_implies_nothing(engine: SessionEngine) -> None:
    log = _story("dahiliye")
    log.answer("chronic_conditions", "unknown")
    state = _answer_all(engine, "dahiliye", log)
    assert "diabetes" in _asked(log) and "hypertension" in _asked(log)
    assert not any(f["origin"] == "implied" for f in state.pending_confirmations)


def test_an_edit_note_is_kept_as_evidence(engine: SessionEngine) -> None:
    """R2-M1: the edit's words the reader did not map stay with the answer (a vaulted note)."""
    log = _story(
        "genel",
        [{"fact_id": "p1", "item_id": "pain_sites", "value": ["bel"], "spans": [{"start": 0, "end": 4}]}],
    )
    state = _answer_all(engine, "genel", log)
    assert state.screen == "confirm"
    log.add("fact_decided", fact_id="p1", decision="edit", value=["bel", "sag_bacak"], note="vault:note-1")
    state = engine.replay(log.events)
    evidence = state.answers["pain_sites"]["evidence"]
    seq = log.events[-1]["seq"]
    assert evidence == [
        {"kind": "narrative_span", "ref": "t1#0-4"},
        {"kind": "answer", "ref": f"event:{seq}"},
        {"kind": "note", "ref": "vault:note-1"},
    ]
