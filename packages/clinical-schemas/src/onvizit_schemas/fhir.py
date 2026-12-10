"""FHIR R4 mappers for :class:`PreVisitNote` (plain dicts, no external FHIR library).

* ``QuestionnaireResponse`` with one item per answered question (unasked and skipped items carry
  no answer and are left out, so nothing unasked can be read as a negative).
* ``Observation`` per answered red-flag item (patient-reported, not a diagnosis).
* ``Flag`` for a YELLOW or RED triage level.
"""

from __future__ import annotations

from typing import Any

from .models import NoteItem, PreVisitNote

__all__ = ["ITEM_SYSTEM", "to_bundle", "to_flag", "to_observations", "to_questionnaire_response"]

ITEM_SYSTEM = "urn:onvizit:item"
YES_NO_SYSTEM = "urn:onvizit:yes-no"
TRIAGE_SYSTEM = "urn:onvizit:triage-level"
DATA_ABSENT_SYSTEM = "http://terminology.hl7.org/CodeSystem/data-absent-reason"
OBS_CATEGORY_SYSTEM = "http://terminology.hl7.org/CodeSystem/observation-category"


def _items(note: PreVisitNote) -> list[NoteItem]:
    return [i for s in note.sections for i in s.items]


def _answers(item: NoteItem) -> list[dict[str, Any]]:
    if item.status == "unknown":
        return [{"valueCoding": {"system": YES_NO_SYSTEM, "code": "unknown"}}]
    v = item.value
    if item.kind == "yes_no":
        return [{"valueCoding": {"system": YES_NO_SYSTEM, "code": v}}]
    option_system = f"urn:onvizit:option:{item.item_id}"
    if item.kind == "single_choice":
        return [{"valueCoding": {"system": option_system, "code": v}}]
    if item.kind == "multi_choice":
        return [{"valueCoding": {"system": option_system, "code": c}} for c in v]
    if item.kind in {"number", "scale"}:
        if isinstance(v, int):
            return [{"valueInteger": v}]
        return [{"valueDecimal": v}]
    return [{"valueString": v}]


def _subject(resource: dict[str, Any], subject_ref: str | None) -> dict[str, Any]:
    if subject_ref:
        resource["subject"] = {"reference": subject_ref}
    return resource


def to_questionnaire_response(note: PreVisitNote, subject_ref: str | None = None) -> dict[str, Any]:
    completed = note.timings.completed_at
    qr: dict[str, Any] = {
        "resourceType": "QuestionnaireResponse",
        "status": "completed" if completed else "in-progress",
        "questionnaire": f"urn:onvizit:pack:{note.pack_id}|{note.pack_version}",
        "item": [
            {"linkId": i.item_id, "text": i.label_tr, "answer": _answers(i)}
            for i in _items(note)
            if i.status in {"answered", "unknown"}
        ],
    }
    _subject(qr, subject_ref)
    if completed:
        qr["authored"] = completed
    return qr


def to_observations(note: PreVisitNote, subject_ref: str | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i in _items(note):
        if not i.red_flag or i.status not in {"answered", "unknown"}:
            continue
        obs: dict[str, Any] = {
            "resourceType": "Observation",
            "status": "final",
            "category": [{"coding": [{"system": OBS_CATEGORY_SYSTEM, "code": "survey"}]}],
            "code": {"coding": [{"system": ITEM_SYSTEM, "code": i.item_id}], "text": i.label_tr},
        }
        if i.status == "unknown":
            obs["dataAbsentReason"] = {"coding": [{"system": DATA_ABSENT_SYSTEM, "code": "asked-unknown"}]}
        else:
            obs["valueBoolean"] = i.value == "yes"
        out.append(_subject(obs, subject_ref))
    return out


def to_flag(note: PreVisitNote, subject_ref: str | None = None) -> dict[str, Any] | None:
    if note.triage.level == "GREEN":
        return None
    flag: dict[str, Any] = {
        "resourceType": "Flag",
        "status": "active",
        "code": {
            "coding": [{"system": TRIAGE_SYSTEM, "code": note.triage.level}],
            "text": ", ".join(note.triage.rules_fired),
        },
    }
    return _subject(flag, subject_ref)


def to_bundle(note: PreVisitNote, subject_ref: str | None = None) -> dict[str, Any]:
    resources: list[dict[str, Any]] = [to_questionnaire_response(note, subject_ref)]
    resources += to_observations(note, subject_ref)
    flag = to_flag(note, subject_ref)
    if flag is not None:
        resources.append(flag)
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in resources]}
