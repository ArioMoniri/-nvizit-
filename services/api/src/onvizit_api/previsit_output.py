"""What a finished interview writes to the pre-visit row: the form JSON, its page and the patient story.

The one path from confirmed answers to ``previsit_store.write`` (docs/contracts/onprem-v1.md, sections
3.1 and 10). :func:`build` joins the pure steps of ``onvizit_protocols.previsit``: the texts of
``model_text.note_and_story`` are placed with the department's field map, the ``_onvizit`` block is
added, the result is checked and the page is rendered from it. :func:`write_output` is the only way
the pair reaches the row: it checks again that the page was rendered from that very content and that
the content agrees with the row's red column, so a page and a JSON that do not belong together, or a
content that has not passed the check, cannot be written.

Nothing here logs a value: a refusal carries problem codes and field paths only.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from onvizit_protocols import form_map, previsit, previsit_html
from onvizit_protocols import patient_questions as patient_questions_mod
from onvizit_protocols.compiler import CompiledPack
from onvizit_protocols.form_map import FieldMap, Problem
from onvizit_protocols.story import note_step
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import previsit_store
from onvizit_api.anonymise import scrub_for_record
from onvizit_api.canonical import canonical_json, sha256_hex

__all__ = ["Output", "OutputRefused", "build", "page_content_sha256", "write_output"]

_META = re.compile(rf'<meta name="{previsit_html.META_CONTENT}" content="([0-9a-f]{{64}})">')


class OutputRefused(ValueError):
    """The content or its page may not be written. Carries codes and paths, never a value."""

    def __init__(self, problems: Sequence[Problem]) -> None:
        self.problems = tuple(problems)
        super().__init__(", ".join(f"{p.code}@{p.path}" for p in self.problems))


@dataclass(frozen=True)
class Output:
    content: dict[str, Any]
    html: str
    patient_story: str
    content_sha256: str
    red: bool
    #: (item, option code) pairs the map has no rule for: a gap of the map to report, never a guess.
    unmapped: tuple[tuple[str, str], ...]


def _for_record(inputs: previsit.Inputs, field_map: FieldMap, identifiers: Sequence[str]) -> previsit.Inputs:
    """``inputs`` with the patient's own words scrubbed as the sentences are: the words for an "other"
    answer and every reply a map places as free text reach a form field directly, so they get the scrub
    of the record before a field is filled. A medicine or allergy reply keeps its numbers (a dose)."""

    def kept(item: str, text: str) -> str:
        return scrub_for_record(text, identifiers, keep_numbers=previsit.states_a_dose([item]))

    free = {f.source.item for f in field_map.fields() if f.source is not None and f.source.free_text}
    values = {
        item: kept(item, value) if item in free and isinstance(value, str) else value
        for item, value in inputs.values.items()
    }
    other = {item: kept(item, text) for item, text in inputs.other_texts.items()}
    return previsit.Inputs(values, inputs.statuses, other)


def _followup_notes(
    pack: CompiledPack, followups: Sequence[Mapping[str, Any]], identifiers: Sequence[str]
) -> list[tuple[str, str, str]]:
    """The answered follow-ups as (the story step of the first fact each followed from, the question,
    the answer), the patient's words scrubbed for the record as every text that reaches a field."""
    out = []
    for record in followups:
        answer, question = record.get("answer"), record.get("text")
        if not (isinstance(answer, str) and answer.strip() and isinstance(question, str)):
            continue
        facts = [str(i) for i in record.get("fact_ids") or () if str(i) in pack.items]
        step = note_step(facts[0], pack.items[facts[0]].section) if facts else ""
        keep = previsit.states_a_dose(facts)
        out.append(
            (
                step,
                scrub_for_record(question, identifiers),
                scrub_for_record(answer, identifiers, keep_numbers=keep),
            )
        )
    return out


def written_oyku(
    oyku: str,
    pack: Any,
    told_denied_entries: Sequence[Mapping[str, Any]] = (),
    told_denied_gate_entries: Sequence[Mapping[str, Any]] = (),
    closing_told: str = "",
) -> str:
    """The doctor's öykü as the row writes it: the note's text with the told-and-denied lines of the site
    retest (a red flag) and of owner decision 161 (a red-flag gate), then (form audit 2026-12-24, C-FORM
    item 2) what the patient told, not asked, at the closing question, in their own words."""
    return patient_questions_mod.with_closing(
        previsit.with_told_denied_gates(
            previsit.with_told_denied(oyku, told_denied_entries), pack, told_denied_gate_entries
        ),
        closing_told,
    )


