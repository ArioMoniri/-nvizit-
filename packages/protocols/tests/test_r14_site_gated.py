"""C-MED R14 (demo 12-24, session 841): «Sağ kolumu kaldıramıyorum» in ortopedi, the planner added the back
questions and the first two questions were the cauda equina flags. The planner never opens a module that
only the pain site opens (back pain); the site answer does."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.frontier import site_gated_modules

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
BACK_ADDED = [
    "leg_weakness",
    "leg_numbness",
    "bladder_bowel_change",
    "saddle_anaesthesia",
    "back_pain_aggravating",
]
BACK_ITEMS = {i for i, it in REG.pack("ortopedi").items.items() if it.module == "back_pain"}


def _value(item_id: str, given: dict[str, Any]) -> Any:
    if item_id in given:
        return given[item_id]
    it = REG.pack("ortopedi").items[item_id]
    if it.kind == "yes_no":
        return "no"
    if it.kind == "single_choice":
        return it.options[-1].code
    if it.kind == "multi_choice":
        return [it.options[-1].code]
    if it.kind in ("number", "scale"):
        return it.min if it.min is not None else 1
    return "metin"


def _visit(given: dict[str, Any], planner: list[str] = BACK_ADDED, limit: int = 60) -> list[str]:
    log = Log()
    log.add("session_started", department_booked="ortopedi", language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("identity_verified", age_years=45, sex="kadin")
    log.add("department_set", code="ortopedi")
    log.add("narrative_submitted", text_ref="t1", source="voice", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="voice", facts=[])
    log.add("narrative_finished", reason="patient_done")
    log.add("plan_merged", added=planner, run_id="r1")
    state = ENGINE.replay(log.events)
    asked: list[str] = []
    for _ in range(limit):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
        elif state.screen == "question" and state.question:
            item = state.question["item_id"]
            asked.append(item)
            log.answer(item, _value(item, given))
        else:
            break
        state = ENGINE.replay(log.events)
    return asked


def test_back_pain_is_a_site_gated_module() -> None:
    assert "back_pain" in site_gated_modules(REG.pack("ortopedi"))
    assert not any(m.startswith("stroke") for m in site_gated_modules(REG.pack("noroloji")))


@pytest.mark.parametrize("site", ["shoulder", "knee", "hand_wrist"])
def test_r14c_an_upper_or_lower_limb_site_never_asks_the_back_questions(site: str) -> None:
    asked = _visit({"pain_location": site})
    assert not BACK_ITEMS & set(asked), asked


def test_r14c_the_back_asks_the_cauda_equina_flags_first() -> None:
    asked = _visit({"pain_location": "back"})
    back = [i for i in asked if i in BACK_ITEMS]
    assert back[:2] == ["bladder_bowel_change", "saddle_anaesthesia"], asked


def test_r14b_the_site_comes_before_any_back_question() -> None:
    asked = _visit({"pain_location": "back"})
    assert asked.index("pain_location") < min(asked.index(i) for i in asked if i in BACK_ITEMS), asked
