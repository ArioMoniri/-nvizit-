"""The automatic log checks: they fail on a recorded flow-1 transcript and pass on a hand-built flow-2 one."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from sim import checks
from sim.simlog import key_paths

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def flow1() -> dict[str, Any]:
    return load("flow1-recorded.json")


@pytest.fixture
def flow2() -> dict[str, Any]:
    return load("flow2-handbuilt.json")


def status(log: dict[str, Any]) -> dict[str, str]:
    return {r.id: r.status for r in checks.run_checks(log)}


def failed(log: dict[str, Any]) -> set[str]:
    return {r.id for r in checks.run_checks(log) if r.status == "fail"}


def events(log: dict[str, Any], kind: str) -> list[dict[str, Any]]:
    return [e for e in log["events"] if e["k"] == kind]


def test_every_check_is_listed_once() -> None:
    assert [c.id for c in checks.CHECKS] == [
        "no_demographic_question",
        "no_repeated_question",
        "red_matches_oracle",
        "red_never_clears",
        "red_flags_asked_after_red",
        "appointment_separation",
        "no_forbidden_payload_key",
        "followups_guarded_within_budget",
        "story_sentences_cited",
    ]


def test_hand_built_flow2_log_passes_every_check(flow2: dict[str, Any]) -> None:
    assert status(flow2) == {c.id: "pass" for c in checks.CHECKS}


def test_recorded_flow1_log_fails_the_new_checks(flow1: dict[str, Any]) -> None:
    got = failed(flow1)
    # age and sex were asked; one question came three times; the interview stopped on the RED screen
    # with two always-required red-flag items never asked; the patient payload carried the red script.
    assert {
        "no_demographic_question",
        "no_repeated_question",
        "red_flags_asked_after_red",
        "no_forbidden_payload_key",
    } <= got


def test_flow1_log_has_no_row_so_the_row_checks_say_not_checked(flow1: dict[str, Any]) -> None:
    got = status(flow1)
    assert got["red_matches_oracle"] == "not_checked"
    assert got["red_never_clears"] == "not_checked"


def test_violations_name_events_and_ids_but_no_patient_words(flow1: dict[str, Any]) -> None:
    said = [e["text"] for e in flow1["events"] if e["k"] == "reply" and e.get("text")]
    for result in checks.run_checks(flow1):
        for violation in result.violations:
            assert isinstance(violation.event, int)
            assert not any(text in violation.detail for text in said)


def test_a_demographic_question_by_wording_is_caught(flow2: dict[str, Any]) -> None:
    prompt = events(flow2, "prompt")[2]
    prompt["item_id"], prompt["text"] = "q_x", "Doğum tarihiniz nedir?"
    assert "no_demographic_question" in failed(flow2)


def test_a_signed_question_asked_twice_is_a_repeat(flow2: dict[str, Any]) -> None:
    again = copy.deepcopy(events(flow2, "prompt")[2])
    flow2["events"].insert(flow2["events"].index(events(flow2, "prompt")[3]), again)
    assert failed(flow2) == {"no_repeated_question"}


def test_a_replay_the_patient_asked_for_is_not_a_repeat(flow2: dict[str, Any]) -> None:
    again = copy.deepcopy(events(flow2, "prompt")[2])
    again["replay"] = True
    flow2["events"].insert(flow2["events"].index(events(flow2, "prompt")[3]), again)
    assert failed(flow2) == set()


def test_a_told_check_after_a_followup_is_not_a_repeat_but_a_story_told_check_twice_is(
    flow2: dict[str, Any],
) -> None:
    second = [e for e in events(flow2, "prompt") if e["item_id"] == "cp_cold_sweat"][1]
    assert second["told"] == "followup"
    second["told"] = "story"
    assert failed(flow2) == {"no_repeated_question"}


def test_red_that_does_not_follow_the_signed_rules_fails(flow2: dict[str, Any]) -> None:
    for e in events(flow2, "rows"):
        e["rows"][0]["red"] = False
    assert failed(flow2) == {"red_matches_oracle"}


def test_red_set_without_a_rule_fails(flow2: dict[str, Any]) -> None:
    events(flow2, "rows")[0]["rows"][0]["red"] = True
    assert "red_matches_oracle" in failed(flow2)


def test_red_that_clears_fails(flow2: dict[str, Any]) -> None:
    events(flow2, "rows")[-1]["rows"][0]["red"] = False
    assert {"red_never_clears", "red_matches_oracle"} <= failed(flow2)


def test_an_answer_to_a_followup_is_no_oracle_input(flow2: dict[str, Any]) -> None:
    answers = checks.confirmed_answers(flow2, "s-h1")
    assert "fu-1" not in answers
    assert answers["cp_cold_sweat"] == "yes"  # the signed told-check that came after it

    # without that signed told-check the follow-up reply alone must leave the oracle unchanged
    log = copy.deepcopy(flow2)
    log["events"] = [e for e in log["events"] if not (e.get("item_id") == "cp_rest_20min")]
    for e in events(log, "rows")[:-2]:
        e["rows"][0]["red"] = False
    assert failed(log) == set()
    events(log, "rows")[-3]["rows"][0]["red"] = True  # the row after the follow-up reply
    assert "red_matches_oracle" in failed(log)


def test_a_red_screen_or_a_missing_red_flag_item_fails(flow2: dict[str, Any]) -> None:
    log = copy.deepcopy(flow2)
    events(log, "screen")[1]["screen"] = "red"
    assert "red_flags_asked_after_red" in failed(log)

    log = copy.deepcopy(flow2)
    log["events"] = [e for e in log["events"] if e.get("item_id") != "syncope"]
    assert "red_flags_asked_after_red" in failed(log)


def test_two_appointments_sharing_a_session_or_a_changed_other_row_fail(flow2: dict[str, Any]) -> None:
    log = copy.deepcopy(flow2)
    log["events"].append(
        {"k": "session", "session": "s-h1", "appointment": "a-h2", "department_code": "noroloji"}
    )
    assert "appointment_separation" in failed(log)

    log = copy.deepcopy(flow2)
    other = {"appointment": "a-h2", "session": None, "status": "filled", "revision": 1, "red": False}
    for n, e in enumerate(events(log, "rows")):
        e["rows"].append({**other, "fp": "same" if n < 3 else "changed"})
    assert failed(log) == {"appointment_separation"}

    log = copy.deepcopy(flow2)
    events(log, "rows")[2]["rows"].append({**other, "session": "s-h1", "fp": "x"})
    assert "appointment_separation" in failed(log)


def test_a_session_started_for_a_rejected_identity_fails(flow2: dict[str, Any]) -> None:
    flow2["events"].insert(
        1,
        {
            "k": "rows",
            "session": None,
            "scope": "rejected_identity",
            "rows": [
                {"appointment": "a-o", "session": "s-o", "status": "in_progress", "revision": 0, "red": False}
            ],
        },
    )
    assert failed(flow2) == {"appointment_separation"}


@pytest.mark.parametrize(
    "key",
    ["red", "triage.level", "question.icd10", "sentences[].icd_suggestions", "doctor_note", "row_id", "tc"],
)
def test_a_forbidden_key_in_a_patient_payload_fails(flow2: dict[str, Any], key: str) -> None:
    events(flow2, "payload")[1]["keys"].append(key)
    assert failed(flow2) == {"no_forbidden_payload_key"}


def test_option_codes_and_red_flag_free_keys_are_allowed() -> None:
    payload = {"question": {"options": [{"code": "yes"}], "kind": "yes_no"}, "progress": {"answered": 1}}
    assert key_paths(payload) == ["progress.answered", "question.kind", "question.options[].code"]
    assert checks.forbidden_keys(key_paths(payload)) == []
    assert checks.forbidden_keys(["a.red_at", "b[].Triage", "c.reduced"]) == ["a.red_at", "b[].Triage"]


def test_an_echoed_identity_number_or_previous_context_fails(flow2: dict[str, Any]) -> None:
    log = copy.deepcopy(flow2)
    events(log, "payload")[0]["tc_echoed"] = True
    assert failed(log) == {"no_forbidden_payload_key"}
    events(flow2, "payload")[3]["context_echoed"] = True
    assert failed(flow2) == {"no_forbidden_payload_key"}


def test_followup_guard_budget_and_store(flow2: dict[str, Any]) -> None:
    log = copy.deepcopy(flow2)
    events(log, "followups")[0]["items"][0]["guard"] = "rejected"
    assert failed(log) == {"followups_guarded_within_budget"}

    log = copy.deepcopy(flow2)
    events(log, "followups")[0]["items"][0]["stored"] = False
    assert failed(log) == {"followups_guarded_within_budget"}

    log = copy.deepcopy(flow2)
    log["followup_budget"] = 0
    assert failed(log) == {"followups_guarded_within_budget"}

    log = copy.deepcopy(flow2)
    log["events"] = [e for e in log["events"] if e["k"] != "followups"]
    assert status(log)["followups_guarded_within_budget"] == "not_checked"


def test_a_followup_that_replaces_a_signed_item_fails(flow2: dict[str, Any]) -> None:
    prompt = next(e for e in events(flow2, "prompt") if e["item_id"] == "syncope")
    prompt["source"] = "followup"
    assert "followups_guarded_within_budget" in failed(flow2)


def test_an_uncited_story_sentence_fails(flow2: dict[str, Any]) -> None:
    events(flow2, "story")[0]["uncited"] = 1
    assert failed(flow2) == {"story_sentences_cited"}


def test_the_oracle_is_the_signed_rule_set() -> None:
    assert checks.rule_oracle("kardiyoloji", {"cp_rest_20min": "yes"}) is True
    assert checks.rule_oracle("kardiyoloji", {"cp_rest_20min": "no", "syncope": "unknown"}) is False
    assert checks.rule_oracle("no_such_department", {}) is None