def oyku_sha256(text: str) -> str:
    """The hash the approval records of the doctor's Turkish text (:func:`written_oyku`): what the row's
    öykü says, so it is checked against the row itself (#314)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build(
    *,
    pack: CompiledPack,
    field_map: FieldMap,
    answers: Mapping[str, Mapping[str, Any]],
    sheets: previsit.Sheets,
    texts: Mapping[str, Mapping[str, Any]],
    visit_date: date,
    written_at: datetime,
    language: str = "tr",
    requested_department: str = "",
    red: Sequence[Mapping[str, Any]] | None = None,
    approved_at: datetime | None = None,
    respondent: str = "patient",
    used_previous_context: bool = False,
    followups: Sequence[Mapping[str, Any]] = (),
    side_replies: Sequence[Mapping[str, Any]] = (),
    patient_questions: Sequence[Mapping[str, Any]] = (),
    icd_suggestions: Mapping[str, Any] | None = None,
    icd_version: str = "11",
    identifiers: Sequence[str] = (),
    selectors: Mapping[str, Any] | None = None,
    completion: Mapping[str, Any] | None = None,
    told_denied_entries: Sequence[Mapping[str, Any]] = (),
    told_denied_gate_entries: Sequence[Mapping[str, Any]] = (),
    retold_entries: Sequence[Mapping[str, Any]] = (),
    degraded: Mapping[str, Any] | None = None,
    narrative_verbatim: Sequence[str] = (),
    regions: Mapping[str, Sequence[str]] | None = None,
    told: Mapping[str, Any] | None = None,
    model_note: Mapping[str, Any] | None = None,
    model_alerts: Sequence[Mapping[str, Any]] = (),
    medicine_checks: Sequence[Mapping[str, Any]] = (),
    attention_lines: Sequence[Mapping[str, Any]] = (),
) -> Output:
    """The row's content, page and patient story for one finished interview.

    ``sheets`` are ``previsit.sheets`` of the same ``answers`` and ``texts`` the result of
    ``model_text.note_and_story`` for them. ``red`` holds the red sources recorded when a rule fired;
    left out, they are read from the signed RED rules on the confirmed answers. ``identifiers`` are the
    patient's known identifiers, as given to ``model_text.note_and_story``: one that carries a digit is
    masked in the patient's own words before they fill a field. ``selectors`` is the filler's map of
    the department's form (``forms_admin.FormChoice``). ``completion`` is the ``_onvizit.completion``
    block of a pre-visit stopped before its end (RB-63; the card then carries its mark). ``regions``
    maps a pack item to the body-map regions the patient tapped for it (RB-59; a map with a region
    table writes them, any other map reads nothing of it). ``model_note``
    (owner decision 207) is the model's note kept after the template texts were shown and approved: it is
    added for staff, marked as model-written, and never replaces a text of the row. ``medicine_checks``
    (kit 3e.1) are the staff summary's signed medicine checks (``staff_view.row_medicine_checks``): their
    text goes to ``_onvizit.staff_lines`` as it is, each with its ``medcheck_*`` id, never a level. Raises
    :class:`OutputRefused` when the result breaks a promise of the contract."""
    note, story = texts["note"], texts["story"]
    # Form audit 2026-12-24 (C-FORM item 2): a Turkish session only; the öykü is Turkish.
    closing_told = ""
    if language == "tr":
        patient_questions, closing_told = patient_questions_mod.split_closing(patient_questions)
    oyku = written_oyku(str(note["oyku"]), pack, told_denied_entries, told_denied_gate_entries, closing_told)
    inputs = previsit.build_inputs(answers)
    placed = _for_record(inputs, field_map, identifiers)
    built = form_map.build_form(
        placed.values,
        visit_date=visit_date,
        field_map=field_map,
        complaint=str(note["yakinma"]["text"]),
        # Owner (site retest 2026-12-22): a red flag the story told and the patient denied is named in
        # the doctor's note too, in the staff line's words. Owner decision 161: a red-flag gate (the chest
        # pain) told and denied is a note in the öykü only, in the same words.
        story=oyku,
        obstetric=form_map.obstetric_visit(inputs.values, pack.department_code, field_map),
        statuses=placed.statuses,
        placed_status="template" if note["yakinma"].get("origin") == "template" else "model",
        icd_version=icd_version,
        stated={item for sentence in note["sentences"] for item in sentence["fact_ids"]},
        other_texts=placed.other_texts,
        sentences=[
            (tuple(s.get("fact_ids") or ()), str(s.get("text") or "")) for s in note.get("sentences") or ()
        ],
        followups=_followup_notes(pack, followups, identifiers),
        regions=regions,
    )
    sources = list(red) if red is not None else previsit.red_sources(pack, inputs.values, written_at)
    content = previsit.content(
        built,
        pack=pack,
        language=language,
        written_at=written_at,
        red=sources,
        rows=sheets.rows,
        requested_department=requested_department,
        note=note.get("note"),
        story_sha256=str(story["story_sha256"]),
        approved_at=approved_at,
        note_sha256=oyku_sha256(oyku) if note.get("oyku_sha256") else None,
        story_fact_ids=[str(i) for sentence in story.get("sentences") or () for i in sentence["fact_ids"]],
        respondent=respondent,
        used_previous_context=used_previous_context,
        followups=followups,
        side_replies=side_replies,
        patient_questions=patient_questions,
        icd_suggestions=icd_suggestions,
        staff_lines=previsit.row_staff_lines(
            pack,
            inputs.values,
            told,
            red=bool(sources),
            rows=sheets.rows,
            medicine_checks=[
                {**x, "text_tr": scrub_for_record(str(x["text_tr"]), identifiers, keep_numbers=True)}
                for x in medicine_checks
            ],
        ),
        told_denied_entries=told_denied_entries,
        told_denied_gate_entries=told_denied_gate_entries,
        # C-FLOW v1.0.1 (onvizit_protocols.handover, harm_view): a proxy visit's «Dikkat» lines; the words a
        # harm-words table read masked like the other words of the row.
        attention_lines=[
            {**x, "text_tr": scrub_for_record(str(x["text_tr"]), identifiers)}
            if str(x.get("rule_id") or "").startswith(("proxy_said_", "patient_said_"))
            else x
            for x in attention_lines
        ],
        # C-MED re-ask ruling: the patient's words masked like the other words of the row.
        retold_entries=[
            {**e, "words": scrub_for_record(e["words"], identifiers) if e.get("words") else e.get("words")}
            for e in retold_entries
        ],
        facts=[
            {
                **fact,
                "value_tr": scrub_for_record(
                    str(fact.get("value_tr") or ""),
                    identifiers,
                    keep_numbers=previsit.states_a_dose([str(fact.get("id") or "")]),
                ),
            }
            for fact in sheets.note.get("facts") or ()
        ],
        selectors=selectors,
        diagnosis=field_map.diagnosis,
        completion=completion,
        degraded=degraded,
        narrative_verbatim=[scrub_for_record(t, identifiers) for t in narrative_verbatim],
        model_note=model_note,
        model_alerts=model_alerts,
    )
    problems = previsit.problems(content, field_map, visit_date=visit_date, pack=pack)
    if problems:
        raise OutputRefused(problems)
    digest = sha256_hex(canonical_json(content))
    html = previsit_html.render(content, field_map, content_sha256=digest)
    return Output(content, html, str(story["text"]), digest, bool(sources), built.unmapped)


def page_content_sha256(html: str) -> str | None:
    """The content hash a page says it was rendered from; None when it carries none or more than one."""
    found = _META.findall(html)
    return found[0] if len(found) == 1 else None


async def write_output(
    db: AsyncSession,
    previsit_id: uuid.UUID,
    session_id: uuid.UUID,
    output: Output,
    *,
    field_map: FieldMap,
    visit_date: date,
    approved_at: datetime | None = None,
    change_kind: str | None = None,
    research_refs: dict[str, Any] | None = None,
    completion: str = "complete",
    stopped_at: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> previsit_store.WriteResult:
    """Write ``output`` as the row's next revision, in the caller's transaction.

    Refused (:class:`OutputRefused`) when the page was not rendered from this content, when the content
    does not pass ``previsit.problems`` for ``field_map``, or when the row is already red and the
    content does not say so (red is latched: the JSON mirrors the column)."""
    digest = sha256_hex(canonical_json(output.content))
    if page_content_sha256(output.html) != digest:
        raise OutputRefused([Problem("page_not_of_content", "html")])
    row = await previsit_store.read(db, previsit_id)
    red = output.content[form_map.EXTRAS_KEY]["red"]["value"] is True
    problems = previsit.problems(
        output.content, field_map, visit_date=visit_date, red_column=True if row.red else None
    )
    if problems:
        raise OutputRefused(problems)
    return await previsit_store.write(
        db,
        previsit_id,
        session_id,
        content_json=output.content,
        html=output.html,
        patient_story=output.patient_story,
        patient_story_approved_at=approved_at,
        red=red,
        change_kind=change_kind,
        research_refs=research_refs,
        completion=completion,
        stopped_at=stopped_at,
        now=now,
    )
