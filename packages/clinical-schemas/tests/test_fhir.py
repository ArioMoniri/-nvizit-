from __future__ import annotations

from typing import Any

from onvizit_schemas import (
    Evidence,
    NoteItem,
    NoteSection,
    NoteTiming,
    NoteTriage,
    PreVisitNote,
)
from onvizit_schemas.fhir import ITEM_SYSTEM, to_bundle, to_flag, to_observations, to_questionnaire_response


def ni(
    item_id: str, kind: str, value: Any, status: str = "answered", red: bool = False, tier: str = "T0"
) -> NoteItem:
    return NoteItem(
        item_id=item_id,
        label_tr=item_id.title(),
        kind=kind,
        tier=tier,
        red_flag=red,  # type: ignore[arg-type]
        status=status,
        value=value,
        value_tr=str(value),  # type: ignore[arg-type]
        evidence=[Evidence(kind="answer", ref="event:1")] if status == "answered" else [],
    )


def note(level: str = "RED") -> PreVisitNote:
    items = [
        ni("cp_rest_20", "yes_no", "yes", red=True),
        ni("bleed", "yes_no", "unknown", status="unknown", red=True),
        ni("radiation", "single_choice", "kol", tier="T2"),
        ni("features", "multi_choice", ["baski", "yanma"], tier="T2"),
        ni("severity", "scale", 7),
        ni("weight", "number", 72.5),
        ni("complaint", "free_text", "Göğsümde ağrı var"),
        ni("allergies", "free_text", None, status="skipped"),
        NoteItem(
            item_id="exercise",
            label_tr="Efor",
            kind="single_choice",
            tier="T2",
            red_flag=False,
            status="not_asked",
            value=None,
            value_tr="Sorulmadı",
        ),
    ]
    return PreVisitNote(
        session_id="0190-test",
        department="kardiyoloji",
        pack_id="kardiyoloji",
        pack_version="1.0.0",
        pack_hash="a" * 64,
        language="tr",
        sections=[NoteSection(section_id="complaint", title_tr="Şikâyetiniz", items=items)],
        triage=NoteTriage(
            level=level,
            rules_fired=["r_cp_rest"] if level == "RED" else [],  # type: ignore[arg-type]
            yellow_review=[],
            red_script_id="s_red" if level == "RED" else None,
        ),
        not_asked=["exercise"],
        timings=NoteTiming(
            started_at="2026-12-10T09:00:00Z",
            completed_at="2026-12-10T09:06:00Z",
            duration_s=360.0,
            questions_presented=9,
            questions_answered=8,
        ),
        generated_from_seq=40,
    )


def test_questionnaire_response_shape() -> None:
    qr = to_questionnaire_response(note(), subject_ref="Patient/p1")
    assert qr["resourceType"] == "QuestionnaireResponse"
    assert qr["status"] == "completed"
    assert qr["questionnaire"] == "urn:onvizit:pack:kardiyoloji|1.0.0"
    assert qr["subject"] == {"reference": "Patient/p1"}
    assert qr["authored"] == "2026-12-10T09:06:00Z"
    by_id = {i["linkId"]: i for i in qr["item"]}
    assert "exercise" not in by_id and "allergies" not in by_id  # unasked / skipped carry no answer
    assert by_id["cp_rest_20"]["answer"] == [{"valueCoding": {"system": "urn:onvizit:yes-no", "code": "yes"}}]
    assert by_id["bleed"]["answer"][0]["valueCoding"]["code"] == "unknown"
    assert by_id["radiation"]["answer"] == [
        {"valueCoding": {"system": "urn:onvizit:option:radiation", "code": "kol"}}
    ]
    assert [a["valueCoding"]["code"] for a in by_id["features"]["answer"]] == ["baski", "yanma"]
    assert by_id["severity"]["answer"] == [{"valueInteger": 7}]
    assert by_id["weight"]["answer"] == [{"valueDecimal": 72.5}]
    assert by_id["complaint"]["answer"] == [{"valueString": "Göğsümde ağrı var"}]


def test_in_progress_when_not_completed() -> None:
    n = note().model_copy(
        update={
            "timings": NoteTiming(
                started_at=None,
                completed_at=None,
                duration_s=None,
                questions_presented=0,
                questions_answered=0,
            )
        }
    )
    qr = to_questionnaire_response(n)
    assert qr["status"] == "in-progress"
    assert "subject" not in qr and "authored" not in qr


def test_observations_for_answered_red_flags_only() -> None:
    obs = to_observations(note(), subject_ref="Patient/p1")
    assert [o["code"]["coding"][0]["code"] for o in obs] == ["cp_rest_20", "bleed"]
    assert obs[0]["code"]["coding"][0]["system"] == ITEM_SYSTEM
    assert obs[0]["valueBoolean"] is True
    assert "valueBoolean" not in obs[1]
    assert obs[1]["dataAbsentReason"]["coding"][0]["code"] == "asked-unknown"
    assert obs[0]["status"] == "final" and obs[0]["subject"] == {"reference": "Patient/p1"}


def test_flag_only_for_yellow_or_red() -> None:
    assert to_flag(note("GREEN")) is None
    flag = to_flag(note("RED"), subject_ref="Patient/p1")
    assert flag is not None
    assert flag["resourceType"] == "Flag" and flag["status"] == "active"
    assert flag["code"]["coding"][0]["code"] == "RED"
    yellow = to_flag(note("YELLOW"))
    assert yellow is not None and "subject" not in yellow


def test_bundle_collects_everything() -> None:
    b = to_bundle(note(), subject_ref="Patient/p1")
    types = [e["resource"]["resourceType"] for e in b["entry"]]
    assert b["resourceType"] == "Bundle" and b["type"] == "collection"
    assert types == ["QuestionnaireResponse", "Observation", "Observation", "Flag"]
    assert [e["resource"]["resourceType"] for e in to_bundle(note("GREEN"))["entry"]] == [
        "QuestionnaireResponse",
        "Observation",
        "Observation",
    ]
