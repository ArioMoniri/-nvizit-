"""Simulation round 23 (rules only: the GPU warming all round), the flow, against the real packs.

* Challenger note (time caps): P4, P5 and P7 lost their optional questions, and P7's story closed on the
  time cap, while their story turns sat queued for a GPU that was 23 minutes away (no AI wait was open:
  the estimate was beyond the maximum). A turn queued for the warming model (``FactsExtracted.queued``)
  now pauses the story's time cap and the pack's time budget until the story closes or the model's late
  read arrives. Older logs carry no such mark and replay as they were (P15).
* M6: the RED core asks the red flags its event names (``red_core_started.flag_slots``): in ortopedi the
  signed head-injury flags after a confirmed head strike. Older logs name none and replay as they were.
* M8: a told source of a derived RED input (the told medicine list) whose gate is confirmed is asked now,
  never left to the end check, with or without the API's early check.
* C1 (code part): an alert row that names no red-flag RED-rule input is reported as a warning. Since pack
  revision 20 (the kadın doğum table signed again) a row that names no red flag and no RED-rule input at
  all is rejected (``validate_table``), but for the four signed gate rows listed in
  ``decision_model.STORY_CLOSE_ONLY_ROWS``.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
import yaml
from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine
from onvizit_protocols.decision_model import load_tables, parse_table, table_warnings, validate_table
from onvizit_protocols.red_core import (
    RED_CORE_DEPARTMENT_SLOTS,
    RED_CORE_FOLLOW_UP_SLOTS,
    RED_CORE_MAX_QUESTIONS,
    red_core_flag_slots,
    red_core_plan,
    thinner_rule_open,
)

ENGINE = SessionEngine(REG)
DECISION = Path(__file__).resolve().parents[3] / "content" / "decision"

# --------------------------------------------------------------------------- time caps


def _story(queued: bool, *, wait_s: float = 660, dept: str = "kardiyoloji") -> Log:
    """P7: a first turn read by the rules while the GPU warms, a second one eleven minutes later."""
    mark = {"queued": True} if queued else {}
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("ai_wait_ended", reason="eta_over_max", waited_s=0, eta_s=1418)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=180)
    log.add("facts_extracted", facts=[], text_ref="t1", skipped="ai_warming", **mark)
    log.add("narrative_submitted", text_ref="t2", source="typed", advance_s=wait_s)
    log.add("facts_extracted", facts=[], text_ref="t2", skipped="ai_warming", advance_s=1, **mark)
    return log


def test_a_queued_turn_pauses_the_story_time_cap() -> None:
    state = ENGINE.replay(_story(queued=True).events)
    # Live (P7): closed with ``time_cap`` after 2 of 4 turns.
    assert state.screen == "narrative" and state.narrative["closed_reason"] is None
    assert state.narrative["time_left_s"] is not None and state.narrative["time_left_s"] > 150


def test_an_older_log_without_the_mark_replays_as_it_was() -> None:
    state = ENGINE.replay(_story(queued=False).events)
    assert state.screen != "narrative" and state.narrative["closed_reason"] == "time_cap"


def test_a_queued_turn_pauses_the_pack_time_budget() -> None:
    """P4, P5: after ten minutes at the story, the optional (T2) questions were all cut."""
    waited = _story(queued=True)
    waited.add("narrative_finished", reason="patient_done")
    straight = _story(queued=True, wait_s=5)
    straight.add("narrative_finished", reason="patient_done")
    a, b = ENGINE.replay(waited.events), ENGINE.replay(straight.events)
    assert a.time_left_s is not None and b.time_left_s is not None
    assert abs(a.time_left_s - b.time_left_s) <= 2, (a.time_left_s, b.time_left_s)
    assert a.eligible == b.eligible
    pack = REG.pack("kardiyoloji")
    assert any(pack.items[i].tier == "T2" and not pack.items[i].red_flag for i in a.eligible)
    old = _story(queued=False)  # the same wait in an older log: the budget was used up
    assert ENGINE.replay(old.events).time_left_s == 0


def test_the_pause_ends_when_the_story_closes() -> None:
    log = _story(queued=True)
    log.add("narrative_finished", reason="patient_done")
    before = ENGINE.replay(log.events).time_left_s
    log.add("question_presented", item_id="age_years", chosen_by="static", advance_s=100)
    after = ENGINE.replay(log.events).time_left_s
    assert before is not None and after is not None and before - after == 100  # the questions count


def test_the_pause_ends_with_the_late_read() -> None:
    log = _story(queued=True, wait_s=5)
    log.add("facts_extracted", facts=[], origin="late", text_ref="t1")
    left = ENGINE.replay(log.events).narrative["time_left_s"]
    log.add("narrative_submitted", text_ref="t3", source="typed", advance_s=60)
    assert left - ENGINE.replay(log.events).narrative["time_left_s"] == 60
    assert ENGINE.replay(log.events).rejected_events == []


def test_a_turn_told_during_an_ai_wait_is_paused_by_the_wait_alone() -> None:
    log = Log()
    log.add("session_started", department_booked="kardiyoloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kardiyoloji")
    log.add("ai_wait_started", reason="warming", eta_s=60)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=180)
    log.add("facts_extracted", facts=[], text_ref="t1", skipped="ai_warming")
    # The wait ends on its maximum with the GPU still warming: the turn stays queued, the caps paused.
    log.add("ai_wait_ended", reason="max_wait", waited_s=90, advance_s=90, queued=True)
    log.add("narrative_submitted", text_ref="t2", source="typed", advance_s=600)
    log.add("facts_extracted", facts=[], text_ref="t2", skipped="ai_warming", advance_s=1, queued=True)
    state = ENGINE.replay(log.events)
    assert state.screen == "narrative" and state.narrative["time_left_s"] > 150
    assert state.rejected_events == []


# --------------------------------------------------------------------------- M6


def _red_after_head_strike(**started: object) -> Log:
    log = Log().start("ortopedi")
    log.answer("recent_injury", "yes").answer("fall_head_strike", "yes").answer("severe_bleeding", "yes")
    plan = red_core_plan(REG.pack("ortopedi"), follow_ups=True)
    log.add("red_core_started", slots=plan, max_questions=RED_CORE_MAX_QUESTIONS, **started)
    return log


def _core(log: Log) -> list[str]:
    asked = []
    for _ in range(12):
        state = ENGINE.replay(log.events)
        if state.screen != "red_core":
            break
        item = state.question["item_id"]
        asked.append(item)
        # Pack revision 20 (sign-off item 5): the ortopedi core also asks weight bearing (three options).
        values = {"age_years": 70, "sex": "kadin", "cannot_bear_weight": "normal"}
        log.answer(item, values.get(item, "no"), chosen_by="red_core")
    return asked


def test_m6_the_follow_up_slots_come_after_sex_only_when_planned() -> None:
    pack = REG.pack("ortopedi")
    flags = [list(s) for s in RED_CORE_FOLLOW_UP_SLOTS["ortopedi"]]
    assert flags == [["head_injury_vomiting"], ["head_injury_loc"], ["head_injury_drowsy"]]
    plan = red_core_plan(pack, follow_ups=True)
    assert plan[:5] == [["age_years"], ["sex"], *flags], plan
    assert all(f not in red_core_plan(pack) for f in flags)  # the signed plan is unchanged
    assert "ortopedi" not in RED_CORE_DEPARTMENT_SLOTS
    assert red_core_flag_slots(pack, plan) == [f[0] for f in flags]
    assert all(pack.items[i].red_flag for i in red_core_flag_slots(pack, plan))
    # A department without follow-ups plans the same core either way.
    assert red_core_plan(REG.pack("dermatoloji"), follow_ups=True) == red_core_plan(REG.pack("dermatoloji"))


def test_m6_the_core_asks_the_named_red_flags_after_the_head_strike() -> None:
    pack = REG.pack("ortopedi")
    plan = red_core_plan(pack, follow_ups=True)
    asked = _core(_red_after_head_strike(flag_slots=red_core_flag_slots(pack, plan)))
    # P2 live: age, sex, allergies, chronic illness; the vomiting was never asked.
    assert asked[:5] == ["age_years", "sex", "head_injury_vomiting", "head_injury_loc", "head_injury_drowsy"]
    assert len(asked) == RED_CORE_MAX_QUESTIONS


def test_m6_the_medicine_slots_stay_inside_the_limit_after_a_head_strike() -> None:
    """Second review: the follow-ups ahead of the common slots pushed the medicine questions past the
    six-question limit, so ``on_blood_thinner`` stayed empty and ``r_anticoag_head_strike`` could not
    fire. With the rule one answer away (the head strike a "yes") the API plans the medicine slots
    right after age, as for a told blood thinner."""
    pack = REG.pack("ortopedi")
    assert thinner_rule_open(pack, {"fall_head_strike"})
    assert not thinner_rule_open(pack, {"recent_injury", "severe_bleeding"}) and not thinner_rule_open(
        pack, set()
    )
    assert not thinner_rule_open(REG.pack("dermatoloji"), {"fall_head_strike"})
    plan = red_core_plan(pack, thinner_rule_open(pack, {"fall_head_strike"}), follow_ups=True)
    assert plan[:4] == [["age_years"], ["current_medicines"], ["medicine_list"], ["sex"]], plan
    log = Log().start("ortopedi")
    log.answer("recent_injury", "yes").answer("fall_head_strike", "yes").answer("severe_bleeding", "yes")
    log.add(
        "red_core_started",
        slots=plan,
        max_questions=RED_CORE_MAX_QUESTIONS,
        flag_slots=red_core_flag_slots(pack, plan),
    )
    asked = []
    for _ in range(12):
        state = ENGINE.replay(log.events)
        if state.screen != "red_core":
            break
        item = state.question["item_id"]
        asked.append(item)
        value = {"age_years": 70, "sex": "kadin", "current_medicines": "yes", "medicine_list": "coumadin"}
        log.answer(item, value.get(item, "no"), chosen_by="red_core")
    assert asked == [
        "age_years",
        "current_medicines",
        "medicine_list",
        "sex",
        "head_injury_vomiting",
        "head_injury_loc",
    ], asked


def test_m6_a_log_that_names_no_red_flag_replays_as_it_was() -> None:
    asked = _core(_red_after_head_strike())
    assert not [i for i in asked if REG.pack("ortopedi").items[i].red_flag], asked


def test_m6_the_head_injury_slots_wait_for_the_head_strike() -> None:
    pack = REG.pack("ortopedi")
    plan = red_core_plan(pack, follow_ups=True)
    log = Log().start("ortopedi").answer("severe_bleeding", "yes")
    log.add(
        "red_core_started",
        slots=plan,
        max_questions=RED_CORE_MAX_QUESTIONS,
        flag_slots=red_core_flag_slots(pack, plan),
    )
    assert not [i for i in _core(log) if i.startswith("head_injury")]


def test_m6_a_yes_in_the_core_adds_its_rule_and_red_stays() -> None:
    pack = REG.pack("ortopedi")
    plan = red_core_plan(pack, follow_ups=True)
    log = _red_after_head_strike(flag_slots=red_core_flag_slots(pack, plan))
    log.answer("age_years", 70, chosen_by="red_core").answer("sex", "kadin", chosen_by="red_core")
    assert ENGINE.replay(log.events).question["item_id"] == "head_injury_vomiting"
    log.answer("head_injury_vomiting", "yes", chosen_by="red_core")
    state = ENGINE.replay(log.events)
    assert state.triage["level"] == "RED" and "r_head_injury_vomiting" in state.triage["rules_fired"]
    assert state.screen == "red_core" and state.question["item_id"] == "head_injury_loc"


# --------------------------------------------------------------------------- M8


def test_m8_a_told_thinner_list_is_asked_once_its_gate_is_confirmed_without_an_early_check() -> None:
    """P2 with the API's early medicine checks off: the told list waited for the end check."""
    log = Log()
    log.add("session_started", department_booked="ortopedi", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="ortopedi")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=180)
    facts = [
        {"fact_id": "f1", "item_id": "fall_head_strike", "value": "yes", "spans": []},
        {"fact_id": "f2", "item_id": "current_medicines", "value": "yes", "spans": []},
        {"fact_id": "f3", "item_id": "medicine_list", "value": "coumadin", "spans": []},
    ]
    log.add("facts_extracted", facts=facts, yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    log.answer("recent_injury", "yes").answer("fall_head_strike", "yes")
    state = ENGINE.replay(log.events)
    assert "medicine_list" not in state.eligible  # its gate is not confirmed yet: gate first, as before
    log.answer("current_medicines", "yes")
    state = ENGINE.replay(log.events)
    assert state.question["item_id"] == "medicine_list", state.question["item_id"]
    # Still a told fact to check: nothing is recorded until the patient answers (P2).
    assert "medicine_list" not in state.answers and state.triage["level"] != "RED"


# --------------------------------------------------------------------------- C1 (code part)


def _table(alerts: list[dict[str, object]]):
    raw = yaml.safe_load((DECISION / "kadin_dogum.yaml").read_text(encoding="utf-8"))
    return parse_table({**raw, "alerts": alerts})


def test_c1_an_alert_row_without_a_red_flag_red_rule_input_is_a_warning_and_now_an_error() -> None:
    pack = REG.pack("kadin_dogum")
    table = _table(
        [
            {"cues": ["bebek kipirda"], "items": ["pregnancy"]},
            {"cues": ["bebek oyna"], "items": ["pregnancy", "preg_reduced_movements"]},
            {"cues": ["suyum geldi"], "items": ["preg_fluid_leak"]},
        ]
    )
    warnings = table_warnings(table, pack)
    assert len(warnings) == 1, warnings
    assert warnings[0].startswith("alerts[0] (pregnancy; first cue: bebek kipirda)"), warnings
    # Pack revision 20 (sim review r23 C1, with the kadın doğum table signed again in item 1): the row
    # that names no red flag and no RED-rule input is rejected too (it was a warning only while the
    # signed table held such a row). See test_signoff_r20_wiring.py.
    assert validate_table(table, pack) == [
        "alerts[0] (pregnancy): names no red-flag item and no RED-rule input"
    ]


def test_c1_the_loader_logs_the_warnings_and_keeps_every_signed_table(caplog) -> None:
    plain = load_tables(DECISION)
    with caplog.at_level(logging.WARNING, logger="onvizit_protocols.decision_model"):
        checked = load_tables(DECISION, REG)
    assert checked == plain  # nothing rejected, nothing changed
    logged = [r.getMessage() for r in caplog.records if "decision_table_warning" in r.getMessage()]
    for dept, table in plain.items():
        lines = table_warnings(table, REG.pack(dept))
        assert all(any(m.endswith(f"department={dept} {line}") for m in logged) for line in lines), dept
    assert all("department=" in m for m in logged)


@pytest.mark.parametrize("dept", sorted(load_tables(DECISION)))
def test_c1_warnings_name_table_rows_only(dept: str) -> None:
    table = load_tables(DECISION)[dept]
    for line in table_warnings(table, REG.pack(dept)):
        n = int(line.split("[", 1)[1].split("]", 1)[0])
        assert 0 <= n < len(table.alerts) and ", ".join(table.alerts[n].items) in line


def test_m6_the_signed_gastro_slot_is_asked_once_the_event_names_it() -> None:
    """Pack revision 15 (sign-off item 28) planned the orthostatic red flag (``abd_faint``) for gastro's
    RED core, but the engine dropped every red flag of the plan, so it was never asked. Named in
    ``flag_slots`` it is asked after sex, once the abdominal pain that opens it is confirmed."""
    pack = REG.pack("gastroenteroloji")
    plan = red_core_plan(pack, follow_ups=True)
    assert plan == red_core_plan(pack) and ["abd_faint"] in plan
    assert red_core_flag_slots(pack, plan) == ["abd_faint"]
    log = Log().start("gastroenteroloji").answer("abdominal_pain", "yes").answer("severe_bleeding", "yes")
    log.add("red_core_started", slots=plan, max_questions=RED_CORE_MAX_QUESTIONS, flag_slots=["abd_faint"])
    assert _core(log)[:3] == ["age_years", "sex", "abd_faint"]
    old = Log().start("gastroenteroloji").answer("abdominal_pain", "yes").answer("severe_bleeding", "yes")
    old.add("red_core_started", slots=plan, max_questions=RED_CORE_MAX_QUESTIONS)
    assert "abd_faint" not in _core(old)
