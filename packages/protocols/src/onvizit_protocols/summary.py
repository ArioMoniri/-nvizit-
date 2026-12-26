"""Summary projection: the patient-view summary (P9)."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from onvizit_schemas import NOT_ASKED, PatientSummary

from .compiler import CompiledPack
from .dsl import Item
from .i18n import LocalizedPack
from .plurals import unit_word
from .story import AGO as _AGO
from .story import TEMPLATES as _TEMPLATES
from .story import ago, brief_text, story_text

__all__ = [
    "COLLECTED_STATUSES",
    "TOLD_PATIENT_TEXT",
    "TOLD_UNCONFIRMED_TEXT",
    "YES_NO_TEXT",
    "build_collected",
    "build_patient_summary",
    "brief_with_list_rows",
    "composed_value",
    "condition_list_shown",
    "item_status",
    "readback_gaps",
    "readback_text",
    "render_value",
    "told_from_pending",
    "told_related_from_pending",
]

#: Read-back words per patient language (non-Turkish entries: see content/packs/README.md).
YES_NO_TEXT = {
    "tr": {"yes": "Evet", "no": "Hayır", "unknown": "Bilmiyorum"},
    "en": {"yes": "Yes", "no": "No", "unknown": "I don't know"},
    "ar": {"yes": "نعم", "no": "لا", "unknown": "لا أعرف"},
    "ru": {"yes": "Да", "no": "Нет", "unknown": "Не знаю"},
}
SKIPPED_TEXT = {"tr": "Boş bırakıldı", "en": "Left blank", "ar": "تُرك دون إجابة", "ru": "Без ответа"}
#: Staff/clinician label (never patient-facing) for a fact the patient told but has not confirmed yet
#: (Turkish text signed, pack SIGNOFF.md revision 7, D14).
#: Staff read Turkish; the English entry is for tests and logs. Other languages fall back to Turkish.
TOLD_UNCONFIRMED_TEXT = {"tr": "Hasta anlattı (doğrulanmadı)", "en": "Told by the patient (not confirmed)"}
#: Patient-facing prefix of a fact the patient told (story or reply) but has not confirmed, on the
#: patient's own summary (sim review r8 F2: such an item is never "Sorulmadı"). Signed in all four languages
#: by Vivax Teknoloji on 2026-12-12 on the clinical owner's instruction (content/packs/SIGNOFF.md). Never in
#: the read-back, never a confirmed answer.
TOLD_PATIENT_TEXT = {
    "tr": "Anlattınız, kontrol edilmedi",
    "en": "You told us; not checked",
    "ar": "ذكرتم ذلك، ولم يُتحقق منه",
    "ru": "Вы рассказали, не проверено",
}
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
        # The unit agrees with the number ("2 дня", "3 أيام", "1 day"): the signed word's own forms.
        return f"{_number(value, lang)} {unit_word(unit, value, lang)}" if unit else _number(value, lang)
    if isinstance(value, str) and "," in value:
        # 12-24 demo review (C-FORM v1.0.1): a list answered "Bilmiyorum" and then added to ("Başka
        # alerjiniz var mı?" → "Gluten") was stored as "unknown, Gluten"; the code is never shown.
        parts = [p for p in value.split(",") if p.strip().casefold() != "unknown"]
        return ",".join(parts).strip() or words["unknown"]
    return str(value)


_WEEKS_DAYS = {
    "tr": "{w} hafta, {d} gün önce",
    "en": "{w} weeks and {d} days ago",
    "ar": "قبل {w} أسبوع و{d} يوم",
    "ru": "{w} нед. {d} дн. назад",
}
_BMI = {
    "tr": "VKİ {b}, beyan",
    "en": "BMI {b}, as told",
    "ar": "مؤشر كتلة الجسم {b}، حسب القول",
    "ru": "ИМТ {b}, со слов",
}


def _value(answers: Mapping[str, Mapping[str, Any]], item_id: str) -> Any:
    v = answers.get(item_id, {}).get("value")
    return None if v in (None, "unknown") else v


_UNIT_DAYS = {"gun": 1, "hafta": 7, "ay": 30, "yil": 365}


def _onset_bucket(days: float) -> str:
    """The ``onset`` code of a duration (``understand.ONSET_RULE``)."""
    if days < 1:
        return "today"
    if days < 2:
        return "yesterday"  # pack revision 17 (sign-off item 10)
    if days < 7:
        return "few_days"
    return "weeks" if days < 28 else "months"


def composed_value(
    item_id: str, rendered: str, answers: Mapping[str, Mapping[str, Any]], language: str
) -> str:
    """Values read together with another answer: "3 gün önce", "6 hafta, 2 gün önce", weight with BMI.

    The onset itself reads "2 ay önce" rather than its bucket when the same answer recorded its amount
    and unit and they fall in that bucket (sim review r3 M3; display only, nothing else is filled)."""
    if item_id == "onset" and (n := _value(answers, "onset_amount")) is not None:
        unit = _value(answers, "onset_unit")
        code = _value(answers, "onset")
        if unit in _AGO[language] and code == _onset_bucket(float(n) * _UNIT_DAYS[unit]):
            return ago(language, unit, n)
    if item_id == "onset_amount" and (n := _value(answers, "onset_amount")) is not None:
        unit = _value(answers, "onset_unit")
        if unit in _AGO[language]:
            return ago(language, unit, n)
    if item_id == "lmp_days_ago" and (n := _value(answers, "lmp_days_ago")) is not None:
        days = int(n)
        return _WEEKS_DAYS[language].format(w=days // 7, d=days % 7)
    if item_id == "weight_kg":
        weight, height = _value(answers, "weight_kg"), _value(answers, "height_cm")
        if weight is not None and height:
            bmi = round(float(weight) / (float(height) / 100) ** 2, 1)
            return f"{rendered} ({_BMI[language].format(b=_number(bmi, language))})"
    return rendered


#: Sim review r17 M7: staff-only wording (never shown to the patient) of a severity whose worst moment,
#: stated in the same reply (``severity_peak``), is higher than now.
_SEVERITY_NOW_PEAK = {"tr": "Şu an {now}/10, en kötü {peak}/10", "en": "Now {now}/10, at worst {peak}/10"}


def staff_severity(item_id: str, answers: Mapping[str, Mapping[str, Any]], language: str) -> str | None:
    """Sim review r17 M7: the staff row of ``severity`` when ``severity_peak`` is higher: "Şu an 0/10, en
    kötü 7/10" (an episodic complaint, "şimdi yok ama merdivende 6 7 olur"). None otherwise (the row
    reads as rendered). Staff voice only: the patient's rows and read-back keep the signed wording."""
    if item_id != "severity" or language not in _SEVERITY_NOW_PEAK:
        return None
    now, peak = _value(answers, "severity"), _value(answers, "severity_peak")
    numbers = all(isinstance(v, int | float) and not isinstance(v, bool) for v in (now, peak))
    if not numbers or float(peak) <= float(now):
        return None
    return _SEVERITY_NOW_PEAK[language].format(now=_number(now, language), peak=_number(peak, language))


