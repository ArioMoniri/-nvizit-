"""A visit written with the general map ``muayene-2`` (decision 140, signoff-r31-forms.md): the history
topics, "Diğer" with a pain-site description and the body-map regions, the fall-risk field and the follow-up
answers in the story, end to end through ``previsit_output.build`` and the row's write.

Made-up answers and synthetic identities only."""

from __future__ import annotations

import datetime as dt
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from onvizit_protocols import form_map, previsit

from onvizit_api import previsit_output
from onvizit_api import previsit_store as store
from onvizit_api.model_text import KINDS, for_record, local_template
from tests.test_previsit_output import DAY, _bound, _write, packs, sm  # noqa: F401 - the shared helpers and fixture

ROOT = Path(__file__).resolve().parents[3]
WRITTEN = dt.datetime(2026, 12, 19, 9, 41, 10, tzinfo=dt.UTC)
IDENTIFIERS = ["Deneme Hasta-031", "P-000031"]
ANSWERS: dict[str, Any] = {
    "chief_complaint": "Göğsümde ağrı var",
    "onset": "few_days",
    "onset_amount": 3,
    "onset_unit": "gun",
    "pain_present": "yes",
    "pain_score": 5,
    "pain_sites": ["gogus", "diger"],
    "allergies": "yes",
    "allergy_list": "penisilin",
    "current_medicines": "yes",
    "medicine_list": "ramipril",
    "previous_surgery": "yes",
    "surgery_list": "apandisit",
    "smoking": "current",
    "alcohol_use": "ara_sira",
    "fall_risk": ["hicbiri"],
    "diabetes": "no",
}
FOLLOWUP = {
    "id": "fu-1",
    "text": "Kullandığınız tansiyon ilacının adını söyleyebilir misiniz?",
    "text_sha256": "6b1f0c2d3e4a5b6c7d8e9f0a1b2c3d4e5f60718293a4b5c6d7e8f9a0b1c2d3e4",
    "fact_ids": ["current_medicines", "medicine_list"],
    "answer": "Ramipril 5 mg, numaram P-000031.",
    "asked_at": "2026-12-19T09:31:20+03:00",
    "validator": "followup-guard.v1",
}


@cache
def draft() -> form_map.FieldMap:
    return form_map.load(ROOT / "content" / "forms" / "muayene.yaml")


def made(field_map: form_map.FieldMap | None = None, **changes: Any) -> previsit_output.Output:
    department = changes.pop("department", "dahiliye")
    pack = packs().pack(department)
    answers = {
        item: {"value": value, "source": "answer", "evidence": [{"kind": "answer", "ref": "event:1"}]}
        for item, value in (ANSWERS | changes.pop("answers", {})).items()
    }
    said = changes.pop("said", "kuyruk sokumu")
    if said:
        answers["pain_sites"]["evidence"].append({"kind": "note", "ref": said})
    sheets = previsit.sheets(pack, answers, active=list(answers))
    texts = {
        kind: for_record(kind, local_template(kind, getattr(sheets, kind), IDENTIFIERS), IDENTIFIERS)
        for kind in KINDS
    }
    return previsit_output.build(
        pack=pack,
        field_map=field_map or draft(),
        answers=answers,
        sheets=sheets,
        texts=texts,
        visit_date=DAY,
        written_at=WRITTEN,
        requested_department=department,
        identifiers=IDENTIFIERS,
        followups=changes.pop("followups", [FOLLOWUP]),
        **changes,
    )


def test_a_visit_on_muayene_2_fills_the_history_the_pain_site_other_and_the_fall_risk() -> None:
    out = made()
    content = out.content
    assert content["form_map_version"] == "muayene-2"
    history = content["_onvizit"]["history"]
    assert set(history) == {"allergies", "medicines", "surgeries", "smoking", "alcohol"}
    assert "penisilin" in history["allergies"] and "ramipril" in history["medicines"]
    assert "apandisit" in history["surgeries"]
    assert history["smoking"] == "Sigara içtiğini belirtiyor."
    assert history["alcohol"] and all("\n" not in text for text in history.values())
    exam = content["ExaminationNoteForm"]
    assert exam["281008_LS"] == "2" and "281008_LS" not in content["_onvizit"]["unfilled_required"]
    assert content["_onvizit"]["sources"]["281008_LS"] == {"item": "fall_risk", "status": "answered"}
    assert (exam["4231_LM"], exam["4231_LM_D"]) == (["5", "999"], "kuyruk sokumu")
    story = content["frmnewcomplaint"]["9900_TC"]
    # Every history sentence stays in the story too.
    for text in history.values():
        assert text in story
    assert previsit.problems(content, draft(), visit_date=DAY) == []


