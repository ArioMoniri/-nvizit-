"""From a finished interview to what the pre-visit row holds (docs/contracts/onprem-v1.md, sections 3
and 10): the two fact sheets, the ``_onvizit`` block around the form JSON and the last check before a
write. Pure: no I/O, no clock, no model.

The steps, in order:

1. :func:`sheets`: the confirmed answers as two fact sheets. The doctor's note is always built from
   the Turkish pack text, whatever language the session ran in; the patient's story is in the
   session's language.
2. the two texts are written from the sheets (the model lanes, or the signed templates alone);
3. ``form_map.build_form`` with the department's map (``form_maps.FormMapRegistry.select``), told by
   :func:`build_inputs` how each answer was confirmed and what the patient said for an "other" answer;
4. :func:`content`: the form JSON with the ``_onvizit`` block: red and why, the pack, the language,
   the time of writing, what was not answered;
5. :func:`problems`: every reason the result may not be written; an empty list means it may;
6. ``previsit_html.render``: the page, from that content and its map (no identity, owner decision 118).
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from . import form_map, identity_number
from .compiler import CompiledPack
from .form_map import EXTRAS_KEY, Diagnosis, FieldMap, FormBuild, Problem
from .i18n import LANGUAGES, LocalizedPack
from .narrative_fill import is_medicine_item
from .staff_lines import staff_line_entries
from .story import CATEGORY, NOTE_HEADINGS, fact_sheet
from .summary import build_patient_summary, render_value
from .triage import evaluate_predicate, matched_items

_log = logging.getLogger(__name__)

__all__ = [
    "OWN_LANGUAGE_TR",
    "Inputs",
    "Sheets",
    "attention_lines",
    "build_inputs",
    "content",
    "diagnosis_entries",
    "icd_problems",
    "important",
    "own_language_row",
    "problems",
    "red_sources",
    "row_staff_lines",
    "sheets",
    "states_a_dose",
]

#: Option codes that mean "something else", for which the patient's own words are kept.
_OTHER_CODES = frozenset({"diger", "other"})
#: The topics whose facts may state a dose: a number in them is the patient's, never a number to mask.
_DOSE_TOPICS = frozenset({"medicines", "allergies"})
_NO_ICD = {"status": "disabled", "kind": "suggestion", "items": []}
_REQUIRED = (
    "red",
    "icd_suggestions",
    "unfilled_required",
    "followups",
    "respondent",
    "approval",
    "used_previous_context",
    "written_at",
    "pack",
    "language",
    "important",
    "filler",
)
#: The kinds of :func:`important`, in the order the page shows them.
IMPORTANT_KINDS = ("red_flag", "blood_thinner", "allergy", "medicine", "pregnancy", "child_reported")
_BLOOD_THINNER = frozenset({"on_blood_thinner"})
_SAID = frozenset({"yes", "value"})


@dataclass(frozen=True)
class Sheets:
    """The fact sheets of one interview and the staff rows they were read from."""

    #: Staff voice, Turkish: what the doctor's note is written from.
    note: dict[str, list[dict[str, Any]]]
    #: Patient voice, the session's language: what the patient's story is written from.
    story: dict[str, list[dict[str, Any]]]
    #: Every row of the staff summary, with its status (answered, unknown, skipped, not asked, told).
    rows: list[dict[str, Any]]


def _rows(
    pack: CompiledPack,
    answers: Mapping[str, Mapping[str, Any]],
    active: Iterable[str],
    skipped: Collection[str],
    *,
    voice: str,
    localized: LocalizedPack | None,
    told: Mapping[str, Any] | None,
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None,
) -> list[dict[str, Any]]:
    summary = build_patient_summary(
        pack, active, answers, skipped, set(), "GREEN", localized, told, voice=voice, lists=lists
    )
    return [row for section in summary["sections"] for row in section["items"]]


def sheets(
    pack: CompiledPack,
    answers: Mapping[str, Mapping[str, Any]],
    *,
    active: Iterable[str] = (),
    skipped: Collection[str] = (),
    told: Mapping[str, Any] | None = None,
    localized: LocalizedPack | None = None,
    lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> Sheets:
    """The two fact sheets of the confirmed ``answers``.

    ``localized`` is the pack in the session's language and is used for the patient's story only. The
    note sheet never sees it: the examination form is Turkish, so its labels, option texts and
    template sentences are always the Turkish pack's."""
    active = list(active)
    language = localized.language if localized is not None else "tr"
    staff = _rows(pack, answers, active, skipped, voice="staff", localized=None, told=told, lists=lists)
    if language != "tr":
        kinds = {item_id: item.kind for item_id, item in pack.items.items()}
        staff = [own_language_row(kinds.get(str(row.get("item_id"))), row) for row in staff]
    patient = _rows(
        pack, answers, active, skipped, voice="patient", localized=localized, told=None, lists=lists
    )
    return Sheets(
        note=fact_sheet(pack, staff, answers, "tr", voice="staff", lists=lists),
        story=fact_sheet(pack, patient, answers, language, voice="patient", localized=localized, lists=lists),
        rows=staff,
    )


#: The doctor's mark after a patient's own free-text words in a session not held in Turkish: the words
#: are kept as said, never machine-translated into the note.
OWN_LANGUAGE_TR = "hastanın kendi dilinde"


def own_language_row(kind: str | None, row: Mapping[str, Any]) -> dict[str, Any]:
    """``row`` of the staff summary (an item of ``kind``) with the doctor's mark after the patient's own
    words: an answered free-text item of a session in another language reads "<words> (hastanın kendi
    dilinde)". Labels, coded answers and numbers are the Turkish pack's already and are left as they are."""
    out = dict(row)
    value = row.get("value_tr")
    if (
        kind == "free_text"
        and row.get("status") == "answered"
        and isinstance(value, str)
        and value.strip()
        and not value.endswith(f"({OWN_LANGUAGE_TR})")
    ):
        out["value_tr"] = f"{value} ({OWN_LANGUAGE_TR})"
    return out


@dataclass(frozen=True)
class Inputs:
    """What ``form_map.build_form`` is told about the answers besides their values."""

    values: dict[str, Any]
    statuses: dict[str, str]
    other_texts: dict[str, str]


