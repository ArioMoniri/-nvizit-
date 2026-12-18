"""Simulation round 22 (rules only: the GPU warming all round), the flow. Each case replays the quoted
turns of the round-22 transcripts against the real packs.

* C2: a told medicine list naming a blood thinner, in a department whose RED rules or staff lines read
  ``on_blood_thinner``, is asked in the RED core right after age and is never passed over as told.
* C3: once the head strike is confirmed, the told medicine gate and list (the source of the derived
  ``on_blood_thinner``) complete the half-armed ``r_anticoag_head_strike``: asked before the further
  head-injury flags.
"""

from __future__ import annotations

from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine
from onvizit_protocols.frontier import red_completing_items
from onvizit_protocols.red_core import (
    RED_CORE_MAX_QUESTIONS,
    RED_CORE_TOLD_LISTS,
    reads_blood_thinner,
    red_core_plan,
    red_core_skip_told,
)

ENGINE = SessionEngine(REG)


def _story(facts: list[dict[str, object]]) -> Log:
    log = Log()
    log.add("session_started", department_booked="ortopedi", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="ortopedi")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=180)
    log.add("facts_extracted", facts=facts, yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    return log


# --------------------------------------------------------------------------- C2


def test_c2_a_department_reading_the_thinner_marker_is_known() -> None:
    assert reads_blood_thinner(REG.pack("ortopedi"))  # r_anticoag_head_strike, d_anticoag_head_strike
    assert not reads_blood_thinner(REG.pack("dermatoloji"))


def test_c2_the_medicine_slots_follow_age_when_a_blood_thinner_is_told() -> None:
    pack = REG.pack("ortopedi")
    plan = red_core_plan(pack, blood_thinner_told=True)
    assert plan[:3] == [["age_years"], ["current_medicines"], ["medicine_list"]], plan
    assert sorted(map(tuple, plan)) == sorted(map(tuple, red_core_plan(pack)))  # same slots, reordered
    assert red_core_plan(REG.pack("dermatoloji"), True) == red_core_plan(REG.pack("dermatoloji"))
    assert "medicine_list" not in red_core_skip_told(True)
    assert red_core_skip_told() == list(RED_CORE_TOLD_LISTS)


def _p1_red(skip_told: list[str], slots: list[list[str]]) -> Log:
    """P1: "kan sulandirici kullaniyo coumadin" told, the head strike and the vomiting answered "yes"."""
    log = _story(
        [
            {"fact_id": "f1", "item_id": "current_medicines", "value": "yes", "spans": []},
            {"fact_id": "f2", "item_id": "medicine_list", "value": "coumadin", "spans": []},
        ]
    )
    log.answer("recent_injury", "yes").answer("fall_head_strike", "yes").answer("head_injury_vomiting", "yes")
    log.add("red_core_started", slots=slots, max_questions=RED_CORE_MAX_QUESTIONS, skip_told=skip_told)
    return log


def test_c2_the_core_asks_the_told_thinner_list_after_age() -> None:
    pack = REG.pack("ortopedi")
    log = _p1_red(red_core_skip_told(True), red_core_plan(pack, True))
    asked = []
    for value in (78, "yes", "Coumadin"):
        state = ENGINE.replay(log.events)
        assert state.screen == "red_core"
        item = state.red_core["item_id"]
        asked.append(item)
        log.answer(item, value)
    # Live: age, allergies, the medicine gate, chronic illness; the told list was passed over.
    assert asked == ["age_years", "current_medicines", "medicine_list"]


def test_c2_an_old_log_replays_as_it_was() -> None:
    pack = REG.pack("ortopedi")
    log = _p1_red(list(RED_CORE_TOLD_LISTS), red_core_plan(pack))
    log.answer("age_years", 78).answer("sex", "kadin").answer("allergies", "no")
    log.answer("current_medicines", "yes")
    assert ENGINE.replay(log.events).red_core["item_id"] != "medicine_list"


# --------------------------------------------------------------------------- C3


def test_c3_the_thinner_source_completes_a_half_armed_rule() -> None:
    pack = REG.pack("ortopedi")
    answers = {"recent_injury": "yes", "fall_head_strike": "yes", "current_medicines": "yes"}
    assert "medicine_list" in red_completing_items(pack, answers, ["medicine_list", "head_injury_loc"])
    assert "medicine_list" not in red_completing_items(pack, {"recent_injury": "yes"}, ["medicine_list"])


def test_c3_the_told_thinner_is_asked_before_the_further_head_flags() -> None:
    """P2: "kafami da hafif vurdum … kan sulandirici kullaniyorum xarelto"; "evet hafif vurdum" confirms
    the strike. Live: LOC, drowsy, vomiting, then the medicine gate and list (RED five questions late)."""
    log = _story(
        [
            {"fact_id": "f1", "item_id": "fall_head_strike", "value": "yes", "spans": []},
            {"fact_id": "f2", "item_id": "current_medicines", "value": "yes", "spans": []},
            {"fact_id": "f3", "item_id": "medicine_list", "value": "xarelto", "spans": []},
        ]
    )
    log.add("told_check_requested", item_id="current_medicines", reason="blood_thinner")
    log.add("told_check_requested", item_id="medicine_list", reason="blood_thinner")
    log.answer("recent_injury", "yes").answer("fall_head_strike", "yes")
    state = ENGINE.replay(log.events)
    assert state.question["item_id"] == "current_medicines", state.question["item_id"]
    log.answer("current_medicines", "yes")
    assert ENGINE.replay(log.events).question["item_id"] == "medicine_list"