#: Read-back lines another line already says (sim review r8 F15; display only, every item stays in its
#: section): the onset's unit and amount once the onset line reads "3 gün önce"; the unit once the amount
#: line does. ``pain_location`` is read in the ``pain_sites`` line when both are answered.
_ONSET_PARTS = ("onset_unit", "onset_amount")


def readback_text(rows: Iterable[Mapping[str, Any]]) -> str:
    """The read-back paragraph from summary rows (``item_id``, ``label_tr``, ``value_tr``, ``status``):
    "<label>: <value>." for each answered (or "Bilmiyorum") row, in order, without the lines another
    line already says (sim review r8 F15). Never drops a red flag's line: only the onset parts and
    ``pain_location`` are folded, and only into a line that is shown."""
    shown = [
        r
        for r in rows
        if r.get("status") in {"answered", "unknown"} and r.get("label_tr") and r.get("value_tr")
    ]
    by_id = {str(r.get("item_id")): r for r in shown}
    skip: set[str] = set()
    onset, amount = by_id.get("onset"), by_id.get("onset_amount")
    if onset is not None and onset.get("status") == "answered" and amount is not None:
        # The onset line reads the amount itself ("3 gün önce") when it carries the same text.
        if amount.get("status") == "answered" and str(amount["value_tr"]) == str(onset["value_tr"]):
            skip.update(_ONSET_PARTS)
    if amount is not None and amount.get("status") == "answered" and "onset_unit" in by_id:
        skip.add("onset_unit")
    merged: dict[str, str] = {}
    sites, location = by_id.get("pain_sites"), by_id.get("pain_location")
    if sites is not None and location is not None and location.get("status") == "answered":
        if sites.get("status") == "answered":
            words = [p.strip() for p in str(sites["value_tr"]).split(",")]
            extra = str(location["value_tr"]).strip()
            # Sim review r14 m14: "Diz" beside "Sağ diz" says the same site again.
            said = {x.casefold() for w in words for x in [w, *w.split()]}
            if extra.casefold() not in said:
                merged["pain_sites"] = f"{sites['value_tr']}, {extra}"
            skip.add("pain_location")
    # Sim review r14 m14: the pain score derived from the same severity says the same number again.
    severity, score = by_id.get("severity"), by_id.get("pain_score")
    if (
        severity is not None
        and score is not None
        and severity.get("status") == score.get("status") == "answered"
        and str(severity["value_tr"]) == str(score["value_tr"])
    ):
        skip.add("pain_score")
    lines = []
    for r in shown:
        item_id = str(r.get("item_id"))
        if item_id in skip:
            continue
        # Sim review r14 m14: the patient's own closing stop is the line's ("merdivende.." never).
        value = _LINE_END.sub("", str(merged.get(item_id, r["value_tr"])))
        lines.append(f"{r['label_tr']}: {value}.")
    return " ".join(lines)


