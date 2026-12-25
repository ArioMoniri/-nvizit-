"""C-SIM verify-5 finding 10 (#271 comment 8034890471), pack revision 45 (owner sign-off pending).

In a pregnancy the pre-eclampsia warning signs and the week question (the inputs of the revision-34/35 RED rules)
were asked as T1 details, after the severity, the allergies, the medicines and the history: red was set at answer
19 in the replay below (answer 25 in C-SIM's visit), so a visit stopped early was saved without it. They are now
asked right after the obstetric red flags, before the severity, the allergies and the medicines. Ordering only:
the same questions, wording and rules; a patient who is not pregnant is never asked them.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine

SIGNS = ("obs_severe_headache_vision", "obs_upper_abdominal_pain", "obs_sudden_swelling")
LATER = ("severity", "allergies", "current_medicines", "chronic_illness", "previous_surgery")


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _default(repo: PackRegistry, item_id: str) -> Any:
    item = repo.pack("kadin_dogum").items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "metin"


def _visit(
    engine: SessionEngine, repo: PackRegistry, pregnant: str, answers: dict[str, Any], flow: int = 1
) -> tuple[list[str], int | None]:
    """The questions asked (until the end or 80), and at which answer red was first set (None: never)."""
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language="tr", flow=flow)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kadin_dogum")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": "s0", "item_id": "pregnancy", "value": pregnant, "spans": [{"start": 0, "end": 4}]},
            {
                "fact_id": "s1",
                "item_id": "headache_present",
                "value": "yes",
                "spans": [{"start": 5, "end": 9}],
            },
        ],
    )
    log.answer("sex", "kadin")
    log.answer("age_years", 29)
    answers = {"pregnancy": pregnant, "headache_present": "yes", **answers}
    state = engine.replay(log.events)
    asked: list[str] = []
    red_at = None
    for _ in range(80):
        q = state.question
        if state.screen != "question" or q is None:
            break
        asked.append(q["item_id"])
        log.answer(q["item_id"], answers.get(q["item_id"], _default(repo, q["item_id"])))
        state = engine.replay(log.events)
        fired = state.triage["rules_fired"]
        if red_at is None and any(r.startswith("r_obs_preeclampsia") for r in fired):
            red_at = len(asked)
    return asked, red_at


@pytest.mark.parametrize("flow", [1, 2])
def test_the_signs_come_before_severity_allergies_and_medicines(engine, repo, flow) -> None:
    asked, _ = _visit(engine, repo, "yes", {"gestation_weeks": 26}, flow)
    present = [i for i in LATER if i in asked]
    assert present, asked
    first_later = min(asked.index(i) for i in present)
    for item_id in (*SIGNS, "gestation_weeks"):
        assert item_id in asked, (item_id, asked)
        assert asked.index(item_id) < first_later, (item_id, asked)


def test_the_obstetric_red_flags_still_come_first(engine, repo) -> None:
    asked, _ = _visit(engine, repo, "yes", {"gestation_weeks": 26})
    flags = (
        "preg_vaginal_bleeding",
        "preg_severe_abdominal_pain",
        "preg_reduced_movements",
        "preg_fluid_leak",
    )
    last_flag = max(asked.index(i) for i in flags)
    assert all(asked.index(i) > last_flag for i in (*SIGNS, "gestation_weeks")), asked


def test_red_is_set_before_the_history_block(engine, repo) -> None:
    asked, red_at = _visit(engine, repo, "yes", {"gestation_weeks": 26, "obs_severe_headache_vision": "yes"})
    assert red_at is not None, asked
    assert not set(asked[:red_at]) & set(LATER), asked[:red_at]


@pytest.mark.parametrize("weeks", [12, "unknown"])
def test_the_rules_are_unchanged(engine, repo, weeks) -> None:
    # Before 20 weeks no RED; a real "Bilmiyorum" to the week is RED (revision 35).
    _, red_at = _visit(engine, repo, "yes", {"gestation_weeks": weeks, "obs_sudden_swelling": "yes"})
    assert (red_at is not None) is (weeks == "unknown")


def test_not_pregnant_is_never_asked_them(engine, repo) -> None:
    asked, red_at = _visit(engine, repo, "no", {})
    assert not set(asked) & {*SIGNS, "gestation_weeks"}, asked
    assert red_at is None
