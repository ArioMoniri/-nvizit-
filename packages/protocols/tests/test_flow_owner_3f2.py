"""Owner findings 13-16 (live visit on kit 3f.1, kardiyoloji, 61 M, chest pressure on exertion for two days):
the engine and flow fixes of kit 3f.2. Ordering and skips only: no wording, rule, threshold or red flag."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.engine import ONSET_NUMBERS
from onvizit_protocols.frontier import red_rule_inputs

DEPT = "kardiyoloji"


@pytest.fixture(scope="module")
def shipped() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _story(facts: list[tuple[str, Any]]) -> Log:
    log = Log()
    log.add("session_started", department_booked=DEPT, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=DEPT)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", max_turns=4, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="narr-1",
        source="typed",
        facts=[
            {"fact_id": f"f{k}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
            for k, (i, v) in enumerate(facts, 1)
        ],
        yellow_review=[],
    )
    log.add("narrative_finished", reason="patient_done")
    return log


def _safe(pack: Any, item_id: str) -> Any:
    item = pack.items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind in ("single_choice", "multi_choice"):
        code = item.options[0].code
        return [code] if item.kind == "multi_choice" else code
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "Ek bilgim yok."


def _asked(registry: PackRegistry, log: Log, answers: dict[str, Any]) -> list[str]:
    """Every question the booth puts, answered from ``answers`` or a safe value, up to the end check."""
    engine, pack, asked = SessionEngine(registry), registry.pack(DEPT), []
    for _ in range(120):
        state = engine.replay(log.events)
        if state.screen != "question" or state.red is not None:
            break
        item = engine.choose_next(state, None)
        if item is None:
            break
        asked.append(item)
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=answers.get(item, _safe(pack, item)), skipped=False)
    return asked


def test_the_onset_numbers_are_no_red_flags_and_no_red_rule_inputs(shipped: PackRegistry) -> None:
    for code in (d.code for d in shipped.departments()):
        pack = shipped.pack(code)
        inputs = red_rule_inputs(pack)
        for item_id in ONSET_NUMBERS:
            if item_id in pack.items:
                assert not pack.items[item_id].red_flag and item_id not in inputs, (code, item_id)


def test_a_two_day_onset_is_never_asked_in_weeks(shipped: PackRegistry) -> None:
    """Finding 13: the story told "İki gündür" (a days count) while the onset bucket read "weeks": the weeks
    question (1 to 8) is not asked; the bucket and the count stay for the end check."""
    log = _story(
        [
            ("chief_complaint", "İki gündür merdiven çıkınca göğsümde baskı oluyor"),
            ("onset", "weeks"),
            ("onset_days_count", 2),
        ]
    )
    asked = _asked(shipped, log, {"chest_pain_present": "yes"})
    assert "onset_weeks_count" not in asked and "onset_days_count" not in asked, asked


def test_no_count_question_follows_a_bucket_with_no_number(shipped: PackRegistry) -> None:
    """Kit 3f.2e (owner test): onset is ONE question. "Birkaç hafta önce" with no number keeps the bucket
    (the form writes its text); the weeks question is never asked as a question of its own."""
    log = _story([("chief_complaint", "göğsümde baskı oluyor")])
    asked = _asked(shipped, log, {"chest_pain_present": "yes", "onset": "weeks"})
    assert "onset_weeks_count" not in asked, asked


def test_the_onset_guard_never_drops_a_red_flag(shipped: PackRegistry) -> None:
    """The same visit with and without the told days count asks the same red flags."""
    pack = shipped.pack(DEPT)
    with_count = _asked(
        shipped,
        _story([("chief_complaint", "göğsümde baskı"), ("onset", "weeks"), ("onset_days_count", 2)]),
        {"chest_pain_present": "yes"},
    )
    without = _asked(
        shipped,
        _story([("chief_complaint", "göğsümde baskı"), ("onset", "weeks")]),
        {"chest_pain_present": "yes"},
    )
    flags = {i for i in without if pack.items[i].red_flag}
    assert flags and flags <= set(with_count), flags - set(with_count)