def build_inputs(answers: Mapping[str, Mapping[str, Any]]) -> Inputs:
    """The plain values of the engine's confirmed answers, how each was confirmed (a fact the patient
    told in their own story and then confirmed is ``told_confirmed``) and, for an "other" answer, the
    patient's own words."""
    values = {item: answer.get("value") for item, answer in answers.items()}
    statuses = {
        item: "told_confirmed"
        for item, answer in answers.items()
        if str(answer.get("source") or "").startswith("narrative")
    }
    other: dict[str, str] = {}
    for item, answer in answers.items():
        value = answer.get("value")
        if isinstance(value, list) and _OTHER_CODES & {code for code in value if isinstance(code, str)}:
            said = [
                str(e.get("ref"))
                for e in answer.get("evidence") or []
                if isinstance(e, Mapping) and e.get("kind") == "note" and e.get("ref")
            ]
            if said:
                other[item] = said[-1]
    return Inputs(values, statuses, other)


def states_a_dose(item_ids: Iterable[str]) -> bool:
    """Whether one of ``item_ids`` is a medicine or allergy fact. Such a fact may hold a dose ("300000
    ünite"), and a confirmed medicine or allergy is never altered: the rule that masks any long number
    in a stored text does not run on it. An identity number, a phone number and an e-mail address are
    masked there as everywhere."""
    return any(
        is_medicine_item(item) or item.startswith("allerg") or CATEGORY.get(item) in _DOSE_TOPICS
        for item in item_ids
    )


def red_sources(pack: CompiledPack, values: Mapping[str, Any], at: datetime) -> list[dict[str, Any]]:
    """One entry per signed RED rule the confirmed ``values`` satisfy, with the labels of the answers
    that satisfied it. Nothing else can make a row red: no model, no level, no other rule."""
    out: list[dict[str, Any]] = []
    for rule in pack.red_rules:
        if not evaluate_predicate(rule.when, values):
            continue
        labels = [
            pack.items[item].label_tr for item, _ in matched_items(rule.when, values) if item in pack.items
        ]
        source: dict[str, Any] = {"kind": "rule", "rule_id": rule.id, "at": at.isoformat()}
        if labels:
            source["label_tr"] = ", ".join(labels)
        out.append(source)
    return out


#: The slot of a signed staff line that the labels of the answers that satisfied its rule fill.
ANSWERS_SLOT_TR = "{yanitlar}"
UNKNOWN_MARK_TR = "bilinmiyor"


#: Owner decision 148 (2026-12-22, site retest k1/k2b): a red flag the story told and the patient then
#: answered "no" is non-red, with this staff line showing both sides. ``{bulgu}`` is the item's signed
#: label. Signed (content/packs/SIGNOFF.md); ``approved_sha256`` pins exactly the words signed.
TOLD_DENIED_TEMPLATE_TR = "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır."
TOLD_DENIED_SIGNOFF: dict[str, str] = {
    "by": "Vivax Teknoloji",
    "role": "clinician",
    "at": "2026-12-22",
    "decision": "148",
    "approved_sha256": "63b119b43e50b0ac659d74405edb6217f55cf8937dedeba4e2e1d87be00a0150",
}
#: ``_onvizit.told_denied[].kind`` and the prefix of the line's own id (``told_denied_<item_id>``).
TOLD_DENIED = "told_denied"
#: ``_onvizit.told_denied_gate[].kind``: a red-flag gate (the chest pain) the story told and the patient
#: then denied. Owner decision 161: no staff line, no change to severity; a note in the doctor's öykü.
TOLD_DENIED_GATE = "told_denied_gate"


#: C-MED re-ask ruling (v1.0.1): the staff lines of a red flag or complaint gate the patient answered «Hayır»
#: and later described in their own words. ALL wording below is owner-approved, relayed by the C-MED medical
#: gate (2026-12-27), and used character for character; the guillemets around whole lines in the rulings are
#: their quoting, not part of the text. ``{sözler}`` is the patient's words; ``{yanıt}`` the re-ask's answer
#: in the item's signed answer label (``render_value``), or :data:`RETOLD_UNANSWERED_TR` with its reason.
RETOLD_LINE_TR = "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: «{sözler}». Yeniden soruldu; yanıt: {yanıt}."  # noqa: E501
#: The line of words kept with no re-ask (``status: not_reasked``), ``{neden}`` from
#: :data:`RETOLD_NOT_REASKED_REASON_TR`.
RETOLD_NOT_REASKED_LINE_TR = "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: «{sözler}». Yeniden sorulmadı ({neden})."  # noqa: E501
#: The two lines of an entry whose words cannot be read back from the vault now (``words`` null: a vault
#: read or decrypt failure at the row write). Owner-approved (C-MED medical gate, 2026-12-27), character
#: for character; ``{yanıt}`` and ``{neden}`` take the same approved values as the two lines above. The
#: next row write with the vault readable has the line with the words again.
RETOLD_UNREADABLE_LINE_TR = "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı; sözleri şu anda kayıttan okunamıyor. Yeniden soruldu; yanıt: {yanıt}."  # noqa: E501
RETOLD_UNREADABLE_NOT_REASKED_LINE_TR = "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı; sözleri şu anda kayıttan okunamıyor. Yeniden sorulmadı ({neden})."  # noqa: E501
#: The ``{yanıt}`` of a re-ask left unanswered (``status: unanswered``), ``{neden}`` from
#: :data:`RETOLD_UNANSWERED_REASON_TR`.
RETOLD_UNANSWERED_TR = "yanıt alınamadı ({neden})"
RETOLD_UNANSWERED_REASON_TR: Mapping[str, str] = {
    "finished_early": "hasta erken bitirdi",
    "left": "hasta ayrıldı",
    "timeout": "hasta ayrıldı",  # owner ruling: a timeout maps to "left"
    "card_rejected": "soru reddedildi",
    "safety_only": "hasta yanıtlamak istemedi",
    "end_check": "son kontrol başladı",
    "red": "bu sırada durum KIRMIZI oldu",
    "not_answered": "yanıt kaydedilemedi",
}
RETOLD_NOT_REASKED_REASON_TR: Mapping[str, str] = {
    "red": "durum zaten KIRMIZI idi",
    "end_check": "son kontrol başlamıştı",
    "not_question_phase": "soru aşaması bitmişti",
    "not_own_answer": "«Hayır» yanıtı hastadan gelmedi",
    "on_screen": "soru o anda ekrandaydı",
    "waiting": "aynı bilgi zaten onay bekliyordu",
}
#: The one reason with no line: ``history`` by ruling (a history item's words are data only).
RETOLD_NO_LINE = frozenset({"history"})
#: Gate ruling (no new wording): an item the re-ask waited on that got its answer elsewhere has the re-asked
#: line with that answer's signed label when the answer is the patient's own (their list's «hiçbiri»: «Hayır»;
#: a told card they confirmed: «Evet»), else ``{yanıt}`` is the catch-all «yanıt alınamadı (yanıt
#: kaydedilemedi)» (the reason ``not_answered``'s words).
RETOLD_ANSWERED_OTHERWISE = "answered_otherwise"
#: ``_onvizit.retold[].kind`` and the prefix of the line's own id (``retold_<item_id>``).
RETOLD = "retold"