_LINE_END = re.compile(r"[\s.]+$")


def item_status(
    item_id: str,
    answers: Mapping[str, Mapping[str, Any]],
    skipped: Collection[str],
    told: Mapping[str, Any] | None = None,
) -> str:
    if item_id in answers:
        return "unknown" if answers[item_id]["value"] == "unknown" else "answered"
    if item_id in skipped:
        return "skipped"
    return "told_unconfirmed" if told and item_id in told else "not_asked"


def told_from_pending(pending: Iterable[Any]) -> dict[str, Any]:
    """``{item_id: value}`` of the facts still awaiting the patient's confirmation (the engine state's
    ``pending_confirmations``); the last fact per item wins. Input for the staff view only."""
    out: dict[str, Any] = {}
    for f in pending:
        if isinstance(f, Mapping) and isinstance(f.get("item_id"), str) and "value" in f:
            out[f["item_id"]] = f["value"]
    return out


def told_related_from_pending(pending: Iterable[Any]) -> dict[str, dict[str, Any]]:
    """``{item_id: {derived item: value}}`` of the durations the told facts' own clauses stated (the
    engine's ``shown_related``; sim review r9 m6), the last fact per item winning. Display only."""
    out: dict[str, dict[str, Any]] = {}
    for f in pending:
        if not isinstance(f, Mapping) or not isinstance(f.get("item_id"), str):
            continue
        rows = f.get("shown_related") or f.get("related") or []
        out[f["item_id"]] = {
            str(r["item_id"]): r.get("value")
            for r in rows
            if isinstance(r, Mapping) and isinstance(r.get("item_id"), str)
        }
    return out


