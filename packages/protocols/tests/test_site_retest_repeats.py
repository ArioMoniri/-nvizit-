"""Site retest 2026-12-22 (kit gd8e1c458d8), finding 4, k2b: "Öksürürken ağzınızdan kan geldi mi?" was asked
twice, the red flag (T0, common ``coughing_blood``) and then the chest-pain set's "Son günlerde öksürürken
ağzınızdan kan geldi mi?" (T2, ``cp_haemoptysis``). The red flag answered "no" covers the variant
(``told_derivations.same_concept_covers``, an ``item_covered`` event the API writes); a "yes" or "unknown"
leaves it asked, and the red flag is never covered by the variant (P6/P9)."""

from __future__ import annotations

from typing import Any

import pytest
from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine
from onvizit_protocols.told_derivations import same_concept_covers

DEPARTMENTS = ("gogus_hastaliklari", "kardiyoloji", "dahiliye")


def _state(dept: str, answers: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {
        "screen": "question",
        "red": None,
        "final_check": False,
        "answers": {k: {"value": v} for k, v in answers.items()},
        "pending_confirmations": [],
        "active_items": list(REG.pack(dept).items),
        "presented": [],
        "skipped": [],
        "waived": {},
        **kw,
    }


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_the_red_flag_answered_no_covers_its_t2_variant(dept: str) -> None:
    assert same_concept_covers(REG.pack(dept), _state(dept, {"coughing_blood": "no"})) == [
        ("cp_haemoptysis", ("coughing_blood",))
    ]


@pytest.mark.parametrize("value", ["yes", "unknown"])
def test_a_yes_or_unknown_leaves_the_variant_asked(value: str) -> None:
    dept = "gogus_hastaliklari"
    assert same_concept_covers(REG.pack(dept), _state(dept, {"coughing_blood": value})) == []


def test_never_over_an_item_asked_or_answered_nor_after_red() -> None:
    dept, pack = "gogus_hastaliklari", REG.pack("gogus_hastaliklari")
    asked = _state(dept, {"coughing_blood": "no"}, presented=[{"item_id": "cp_haemoptysis"}])
    assert same_concept_covers(pack, asked) == []
    answered = _state(dept, {"coughing_blood": "no", "cp_haemoptysis": "no"})
    assert same_concept_covers(pack, answered) == []
    assert same_concept_covers(pack, _state(dept, {"coughing_blood": "no"}, red={"rule": "x"})) == []
    assert same_concept_covers(pack, _state(dept, {"cp_haemoptysis": "no"})) == []  # never the red flag


def test_the_engine_takes_the_cover_and_never_asks_the_variant() -> None:
    engine = SessionEngine(REG)
    log = Log()
    log.add("session_started", department_booked="gogus_hastaliklari", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="gogus_hastaliklari")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=180)
    log.add("facts_extracted", text_ref="t1", facts=[])
    log.add("narrative_finished", reason="patient_done")
    log.answer("chest_pain_present", "yes")
    log.answer("coughing_blood", "no")
    state = engine.replay(log.events)
    assert "cp_haemoptysis" in state.eligible
    covers = same_concept_covers(REG.pack("gogus_hastaliklari"), state)
    assert covers == [("cp_haemoptysis", ("coughing_blood",))]
    log.add("item_covered", item_id="cp_haemoptysis", by=["coughing_blood"], rule="code:same_concept")
    state = engine.replay(log.events)
    assert state.rejected_events == [] and "cp_haemoptysis" not in state.eligible
