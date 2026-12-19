"""The driver against the fixture booth API and the wave-1 stand-ins: TC entry to the "işaretlendi" screen."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import jsonschema
import pytest

from sim import checks
from sim.driver import BoothClient, PersonaRunner, RunResult
from sim.harness import LocalStack
from sim.persona import REQUIRED_TAGS, Persona, load_personas

REPO = Path(__file__).resolve().parents[3]
SCHEMAS = REPO / "docs/contracts/schemas"
PERSONAS = {p.id: p for p in load_personas()}


@pytest.fixture
def stack() -> Iterator[LocalStack]:
    with LocalStack(list(PERSONAS.values()), seed=20261219) as running:
        yield running
        running.assert_ceilings_respected()


def run(stack: LocalStack, persona_id: str) -> RunResult:
    return PersonaRunner(stack.env(PERSONAS[persona_id])).run()


def of(result: RunResult, kind: str) -> list[dict[str, Any]]:
    return [e for e in result.log["events"] if e["k"] == kind]


def failed(result: RunResult) -> dict[str, list[str]]:
    return {r.id: [v.detail for v in r.violations] for r in result.checks if r.status == "fail"}


def schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


# ── the booth lookup endpoint as the contract shows it ─────────────────────────────────────────────────


def test_lookup_answers_in_the_contract_shape_and_never_echoes_the_number(stack: LocalStack) -> None:
    plan = stack.plan("rest-chest-pain")
    client = BoothClient(stack.booth_url)
    status, body = client.lookup(plan.tc)
    assert status == 200
    jsonschema.Draft202012Validator(schema("booth-lookup-response.schema.json")).validate(body)
    assert plan.tc not in json.dumps(body)
    assert len(body["appointments"]) == 1
    assert body["appointments"][0]["existing"] is None


def test_lookup_refuses_a_bad_number_before_any_query_and_hides_why_nothing_was_found(
    stack: LocalStack,
) -> None:
    client = BoothClient(stack.booth_url)
    status, body = client.lookup("1" * 11)
    assert (status, body["error"]["code"]) == (422, "tc_invalid")
    assert stack.appointments.stub.stats.requests == 0

    unknown = stack.spare_tc()
    status, body = client.lookup(unknown)
    assert (status, body["error"]["code"]) == (404, "lookup_no_result")
    jsonschema.Draft202012Validator(schema("error.schema.json")).validate(body)

    stack.appointments.stub.faults.set("error", times=1)
    status, down = client.lookup(stack.plan("rest-chest-pain").tc)
    assert (status, down) == (404, body)


def test_the_identity_number_travels_in_bodies_only(stack: LocalStack) -> None:
    result = run(stack, "rest-chest-pain")
    assert result.ok, failed(result)
    seen = stack.booth.stub.urls + stack.appointments.stub.urls
    # A session id is a UUID and can hold eleven digits in a row by chance; take ids out first,
    # then no eleven-digit run may remain, and the plan's own identity number appears nowhere.
    uuid = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
    stripped = [uuid.sub("<id>", url) for url in seen]
    assert seen and not any(re.search(r"\d{11}", url) for url in stripped)
    tc = stack.plan("rest-chest-pain").tc
    assert not any(tc in url for url in seen)


def test_a_session_needs_its_cookie(stack: LocalStack) -> None:
    plan = stack.plan("rest-chest-pain")
    client = BoothClient(stack.booth_url)
    _, found = client.lookup(plan.tc)
    status, started = client.start(found["lookup_id"], found["appointments"][0]["choice_id"])
    assert status == 201
    bare = httpx.get(f"{stack.booth_url}/api/v1/sessions/{started['session_id']}/state")
    assert bare.status_code == 401
    assert client.state()[0] == 200


# ── scripted personas end to end ───────────────────────────────────────────────────────────────────────


def test_the_required_persona_set_is_complete() -> None:
    assert {tag for p in PERSONAS.values() for tag in p.covers} >= set(REQUIRED_TAGS)
    assert len(REQUIRED_TAGS) == 14


@pytest.mark.parametrize("persona_id", sorted(PERSONAS))
def test_every_persona_runs_green_against_the_fixture_booth(stack: LocalStack, persona_id: str) -> None:
    result = run(stack, persona_id)
    assert result.completed
    assert failed(result) == {}
    assert result.expectation_problems == []
    assert result.ok


def test_the_main_open_question_comes_first_and_nothing_demographic_is_asked(stack: LocalStack) -> None:
    result = run(stack, "rest-chest-pain")
    prompts = of(result, "prompt")
    assert prompts[0]["kind"] == "open" and prompts[0]["item_id"] is None
    assert of(result, "verify")[0]["shown"] == ["display_name", "sex", "age_years", "department", "doctor"]
    assert of(result, "done")[0]["marked"] is True


def test_the_log_and_the_numbers_carry_no_identity_number(stack: LocalStack) -> None:
    plan = stack.plan("two-appointments-one-day")
    result = run(stack, "two-appointments-one-day")
    text = json.dumps(result.log, ensure_ascii=False) + json.dumps(result.numbers)
    assert plan.tc not in text
    assert not re.search(r"(?<!\d)\d{11}(?!\d)", text)
    for appointment in plan.case.appointments:
        assert appointment.appointment_id not in text


def test_numbers_hold_no_words_the_patient_said(stack: LocalStack) -> None:
    result = run(stack, "self-harm-disclosure")
    said = [e["text"] for e in of(result, "reply") if e.get("text")]
    assert said
    numbers = json.dumps(result.numbers, ensure_ascii=False)
    assert not any(text in numbers for text in said)
    assert result.numbers["questions"] > 0 and result.numbers["red"] is True


def test_tap_only_never_types_or_speaks(stack: LocalStack) -> None:
    result = run(stack, "tap-only")
    replies = of(result, "reply")
    assert replies and {r["via"] for r in replies} == {"tap"}
    assert all(r.get("text") is None for r in replies)


def test_someone_elses_number_is_rejected_at_verification_and_starts_nothing(stack: LocalStack) -> None:
    result = run(stack, "wrong-number-typed")
    assert [e["accepted"] for e in of(result, "verify")] == [False, True]
    assert len(of(result, "reject")) == 1
    scoped = [e for e in of(result, "rows") if e["scope"] == "rejected_identity"]
    assert scoped and all(row["session"] is None for e in scoped for row in e["rows"])
    assert len(of(result, "session")) == 1


def test_two_appointments_on_one_day_stay_apart(stack: LocalStack) -> None:
    result = run(stack, "two-appointments-one-day")
    sessions = of(result, "session")
    assert len(sessions) == 2
    assert sessions[0]["appointment"] != sessions[1]["appointment"]
    last = {row["appointment"]: row for row in of(result, "rows")[-1]["rows"]}
    assert last[sessions[0]["appointment"]]["red"] is True
    assert last[sessions[1]["appointment"]]["red"] is False
    assert last[sessions[0]["appointment"]]["session"] != last[sessions[1]["appointment"]]["session"]


def test_a_restart_after_red_asks_everything_again_and_red_stays(stack: LocalStack) -> None:
    result = run(stack, "restart-after-red")
    first, second = of(result, "session")
    assert second["on_existing"] == "restart" and first["appointment"] == second["appointment"]
    asked = [
        {e["item_id"] for e in of(result, "prompt") if e["session"] == s["session"] and e["item_id"]}
        for s in (first, second)
    ]
    assert asked[0] == asked[1]
    yes = [e for e in of(result, "reply") if e["session"] == second["session"] and e["value"] == "yes"]
    assert yes == []
    assert of(result, "rows")[-1]["rows"][0]["red"] is True


def test_a_returning_patient_changes_one_part_only(stack: LocalStack) -> None:
    result = run(stack, "returning-changes-one-part")
    first, second = of(result, "session")
    assert second["on_existing"] == "reopen"
    signed = [e for e in of(result, "prompt") if e["session"] == second["session"] and e["kind"] == "yes_no"]
    assert signed == []
    assert of(result, "rows")[-1]["rows"][0]["revision"] == 2


def test_a_planted_story_error_that_is_approved_is_counted(stack: LocalStack) -> None:
    result = run(stack, "approves-planted-error")
    story = of(result, "story")[0]
    assert (story["planted"], story["caught"], story["approved"]) == (True, False, True)
    assert result.numbers["planted_errors"] == 1 and result.numbers["planted_errors_caught"] == 0


def test_asking_to_hear_it_again_is_a_replay_not_a_repeat(stack: LocalStack) -> None:
    result = run(stack, "hard-of-hearing")
    assert [e for e in of(result, "reply") if e["intent"] == "repeat"]
    assert [e for e in of(result, "prompt") if e["replay"]]
    assert result.numbers["replays"] >= 1 and failed(result) == {}


def test_a_red_flag_fact_told_in_a_followup_sets_red_only_after_the_signed_question(
    stack: LocalStack,
) -> None:
    result = run(stack, "followup-new-red-flag")
    events = result.log["events"]
    followup_reply = next(i for i, e in enumerate(events) if e["k"] == "reply" and e["item_id"] == "fu-1")
    told_check = next(i for i, e in enumerate(events) if e["k"] == "prompt" and e.get("told") == "followup")
    assert told_check > followup_reply
    red_at = next(i for i, e in enumerate(events) if e["k"] == "rows" and e["rows"][0]["red"])
    assert red_at > told_check
    assert of(result, "followups")[-1]["items"][0]["guard"] == "passed"


def test_previous_visit_context_is_never_shown(stack: LocalStack) -> None:
    result = run(stack, "stale-previous-context")
    assert stack.plan("stale-previous-context").context_phrases
    assert not any(e["context_echoed"] for e in of(result, "payload"))


def test_the_end_check_of_told_facts_is_confirmed_when_the_booth_shows_one() -> None:
    persona = PERSONAS["rest-chest-pain"]
    with LocalStack([persona], seed=5, end_check=True) as checking:
        result = PersonaRunner(checking.env(persona)).run()
    assert result.ok, failed(result)
    assert of(result, "confirm") == [
        {"k": "confirm", "session": of(result, "session")[0]["session"], "facts": 1, "rejected": 0}
    ]
    screens = [e["screen"] for e in of(result, "screen")]
    assert screens == ["narrative", "question", "confirm", "story", "done"]
    assert result.numbers["end_checks"] == 1


def test_personas_run_in_parallel_under_the_ceiling(stack: LocalStack) -> None:
    results = stack.run_all(parallel=8)
    assert len(results) == len(PERSONAS)
    assert all(r.ok for r in results), {r.persona: failed(r) for r in results if not r.ok}


# ── a booth that breaks a rule is caught by the checks ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("defect", "persona_id", "check"),
    [
        ("asks_age", "rest-chest-pain", "no_demographic_question"),
        ("asks_twice", "rest-chest-pain", "no_repeated_question"),
        ("red_from_followup", "followup-new-red-flag", "red_matches_oracle"),
        ("clears_red_on_restart", "restart-after-red", "red_never_clears"),
        ("stops_on_red", "rest-chest-pain", "red_flags_asked_after_red"),
        ("shares_row", "two-appointments-one-day", "appointment_separation"),
        ("leaks_red", "rest-chest-pain", "no_forbidden_payload_key"),
        ("echoes_context", "stale-previous-context", "no_forbidden_payload_key"),
        ("skips_guard", "followup-new-red-flag", "followups_guarded_within_budget"),
        ("uncited_story", "rest-chest-pain", "story_sentences_cited"),
    ],
)
def test_a_broken_booth_is_caught(defect: str, persona_id: str, check: str) -> None:
    persona: Persona = PERSONAS[persona_id]
    with LocalStack([persona], seed=7, defects={defect}) as broken:
        result = PersonaRunner(broken.env(persona)).run()
    assert check in failed(result), failed(result)
    assert not result.ok


def test_checks_are_the_ones_the_log_module_runs(stack: LocalStack) -> None:
    result = run(stack, "rest-chest-pain")
    assert [r.id for r in result.checks] == [c.id for c in checks.CHECKS]
