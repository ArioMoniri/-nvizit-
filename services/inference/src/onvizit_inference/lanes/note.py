"""Doctor-note lane: Yakınma (the brief chief complaint) and Öykü (the story as the doctor would
write it after listening), from the patient's confirmed facts only.

The model writes third-person sentences that each cite fact ids; ``grounding`` checks every one and
replaces what fails by the signed staff-voice template sentence. Template-only classes (negatives,
"don't know", red-flag items, RED-rule inputs, medicines with doses, allergies, pregnancy, numbers)
are never model-worded. With no model the whole note is the template text and the answer is still
a 200. The story field is laid out under the form's fixed sub-headings
(docs/contracts/onprem-v1.md, section 10.1); the caller hands ``yakinma`` and ``oyku`` to the form
builder (``onvizit_protocols.form_map.build_form``), which fills the other fields from the answers.

Sim review r31 F3 (the guards replaced every model sentence of 3 of 3 live notes): the model is sent, and
may cite, only the facts a model sentence may state (``note.v2``: their exact words, short sentences, a
worked example), and ``model.note.model_text`` (``on`` / ``off`` / ``auto``, ``model.textswitch``) decides
whether the model is asked at all; without it the note is the template text at once.
"""

from __future__ import annotations

import hashlib
from typing import Any

from onvizit_protocols.story import cut_words, note_text
from pydantic import Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.lanes.grounded_text import (
    DEGRADED,
    TextRequest,
    draft,
    judged_down,
    log_rejections,
    model_input,
    prompt_name,
    sentence_schema,
    wordable,
)
from onvizit_inference.lanes.grounding import ModelSentence, assemble, check_sentence
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

#: The model's complaint line; the form field itself takes 200 characters.
MAX_COMPLAINT = 120
MAX_COMPLAINT_FIELD = 200
MAX_COMPLAINT_FACTS = 3


class NoteRequest(TextRequest):
    #: The fact that holds the patient's own complaint words.
    complaint_id: str = Field(default="chief_complaint", min_length=1, max_length=128)


def note_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "yakinma": sentence_schema(ids, MAX_COMPLAINT),
            "sentences": {"type": "array", "maxItems": len(ids) + 2, "items": sentence_schema(ids)},
        },
        "required": ["yakinma", "sentences"],
        "additionalProperties": False,
    }


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def template_complaint(req: NoteRequest) -> dict[str, Any]:
    """The complaint in the patient's own confirmed words ("" when no complaint was confirmed)."""
    fact = req.by_id.get(req.complaint_id)
    text = (
        cut_words(scrub(fact.value_tr, req.identifiers).text, MAX_COMPLAINT_FIELD).rstrip(".") if fact else ""
    )
    return {
        "text": text,
        "text_sha256": _sha(text),
        "origin": "template",
        "fact_ids": [req.complaint_id] if fact else [],
    }


def complaint_codes(req: NoteRequest, line: ModelSentence) -> list[str]:
    codes = check_sentence(
        line.text, line.fact_ids, req.by_id, "doctor", identifiers=req.identifiers, max_len=MAX_COMPLAINT
    )
    if not codes and (req.complaint_id not in line.fact_ids or len(set(line.fact_ids)) > MAX_COMPLAINT_FACTS):
        codes = ["no_citation"]
    return codes


async def note(deps: LaneDeps, req: NoteRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("note")
    facts = req.by_id
    # Sim review r31 F3: the model is shown, and may cite, only the facts a model sentence may state.
    ids = [f.id for f in wordable(req)] or [f.id for f in req.facts]
    switch = deps.llm.note_text
    made = await draft(
        deps,
        req,
        job="note",
        prompt=prompt,
        schema=note_schema(ids),
        wordable_only=True,
        use_model=True if req.force_template else switch.use_model(),
        check_schema=note_schema([f.id for f in req.facts]),
    )

    complaint = template_complaint(req)
    rejected: dict[str, int] = {}
    deleted: set[int] = set()
    if made.sentences is not None:
        line = ModelSentence(**made.data["yakinma"])
        # The complaint line is judged with the story sentences, as the last of them.
        down = await judged_down(deps, req, made.resolved, [*made.sentences, line], "doctor")
        deleted = down - {len(made.sentences)}
        codes = complaint_codes(req, line)
        if not codes and len(made.sentences) in down:
            codes = ["judge"]
        if codes:
            rejected = dict.fromkeys(codes, 1)
        else:
            text = line.text.strip().rstrip(".")
            complaint = {
                "text": text,
                "text_sha256": _sha(text),
                "origin": "model",
                "fact_ids": list(dict.fromkeys(line.fact_ids)),
            }
    built = assemble(
        made.sentences, facts, req.templates, "doctor", identifiers=req.identifiers, deleted=deleted
    )
    for code, count in built.rejected.items():
        rejected[code] = rejected.get(code, 0) + count
    oyku = note_text((s["step"], s["text"]) for s in built.sentences)
    mode = built.mode
    if complaint["origin"] == "model" and mode == "template":
        mode = "mixed"
    elif complaint["origin"] == "template" and complaint["text"] and mode == "model":
        mode = "mixed"
    outcome = made.outcome
    if outcome == "ok" and mode == "template":
        # The model's answer fitted the schema and the guards replaced every sentence with its template:
        # a valid answer of no use, not a schema failure (MEDLOG schema_valid stays true).
        outcome = "rejected"
    log_rejections("note", outcome, rejected, built.model_sentences, len(made.sentences or ()))
    if made.sentences is not None:
        # The complaint line is one model sentence more.
        switch.record(built.model_sentences + (complaint["origin"] == "model"), len(made.sentences) + 1)
    name = prompt_name(prompt)
    body: dict[str, Any] = {
        "mode": mode,
        "prompt": name,
        "yakinma": complaint,
        "oyku": oyku,
        "oyku_sha256": _sha(oyku),
        "sentences": built.sentences,
        "template_share": built.template_share,
        "rejected": rejected,
        "fact_polarity": built.fact_polarity,
        "degraded": outcome in DEGRADED,
    }
    return finish(
        deps,
        lane="summary",
        metric_lane="note",
        run_id=run_id,
        session_id=req.session_id,
        resolved=made.resolved,
        prompt=prompt,
        input_obj=model_input(req, wordable_only=True),
        output_obj=body,
        schema_valid=outcome != "invalid",
        outcome=outcome if outcome != "forced" else "short_circuit",
        timer=timer,
        status_code=200,
        # ``note`` is the block the stored row keeps under ``_onvizit.note``.
        body={**body, "run_id": run_id, "note": {"mode": mode, "prompt": name, "run_id": run_id}},
    )
