"""Decision-model eval: next-question top-3 accuracy and questions to the stop, before vs after."""

from __future__ import annotations

import pytest
from onvizit_evals.decision import Harness, load_cases, load_scripts, oracle_value, report
from onvizit_protocols.narrative_fill import ONSET_ITEM

OWNER = "kardiyo_owner_story"
STROKE_SCREEN = {"sudden_one_side_weakness", "sudden_speech_difficulty"}


@pytest.fixture(scope="module")
def harness() -> Harness:
    return Harness()


@pytest.fixture(scope="module")
def result(harness: Harness) -> dict:
    return report(harness)


def test_datasets_load_and_reference_real_items(harness: Harness) -> None:
    cases, scripts = load_cases(), load_scripts()
    assert len(cases) >= 12 and len(scripts) >= 10
    for case in cases:
        pack = harness.registry.pack(case.department)
        assert 1 <= len(case.expected) <= 3
        assert set(case.expected) | set(case.never) | set(case.answers) <= set(pack.items), case.id
    for script in scripts:
        assert script.department in harness.tables, script.id


def test_top3_accuracy_meets_the_bar(result: dict) -> None:
    assert result["top3_accuracy"] >= 0.75, [c for c in result["cases"] if not c["hit"]]


def test_owner_story_asks_the_exertional_chest_pain_follow_ups(result: dict) -> None:
    by_id = {c["id"]: c for c in result["cases"]}
    assert by_id["kardiyo_owner_after_chest_pain"]["hit"]
    assert by_id["kardiyo_owner_follow_ups"]["hit"]
    owner = next(s for s in result["scripts"] if s["id"] == OWNER)
    asked = owner["after_asked"]
    assert ONSET_ITEM not in asked, "the story said the onset"
    assert not STROKE_SCREEN & set(asked), "no unrelated stroke screening in a cardiology story"
    assert owner["after"] < owner["before"]


def test_fewer_questions_on_average_and_never_more(result: dict) -> None:
    assert result["mean_questions_after"] < result["mean_questions_before"]
    for run in result["scripts"]:
        assert run["after"] <= run["before"], run["id"]
        assert run["after_stop"] == run["before_stop"] == "summary", run["id"]


def test_onset_said_in_the_story_is_not_asked_again(harness: Harness, result: dict) -> None:
    from onvizit_protocols.narrative_fill import onset_from_narrative

    for script in load_scripts():
        if onset_from_narrative(script.narrative) is None:
            continue
        run = next(r for r in result["scripts"] if r["id"] == script.id)
        assert ONSET_ITEM not in run["after_asked"], script.id


def test_decision_model_never_changes_triage(result: dict) -> None:
    """Same patient, same triage and red result: the model changes the order and the optional tail."""
    for run in result["scripts"]:
        assert run["same_triage"], run["id"]


def test_oracle_gives_neutral_answers(harness: Harness) -> None:
    pack = harness.registry.pack("kardiyoloji")
    assert oracle_value(pack, "syncope", {}) == "no"
    assert oracle_value(pack, "syncope", {"syncope": "yes"}) == "yes"
    assert isinstance(oracle_value(pack, "severity", {}), int)