def test_a_follow_up_answer_is_in_the_story_under_its_heading_scrubbed_with_its_dose_kept() -> None:
    story = made().content["frmnewcomplaint"]["9900_TC"]
    line = next(line for line in story.splitlines() if line.startswith("İlaçlar: "))
    assert line.endswith(
        "Ek soru: Kullandığınız tansiyon ilacının adını söyleyebilir misiniz? "
        "Ramipril 5 mg, numaram [KİMLİK]."
    )
    assert "P-000031" not in story


def test_tapped_body_map_regions_fill_the_pain_site_field() -> None:
    out = made(answers={"pain_sites": ["gogus"]}, regions={"pain_sites": ["kulak_sag", "gogus_orta"]})
    exam = out.content["ExaminationNoteForm"]
    assert exam["4231_LM"] == ["5", "999"] and exam["4231_LM_D"].startswith("Sağ kulak")


def test_the_muayene_1_rules_write_the_same_visit_as_before() -> None:
    signed = form_map.load(ROOT / "packages" / "protocols" / "tests" / "fixtures" / "muayene_map.draft.yaml")
    out = made(signed, regions={"pain_sites": ["kulak_sag"]})
    content = out.content
    assert content["form_map_version"] == "muayene-draft-1" and "history" not in content["_onvizit"]
    exam = content["ExaminationNoteForm"]
    assert exam["281008_LS"] == "" and (exam["4231_LM"], exam["4231_LM_D"]) == (["5", "999"], "kuyruk sokumu")
    assert "Ek soru" not in content["frmnewcomplaint"]["9900_TC"]


def test_a_follow_up_without_an_answer_or_of_an_unknown_fact_files_safely() -> None:
    blank = {**FOLLOWUP, "answer": None}
    other = {**FOLLOWUP, "fact_ids": ["not_in_pack"], "answer": "Dün başladı."}
    story = made(followups=[blank, other]).content["frmnewcomplaint"]["9900_TC"]
    assert "Eşlik eden belirtiler: " in story and "Ek soru: Kullandığınız" in story
    assert story.count("Ek soru:") == 1


@pytest.mark.integration
async def test_a_muayene_2_row_is_written(sm) -> None:  # noqa: F811
    previsit_id, session_id = await _bound(sm)
    out = made()
    result = await _write(sm, previsit_id, session_id, out, draft(), approved_at=None)
    assert result.revision == 1
    async with sm() as db:
        row = await store.read(db, previsit_id)
    assert row.content_json["_onvizit"]["history"] == out.content["_onvizit"]["history"]
    assert row.content_json["ExaminationNoteForm"]["281008_LS"] == "2"


def test_the_owners_example_visit_end_to_end() -> None:
    """The owner's example row (kadin_dogum, written with muayene-1: `281008_LS` empty, `4231_LM` ["7"] with
    "Alt karın", the history only in the story), the same answers on muayene-2 (made-up words)."""
    out = made(
        department="kadin_dogum",
        said="",
        followups=[],
        answers={
            "chief_complaint": "İki gündür kasıklarımda kramp gibi ağrı var",
            "pain_sites": ["alt_karin"],
            "pain_score": 4,
            "surgery_list": "sezaryen",
            "medicine_list": "folik asit",
            "smoking": "never",
            "alcohol_use": "hic",
            "fall_risk": ["hicbiri"],
        },
    )
    content = out.content
    exam = content["ExaminationNoteForm"]
    assert exam["281008_LS"] == "2" and "281008_LS" not in content["_onvizit"]["unfilled_required"]
    assert (exam["4231_LM"], exam["4231_LM_D"]) == (["7", "999"], "Alt karın")
    history = content["_onvizit"]["history"]
    assert "sezaryen" in history["surgeries"] and "folik asit" in history["medicines"]
    assert "penisilin" in history["allergies"] and history["smoking"] and history["alcohol"]
    story = content["frmnewcomplaint"]["9900_TC"]
    assert all(text in story for text in history.values())
    assert previsit.problems(content, draft(), visit_date=DAY) == []
