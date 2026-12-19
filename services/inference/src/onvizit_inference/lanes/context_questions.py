"""Context questions lane (RB-46): patient-specific questions from the previous-visit context.

A background lane: nobody waits for it and it never delays the interview. It answers with an ordered
list of questions that each passed the deterministic gate of ``onvizit_protocols.context_questions``;
the colleague asks them later, after the department's own red-flag and core questions.

* **Medicines need no model.** Every medicine the signed lexicon reads by its exact name in the context
  gets the fixed question frame. This path runs with the model off, late, down or refused.
* **Conditions** the signed lexicon reads get their fixed frame the same way (mode ``all`` only).
* **The model** (mode ``all`` only, with consent) may point at other mentions and may word a question.
  It answers with a kind, a verbatim quote of the context and a text. The quote must be found in the
  scrubbed context away from every removed identifier; the wording must pass the gate and the grounding
  check (:func:`onvizit_inference.lanes.grounding.check_sentence` against the quote and the frame
  words), or the fixed frame is used instead; a candidate that fails with its frame too is dropped.
  The model's medicine proposals are not read: the lexicon path is the only one.
* The model never sees the TC or the name (the context is scrubbed with the lookup identifiers), never
  gives advice, never states a diagnosis and never touches red: its output is only ever a question
  about a span of the hospital's own record.
* An empty context, mode ``off``, a zero ceiling or a session language other than Turkish makes no call
  and answers with no question.

Always a 200. Spans are offsets into the context text as it was sent.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from onvizit_protocols import context_questions as cq
from onvizit_protocols.context_questions import CONDITION, MENTION, Candidate, Frames
from pydantic import BaseModel, ConfigDict, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.lanes.extract import MAX_QUOTE, locate
from onvizit_inference.lanes.grounding import GroundFact, check_sentence
from onvizit_inference.model import LlmError, ModelRequest
from onvizit_inference.pii import ScrubResult, scrub
from onvizit_inference.prompts import Prompt, load_prompt

JOB = "context_questions"
#: The registry lane whose endpoint writes reports; MEDLOG records this lane under it.
REGISTRY_LANE = "summary"
MAX_PROPOSALS = 40
MODEL_KINDS = (MENTION, CONDITION)
#: Grounding codes that do not apply to a question about a span (it cites one span, as a value).
_IGNORED_CODES = frozenset({"template_only", "qualifier_dropped"})


class Topic(BaseModel):
    model_config = ConfigDict(extra="ignore")
    topic_id: str = Field(min_length=1, max_length=64)
    label_tr: str = Field(default="", max_length=200)


class ContextQuestionsRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    #: ``onvizit_protocols.context_questions.flatten_context`` of the row's previous-visit context.
    context_text: str = Field(default="", max_length=cq.MAX_CONTEXT)
    department: str | None = Field(default=None, max_length=64)
    #: The opening complaint in the patient's own words, once known.
    complaint: str = Field(default="", max_length=4000)
    #: The department's signed topic catalogue (labels only): what today's visit is about.
    topics: list[Topic] = Field(default_factory=list, max_length=200)
    told_medicines: list[str] = Field(default_factory=list, max_length=100)
    told_conditions: list[str] = Field(default_factory=list, max_length=100)
    mode: Literal["off", "medicines_only", "all"] = "off"
    disclosure: Literal["named", "open"] = "named"
    #: The patient accepted the verification screen of this appointment.
    identity_confirmed: bool = False
    max_questions: int = Field(default=0, ge=0, le=cq.MAX_QUESTIONS)
    #: The fixed wording (``Frames.as_dict``); the caller decides whether a draft may be used.
    frames: dict[str, Any]
    # Transient identifiers of the lookup (name tokens, TC, protocol no). Never stored or logged.
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    deadline_ms: int | None = Field(default=None, ge=50, le=120000)


def model_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "maxItems": MAX_PROPOSALS,
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": list(MODEL_KINDS)},
                        "quote": {"type": "string", "minLength": 1, "maxLength": MAX_QUOTE},
                        "text": {"type": "string", "maxLength": cq.MAX_QUESTION},
                    },
                    "required": ["kind", "quote"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["questions"],
        "additionalProperties": False,
    }


def grounded_wording(text: str, span: str, frames: Frames, identifiers: list[str]) -> list[str]:
    """Grounding reject codes of a model-worded question against its span and the frame wording."""
    fact = GroundFact(
        id="span",
        label_tr="",
        value_tr=" ".join([span, *frames.questions.values(), *sorted(frames.question_words)])[:8000],
    )
    codes = check_sentence(text, ["span"], {"span": fact}, "patient", identifiers=identifiers)
    return [c for c in codes if c not in _IGNORED_CODES]


def from_model(
    parsed: dict[str, Any] | None,
    scrubbed: ScrubResult,
    frames: Frames,
    identifiers: list[str],
    drop: Any,
) -> tuple[list[Candidate], bool]:
    """The model's proposals as candidates over the scrubbed text, each with a wording that passed, in
    the model's order. Anything else it wrote is not read."""
    if parsed is None or not isinstance(parsed.get("questions"), list):
        drop("unparseable")
        return [], False
    valid = not (set(parsed) - {"questions"})
    out: list[Candidate] = []
    text = scrubbed.text
    for raw in parsed["questions"][:MAX_PROPOSALS]:
        if not isinstance(raw, dict) or raw.get("kind") not in MODEL_KINDS:
            valid = False
            drop("kind")
            continue
        quote = raw.get("quote")
        found = locate(text, quote) if isinstance(quote, str) else None
        if found is None:
            drop("span_not_found")
            continue
        start, end = found
        if scrubbed.span_touches_redaction(start, end):
            drop("span_redacted")
            continue
        span = text[start:end]
        kind = str(raw["kind"])
        worded = raw.get("text")
        if isinstance(worded, str) and worded.strip():
            candidate = Candidate(kind, start, end, worded.strip(), "model", span)
            if cq.reject_question(candidate, text, frames) is None and not grounded_wording(
                candidate.text, span, frames, identifiers
            ):
                out.append(candidate)
                continue
            drop("wording_replaced")
        candidate = cq.framed(kind, text, start, end, frames)
        problem = cq.reject_question(candidate, text, frames)
        if problem is not None:
            drop(problem)
            continue
        out.append(candidate)
    return out, valid


