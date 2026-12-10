from __future__ import annotations

import pytest
from pydantic import ValidationError

from onvizit_schemas import (
    Evidence,
    NoteItem,
    NoteSection,
    NoteTiming,
    NoteTriage,
    PatientSummary,
    PreVisitNote,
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
        triage=SummaryTriage(level="GREEN", patient_text_tr="Bilgileriniz doktorunuza iletilecek."),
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


def test_previsit_note_not_asked_must_match_items() -> None:
    item = NoteItem(
        item_id="rad",
        label_tr="Yayılma",
        kind="single_choice",
        tier="T2",
        red_flag=False,
        status="not_asked",
        value=None,
        value_tr="Sorulmadı",
    )
    base = dict(
        department="kardiyoloji",
        pack_id="kardiyoloji",
        pack_version="1.0.0",
        pack_hash="0" * 64,
        language="tr",
        sections=[NoteSection(section_id="details", title_tr="Ayrıntılar", items=[item])],
        triage=NoteTriage(level="GREEN", rules_fired=[], yellow_review=[]),
        timings=NoteTiming(
            started_at=None, completed_at=None, duration_s=None, questions_presented=0, questions_answered=0
        ),
        generated_from_seq=3,
    )
    note = PreVisitNote(**base, not_asked=["rad"])  # type: ignore[arg-type]
    assert note.not_asked == ["rad"]
    with pytest.raises(ValidationError, match="not_asked"):
        PreVisitNote(**base, not_asked=[])  # type: ignore[arg-type]


def test_not_asked_item_cannot_carry_a_value() -> None:
    with pytest.raises(ValidationError, match="not_asked"):
        NoteItem(
            item_id="rad",
            label_tr="Yayılma",
            kind="yes_no",
            tier="T2",
            red_flag=False,
            status="not_asked",
            value="no",
            value_tr="Hayır",
        )
    with pytest.raises(ValidationError, match="not_asked"):
        SummaryItem(item_id="x", label_tr="x", value_tr="Hayır", status="not_asked", evidence=[])