def _told_shown(
    item: Item,
    value: Any,
    localized: LocalizedPack | None,
    lang: str,
    related: Mapping[str, Any] | None = None,
) -> str | None:
    """A told fact's value as shown (no marker), or None when it cannot be rendered."""
    try:
        shown = render_value(item, value, localized)
    except (KeyError, TypeError, ValueError):
        return None
    if related:
        # Sim review r9 m6: the amount and unit the story said ("3 haftadır") read "3 hafta önce",
        # never only the bucket "Birkaç hafta önce"; the same rule as a confirmed answer's line.
        answers = {item.id: {"value": value}, **{i: {"value": v} for i, v in related.items()}}
        shown = composed_value(item.id, shown, answers, lang if lang in _AGO else "tr")
    return shown


def _shown_items(
    pack: CompiledPack,
    active: Iterable[str],
    answers: Mapping[str, Any],
    skipped: Collection[str],
    told: Collection[str] = (),
) -> list[str]:
    shown = set(active) | set(answers) | set(skipped) | set(told)
    return [i for i in pack.item_order if i in shown]


def readback_gaps(language: str) -> list[str]:
    """The signed read-back template lines (patient voice) with no wording in ``language``: what its read-back
    could not say in the patient's own language. Empty for a language the read-back covers whole. Nothing
    falls back to Turkish: the startup gate refuses a booth language with a gap
    (``onvizit_api.languages.check_startup``)."""
    from . import story

    tables: dict[str, Mapping[str, Any]] = {
        "story.TEMPLATES.patient": story.TEMPLATES["patient"],
        "story.CHILD_TEMPLATES.patient": story.CHILD_TEMPLATES["patient"],
        "story.AGO": story.AGO,
        "story.MED_LABELS": story.MED_LABELS,
        "story.MED_CLAUSES": story.MED_CLAUSES,
        "story._AND": story._AND,
        "summary.YES_NO_TEXT": YES_NO_TEXT,
        "summary.NOT_ASKED": NOT_ASKED,
        "summary.SKIPPED_TEXT": SKIPPED_TEXT,
        "summary.TOLD_PATIENT_TEXT": TOLD_PATIENT_TEXT,
        "summary._WEEKS_DAYS": _WEEKS_DAYS,
        "summary._BMI": _BMI,
    }
    gaps: list[str] = []
    for name, by_language in tables.items():
        turkish, own = by_language.get("tr"), by_language.get(language)
        if own is None:
            gaps.append(f"{name}: no {language} wording")
        elif isinstance(turkish, Mapping) and isinstance(own, Mapping):
            gaps += [f"{name}.{key}: no {language} wording" for key in sorted(set(turkish) - set(own))]
    return gaps


