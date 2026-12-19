"""Context flags lane: previous-visit text mapped onto the signed topic list.

The previous-visit context is free text written by the hospital side. The model does not turn it
into questions or wording: it may only pick ids from the signed topic list it is given, each with a
verbatim quote that is found in the context. What a flag does (which signed questions move forward)
is decided by the flow, never here; a flag never sets red and is never quoted to the patient.

* An id outside the list, and a flag whose quote is missing, not in the context or on a removed
  identifier, are dropped.
* The context is scrubbed with the lookup identifiers first; the model never sees the TC or the name.
* An empty context or an empty topic list makes no model call.
* Without consent, a model or an answer in time the set is empty (``degraded``) and the interview
  goes on as planned.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from onvizit_inference.lanes.common import LaneDeps, LaneOutcome
from onvizit_inference.lanes.sweep import id_quote_schema, pick, run_sweep
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

JOB = "context_flags"
MAX_FLAGS = 20


class ContextTopic(BaseModel):
    model_config = ConfigDict(extra="ignore")
    topic_id: str = Field(min_length=1, max_length=64)
    label_tr: str = Field(default="", max_length=200)


class ContextFlagsRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    context_text: str = Field(default="", max_length=20000)
    # The signed topic list of the pack revision in use.
    topics: list[ContextTopic] = Field(default_factory=list, max_length=200)
    # Transient identifiers of the lookup (name tokens, TC, protocol no). Never stored or logged.
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    deadline_ms: int | None = Field(default=None, ge=50, le=60000)


async def context_flags(
    deps: LaneDeps, req: ContextFlagsRequest, prompt: Prompt | None = None
) -> LaneOutcome:
    prompt = prompt or load_prompt(JOB)
    scrubbed = scrub(req.context_text[: deps.settings.extract_max_chars], req.identifiers)
    deps.metrics.pii_redactions.inc(scrubbed.redaction_count)
    topics = list({t.topic_id: t for t in req.topics}.values())
    ids = [t.topic_id for t in topics]
    return await run_sweep(
        deps,
        job=JOB,
        session_id=req.session_id,
        prompt=prompt,
        input_obj={"text": scrubbed.text, "topics": ids},
        list_key="flags",
        consent=req.ai_processing_cross_border,
        nothing_to_ask=not ids or not scrubbed.text.strip(),
        user={
            "konular": [{"topic_id": t.topic_id, "label_tr": t.label_tr} for t in topics],
            "metin": scrubbed.text,
        },
        schema=id_quote_schema("flags", "topic_id", ids, MAX_FLAGS),
        deadline_ms=req.deadline_ms,
        validate=lambda parsed: pick(
            parsed, list_key="flags", id_key="topic_id", allowed=ids, scrubbed=scrubbed, max_items=MAX_FLAGS
        ),
    )
