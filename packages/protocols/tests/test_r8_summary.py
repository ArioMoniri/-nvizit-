"""Sim review round 8, F2: a fact the patient told but never confirmed is never "Sorulmadı" on the
patient's own summary. On a RED there is no end check, so the whole told history (a second red flag
included) used to read "Sorulmadı" while the staff handoff said "Hasta anlattı (doğrulanmadı)"."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log
from onvizit_schemas import NOT_ASKED_TR, PatientSummary

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.summary import TOLD_PATIENT_TEXT, TOLD_UNCONFIRMED_TEXT, build_patient_summary

PATIENT = TOLD_PATIENT_TEXT["tr"]
STAFF = TOLD_UNCONFIRMED_TEXT["tr"]


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _fact(fid: str, item: str, value: Any) -> dict[str, Any]:
    return {"fact_id": fid, "item_id": item, "value": value, "spans": [{"start": 0, "end": 4}]}


def _story(dept: str, facts: list[dict[str, Any]], language: str = "tr") -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language=language)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts)
    return log


def _tia(engine: SessionEngine, language: str = "tr") -> EngineState:
    """P6: "bu sabah sağ elim tutmadı, konuşamadım, 15 dakika sürdü geçti" → RED on the weakness."""
    log = _story(
        "noroloji",
        [
            _fact("f1", "sudden_one_side_weakness", "yes"),
            _fact("f2", "sudden_speech_difficulty", "yes"),
            _fact("f3", "hypertension", "yes"),
        ],
        language,
    )
    log.add("narrative_finished", reason="red_flag")
    log.answer("sudden_one_side_weakness", "yes")
    return engine.replay(log.events)


def _items(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in summary["sections"] for i in s["items"]}


def test_a_second_red_flag_told_on_a_red_is_not_not_asked(engine: SessionEngine) -> None:
    state = _tia(engine)
    assert state.screen == "red"
    summary = engine.patient_summary(state)
    items = _items(summary)
    speech = items["sudden_speech_difficulty"]
    assert speech["status"] == "told_unconfirmed"
    assert speech["value_tr"] == f"{PATIENT}: Evet"
    assert speech["evidence"] == []
    assert items["hypertension"]["status"] == "told_unconfirmed"
    assert items["sudden_one_side_weakness"]["status"] == "answered"
    # Never read back as a confirmed answer, never the staff marker on the patient's summary.
    assert f"{speech['label_tr']}:" not in summary["readback_text_tr"]
    assert STAFF not in str(summary)
    PatientSummary.model_validate(summary)  # the shared schema accepts the status


def test_no_told_item_reads_not_asked(engine: SessionEngine) -> None:
    state = _tia(engine)
    told = {f["item_id"] for f in state.pending_confirmations}
    for item in _items(engine.patient_summary(state)).values():
        if item["item_id"] in told:
            assert item["status"] != "not_asked" and item["value_tr"] != NOT_ASKED_TR


def test_staff_summary_keeps_the_staff_marker(engine: SessionEngine) -> None:
    items = _items(engine.staff_summary(_tia(engine)))
    assert items["sudden_speech_difficulty"]["value_tr"] == f"{STAFF}: Evet"


def test_the_patient_language_carries_the_prefix(engine: SessionEngine) -> None:
    items = _items(engine.patient_summary(_tia(engine, "en")))
    assert items["sudden_speech_difficulty"]["value_tr"].startswith(f"{TOLD_PATIENT_TEXT['en']}: ")


def test_a_told_no_is_never_a_bare_negative() -> None:
    """P9 spirit: an unconfirmed "no" is shown marked, never as a plain "Hayır"."""
    pack = PackRegistry.load(REPO_PACKS).pack("dahiliye")
    out = build_patient_summary(
        pack,
        ["hypertension"],
        {},
        [],
        set(),
        "GREEN",
        told={"hypertension": "no"},
        told_label=TOLD_PATIENT_TEXT,
    )
    row = _items(out)["hypertension"]
    assert row["status"] == "told_unconfirmed" and row["value_tr"] == f"{PATIENT}: Hayır"
    assert out["readback_text_tr"] == ""


def test_a_session_without_told_facts_is_unchanged(engine: SessionEngine) -> None:
    """No pending facts: the patient summary equals the one built without any told input (hashes of
    such sessions, the summary screen included, do not move)."""
    log = _story("dahiliye", [])
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    assert state.pending_confirmations == []
    pack = engine.registry.pack("dahiliye")
    plain = build_patient_summary(
        pack,
        [i for i in state.active_items if i not in state.provisional_items],
        state.answers,
        state.skipped,
        set(state.approved_sections),
        state.triage["level"],
    )
    assert engine.patient_summary(state) == plain


def test_replay_gives_the_same_patient_summary(engine: SessionEngine) -> None:
    assert engine.patient_summary(_tia(engine)) == engine.patient_summary(_tia(engine))  # P15


# --------------------------------------------------------------------------- F15 read-back duplicates


def _row(item_id: str, label: str, value: str, status: str = "answered") -> dict[str, str]:
    return {"item_id": item_id, "label_tr": label, "value_tr": value, "status": status}


def test_the_onset_parts_are_not_read_twice() -> None:
    from onvizit_protocols.summary import readback_text

    rows = [
        _row("onset", "Başlangıç", "3 gün önce"),
        _row("onset_unit", "Süre birimi", "Gün"),
        _row("onset_amount", "Geçen süre", "3 gün önce"),
    ]
    assert readback_text(rows) == "Başlangıç: 3 gün önce."
    # The onset kept its bucket (the amount does not fit it): the amount line stays, the unit goes.
    rows[0] = _row("onset", "Başlangıç", "Birkaç gün önce")
    rows[2] = _row("onset_amount", "Geçen süre", "2 ay önce")
    assert readback_text(rows) == "Başlangıç: Birkaç gün önce. Geçen süre: 2 ay önce."


def test_pain_location_is_read_in_the_pain_sites_line() -> None:
    from onvizit_protocols.summary import readback_text

    rows = [_row("pain_location", "Ağrının yeri", "Bel"), _row("pain_sites", "Ağrının yeri", "Bel, Boyun")]
    assert readback_text(rows) == "Ağrının yeri: Bel, Boyun."
    rows[0] = _row("pain_location", "Ağrının yeri", "Diz")
    assert readback_text(rows) == "Ağrının yeri: Bel, Boyun, Diz."
    # Alone, each line stays.
    assert readback_text(rows[:1]) == "Ağrının yeri: Diz."


def test_red_flag_lines_are_never_folded() -> None:
    from onvizit_protocols.summary import readback_text

    rows = [
        _row("rash", "Döküntü", "Hayır"),
        _row("child_non_fading_rash", "Ateşle solmayan morumsu döküntü", "Hayır"),
        _row("x", "Told", "Anlattınız, kontrol edilmedi: Evet", "told_unconfirmed"),
        _row("y", "Not asked", NOT_ASKED_TR, "not_asked"),
    ]
    assert readback_text(rows) == "Döküntü: Hayır. Ateşle solmayan morumsu döküntü: Hayır."


def test_the_engine_read_back_drops_the_onset_duplicates(engine: SessionEngine) -> None:
    log = _story("dahiliye", [])
    log.add("narrative_finished", reason="patient_done")
    log.add("question_presented", item_id="onset", chosen_by="static")
    log.add(
        "answer_recorded",
        item_id="onset",
        value="few_days",
        related=[{"item_id": "onset_unit", "value": "gun"}, {"item_id": "onset_amount", "value": 3}],
    )
    summary = engine.patient_summary(engine.replay(log.events))
    items = _items(summary)
    assert items["onset"]["value_tr"] == "3 gün önce"
    assert {"onset_unit", "onset_amount"} <= set(items)  # every item stays in its section
    assert summary["readback_text_tr"].count("3 gün önce") == 1


# --------------------------------------------------------------------------- F17 bound kept as a note


def test_an_answer_note_is_kept_as_evidence(engine: SessionEngine) -> None:
    log = _story("noroloji", [])
    log.add("narrative_finished", reason="patient_done")
    log.add("question_presented", item_id="age_years", chosen_by="static")
    log.add("answer_recorded", item_id="age_years", value=40, note="txt_00000000-0000-0000-0000-000000000001")
    state = engine.replay(log.events)
    evidence = state.answers["age_years"]["evidence"]
    assert {"kind": "note", "ref": "txt_00000000-0000-0000-0000-000000000001"} in evidence
    assert engine.replay(log.events) == state  # P15
