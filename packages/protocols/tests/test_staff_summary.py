"""Staff view of a session (sim review r2 2026-12-11, R2-C2): what the patient told in the story
is shown to staff, marked unverified, while the patient's own (signed) summary is unchanged."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.summary import TOLD_PATIENT_TEXT, TOLD_UNCONFIRMED_TEXT

DEPT = "gastroenteroloji"
TOLD = TOLD_UNCONFIRMED_TEXT["tr"]
TOLD_PATIENT = TOLD_PATIENT_TEXT["tr"]


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _fact(fid: str, item: str, value: Any) -> dict[str, Any]:
    return {"fact_id": fid, "item_id": item, "value": value, "spans": [{"start": 0, "end": 4}]}


def _melena(engine: SessionEngine, answer: str = "yes") -> EngineState:
    log = Log()
    log.add("session_started", department_booked=DEPT, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=DEPT)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=600)
    facts = [
        _fact("f1", "chief_complaint", "dışkım kömür gibi kapkaraydı"),
        _fact("f2", "current_medicines", "yes"),
        _fact("f3", "medicine_list", "aspirin, ağrı kesici, metformin"),
        _fact("f4", "diabetes", "yes"),
        _fact("f5", "blood_vomit_stool", "yes"),
        _fact("f6", "age_years", 74),
    ]
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts)
    log.add("narrative_finished", reason="red_flag")
    log.answer("blood_vomit_stool", answer)
    return engine.replay(log.events)


def _items(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in summary["sections"] for i in s["items"]}


def test_staff_summary_shows_the_told_facts_on_red(engine: SessionEngine) -> None:
    state = _melena(engine)
    assert state.screen == "red"
    items = _items(engine.staff_summary(state))
    assert items["medicine_list"]["status"] == "told_unconfirmed"
    assert items["medicine_list"]["value_tr"] == f"{TOLD}: aspirin, ağrı kesici, metformin"
    assert items["current_medicines"]["value_tr"] == f"{TOLD}: Evet"
    assert items["diabetes"]["value_tr"] == f"{TOLD}: Evet"
    assert items["age_years"]["status"] == "told_unconfirmed"
    assert items["chief_complaint"]["value_tr"] == f"{TOLD}: dışkım kömür gibi kapkaraydı"
    assert items["blood_vomit_stool"]["status"] == "answered"


def test_staff_summary_is_turkish_and_leaves_the_patient_summary_alone(engine: SessionEngine) -> None:
    """Sim review r8 F2 changed the patient side: a told fact reads "Anlattınız, kontrol edilmedi: …"
    there (never "Sorulmadı"), and the staff marker never reaches the patient."""
    state = _melena(engine)
    before = engine.patient_summary(state)
    engine.staff_summary(state)
    patient = engine.patient_summary(state)
    assert patient == before
    items = _items(patient)
    assert items["medicine_list"]["status"] == "told_unconfirmed"
    assert items["medicine_list"]["value_tr"] == f"{TOLD_PATIENT}: aspirin, ağrı kesici, metformin"
    assert items["medicine_list"]["evidence"] == []
    assert TOLD not in str(patient)
    # Pack revision 15 (sign-off item 31, round-14 M11): the item's label names black stool too.
    assert (
        patient["readback_text_tr"]
        == "Kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı olduğunu belirttiniz."
    )
    assert "aspirin" not in patient["readback_text_tr"]
    # The staff brief is the same story in the third person; told facts only at its end, marked unconfirmed.
    staff = engine.staff_summary(state)["readback_text_tr"]
    assert staff.startswith("Kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı olduğunu belirtiyor. ")
    assert staff.endswith(
        "Kullanılan ilaçlar: aspirin, ağrı kesici, metformin; Diyabet (şeker hastalığı): Evet."
    )
    assert "Hasta ayrıca şunları anlattı (doğrulanmadı): Ana şikâyet: dışkım kömür gibi kapkaraydı;" in staff


def test_red_trigger_names_the_rule_and_its_items(engine: SessionEngine) -> None:
    assert engine.red_trigger(_melena(engine)) == {
        "rule_id": "r_blood_vomit_stool",
        "script_id": "s_red_gastroenteroloji",
        "item_ids": ["blood_vomit_stool"],
    }
    assert engine.red_trigger(_melena(engine, "no")) is None
