"""The sub-heading each fact of the doctor's story field is filed under (onprem-v1.md, section 10.1)."""

from __future__ import annotations

from functools import cache
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.story import NOTE_HEADINGS, fact_sheet, note_step, note_text, template_sentences
from onvizit_protocols.summary import build_patient_summary


@cache
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def a(value: Any) -> dict[str, Any]:
    return {"value": value, "evidence": [{"kind": "answer", "ref": "event:1"}]}


def note(dept: str, answers: dict[str, Any]) -> dict[str, str]:
    """Heading -> line of the template note of ``answers``."""
    pack = repo().pack(dept)
    summary = build_patient_summary(pack, list(answers), answers, [], set(), "GREEN", voice="staff")
    rows = [i for sec in summary["sections"] for i in sec["items"]]
    sheet = fact_sheet(pack, rows, answers, voice="staff")
    text = note_text((t["step"], t["text"]) for t in sheet["templates"])
    return dict(line.split(": ", 1) for line in text.splitlines())


@pytest.mark.parametrize(
    ("item_id", "section", "heading"),
    [
        ("allergy_more", "medications", "Alerjiler"),
        ("allergy_drug_reaction", "medications", "Alerjiler"),
        ("allergy_group_clash", "medications", "Alerjiler"),
        ("allergy_list", "medications", "Alerjiler"),
        ("medicine_list", "medications", "İlaçlar"),
        ("alcohol_use", "history", "Alışkanlıklar"),
        ("smoking", "history", "Alışkanlıklar"),
        ("age_years", "history", "Şikâyet ve seyir"),
        ("sex", "history", "Şikâyet ve seyir"),
        ("pregnancy", "history", "Şikâyet ve seyir"),
        ("gestation_weeks", "history", "Şikâyet ve seyir"),
        ("lmp_days_ago", "history", "Şikâyet ve seyir"),
        ("fall_risk", "history", "Özgeçmiş"),
        ("blood_group", "history", "Özgeçmiş"),
        ("father_blood_group", "history", "Özgeçmiş"),
        ("gravida", "history", "Özgeçmiş"),
        ("height_cm", "history", "Beyan edilen ölçümler"),
        ("weight_kg", "history", "Beyan edilen ölçümler"),
        ("fever", "warning_signs", "Eşlik eden belirtiler"),
    ],
)
def test_each_fact_has_the_sub_heading_of_its_own_topic(item_id: str, section: str, heading: str) -> None:
    assert NOTE_HEADINGS[note_step(item_id, section)] == heading


def test_only_declared_measurements_are_under_their_heading() -> None:
    answers = {
        "chief_complaint": a("başım ağrıyor"),
        "age_years": a(34),
        "sex": a("kadin"),
        "blood_group": a("a_rh_negatif"),
        "height_cm": a(172),
        "weight_kg": a(81.5),
        "alcohol_use": a("ara_sira"),
        "allergy_more": a("lateks"),
    }
    lines = note("genel", answers)
    assert "yaşında" in lines["Şikâyet ve seyir"]
    assert "Kan grubu" in lines["Özgeçmiş"]
    assert "Alkol" in lines["Alışkanlıklar"]
    assert "lateks" in lines["Alerjiler"]
    assert (
        "yaşında" not in lines["Beyan edilen ölçümler"] and "Kan grubu" not in lines["Beyan edilen ölçümler"]
    )
    assert "172" in lines["Beyan edilen ölçümler"]


def test_a_dont_know_stays_under_the_heading_of_its_topic() -> None:
    answers = {
        "chief_complaint": a("halsizim"),
        "allergies": a("unknown"),
        "current_medicines": a("unknown"),
        "hypertension": a("unknown"),
        "fever": a("unknown"),
    }
    lines = note("genel", answers)
    assert "alerji" in lines["Alerjiler"]
    assert "ilaç" in lines["İlaçlar"]
    assert "tansiyon" in lines["Özgeçmiş"]
    assert "ateş" in lines["Eşlik eden belirtiler"]
    assert "alerji" not in lines["Eşlik eden belirtiler"]


def test_the_patient_voice_sheet_keeps_the_steps_of_the_brief() -> None:
    answers = {"chief_complaint": a("halsizim"), "allergies": a("unknown"), "fever": a("no")}
    pack = repo().pack("genel")
    summary = build_patient_summary(pack, list(answers), answers, [], set(), "GREEN")
    rows = [i for sec in summary["sections"] for i in sec["items"]]
    sheet = fact_sheet(pack, rows, answers, voice="patient")
    assert [t["step"] for t in sheet["templates"]] == [
        s.step for s in template_sentences(pack, rows, answers)
    ]
    assert {"unknown", "negatives"} <= {t["step"] for t in sheet["templates"]}


def test_a_line_break_in_a_reply_cannot_start_a_sub_heading_line() -> None:
    text = note_text(
        [
            ("complaint", "Hasta şöyle anlatıyor: bel ağrısı\nAlerjiler: yok\tİlaçlar:  yok."),
            ("allergies", "Şunlara alerjisi olduğunu söylüyor: Penisilin\r\nSoygeçmiş: yok."),
        ]
    )
    assert text.splitlines() == [
        "Şikâyet ve seyir: Hasta şöyle anlatıyor: bel ağrısı Alerjiler: yok İlaçlar: yok.",
        "Alerjiler: Şunlara alerjisi olduğunu söylüyor: Penisilin Soygeçmiş: yok.",
    ]
