"""Summary projections: the patient-view summary and the clinician PreVisitNote (P9)."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from datetime import datetime
from typing import TYPE_CHECKING, Any

from onvizit_schemas import (
    NOT_ASKED_TR,
    NoteItem,
    NoteSection,
    NoteTiming,
    NoteTriage,
    PatientSummary,
    PreVisitNote,
)

from .compiler import CompiledPack
from .dsl import Item

if TYPE_CHECKING:
    from .engine import EngineState

__all__ = ["build_clinician_note", "build_patient_summary", "item_status", "render_value"]

_YES_NO_TR = {"yes": "Evet", "no": "Hayır", "unknown": "Bilmiyorum"}
_SKIPPED_TR = "Boş bırakıldı"


def _number_tr(v: float) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace(".", ",")


def render_value(item: Item, value: Any) -> str:
    """Patient-readable Turkish rendering of a confirmed value, from pack text only."""
    if value == "unknown":
        return _YES_NO_TR["unknown"]
    if item.kind == "yes_no":
        return _YES_NO_TR[value]
    options = {o.code: o.text_tr for o in item.options}
    if item.kind == "single_choice":
        return options[value]
    if item.kind == "multi_choice":
        return ", ".join(options[v] for v in value)
    if item.kind == "scale":
        return f"{_number_tr(value)} / {_number_tr(item.max)}" if item.max is not None else _number_tr(value)
    if item.kind == "number":
        return f"{_number_tr(value)} {item.unit.text_tr}" if item.unit else _number_tr(value)
    return str(value)


def item_status(item_id: str, answers: Mapping[str, Mapping[str, Any]], skipped: Collection[str]) -> str:
    if item_id in answers:
        return "unknown" if answers[item_id]["value"] == "unknown" else "answered"
    return "skipped" if item_id in skipped else "not_asked"


def _shown_items(
    pack: CompiledPack, active: Iterable[str], answers: Mapping[str, Any], skipped: Collection[str]
) -> list[str]:
    shown = set(active) | set(answers) | set(skipped)
    return [i for i in pack.item_order if i in shown]


def build_patient_summary(
    pack: CompiledPack,
    active: Iterable[str],
    answers: Mapping[str, Mapping[str, Any]],
    skipped: Collection[str],
    approved: Collection[str],
    level: str,
) -> dict[str, Any]:
    """PatientSummary shape from api.md, without ``clip_url`` and ``document_hash``."""
    shown = _shown_items(pack, active, answers, skipped)
    sections: list[dict[str, Any]] = []
    readback: list[str] = []
    for section in pack.sections:
        items = []
        for item_id in (i for i in shown if pack.items[i].section == section.id):
            item = pack.items[item_id]
            status = item_status(item_id, answers, skipped)
            if status in {"answered", "unknown"}:
                value_tr = render_value(item, answers[item_id]["value"])
                readback.append(f"{item.label_tr}: {value_tr}.")
            else:
                value_tr = _SKIPPED_TR if status == "skipped" else NOT_ASKED_TR
            evidence = list(answers[item_id]["evidence"]) if item_id in answers else []
            items.append(
                {
                    "item_id": item_id,
                    "label_tr": item.label_tr,
                    "value_tr": value_tr,
                    "status": status,
                    "evidence": evidence,
                }
            )
        if items:
            sections.append(
                {
                    "section_id": section.id,
                    "title_tr": section.title_tr,
                    "items": items,
                    "approved": section.id in approved,
                }
            )
    model = PatientSummary.model_validate(
        {
            "sections": sections,
            "readback_text_tr": " ".join(readback),
            "triage": {"level": level, "patient_text_tr": getattr(pack.triage_texts, level)},
        }
    )
    return model.model_dump(
        mode="json", exclude={"document_hash": True, "sections": {"__all__": {"clip_url"}}}
    )


def _parse(ts: str | None) -> datetime | None:
    return None if ts is None else datetime.fromisoformat(ts)


def build_clinician_note(pack: CompiledPack, state: EngineState, session_id: str | None) -> PreVisitNote:
    shown = _shown_items(pack, state.active_items, state.answers, state.skipped)
    sections: list[NoteSection] = []
    not_asked: list[str] = []
    for section in pack.sections:
        items: list[NoteItem] = []
        for item_id in (i for i in shown if pack.items[i].section == section.id):
            item = pack.items[item_id]
            status = item_status(item_id, state.answers, state.skipped)
            answer = state.answers.get(item_id)
            if status == "not_asked":
                not_asked.append(item_id)
            value_tr = (
                render_value(item, answer["value"])
                if answer is not None
                else _SKIPPED_TR
                if status == "skipped"
                else NOT_ASKED_TR
            )
            items.append(
                NoteItem.model_validate(
                    {
                        "item_id": item_id,
                        "label_tr": item.label_tr,
                        "kind": item.kind,
                        "tier": item.tier,
                        "red_flag": item.red_flag,
                        "status": status,
                        "value": answer["value"] if answer else None,
                        "value_tr": value_tr,
                        "evidence": answer["evidence"] if answer else [],
                    }
                )
            )
        if items:
            sections.append(NoteSection(section_id=section.id, title_tr=section.title_tr, items=items))
    started, completed = _parse(state.started_at), _parse(state.stopped_at)
    return PreVisitNote(
        session_id=session_id,
        department=pack.department_code,
        pack_id=pack.pack_id,
        pack_version=pack.version,
        pack_hash=pack.hash,
        language=state.language,
        sections=sections,
        triage=NoteTriage(
            level=state.triage["level"],
            rules_fired=list(state.triage["rules_fired"]),
            yellow_review=list(state.triage["yellow_review"]),
            red_script_id=state.red["script_id"] if state.red else None,
        ),
        not_asked=not_asked,
        timings=NoteTiming(
            started_at=state.started_at,
            completed_at=state.stopped_at,
            duration_s=(completed - started).total_seconds() if started and completed else None,
            questions_presented=len(state.presented),
            questions_answered=state.questions_answered,
        ),
        generated_from_seq=state.last_seq,
    )