def build_patient_summary(
    pack: CompiledPack,
    active: Iterable[str],
    answers: Mapping[str, Mapping[str, Any]],
    skipped: Collection[str],
    approved: Collection[str],
    level: str,
    localized: LocalizedPack | None = None,
    told: Mapping[str, Any] | None = None,
    told_label: Mapping[str, str] = TOLD_UNCONFIRMED_TEXT,
    told_related: Mapping[str, Mapping[str, Any]] | None = None,
    voice: str = "patient",
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    said: Mapping[str, str] | None = None,
    contradicted: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """PatientSummary shape from api.md, without ``clip_url`` and ``document_hash``.

    With ``localized`` every text (labels, values, titles, read-back, triage text) is in that
    language under the same keys; statuses, ids and evidence are language independent.

    ``told``: ``{item_id: value}`` of facts the patient told but has not confirmed
    (``told_from_pending``). An item with no confirmed answer then shows ``told_unconfirmed`` with
    "<told_label>: <value>" instead of "Sorulmadı": the staff view's "Hasta anlattı (doğrulanmadı)"
    (default), the patient's own summary :data:`TOLD_PATIENT_TEXT` (sim review r8 F2). Told facts are
    never part of the patient's read-back and carry no evidence: they are not confirmed answers.
    ``told_related`` (``told_related_from_pending``): the duration a told onset's own clause stated,
    shown in its line ("3 hafta önce", sim review r9 m6).

    ``readback_text_tr`` in ``voice`` ``patient`` is the brief history of today's visit the patient reads
    and signs (:func:`~onvizit_protocols.story.brief_text`, owner report 2026-12; told facts never in
    it); in ``staff`` the story brief (:func:`~onvizit_protocols.story.story_text`,
    (third person; told facts read last in one sentence marked unconfirmed). ``lists``: the entries recorded
    with list answers (``{item_id: entries}``), read by the story brief only. ``said`` (staff voice, sim
    review r30 T5): ``{item_id: "Hastanın sözleri: orta"}`` of "Bilmiyorum" answers a verbal word was said
    to, read by the staff story brief in place of "does not know"
    (:func:`~onvizit_protocols.story.story_text`)."""
    lang = localized.language if localized is not None else "tr"
    told_shown: dict[str, str] = {}
    told_text: dict[str, str] = {}
    for item_id, value in (told or {}).items():
        if item_id in pack.items and item_id not in answers and item_id not in skipped:
            stated = (told_related or {}).get(item_id)
            shown_value = _told_shown(pack.items[item_id], value, localized, lang, stated)
            if shown_value is not None:
                told_shown[item_id] = shown_value
                told_text[item_id] = f"{told_label.get(lang, told_label['tr'])}: {shown_value}"
    shown = _shown_items(pack, active, answers, skipped, told_text)
    if voice != "staff":
        # Pack revision 15: a staff-only context item (the allergy-group check) is never shown, read back
        # or signed by the patient (a patient-facing warning would be advice).
        shown = [i for i in shown if not pack.items[i].staff_only]
    sections: list[dict[str, Any]] = []
    for section in pack.sections:
        items = []
        for item_id in (i for i in shown if pack.items[i].section == section.id):
            item = pack.items[item_id]
            status = item_status(item_id, answers, skipped, told_text)
            label = localized.labels[item_id] if localized is not None else item.label_tr
            if status in {"answered", "unknown"}:
                value_tr = composed_value(
                    item_id, render_value(item, answers[item_id]["value"], localized), answers, lang
                )
                if voice == "staff":
                    value_tr = staff_severity(item_id, answers, lang) or value_tr
            elif status == "told_unconfirmed":
                value_tr = told_text[item_id]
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
            # Owner report 2026-12 (end-check read-back too long and raw): the patient reads and signs a
            # brief history of today's visit (``brief_text``); staff keep the full story brief.
            "readback_text_tr": brief_text(
                pack,
                (i for sec in sections for i in sec["items"]),
                answers,
                lang,
                localized=localized,
                lists=lists,
            )
            if voice == "patient"
            else story_text(
                pack,
                (i for sec in sections for i in sec["items"]),
                answers,
                lang,
                voice=voice,
                localized=localized,
                told=told_shown,
                lists=lists,
                said=said,
                contradicted=contradicted if voice == "staff" else None,
            ),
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


#: Statuses of the patient's live "collected information" panel (:func:`build_collected`).
COLLECTED_STATUSES = ("done", "to_check", "asking", "upcoming", "skipped", "not_needed")
#: The statuses an item counts toward progress with (``skipped`` is the patient's choice: neither).
_RELEVANT = frozenset({"done", "to_check", "asking", "upcoming"})


def _chips(item: Item, value: Any, localized: LocalizedPack | None) -> list[str]:
    """Option texts of a multi-choice value (shown as chips); empty for any other value."""
    if item.kind != "multi_choice" or not isinstance(value, list):
        return []
    options = (
        localized.options[item.id] if localized is not None else {o.code: o.text_tr for o in item.options}
    )
    return [options[v] for v in value if v in options]


def build_collected(
    pack: CompiledPack,
    answers: Mapping[str, Mapping[str, Any]],
    skipped: Collection[str],
    *,
    asking: str | None,
    upcoming: Iterable[str],
    pending: Iterable[Mapping[str, Any]],
    localized: LocalizedPack | None = None,
    not_needed: Mapping[str, tuple[str, str | None]] | None = None,
    added: Mapping[str, str] | None = None,
    previous: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The patient's live "collected information" panel: display only, never signed, never triage.

    Same sections, titles, labels and answered values as :func:`build_patient_summary` (pack or
    pack-translation text only). Per item: ``done`` (answered, also "Bilmiyorum"), ``to_check`` (a
    pending fact: told in the story or a reply, waiting for the patient's check; its value is the
    fact's own rendering, as in the end check), ``asking`` (the current question), ``upcoming``
    (still to be asked: ``upcoming`` is the engine's askable set) and ``skipped``. Items the engine
    will not ask (out of scope, covered by another answer, past the budget) are left out. Progress:
    done over done + to_check + asking + upcoming, per section and overall.

    What the latest patient turn changed (the engine works it out from the log, ``panel_before``), for
    one state: ``not_needed`` (item → (reason, covering item)): a row the previous panel planned that
    another answer covers (``covered_by``, with ``by_label``) or that left the plan's scope
    (``out_of_scope``), status ``not_needed``, outside the progress count; ``added`` (item → the
    patient-told item whose answer or story fact opened it): ``added`` and ``added_by_label`` on the
    upcoming row; ``previous`` (item → its old value): ``previous_value_tr`` on a corrected answer.
    Upcoming rows carry ``rank``, their place in the asking order (display only)."""
    lang = localized.language if localized is not None else "tr"
    told: dict[str, Mapping[str, Any]] = {}
    for fact in pending:
        item_id = fact.get("item_id")
        if isinstance(item_id, str) and item_id in pack.items:
            told[item_id] = fact  # the last fact per item wins, as in the staff view
    order = {item_id: n for n, item_id in enumerate(dict.fromkeys(upcoming))}
    later = set(order)
    unneeded = {k: v for k, v in (not_needed or {}).items() if k in pack.items}
    shown = set(answers) | set(skipped) | set(told) | later | ({asking} if asking else set()) | set(unneeded)
    shown = {i for i in shown if not pack.items[i].staff_only}  # pack revision 15: staff only

    def label(item_id: str) -> str:
        return localized.labels[item_id] if localized is not None else pack.items[item_id].label_tr

    sections: list[dict[str, Any]] = []
    done_all = total_all = 0
    for section in pack.sections:
        items: list[dict[str, Any]] = []
        for item_id in pack.item_order:
            if item_id not in shown or pack.items[item_id].section != section.id:
                continue
            item = pack.items[item_id]
            value_tr: str | None = None
            chips: list[str] = []
            extra: dict[str, Any] = {}
            if item_id in answers:
                status = "done"
                value = answers[item_id]["value"]
                value_tr = composed_value(item_id, render_value(item, value, localized), answers, lang)
                chips = _chips(item, value, localized)
                if previous and item_id in previous and previous[item_id] != value:
                    try:
                        old = composed_value(
                            item_id, render_value(item, previous[item_id], localized), answers, lang
                        )
                    except (KeyError, TypeError, ValueError):
                        old = None
                    if old is not None and old != value_tr:
                        extra["previous_value_tr"] = old
            elif item_id in skipped:
                status = "skipped"
            elif item_id == asking or item_id in told:
                status = "asking" if item_id == asking else "to_check"
                fact = told.get(item_id)
                if fact is not None:
                    shown_value = fact.get("value_tr")
                    value_tr = shown_value if isinstance(shown_value, str) else None
                    chips = _chips(item, fact.get("value"), localized)
            elif item_id in later:
                status = "upcoming"
                extra["rank"] = order[item_id]
                if added and item_id in added and added[item_id] in pack.items:
                    extra |= {"added": True, "added_by_label": label(added[item_id])}
            else:
                status = "not_needed"
                reason, by = unneeded[item_id]
                extra["reason"] = reason
                if reason == "covered_by" and by in pack.items:
                    extra["by_label"] = label(by)
            items.append(
                {
                    "item_id": item_id,
                    "label_tr": label(item_id),
                    "value_tr": value_tr,
                    "status": status,
                    "chips": chips,
                    **extra,
                }
            )
        if not items:
            continue
        done = sum(i["status"] == "done" for i in items)
        total = sum(i["status"] in _RELEVANT for i in items)
        done_all, total_all = done_all + done, total_all + total
        sections.append(
            {
                "section_id": section.id,
                "title_tr": localized.sections[section.id] if localized is not None else section.title_tr,
                "items": items,
                "progress": {"done": done, "total": total},
            }
        )
    return {"language": lang, "sections": sections, "progress": {"done": done_all, "total": total_all}}


#: Sim review r15 m5: the known-condition yes/no items that "Uzun süreli hastalıklar" leaves out by
#: design (each has its own row); the list row names them too, so it never reads as the whole history.
CONDITION_ITEMS = ("hypertension", "diabetes", "high_cholesterol")
_CONDITION_LIST = "chronic_illness_list"
#: Label words that say nothing of the condition itself ("Yüksek kolesterol" beside "kolesterol").
_LABEL_GLUE = frozenset({"yuksek", "hastaligi", "hastalik", "seker"})


def condition_list_shown(rows: Sequence[Mapping[str, Any]], language: str = "tr") -> str | None:
    """Sim review r15 m5: the "Uzun süreli hastalıklar" row's value shown with the signed labels of the
    known-condition rows answered "yes" ("Yüksek tansiyon, kolesterol"), a label left out when the list
    already names the condition. None when nothing is added (the row as it is). Display only."""
    from .medicines import fold

    by_id = {str(r.get("item_id")): r for r in rows}
    row = by_id.get(_CONDITION_LIST)
    if row is None or row.get("status") != "answered" or not isinstance(row.get("value_tr"), str):
        return None
    yes = YES_NO_TEXT.get(language, YES_NO_TEXT["tr"])["yes"]
    said = fold(str(row["value_tr"]))
    added: list[str] = []
    for item_id in CONDITION_ITEMS:
        r = by_id.get(item_id)
        if r is None or r.get("status") != "answered" or r.get("value_tr") != yes or not r.get("label_tr"):
            continue
        label = str(r["label_tr"])
        words = [w for w in re.findall(r"[^\W\d_]+", fold(label)) if w not in _LABEL_GLUE and len(w) >= 4]
        if any(w[:5] in said for w in words):
            continue
        added.append(label)
    if not added:
        return None
    return ", ".join([*added, str(row["value_tr"])])


def brief_with_list_rows(text: str, rows: Iterable[Mapping[str, Any]], language: str = "tr") -> str:
    """Sim review r15 m6: the patient's brief with its medicine and allergy sentences reading the summary
    rows' own values (the signed sentence, the row's words), every other sentence (the complaint, the
    onset, the told findings) as it was. ``text`` unchanged without such a sentence."""
    t = _TEMPLATES["patient"].get(language) or _TEMPLATES["patient"]["tr"]
    by_id = {str(r.get("item_id")): r for r in rows if r.get("status") == "answered"}
    keys = {"medicines": "medicine_list", "allergies": "allergy_list"}
    heads = {k: t[k].split("{value}")[0] for k in keys}
    for key, item_id in keys.items():
        row = by_id.get(item_id)
        at = text.find(heads[key])
        if row is None or at < 0 or not isinstance(row.get("value_tr"), str):
            continue
        ends = [i for h in heads.values() if (i := text.find(h, at + len(heads[key]))) > at]
        end = min(ends) if ends else len(text)
        value = _LINE_END.sub("", str(row["value_tr"]).strip())
        if not value:
            continue
        sentence = t[key].format(value=value)
        text = text[:at] + sentence + (" " if end < len(text) else "") + text[end:].lstrip()
    return text
