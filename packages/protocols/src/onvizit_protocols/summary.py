"""Summary projection: the patient-view summary (P9)."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import Any

from onvizit_schemas import NOT_ASKED, PatientSummary

from .compiler import CompiledPack
from .dsl import Item
from .i18n import LocalizedPack

__all__ = ["YES_NO_TEXT", "build_patient_summary", "item_status", "render_value"]

#: Read-back words per patient language (non-Turkish entries are drafts, see content/packs/README.md).
YES_NO_TEXT = {
    "tr": {"yes": "Evet", "no": "Hayır", "unknown": "Bilmiyorum"},
    "en": {"yes": "Yes", "no": "No", "unknown": "I don't know"},
    "ar": {"yes": "نعم", "no": "لا", "unknown": "لا أعرف"},
    "ru": {"yes": "Да", "no": "Нет", "unknown": "Не знаю"},
}
SKIPPED_TEXT = {"tr": "Boş bırakıldı", "en": "Left blank", "ar": "تُرك دون إجابة", "ru": "Без ответа"}
_DECIMAL_COMMA = frozenset({"tr", "ru"})


def _number(v: float, language: str) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).replace(".", ",") if language in _DECIMAL_COMMA else str(v)


def render_value(item: Item, value: Any, localized: LocalizedPack | None = None) -> str:
    """Patient-readable rendering of a confirmed value, from pack (or pack translation) text only."""
    lang = localized.language if localized is not None else "tr"
    words = YES_NO_TEXT[lang]
    if value == "unknown":
        return words["unknown"]
    if item.kind == "yes_no":
        return words[value]
    options = (
        localized.options[item.id] if localized is not None else {o.code: o.text_tr for o in item.options}
    )
    if item.kind == "single_choice":
        return options[value]
    if item.kind == "multi_choice":
        return ", ".join(options[v] for v in value)
    if item.kind == "scale":
        if item.max is None:
            return _number(value, lang)
        return f"{_number(value, lang)} / {_number(item.max, lang)}"
    if item.kind == "number":
        unit = (localized.units.get(item.id) if localized is not None else None) or (
            item.unit.text_tr if item.unit else None
        )
        return f"{_number(value, lang)} {unit}" if unit else _number(value, lang)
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
    localized: LocalizedPack | None = None,
) -> dict[str, Any]:
    """PatientSummary shape from api.md, without ``clip_url`` and ``document_hash``.

    With ``localized`` every text (labels, values, titles, read-back, triage text) is in that
    language under the same keys; statuses, ids and evidence are language independent."""
    lang = localized.language if localized is not None else "tr"
    shown = _shown_items(pack, active, answers, skipped)
    sections: list[dict[str, Any]] = []
    readback: list[str] = []
    for section in pack.sections:
        items = []
        for item_id in (i for i in shown if pack.items[i].section == section.id):
            item = pack.items[item_id]
            status = item_status(item_id, answers, skipped)
            label = localized.labels[item_id] if localized is not None else item.label_tr
            if status in {"answered", "unknown"}:
                value_tr = render_value(item, answers[item_id]["value"], localized)
                readback.append(f"{label}: {value_tr}.")
            else:
                value_tr = SKIPPED_TEXT[lang] if status == "skipped" else NOT_ASKED[lang]
            evidence = list(answers[item_id]["evidence"]) if item_id in answers else []
            items.append(
                {
                    "item_id": item_id,
                    "label_tr": label,
                    "value_tr": value_tr,
                    "status": status,
                    "evidence": evidence,
                }
            )
        if items:
            sections.append(
                {
                    "section_id": section.id,
                    "title_tr": localized.sections[section.id] if localized is not None else section.title_tr,
                    "items": items,
                    "approved": section.id in approved,
                }
            )
    model = PatientSummary.model_validate(
        {
            "sections": sections,
            "readback_text_tr": " ".join(readback),
            "triage": {
                "level": level,
                "patient_text_tr": localized.triage_texts[level]
                if localized is not None
                else getattr(pack.triage_texts, level),
            },
        }
    )
    return model.model_dump(
        mode="json", exclude={"document_hash": True, "sections": {"__all__": {"clip_url"}}}
    )