def to_original(c: Candidate, scrubbed: ScrubResult) -> Candidate | None:
    """``c`` with its offsets in the text as sent, or None when the words there are not the same."""

    def at(start: int, end: int) -> tuple[int, int] | None:
        s, e = scrubbed.to_original(start, end)
        return (s, e) if scrubbed.original[s:e] == scrubbed.text[start:end] else None

    spans = [at(s, e) for s, e in c.spans]
    here = at(c.start, c.end)
    if here is None or any(s is None for s in spans):
        return None
    return Candidate(
        c.kind, here[0], here[1], c.text, c.wording, c.entity, c.answer_type, c.step,
        tuple(s for s in spans if s is not None),
    )  # fmt: skip


def plan(
    req: ContextQuestionsRequest,
    frames: Frames,
    scrubbed: ScrubResult,
    parsed: dict[str, Any] | None,
    answered: bool,
    drop: Any,
) -> tuple[list[Candidate], bool]:
    """The questions of this request, in asking order, from the lexicon paths and from the model's
    answer (``answered`` false: there is none). No model is called here: the evals run this function
    with authored answers. Second value: whether the model's answer had the asked shape."""
    text = scrubbed.text
    candidates = cq.medicine_candidates(text, frames)
    lexicon_conditions = (
        [cq.framed(CONDITION, text, s, e, frames) for s, e, _ in cq.condition_spans(text)]
        if req.mode == "all"
        else []
    )
    proposed, shaped = from_model(parsed, scrubbed, frames, req.identifiers, drop) if answered else ([], True)
    # The model's order ranks the rest; a lexicon condition it did not name follows.
    named = {(c.start, c.end) for c in proposed}
    candidates += proposed + [c for c in lexicon_conditions if (c.start, c.end) not in named]
    kept, refused = cq.select(
        candidates,
        context=text,
        frames=frames,
        mode=req.mode,
        disclosure=req.disclosure,
        max_questions=req.max_questions,
        identity_confirmed=req.identity_confirmed,
        told_medicines=req.told_medicines,
        told_conditions=req.told_conditions,
        told_text=" ".join([req.complaint, *req.told_medicines, *req.told_conditions]),
        relevance_text=" ".join([req.department or "", req.complaint, *(t.label_tr for t in req.topics)]),
    )
    for code, count in refused.items():
        for _ in range(count):
            drop(code)
    questions = []
    for c in kept:
        mapped = to_original(c, scrubbed)
        if mapped is None:
            drop("span_redacted")
        else:
            questions.append(mapped)
    return questions, shaped