def retold_line(words: str | None, answer_tr: str) -> str:
    """The staff line of a re-asked item, in the approved words, the patient's words and the answer label;
    the words-unreadable line when there are no words (:data:`RETOLD_UNREADABLE_LINE_TR`)."""
    if not words:
        return RETOLD_UNREADABLE_LINE_TR.replace("{yanıt}", answer_tr)
    return RETOLD_LINE_TR.replace("{sözler}", words).replace("{yanıt}", answer_tr)


def retold_not_reasked_line(words: str | None, reason_tr: str) -> str:
    """The staff line of words kept with no re-ask; the words-unreadable one when there are no words."""
    if not words:
        return RETOLD_UNREADABLE_NOT_REASKED_LINE_TR.replace("{neden}", reason_tr)
    return RETOLD_NOT_REASKED_LINE_TR.replace("{sözler}", words).replace("{neden}", reason_tr)


def retold_lines(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The staff lines of ``_onvizit.retold``: one per entry, in the approved wording of its status and
    reason; none for a reason of :data:`RETOLD_NO_LINE` (the data entry stays). An entry with no words (the
    vault could not be read at the write) has the approved words-unreadable form of the same line. Never
    raises (a row write never fails on a line): a reason with no approved words (``test_the_mapping_is_total``
    keeps the mapping total) is logged; an unanswered one takes the approved catch-all («yanıt alınamadı
    (yanıt kaydedilemedi)»), a not-re-asked one has no line."""
    out = []
    for e in entries:
        status, reason = e.get("status"), e.get("reason")
        words = str(e["words"]) if e.get("words") else None
        if status == "reasked" or reason in RETOLD_NO_LINE:
            continue
        if status == "answered":
            text = retold_line(words, str(e["answer"]))
        elif status == "unanswered" and reason == RETOLD_ANSWERED_OTHERWISE and e.get("answer"):
            text = retold_line(words, str(e["answer"]))
        elif status == "unanswered":
            why = "not_answered" if reason == RETOLD_ANSWERED_OTHERWISE else str(reason)
            if why not in RETOLD_UNANSWERED_REASON_TR:
                _log.warning("retold_reason_unmapped status=unanswered reason=%s", why)
                why = "not_answered"
            answer = RETOLD_UNANSWERED_TR.replace("{neden}", RETOLD_UNANSWERED_REASON_TR[why])
            text = retold_line(words, answer)
        elif str(reason) in RETOLD_NOT_REASKED_REASON_TR:
            text = retold_not_reasked_line(words, RETOLD_NOT_REASKED_REASON_TR[str(reason)])
        else:
            _log.warning("retold_reason_unmapped status=%s reason=%s", status, reason)
            continue
        out.append({"rule_id": f"{RETOLD}_{e['item_id']}", "item_ids": [str(e["item_id"])], "text_tr": text})
    return out


def told_denied_line(label_tr: str) -> str:
    """The staff line of a told red flag then denied, in the template's words and the item's signed label."""
    return TOLD_DENIED_TEMPLATE_TR.replace("{bulgu}", label_tr)


def told_denied(pack: CompiledPack, marks: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """``_onvizit.told_denied``: one audit entry per red flag the story told and the patient denied
    (``told_denied_marks`` of the engine), shaped like a red source: ``kind``, ``item_id``, the signed
    ``label``, the ``answer`` ("Hayır") and ``at``. Kept although the visit is non-red. A red-flag gate
    is never one (owner decision 161: :func:`told_denied_gate`), unless a RED rule read its told value
    (``TOLD_DENIED_RED``: the mark names the ``rule``)."""
    out: list[dict[str, str]] = []
    for mark in marks:
        item = pack.items.get(str(mark.get("item_id")))
        if item is None or not (item.red_flag or mark.get("rule")):
            continue
        out.append(
            {
                "kind": TOLD_DENIED,
                "item_id": item.id,
                "label": item.label_tr,
                "answer": render_value(item, "no"),
                "at": str(mark.get("at")),
            }
        )
    return out


def with_told_denied(story: str, entries: Iterable[Mapping[str, Any]]) -> str:
    """The doctor's note with each told-then-denied line first in its complaint line ("Şikâyet ve seyir:
    …", owner decision 148: the first finding the doctor reads); the note keeps one line per heading. A
    note without that line gets one."""
    said = " ".join(told_denied_line(str(e["label"])) for e in entries)
    if not said:
        return story
    head = f"{NOTE_HEADINGS['complaint']}: "
    lines = story.splitlines()
    for n, line in enumerate(lines):
        if line.startswith(head):
            lines[n] = f"{head}{said} {line[len(head) :].lstrip()}".rstrip()
            return "\n".join(lines)
    return "\n".join([f"{head}{said}", *lines])


def told_denied_gate(pack: CompiledPack, marks: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """``_onvizit.told_denied_gate``: one audit entry per red-flag gate (kardiyoloji's chest pain, a yes/no
    item that is no red flag itself) the story told and the patient denied (``told_denied_gate_marks`` of
    the engine): ``kind``, ``item_id`` and ``at`` only, never the patient's words. Owner decision 161: no
    staff line and no change to severity; :func:`with_told_denied_gates` writes the note in the öykü."""
    out: list[dict[str, str]] = []
    for mark in marks:
        item = pack.items.get(str(mark.get("item_id")))
        if item is None or item.red_flag or item.kind != "yes_no":
            continue
        out.append({"kind": TOLD_DENIED_GATE, "item_id": item.id, "at": str(mark.get("at"))})
    return out


def with_told_denied_gates(story: str, pack: CompiledPack, entries: Iterable[Mapping[str, Any]]) -> str:
    """The doctor's öykü with a note for each red-flag gate the story told and the patient then denied
    (owner decision 161), in decision 148's words with the item's signed label: "Şikâyette anlatıldı:
    Göğüs ağrısı. Soruya yanıtı: hayır.". The note closes the complaint line ("Şikâyet ve seyir: …"),
    after what the story says; a red flag's line stays first (:func:`with_told_denied`). The note keeps one
    line per heading; a note without the complaint line gets one."""
    said = " ".join(
        told_denied_line(pack.items[str(e["item_id"])].label_tr)
        for e in entries
        if str(e["item_id"]) in pack.items
    )
    if not said:
        return story
    head = f"{NOTE_HEADINGS['complaint']}: "
    lines = story.splitlines()
    for n, line in enumerate(lines):
        if line.startswith(head):
            lines[n] = f"{line.rstrip()} {said}"
            return "\n".join(lines)
    return "\n".join([f"{head}{said}", *lines])


def told_denied_lines(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The staff lines of :func:`told_denied`, each with its own id ``told_denied_<item_id>``."""
    return [
        {
            "rule_id": f"{TOLD_DENIED}_{e['item_id']}",
            "item_ids": [str(e["item_id"])],
            "text_tr": told_denied_line(str(e["label"])),
        }
        for e in entries
    ]


#: Decision 145 (P0 from the pod evaluation, #271): the row statuses of a red flag that ended without a
#: confirmed answer: "Bilmiyorum", skipped, never asked (the visit cut), or a told reading never confirmed.
OPEN_RED_FLAG_STATUSES = ("unknown", "skipped", "not_asked", "told_unconfirmed")
#: The signed staff note of ``y_red_flag_unknown`` (revision 29 S2), for a red flag no signed rule names.
UNANSWERED_NOTE_TR = "Yanıtlanmadı: " + ANSWERS_SLOT_TR


def open_red_flags(pack: CompiledPack, rows: Iterable[Mapping[str, Any]]) -> list[str]:
    """The red-flag items of the staff ``rows`` (:func:`sheets`) that ended without a confirmed answer
    (:data:`OPEN_RED_FLAG_STATUSES`), in row order, each once."""
    out: list[str] = []
    for r in rows:
        item = str(r.get("item_id") or "")
        it = pack.items.get(item)
        if it is not None and it.red_flag and r.get("status") in OPEN_RED_FLAG_STATUSES and item not in out:
            out.append(item)
    return out


def unanswered_lines(
    pack: CompiledPack, values: Mapping[str, Any], open_items: Iterable[str] = ()
) -> list[dict[str, Any]]:
    """Clinical sign-off revision 29 S2 (decision 130) on the pod: the signed staff line "Yanıtlanmadı:
    {yanitlar}" of the rules with that slot the confirmed ``values`` satisfy (the red flags left unknown:
    ``y_red_flag_unknown``, ``y_child_red_flag_unknown``, ``y_allergy_reaction_unknown``, ...), the slot
    filled with each matched answer's signed label and "(bilinmiyor)", as the cloud staff view writes it.
    Rules that share one signed note give one line, and every item is named once, in pack order (site
    retest 2026-12-22, k2c: the resting breathlessness two rules read was named twice). ``item_ids``
    are the items named. Staff only, Turkish; never a level, never red, whatever the booth's flags.

    ``open_items`` (decision 145, the safety net of the P0 from #271): red flags that ended with no
    confirmed answer (skipped, never asked, a told reading held back): each is read as unknown here, so
    the signed rule that names it writes its line, and one no rule names is named in the signed
    ``y_red_flag_unknown`` note ("Yanıtlanmadı: <label> (bilinmiyor)"). Only these lines read them."""
    values = dict(values)
    extra = [i for i in open_items if values.get(i) is None]
    values.update(dict.fromkeys(extra, "unknown"))
    lines: dict[str, list[tuple[str, Any]]] = {}
    named: set[str] = set()
    for rule in pack.yellow_rules:
        note = rule.staff_note_tr
        if not note or ANSWERS_SLOT_TR not in note or not evaluate_predicate(rule.when, values):
            continue
        for item, value in matched_items(rule.when, values):
            if item not in named:
                named.add(item)
                lines.setdefault(note, []).append((item, value))
    fallback = next(
        (r.staff_note_tr for r in pack.yellow_rules if r.id == "y_red_flag_unknown" and r.staff_note_tr),
        UNANSWERED_NOTE_TR,
    )
    for item in extra:
        if item not in named and item in pack.items and pack.items[item].red_flag:
            named.add(item)
            lines.setdefault(fallback, []).append((item, "unknown"))
    out: list[dict[str, Any]] = []
    for note, items in lines.items():
        shown = []
        for item, value in items:
            label = pack.items[item].label_tr if item in pack.items else item
            shown.append(f"{label} ({UNKNOWN_MARK_TR})" if value == "unknown" else label)
        out.append(
            {"item_ids": [i for i, _ in items], "text_tr": note.replace(ANSWERS_SLOT_TR, ", ".join(shown))}
        )
    return out


#: Owner decision 207 (T2-VERIFY note 3): the staff line of an item a late story reading found once the
#: patient could no longer be asked (new wording, for the Medical Directorate's sign-off).
MODEL_STORY = "model_story"
MODEL_STORY_LINE = "Modelin hikâye okuması: {label}: kontrol edin."


def model_story_lines(items: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """One line per item, its own id ``model_story_<item_id>``; the item's signed label, never the
    patient's words."""
    return [
        {
            "rule_id": f"{MODEL_STORY}_{item['item_id']}",
            "item_ids": [str(item["item_id"])],
            "text_tr": MODEL_STORY_LINE.format(label=str(item.get("label_tr") or item["item_id"])),
        }
        for item in items
    ]


def attention_lines(
    pack: CompiledPack,
    values: Mapping[str, Any],
    told: Mapping[str, Any] | None = None,
    red: bool = False,
) -> list[dict[str, Any]]:
    """K3E-STAFFLINES (MED-VERIFY ruling 2026-12-23): the pack's signed "Doktor dikkatine" lines (the
    ``d_*`` staff lines, :func:`~onvizit_protocols.staff_lines.staff_line_entries`) that hold on the
    confirmed ``values``, in pack order, each with its own ``rule_id``, the items it read and the signed
    text exactly as the cloud staff view shows it. Never a level, never red: the severity is the red
    sources' alone. With ``red`` (the row is red) a ``told_in_red`` line may also hold with ``told``
    (:func:`~onvizit_protocols.staff_lines.told_for_lines` of the pending confirmations), marked with the
    signed "(doğrulanmadı: <labels>)" as the staff view writes it (MED-DIRECTOR 2026-12-23: a RED visit
    stops before the told facts are confirmed). Staff information only, never triage."""
    return staff_line_entries(pack, values, told, red)


def row_staff_lines(
    pack: CompiledPack,
    values: Mapping[str, Any],
    told: Mapping[str, Any] | None = None,
    red: bool = False,
    rows: Iterable[Mapping[str, Any]] = (),
    medicine_checks: Iterable[Mapping[str, Any]] = (),
) -> list[dict[str, Any]]:
    """The row's ``_onvizit.staff_lines`` read from the confirmed ``values`` (the told-denied lines are
    added by :func:`content`): the signed "Yanıtlanmadı" lines (:func:`unanswered_lines`), then the signed
    "Doktor dikkatine" lines (:func:`attention_lines`), in pack order, then (kit 3e.1) the signed medicine
    checks the staff summary shows (``medicine_checks``: ``medicine_clarify.staff_check_entries``, each
    with its ``medcheck_*`` rule id), in their order, as they are. A line is written once: a rule id or a
    text already in the list is not added again."""
    out: list[dict[str, Any]] = []
    rules: set[str] = set()
    texts: set[str] = set()
    unanswered = unanswered_lines(pack, values, open_red_flags(pack, rows))
    checks = [
        {
            "rule_id": str(x["rule_id"]),
            "item_ids": [str(i) for i in x["item_ids"]],
            "text_tr": str(x["text_tr"]),
        }
        for x in medicine_checks
    ]
    for line in [*unanswered, *attention_lines(pack, values, told, red), *checks]:
        rule = line.get("rule_id")
        if line["text_tr"] in texts or (rule is not None and rule in rules):
            continue
        texts.add(line["text_tr"])
        if rule is not None:
            rules.add(rule)
        out.append(line)
    return out


def _row(row: Mapping[str, Any], *keys: str) -> dict[str, Any]:
    return {
        "item_id": str(row["item_id"]),
        "label_tr": str(row["label_tr"]),
        **{k: str(row[k]) for k in keys},
    }


#: Form audit 2026-12-24 (C-FORM item 6): allergy items that sit in the medicines section ("Başka
#: alerjiniz var mı?", ``allergy_more``): an allergy, never a medicine.
_ALLERGY_ITEMS = frozenset({"allergy_more"})


def important(facts: Iterable[Mapping[str, Any]]) -> list[dict[str, str]]:
    """What the doctor sees first, from the note sheet's confirmed facts: a red-flag answer said yes,
    a blood thinner, an allergy, a medicine, a pregnancy, and every answer a child gave that is marked
    child-reported. One entry per kind and item, in :data:`IMPORTANT_KINDS` order."""
    found: dict[str, list[dict[str, str]]] = {kind: [] for kind in IMPORTANT_KINDS}
    for fact in facts:
        classes, said = set(fact.get("classes") or ()), fact.get("polarity") in _SAID
        item = str(fact.get("id") or "")
        kinds = [
            kind
            for kind, holds in (
                ("red_flag", "red_flag" in classes and fact.get("polarity") == "yes"),
                ("blood_thinner", item in _BLOOD_THINNER and said),
                ("allergy", ("allergy" in classes or item in _ALLERGY_ITEMS) and said),
                (
                    "medicine",
                    "medicine_dose" in classes
                    and said
                    and item not in _BLOOD_THINNER
                    and item not in _ALLERGY_ITEMS,
                ),
                ("pregnancy", "pregnancy" in classes and said),
                ("child_reported", fact.get("reported_by") == "child"),
            )
            if holds
        ]
        for kind in kinds:
            found[kind].append(
                {
                    "kind": kind,
                    "item_id": item,
                    "label_tr": str(fact.get("label_tr") or ""),
                    "value_tr": str(fact.get("value_tr") or ""),
                }
            )
    return [entry for kind in IMPORTANT_KINDS for entry in found[kind]]


def diagnosis_entries(icd: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    """The ICD suggestions as the rows of a department form's diagnosis list: each marked
    ``suggestion``, the ICD-10 and ICD-11 codes in the form's own terms and, where the map pairs them,
    the mapping (``relatedto``: the WHO map links categories, it does not state an equivalence)."""
    if not (isinstance(icd, Mapping) and icd.get("status") == "ok"):
        return []
    out = []
    for item in icd.get("items") or []:
        ten, eleven = item.get("icd10"), item.get("icd11")
        entry10 = {"code": ten["code"], "title": ten["title"]} if ten else None
        entry11 = (
            {"code": eleven["code"], "title": eleven["title"], "foundationUri": eleven["uri"]}
            if eleven
            else None
        )
        mapping = (
            {
                "sourceSystem": "ICD-10",
                "sourceCode": ten["code"],
                "targetSystem": "ICD-11",
                "targetCode": eleven["code"],
                "equivalence": "relatedto",
            }
            if ten and eleven
            else None
        )
        out.append(
            {
                "status": "suggestion",
                "icd10": entry10,
                "icd11": entry11,
                "mapping": mapping,
                "side": item.get("side") or "",
            }
        )
    return out


def _unknown_leaves(p: Any) -> set[str]:
    """The items a predicate reads as ``eq: unknown`` (not under a ``not``)."""
    if p.item is not None:
        return {p.item} if p.eq == "unknown" else set()
    found: set[str] = set()
    for child in (*(p.all_ or ()), *(p.any_ or ())):
        found |= _unknown_leaves(child)
    return found


def unknown_is_unanswered(pack: CompiledPack) -> frozenset[str]:
    """The items whose "Bilmiyorum" the record lists under ``unanswered`` (status ``unknown``): every red
    flag of the pack, and every item a signed YELLOW rule reads as ``eq: unknown`` (``y_red_flag_unknown``,
    ``y_self_harm_unknown``, ...). An unknown answer to any other question is an answer."""
    flags = {i for i, item in pack.items.items() if item.red_flag}
    for rule in pack.yellow_rules:
        flags |= _unknown_leaves(rule.when)
    return frozenset(flags)


#: Owner decision 207: the mark of the model's note added after the patient approved the template texts
#: (new wording, listed for sign-off).
MODEL_NOTE_LABEL = "Model tarafından yazılmış not. Hastanın onayladığı metin değildir."


def content(
    build: FormBuild,
    *,
    pack: CompiledPack,
    language: str,
    written_at: datetime,
    red: Sequence[Mapping[str, Any]] = (),
    rows: Iterable[Mapping[str, Any]] = (),
    requested_department: str = "",
    note: Mapping[str, Any] | None = None,
    story_sha256: str | None = None,
    approved_at: datetime | None = None,
    note_sha256: str | None = None,
    story_fact_ids: Iterable[str] = (),
    respondent: str = "patient",
    used_previous_context: bool = False,
    followups: Sequence[Mapping[str, Any]] = (),
    side_replies: Sequence[Mapping[str, Any]] = (),
    patient_questions: Sequence[Mapping[str, Any]] = (),
    icd_suggestions: Mapping[str, Any] | None = None,
    narrative_verbatim: Sequence[str] = (),
    facts: Iterable[Mapping[str, Any]] = (),
    selectors: Mapping[str, Any] | None = None,
    diagnosis: Diagnosis | None = None,
    completion: Mapping[str, Any] | None = None,
    staff_lines: Sequence[Mapping[str, Any]] = (),
    told_denied_entries: Sequence[Mapping[str, Any]] = (),
    told_denied_gate_entries: Sequence[Mapping[str, Any]] = (),
    retold_entries: Sequence[Mapping[str, Any]] = (),
    degraded: Mapping[str, Any] | None = None,
    model_note: Mapping[str, Any] | None = None,
    model_alerts: Sequence[Mapping[str, Any]] = (),
    attention_lines: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """``build.content`` with the whole ``_onvizit`` block.

    ``degraded`` (site N7) is ``{"model": true}`` for a visit that ran without the model: the note and the
    story are the signed templates and the patient's own words are kept in ``narrative_verbatim``.

    ``red`` is :func:`red_sources` (or the sources recorded when the rule fired); ``rows`` are the staff
    rows of :func:`sheets`, from which the questions left unanswered and the facts told but not
    confirmed are listed, so the doctor can tell "not asked" from "nothing to report".
    ``requested_department`` is the department code of the appointment; it is recorded only when it
    is not the pack's own, i.e. when the department had no pack and the fallback pack was used.
    ``facts`` are the note sheet's facts (:func:`important` is made from them); ``selectors`` the
    filler's map of the form (``ehr_forms.selector_map``), empty when none was imported; with a
    ``list`` ``diagnosis`` the ICD suggestions also fill the form's diagnosis list. ``completion``
    (RB-63) is where a pre-visit stopped before its end (``{"status": "incomplete", "reason", "screen",
    "item_id", "minute", "asked", "answered"}``); the block is left out of a whole pre-visit.
    ``model_note`` (owner decision 207): the model's note that came after the template texts the patient
    approved, for staff, marked as model-written (:data:`MODEL_NOTE_LABEL`); present only when there is
    one. ``model_alerts``: the items a late story reading found once the patient could no longer be
    asked, one staff line each after the others (:func:`model_story_lines`); never a change to red.
    ``attention_lines`` (C-FLOW v1.0.1): the proxy visit's «Dikkat» lines (``onvizit_protocols.handover``:
    ``proxy_unasked_*``, ``proxy_unknown_*``), each ``{"rule_id", "item_ids", "text_tr"}``, after the
    told-denied and re-ask lines and before the signed staff lines; never a change to red."""
    rows = list(rows)
    unknown_red = unknown_is_unanswered(pack)
    sources = [dict(source) for source in red]
    extras: dict[str, Any] = {
        # Owner decision 106: "Hastanın doktora soruları" first (the side questions asked during the
        # interview and the answers to the closing question); present only when there are any.
        **({"patient_questions": [dict(q) for q in patient_questions]} if patient_questions else {}),
        "red": {
            "value": bool(sources),
            "at": min((str(s["at"]) for s in sources), default=None),
            "sources": sources,
        },
        # Owner (site retest 2026-12-22): severity is red or non-red only, as the column of the same name.
        "clinicalSeverity": "red" if sources else "non_red",
        "icd_suggestions": dict(icd_suggestions) if icd_suggestions is not None else dict(_NO_ICD),
        **build.content[EXTRAS_KEY],
        "followups": [dict(f) for f in followups],
        # Owner decisions 98, 99: the side questions the patient asked and the booth's replies (present
        # only when there were any).
        **({"side_replies": [dict(r) for r in side_replies]} if side_replies else {}),
        # Site test 2026-12-22, finding 2: a red flag answered "Bilmiyorum" is no answer either
        # (``unknown``), so the doctor sees it beside the questions skipped or not asked
        # (signed rule ``y_red_flag_unknown``).
        "unanswered": [
            _row(r, "status")
            for r in rows
            if r.get("status") in ("skipped", "not_asked")
            or (r.get("status") == "unknown" and str(r.get("item_id")) in unknown_red)
        ],
        # Revision 29 S2: the signed "Yanıtlanmadı: …" staff lines (:func:`unanswered_lines`) and the
        # signed "Doktor dikkatine" lines (:func:`attention_lines`, K3E-STAFFLINES), present only when any.
        **(
            {
                "staff_lines": [
                    *told_denied_lines(told_denied_entries),
                    *retold_lines(retold_entries),
                    *(dict(x) for x in attention_lines),
                    *(dict(x) for x in staff_lines),
                ]
            }
            if staff_lines or told_denied_entries or retold_lines(retold_entries) or attention_lines
            else {}
        ),
        # C-MED re-ask ruling: every red flag or gate answered «Hayır» that the patient's own words later
        # described, with the words, whether it was asked again and its answer (present only when any).
        **({"retold": [dict(e) for e in retold_entries]} if retold_entries else {}),
        # The told red flags the patient denied (owner: non-red), for audit; present only when any.
        **({"told_denied": [dict(e) for e in told_denied_entries]} if told_denied_entries else {}),
        # Owner decision 161: the told red-flag gates the patient denied (the chest pain), for audit only:
        # no staff line, no change to severity; the öykü carries the note. Present only when any.
        **(
            {"told_denied_gate": [dict(e) for e in told_denied_gate_entries]}
            if told_denied_gate_entries
            else {}
        ),
        "unconfirmed_told": [_row(r, "value_tr") for r in rows if r.get("status") == "told_unconfirmed"],
        "narrative_verbatim": list(narrative_verbatim),
        "respondent": {"kind": respondent},
        "approval": {
            "story_approved": approved_at is not None,
            "approved_at": approved_at.isoformat() if approved_at is not None else None,
            "story_sha256": story_sha256,
            # The patient approves the story in their own language; the doctor reads the Turkish note
            # written from the same confirmed facts (model_text.note_and_story makes the two agree).
            "language": language,
            "note_sha256": note_sha256,
            "fact_ids": sorted(set(story_fact_ids)),
        },
        "used_previous_context": used_previous_context,
        "written_at": written_at.isoformat(),
        "pack": {"department": pack.department_code, "hash": pack.hash},
        "language": language,
        "important": important(facts),
        "filler": {key: dict(value) for key, value in (selectors or {}).items()},
    }
    body = dict(build.content)
    if diagnosis is not None and diagnosis.kind == "list":
        body[diagnosis.part] = {
            **body[diagnosis.part],
            diagnosis.rows_field: diagnosis_entries(extras["icd_suggestions"]),
        }
    if note is not None:
        extras["note"] = {key: note[key] for key in ("mode", "prompt", "run_id")}
    if completion is not None:
        extras["completion"] = dict(completion)
    if degraded:
        extras["degraded"] = dict(degraded)
    if model_alerts:
        extras["staff_lines"] = [*extras.get("staff_lines", []), *model_story_lines(model_alerts)]
    if model_note is not None:
        extras["model_note"] = {
            "origin": "model",
            "label_tr": MODEL_NOTE_LABEL,
            "complaint": str((model_note.get("yakinma") or {}).get("text") or ""),
            "oyku": str(model_note.get("oyku") or ""),
            "prompt": str(model_note.get("prompt") or "none"),
            "run_id": str(model_note.get("run_id")),
        }
    if requested_department and requested_department != pack.department_code:
        extras["pack"]["requested"] = requested_department
    return {**body, EXTRAS_KEY: extras}


# ---------------------------------------------------------------- the last check before a write


def _time_ok(value: Any) -> bool:
    try:
        return isinstance(value, str) and datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False


def _questions_ok(found: Any) -> bool:
    """Owner decisions 106 and 118: each question in the patient's words; a Turkish translation only
    with its mark (``machine_translated: true``), and the mark only with a translation."""

    def ok(q: Any) -> bool:
        if not (isinstance(q, Mapping) and isinstance(q.get("text"), str) and q["text"].strip()):
            return False
        marked, turkish = q.get("machine_translated"), q.get("text_tr")
        if "machine_translated" in q and not isinstance(marked, bool):
            return False
        has_turkish = isinstance(turkish, str) and bool(turkish.strip())
        return ("text_tr" not in q or has_turkish) and (marked is True) == has_turkish

    return isinstance(found, list) and all(ok(q) for q in found)


#: RB-63: why a pre-visit stopped before its end.
STOP_REASONS = ("finish_early", "abandoned", "timeout")


def _completion_ok(found: Any) -> bool:
    """RB-63: an ``incomplete`` mark with a closed reason; the screen and item are ids, the counts whole."""
    if not isinstance(found, Mapping) or found.get("status") != "incomplete":
        return False
    if found.get("reason") not in STOP_REASONS:
        return False
    for key in ("screen", "item_id"):
        if found.get(key) is not None and not isinstance(found.get(key), str):
            return False
    for key in ("asked", "answered"):
        value = found.get(key)
        if value is not None and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
            return False
    minute = found.get("minute")
    return minute is None or (
        isinstance(minute, int | float) and not isinstance(minute, bool) and minute >= 0
    )


def _red_problems(red: Any, red_column: bool | None) -> list[Problem]:
    path = f"{EXTRAS_KEY}.red"
    if not isinstance(red, Mapping) or not isinstance(red.get("value"), bool):
        return [Problem("bad_red", path)]
    sources = red.get("sources")
    ok = (
        isinstance(sources, list)
        and bool(sources) == red["value"]
        and all(
            isinstance(s, Mapping)
            and _time_ok(s.get("at"))
            and (
                (
                    s.get("kind") in ("rule", "unknown_red_flag", TOLD_DENIED)
                    and isinstance(s.get("rule_id"), str)
                    and s["rule_id"]
                )
                or (
                    s.get("kind") == "model_unconfirmed"
                    and isinstance(s.get("item_id"), str)
                    and s["item_id"]
                )
            )
            for s in sources
        )
        and (_time_ok(red.get("at")) if red["value"] else red.get("at") is None)
    )
    out = [] if ok else [Problem("bad_red", path)]
    if red_column is not None and red_column != red["value"]:
        out.append(Problem("red_mismatch", f"{path}.value"))
    return out


def _severity_problems(extras: Mapping[str, Any]) -> list[Problem]:
    """``clinicalSeverity``, when present (rows written since migration 0027), is ``red`` exactly when the
    row is red: two values, never a level."""
    if "clinicalSeverity" not in extras:
        return []
    red = extras.get("red")
    want = "red" if isinstance(red, Mapping) and red.get("value") is True else "non_red"
    if extras["clinicalSeverity"] != want:
        return [Problem("clinical_severity_mismatch", f"{EXTRAS_KEY}.clinicalSeverity")]
    return []


_ICD_STATUSES = ("ok", "unavailable", "disabled")
_ICD_ITEM_KEYS = frozenset({"icd10", "icd11", "mapped", "group", "level", "side", "fact_ids"})
_ICD_URI = "http://id.who.int/icd/"


def _icd_code_ok(entry: Any, keys: Collection[str]) -> bool:
    return (
        isinstance(entry, Mapping)
        and set(entry) == set(keys)
        and all(isinstance(entry[key], str) and entry[key] for key in keys)
    )


def _icd_item_ok(item: Any) -> bool:
    if not isinstance(item, Mapping) or set(item) != _ICD_ITEM_KEYS:
        return False
    ten, eleven = item["icd10"], item["icd11"]
    facts = item["fact_ids"]
    return (
        (ten is None or _icd_code_ok(ten, ("code", "title")))
        # The WHO licence: an ICD-11 code is stored with its title and its WHO URI, or not at all.
        and (
            eleven is None
            or (
                _icd_code_ok(eleven, ("code", "title", "uri"))
                and eleven["uri"].replace("https://", "http://", 1).startswith(_ICD_URI)
            )
        )
        and (ten is not None or eleven is not None)
        and item["mapped"] is (ten is not None and eleven is not None)
        and item["group"] in ("symptom", "stated_condition")
        and item["level"] in ("leaf", "category")
        and item["side"] in ("", "Sağ", "Sol", "Bilateral")
        and isinstance(facts, list)
        and bool(facts)
        and all(isinstance(fact, str) and fact for fact in facts)
    )


def icd_problems(icd: Any) -> list[Problem]:
    """The suggestion block as the contract's section 11 has it: always marked a suggestion, no item
    unless the status is ``ok``, every item with a code, no score of any kind."""
    ok = (
        isinstance(icd, Mapping)
        and icd.get("kind") == "suggestion"
        and icd.get("status") in _ICD_STATUSES
        and isinstance(icd.get("items"), list)
        and (icd["status"] == "ok" or not icd["items"])
        and all(_icd_item_ok(item) for item in icd["items"])
    )
    return [] if ok else [Problem("bad_icd", f"{EXTRAS_KEY}.icd_suggestions")]


def _story_problems(text: str, path: str) -> list[Problem]:
    """The story field is one line per fixed sub-heading, each at most once, in the form's order."""
    order = list(dict.fromkeys(NOTE_HEADINGS.values()))
    found = [line.split(": ", 1)[0] for line in text.splitlines()]
    ranks = [order.index(head) for head in found if head in order]
    whole = len(ranks) == len(found) and ranks == sorted(set(ranks))
    return [] if whole else [Problem("story_headings", path)]


def _text_problems(body: Mapping[str, Any], field_map: FieldMap) -> list[Problem]:
    out: list[Problem] = []
    for part in field_map.parts:
        block = body.get(part.id)
        for field in part.fields if isinstance(block, Mapping) else ():
            value = block.get(field.id)
            if not isinstance(value, str) or not value:
                continue
            path = f"{part.id}.{field.id}"
            if identity_number.found(value):
                out.append(Problem("identifier_in_text", path))
            if field.source is not None and field.source.rule == "story":
                out += _story_problems(value, path)
            elif "\n" in value or "\r" in value:
                out.append(Problem("line_break", path))
    return out


def problems(
    body: Mapping[str, Any],
    field_map: FieldMap,
    *,
    visit_date: date | None = None,
    pack: CompiledPack | None = None,
    red_column: bool | None = None,
) -> list[Problem]:
    """Every reason ``body`` (the result of :func:`content`) may not be written to the row.

    ``form_map.validate`` first; then the ``_onvizit`` block: every key the contract requires, a red
    block that agrees with itself and, when given, with the row's ``red`` column, a suggestion block that
    is one (every ICD-11 code with its WHO URI, no score), the pack that was
    used (and that it is ``pack``), a time of writing, a known language, the patient's questions (a
    Turkish translation only with its mark, owner decision 118); then the text fields: none
    holds an identity number (``identity_number``: in a row, in groups or digit by digit), none but the
    story field holds a line break, and the story field is one line per fixed sub-heading."""
    out = form_map.validate(body, field_map, visit_date=visit_date)
    if not isinstance(body, Mapping) or not isinstance(body.get(EXTRAS_KEY), Mapping):
        return out
    extras = body[EXTRAS_KEY]
    out += [Problem("missing_key", f"{EXTRAS_KEY}.{key}") for key in _REQUIRED if key not in extras]
    out += _red_problems(extras.get("red"), red_column)
    out += _severity_problems(extras)
    if "icd_suggestions" in extras:
        out += icd_problems(extras["icd_suggestions"])
    used = extras.get("pack")
    if not (
        isinstance(used, Mapping)
        and all(isinstance(used.get(key), str) and used.get(key) for key in ("department", "hash"))
        and (pack is None or (used["department"], used["hash"]) == (pack.department_code, pack.hash))
    ):
        out.append(Problem("bad_pack", f"{EXTRAS_KEY}.pack"))
    if not _time_ok(extras.get("written_at")):
        out.append(Problem("bad_time", f"{EXTRAS_KEY}.written_at"))
    if extras.get("language") not in LANGUAGES:
        out.append(Problem("bad_language", f"{EXTRAS_KEY}.language"))
    if "patient_questions" in extras and not _questions_ok(extras["patient_questions"]):
        out.append(Problem("bad_patient_questions", f"{EXTRAS_KEY}.patient_questions"))
    if "completion" in extras and not _completion_ok(extras["completion"]):
        out.append(Problem("bad_completion", f"{EXTRAS_KEY}.completion"))
    return out + _text_problems(body, field_map)
