from __future__ import annotations

import pytest
from pydantic import ValidationError

from onvizit_schemas import (
    Evidence,
    PatientSummary,
    SummaryItem,
    SummarySection,
    SummaryTriage,
    canonical_json,
)


def summary() -> PatientSummary:
    return PatientSummary(
        sections=[
            SummarySection(
                section_id="complaint",
                title_tr="Şikâyetiniz",
                items=[
                    SummaryItem(
                        item_id="cp",
                        label_tr="Göğüs ağrısı",
                        value_tr="Evet",
                        status="answered",
                        evidence=[Evidence(kind="answer", ref="event:7")],
                    ),
                    SummaryItem(item_id="rad", label_tr="Yayılma", value_tr="Sorulmadı", status="not_asked"),
                ],
            )
        ],
        readback_text_tr="Göğüs ağrısı: Evet.",
        triage=SummaryTriage(level="GREEN", patient_text_tr="Teşekkür ederiz."),
    )


def test_summary_round_trip_and_hash_excludes_volatile_fields() -> None:
    s = summary()
    again = PatientSummary.model_validate_json(s.model_dump_json())
    assert again == s
    h = s.compute_document_hash()
    assert len(h) == 64
    with_url = s.model_copy(update={"document_hash": h})
    with_url.sections[0].clip_url = "/api/v1/clips/abc.mp3"
    assert with_url.compute_document_hash() == h


def test_hash_changes_with_content() -> None:
    s = summary()
    t = s.model_copy(deep=True)
    t.sections[0].items[0].value_tr = "Hayır"
    assert t.compute_document_hash() != s.compute_document_hash()


def test_status_and_kind_are_closed_sets() -> None:
    with pytest.raises(ValidationError):
        SummaryItem(item_id="x", label_tr="x", value_tr="", status="negative")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        Evidence(kind="guess", ref="x")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        SummaryTriage(level="ORANGE", patient_text_tr="x")  # type: ignore[arg-type]


def test_canonical_json_is_sorted_and_compact() -> None:
    assert canonical_json({"b": 1, "a": "ş"}) == '{"a":"ş","b":1}'


def test_not_asked_item_cannot_carry_a_value() -> None:
    with pytest.raises(ValidationError, match="not_asked"):
        SummaryItem(item_id="x", label_tr="x", value_tr="Hayır", status="not_asked", evidence=[])


@pytest.mark.parametrize("language", ["tr", "en", "ar", "ru"])
def test_not_asked_text_exists_per_language(language: str) -> None:
    from onvizit_schemas import NOT_ASKED

    item = SummaryItem(item_id="x", label_tr="L", value_tr=NOT_ASKED[language], status="not_asked")
    assert item.value_tr == NOT_ASKED[language]


def test_not_asked_rejects_a_negative_in_any_language() -> None:
    with pytest.raises(ValidationError):
        SummaryItem(item_id="x", label_tr="L", value_tr="No", status="not_asked")


def test_told_unconfirmed_is_a_status() -> None:
    item = SummaryItem(
        item_id="htn",
        label_tr="Yüksek tansiyon",
        value_tr="Hasta anlattı (doğrulanmadı): Evet",
        status="told_unconfirmed",
    )
    assert item.status == "told_unconfirmed"