async def context_questions(
    deps: LaneDeps, req: ContextQuestionsRequest, prompt: Prompt | None = None
) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt(JOB)
    dropped: dict[str, int] = {}

    def drop(code: str) -> None:
        dropped[code] = dropped.get(code, 0) + 1

    def done(questions: list[Candidate], outcome: str, valid: bool, resolved: Any = None) -> LaneOutcome:
        for c in questions:
            deps.metrics.context_questions.labels(kind=c.kind, mode=c.wording).inc()
        for code, count in dropped.items():
            deps.metrics.extraction_dropped.labels(reason=f"{JOB}_{code}").inc(count)
        body = {
            "questions": [c.as_dict() for c in questions],
            "dropped": dict(sorted(dropped.items())),
            "frames_version": req.frames.get("version") if isinstance(req.frames, dict) else None,
            "validator": cq.VERSION,
            "degraded": outcome in {"degraded", "disabled", "no_consent", "timeout", "error"},
        }
        return finish(
            deps,
            lane=REGISTRY_LANE,
            metric_lane=JOB,
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj={
                "context": req.context_text,
                "department": req.department,
                "complaint": req.complaint,
                "mode": req.mode,
                "disclosure": req.disclosure,
                "max_questions": req.max_questions,
            },
            output_obj=body,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={**body, "run_id": run_id},
        )

    if req.mode == "off" or req.max_questions <= 0 or req.language != "tr" or not req.context_text.strip():
        return done([], "skipped", True)
    try:
        frames = cq.parse_frames(req.frames)
    except cq.FramesError:
        return done([], "invalid", False)

    scrubbed = scrub(req.context_text, req.identifiers)
    deps.metrics.pii_redactions.inc(scrubbed.redaction_count)

    outcome, valid, resolved, parsed, answered = "ok", True, None, None, False
    if req.mode != "all":
        outcome = "short_circuit"  # medicines only: the lexicon path is the whole answer
    elif not req.ai_processing_cross_border:
        outcome = "no_consent"
    elif not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        outcome = "disabled"
    else:
        resolved = await deps.registry.resolve(REGISTRY_LANE)
        if resolved is None:
            outcome = "degraded"
        else:
            if deps.gpu is not None and resolved.managed:
                deps.gpu.touch()
            complaint = scrub(req.complaint, req.identifiers)
            deps.metrics.pii_redactions.inc(complaint.redaction_count)
            user = {
                "kayit": scrubbed.text,
                "bolum": req.department or "",
                "bugunku_yakinma": complaint.text,
                "bolum_konulari": [t.label_tr for t in req.topics if t.label_tr][:60],
                "bugun_soylenenler": [*req.told_medicines, *req.told_conditions][:60],
                "kullanilabilir_kelimeler": sorted(frames.vocabulary),
            }
            budget_ms = min(req.deadline_ms or resolved.config.timeout_ms, resolved.config.timeout_ms)
            request = ModelRequest(
                job=JOB,
                instructions=prompt.text,
                input=json.dumps(user, ensure_ascii=False),
                schema=model_schema(),
                max_output_tokens=900,
                priority="background",
            )
            try:
                result = await asyncio.wait_for(
                    deps.llm.complete(resolved, request), timeout=max(0.05, (budget_ms - timer.ms) / 1000.0)
                )
            except TimeoutError:
                outcome = "timeout"
            except LlmError as exc:
                outcome = "timeout" if exc.code == "timeout" else "error"
            else:
                parsed, answered = result.data, True
                valid = result.schema_valid
    # The lexicon readers are plain CPU work: off the event loop, so no other lane waits behind them.
    questions, shaped = await asyncio.to_thread(plan, req, frames, scrubbed, parsed, answered, drop)
    if answered:
        valid = valid and shaped
        outcome = "ok" if valid else "invalid"
    return done(questions, outcome, valid, resolved)
