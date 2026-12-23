"""Patient-story lane: the story in the patient's own voice, read on screen, approved, and with
research consent read aloud sentence by sentence.

A separate model call with its own prompt: the story is never derived from the doctor's note, so an
error in one cannot leak into the other. Same citations and checks as the note, with the patient
word list (no advice, reassurance, prognosis, severity judgement or "sen" form). A rejected
sentence is replaced by the signed patient-voice template sentence, and with no model the whole
story is the template text, with a 200.

Each sentence is one chunk: ``n`` (from 1), ``text``, ``text_sha256``, ``origin`` (``model`` or
``template``), ``fact_ids`` and ``recordable`` (false when the scrubber finds an identifier in it:
shown for approval, never recorded).
"""

from __future__ import annotations

import hashlib
from typing import Any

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
)
from onvizit_inference.lanes.grounding import assemble
from onvizit_inference.prompts import Prompt, load_prompt


class StoryRequest(TextRequest):
    """The patient-voice fact sheet: confirmed facts and their signed patient-voice sentences."""


def story_schema(ids: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "sentences": {"type": "array", "maxItems": len(ids) + 2, "items": sentence_schema(ids)}
        },
        "required": ["sentences"],
        "additionalProperties": False,
    }


async def patient_story(deps: LaneDeps, req: StoryRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("patient_story")
    made = await draft(deps, req, job="story", prompt=prompt, schema=story_schema([f.id for f in req.facts]))
    deleted: set[int] = set()
    if made.sentences is not None:
        deleted = await judged_down(deps, req, made.resolved, made.sentences, "patient")
    built = assemble(
        made.sentences, req.by_id, req.templates, "patient", identifiers=req.identifiers, deleted=deleted
    )
    text = " ".join(s["text"] for s in built.sentences)
    outcome = made.outcome
    if outcome == "ok" and built.mode == "template":
        outcome = "rejected"  # a schema-valid answer whose every sentence the guards replaced
    log_rejections("story", outcome, built.rejected, built.model_sentences, len(made.sentences or ()))
    body: dict[str, Any] = {
        "mode": built.mode,
        "prompt": prompt_name(prompt),
        "text": text,
        "story_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "sentences": built.sentences,
        "template_share": built.template_share,
        "rejected": built.rejected,
        "fact_polarity": built.fact_polarity,
        "degraded": outcome in DEGRADED,
    }
    return finish(
        deps,
        lane="summary",
        metric_lane="story",
        run_id=run_id,
        session_id=req.session_id,
        resolved=made.resolved,
        prompt=prompt,
        input_obj=model_input(req),
        output_obj=body,
        schema_valid=outcome != "invalid",
        outcome=outcome if outcome != "forced" else "short_circuit",
        timer=timer,
        status_code=200,
        body={**body, "run_id": run_id},
    )
