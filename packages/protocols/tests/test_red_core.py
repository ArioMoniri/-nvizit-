"""RED core (owner instruction, 2026-12-12): on a RED, staff are alerted at once and the patient then
answers a short set of core questions (allergies, medicines, chronic conditions, age, sex, pregnancy)
before the full RED screen. Driven only by events: ``red_core_started`` (written by the API with the
plan) and ``red_core_ended`` (patient stop, staff arrived, the API's 2-minute cutoff)."""

from __future__ import annotations

import json
import random

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.red_core import (
    RED_CORE_END_REASONS,
    RED_CORE_MAX_QUESTIONS,
    RED_CORE_SLOTS,
    red_core_plan,
)

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)


def _red(department: str = "dahiliye") -> Log:
    """A session that just turned RED (the universal bleeding red flag answered "yes")."""
    return Log().start(department).answer("severe_bleeding", "yes")


def _start(log: Log, department: str = "dahiliye") -> Log:
    plan = red_core_plan(REG.pack(department))
    return log.add("red_core_started", slots=plan, max_questions=RED_CORE_MAX_QUESTIONS)


def test_core_plan_uses_only_signed_non_red_flag_items_of_the_pack() -> None:
    for d in REG.departments():
        pack = REG.pack(d.code)
        for slot in red_core_plan(pack):
            assert slot, d.code
            for item_id in slot:
                item = pack.items[item_id]
                assert not item.red_flag and item.derived_from is None
                assert any(item_id in s for s in RED_CORE_SLOTS)
    # One chronic question only: the common yes/no where the pack has it, else dahiliye's list.
    assert ["chronic_illness", "chronic_conditions"] in red_core_plan(REG.pack("dahiliye"))
    assert all("chronic_illness" not in s for s in red_core_plan(REG.pack("pediatri")))


def test_red_is_decided_on_the_same_event_and_core_needs_the_api_event() -> None:
    log = _red()
    s = ENGINE.replay(log.events)
    # Old logs and the instant of the decision: the RED screen, script and triage latched at once.
    assert s.screen == "red" and s.red is not None and s.triage["level"] == "RED"
    assert s.red_core is None
    _start(log)
    s = ENGINE.replay(log.events)
    assert s.screen == "red_core"
    assert s.red is not None and s.triage["level"] == "RED"  # unchanged by the core
    assert s.red_core is not None
    assert s.red_core["started_at"] == log.events[-1]["at"]
    assert s.red_core["red_at"] == log.events[-2]["at"]  # the answer that decided RED
    assert s.red_core["red_seq"] == log.events[-2]["seq"]
    assert s.question is not None and s.question["item_id"] == "allergies"
    assert s.eligible == [] and s.candidates == [] and s.can_finish_early is False


def test_core_asks_in_order_skips_answered_and_opens_lists_only_on_yes() -> None:
    log = Log().start("dahiliye").answer("age_years", 40).answer("severe_bleeding", "yes")
    _start(log)
    asked = []
    answers = {
        "allergies": "yes",
        "allergy_list": "penisilin",
        "current_medicines": "no",
        "chronic_illness": "no",
    }
    for _ in range(10):
        s = ENGINE.replay(log.events)
        if s.screen != "red_core":
            break
        item = s.question["item_id"]
        asked.append(item)
        log.add("question_presented", item_id=item, chosen_by="red_core")
        log.add("answer_recorded", item_id=item, value=answers.get(item, "erkek" if item == "sex" else "no"))
    # age already answered: not asked; no medicine list after "no"; sex male: no pregnancy question.
    assert asked == ["allergies", "allergy_list", "current_medicines", "chronic_illness", "sex"]
    s = ENGINE.replay(log.events)
    assert s.screen == "red" and s.red_core["closed_reason"] is None
    assert s.red_core["asked"] == asked
    assert s.triage["level"] == "RED"


def test_pregnancy_is_asked_for_eligible_women_and_the_cap_holds() -> None:
    log = _start(_red())
    asked = []
    values = {
        "allergies": "yes",
        "allergy_list": "penisilin",
        "current_medicines": "yes",
        "medicine_list": "coumadin",
        "chronic_illness": "yes",
        "chronic_illness_list": "tansiyon",
        "age_years": 30,
        "sex": "kadin",
    }
    while (s := ENGINE.replay(log.events)).screen == "red_core":
        item = s.question["item_id"]
        asked.append(item)
        log.add("answer_recorded", item_id=item, value=values.get(item, "no"))
    assert len(asked) == RED_CORE_MAX_QUESTIONS == 6
    assert ENGINE.replay(log.events).screen == "red"
    # Fewer yes answers leave room for age, sex and pregnancy.
    log = _start(_red())
    asked = []
    values = {
        "allergies": "no",
        "current_medicines": "no",
        "chronic_illness": "no",
        "age_years": 30,
        "sex": "kadin",
    }
    while (s := ENGINE.replay(log.events)).screen == "red_core":
        item = s.question["item_id"]
        asked.append(item)
        log.add("answer_recorded", item_id=item, value=values.get(item, "unknown"))
    assert asked == ["allergies", "current_medicines", "chronic_illness", "age_years", "sex", "pregnancy"]


