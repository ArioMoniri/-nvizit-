"""The booth waits for the AI (GPU cold start) at the opening narrative: the wait never eats the
signed narrative time cap or the pack's time budget, and queued turns are extracted after it."""

from __future__ import annotations

import pytest
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine


@pytest.fixture
def engine(registry: PackRegistry) -> SessionEngine:
    return SessionEngine(registry)


def _waiting(time_cap_s: int = 60) -> Log:
    log = Log()
    log.add("session_started", department_booked="test_kardiyo", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="test_kardiyo")
    log.add("ai_wait_started", reason="warming", eta_s=500)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=time_cap_s)
    return log


def test_a_queued_turn_holds_the_narrative_open_during_the_wait(engine: SessionEngine) -> None:
    log = _waiting()
    log.add("narrative_finished", reason="patient_done", advance_s=20)
    state = engine.replay(log.events)
    assert state.screen == "narrative" and state.narrative["open"] is True
    assert state.narrative["turns"] == 0


def test_the_wait_does_not_count_against_the_narrative_time_cap(engine: SessionEngine) -> None:
    log = _waiting(time_cap_s=60)
    log.add("narrative_submitted", text_ref="t2", source="typed", advance_s=10)
    log.add("ai_wait_ended", reason="ready", waited_s=500, advance_s=480)
    log.add("facts_extracted", facts=[], text_ref="t1", advance_s=1)
    log.add("facts_extracted", facts=[], text_ref="t2", advance_s=1)
    state = engine.replay(log.events)
    # 500 s passed on the wall clock, but only ~17 s of it outside the wait: still open.
    assert state.narrative["open"] is True and state.narrative["closed_reason"] is None
    assert state.narrative["time_left_s"] is not None and state.narrative["time_left_s"] > 30
    log.add("narrative_finished", reason="patient_done")
    done = engine.replay(log.events)
    assert done.screen != "narrative" and done.narrative["closed_reason"] == "patient_done"


def test_the_wait_does_not_count_against_the_pack_time_budget(engine: SessionEngine) -> None:
    log = _waiting()
    log.add("ai_wait_ended", reason="ready", waited_s=900, advance_s=900)
    log.add("facts_extracted", facts=[], text_ref="t1")
    log.add("narrative_finished", reason="patient_done")
    waited = engine.replay(log.events)
    plain = Log()
    plain.add("session_started", department_booked="test_kardiyo", language="tr")
    plain.add("consent_given", scopes=["care"], terms_version="v1")
    plain.add("department_set", code="test_kardiyo")
    plain.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=60)
    plain.add("facts_extracted", facts=[], text_ref="t1")
    plain.add("narrative_finished", reason="patient_done")
    straight = engine.replay(plain.events)
    assert waited.time_left_s is not None and straight.time_left_s is not None
    assert abs(waited.time_left_s - straight.time_left_s) <= 15
    assert waited.eligible == straight.eligible


def test_an_open_wait_is_paused_up_to_the_last_event(engine: SessionEngine) -> None:
    log = _waiting(time_cap_s=60)
    log.add("narrative_submitted", text_ref="t2", source="typed", advance_s=400)
    state = engine.replay(log.events)
    assert state.narrative["time_left_s"] is not None and state.narrative["time_left_s"] > 50
    # A second start while waiting and an end without a start change nothing.
    log.add("ai_wait_started", reason="warming")
    log.add("ai_wait_ended", reason="ready", advance_s=1)
    log.add("ai_wait_ended", reason="ready", advance_s=1)
    assert engine.replay(log.events).rejected_events == []


def test_done_without_a_story_is_held_until_the_wait_ends(engine: SessionEngine) -> None:
    log = Log()
    log.add("session_started", department_booked="test_kardiyo", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="test_kardiyo")
    log.add("ai_wait_started", reason="warming")
    log.add("narrative_finished", reason="patient_done")
    assert engine.replay(log.events).screen == "narrative"
    log.add("ai_wait_ended", reason="staff_override")
    after = engine.replay(log.events)
    assert after.screen != "narrative" and after.narrative["closed_reason"] == "patient_done"


def test_a_red_flag_close_keeps_its_reason_when_the_queue_drains(engine: SessionEngine) -> None:
    log = _waiting()
    log.add("ai_wait_ended", reason="red_flag")
    log.add("narrative_finished", reason="red_flag")
    assert engine.replay(log.events).screen == "narrative"  # the turn is not extracted yet
    log.add("facts_extracted", facts=[], text_ref="t1")
    state = engine.replay(log.events)
    assert state.screen != "narrative" and state.narrative["closed_reason"] == "red_flag"