@pytest.mark.parametrize("reason", RED_CORE_END_REASONS)
def test_stop_staff_or_time_limit_ends_the_core(reason: str) -> None:
    log = _start(_red())
    log.add("answer_recorded", item_id="allergies", value="no")
    assert ENGINE.replay(log.events).screen == "red_core"
    log.add("red_core_ended", reason=reason)
    s = ENGINE.replay(log.events)
    assert s.screen == "red" and s.question is None
    assert s.red_core["closed_reason"] == reason
    assert s.red_core["asked"] == ["allergies"]
    assert s.answers["allergies"]["value"] == "no"
    # Further answers or a second end change nothing about the screen or triage.
    log.add("red_core_ended", reason="time_limit")
    s = ENGINE.replay(log.events)
    assert s.screen == "red" and s.red_core["closed_reason"] == reason


def test_core_answers_never_undo_red_and_core_never_asks_red_flags() -> None:
    log = _start(_red())
    for _ in range(10):
        s = ENGINE.replay(log.events)
        if s.screen != "red_core":
            break
        item = s.question["item_id"]
        assert not REG.pack("dahiliye").items[item].red_flag
        log.add("answer_recorded", item_id=item, value={"age_years": 50, "sex": "erkek"}.get(item, "no"))
    s = ENGINE.replay(log.events)
    assert s.triage["level"] == "RED" and s.red["script_id"] == "s_red_bleeding"
    # A correction of the red flag itself leaves RED latched too.
    log.add("summary_edited", item_id="severe_bleeding", value="no")
    s = ENGINE.replay(log.events)
    assert s.triage["level"] == "RED" and s.screen == "red"


def test_told_core_facts_are_confirmed_not_asked_cold() -> None:
    log = Log().add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add(
        "facts_extracted",
        facts=[{"fact_id": "f1", "item_id": "allergies", "value": "yes", "spans": [{"start": 0, "end": 5}]}],
        yellow_review=[],
    )
    log.answer("severe_bleeding", "yes")
    _start(log)
    s = ENGINE.replay(log.events)
    assert s.screen == "red_core" and s.question["item_id"] == "allergies"
    assert s.question["told"] is not None and s.question["told"]["value"] == "yes"
    log.add("answer_recorded", item_id="allergies", value="yes")
    s = ENGINE.replay(log.events)
    assert s.answers["allergies"]["value"] == "yes"
    assert s.question["item_id"] == "allergy_list"


def test_core_events_are_guarded() -> None:
    # No core before RED; the plan is filtered to pack items that are not red flags.
    log = Log().start("dahiliye")
    log.add("red_core_started", slots=[["allergies"]], max_questions=6)
    assert ENGINE.replay(log.events).rejected_events[-1]["reason"] == "not_red"
    log = _red()
    log.add("red_core_ended", reason="patient_stop")
    assert ENGINE.replay(log.events).rejected_events[-1]["reason"] == "red_core_not_started"
    log = _red()
    plan = [["severe_bleeding"], ["nope"], ["onset_unit"], ["sex"]]
    log.add("red_core_started", slots=plan, max_questions=6)
    s = ENGINE.replay(log.events)
    assert s.red_core["slots"] == [["sex"]]
    assert s.question["item_id"] == "sex"
    log.add("red_core_started", slots=[["allergies"]], max_questions=6)
    assert ENGINE.replay(log.events).rejected_events[-1]["reason"] == "red_core_started"
    # An empty plan (everything known) goes straight to the RED screen.
    log = _red()
    log.add("red_core_started", slots=[], max_questions=6)
    assert ENGINE.replay(log.events).screen == "red"


def test_replay_is_deterministic_and_order_free() -> None:
    log = _start(_red())
    log.add("answer_recorded", item_id="allergies", value="yes")
    log.add("red_core_ended", reason="time_limit")
    events = json.loads(json.dumps(log.events))
    s = ENGINE.replay(events)
    shuffled = list(events)
    random.Random(7).shuffle(shuffled)
    assert ENGINE.replay(shuffled) == s
    assert ENGINE.staff_summary(s) == ENGINE.staff_summary(ENGINE.replay(events))


def test_unasked_core_items_stay_not_asked_never_negative() -> None:
    log = _start(_red())
    log.add("answer_recorded", item_id="allergies", value="no")
    log.add("red_core_ended", reason="patient_stop")
    s = ENGINE.replay(log.events)
    rows = {i["item_id"]: i for sec in ENGINE.staff_summary(s)["sections"] for i in sec["items"]}
    assert rows["allergies"]["status"] == "answered"
    assert rows["current_medicines"]["status"] == "not_asked"
