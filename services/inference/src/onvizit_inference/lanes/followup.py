"""Follow-up lane (RB-41): the model proposes at most one question from this visit's facts.

The lane only proposes. It never sees the previous-visit context, the identifiers reach it only for the
scrub, and every proposal passes :func:`onvizit_protocols.followup.check` here and again in the api
before the patient hears it. A proposal citing no given fact, a late answer, no model or no consent is no
proposal (``question: null``): the interview goes on with the signed questions and nobody waits past the
deadline.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from onvizit_protocols import followup as guard
from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.model import LlmError, ModelRequest
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

JOB = "followup"
REGISTRY_LANE = "summary"


class FollowupFact(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(max_length=200)
    value: str = Field(max_length=600)


class FollowupRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    facts: list[FollowupFact] = Field(min_length=1, max_length=60)
    last_question: str = Field(default="", max_length=600)
    # The patient's own words of this visit: the only words a disease name may come from.
    said: str = Field(default="", max_length=6000)
    asked: list[str] = Field(default_factory=list, max_length=150)
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    language: Literal["tr"] = "tr"
    deadline_ms: int = Field(default=2500, ge=100, le=10000)


def model_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["question", "fact_ids"],
        "properties": {
            "question": {"type": ["string", "null"], "maxLength": 300},
            "fact_ids": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 64}},
        },
    }


async def followup(deps: LaneDeps, req: FollowupRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt(JOB)
    known = {f.id for f in req.facts}

    def done(
        question: str | None,
        cites: list[str],
        outcome: str,
        valid: bool,
        rejected: list[str],
        resolved: Any = None,
    ) -> LaneOutcome:
        body = {"question": question, "fact_ids": cites, "validator": guard.VERSION, "rejected": rejected}
        return finish(
            deps,
            lane=REGISTRY_LANE,
            metric_lane=JOB,
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj={
                "facts": [f.model_dump() for f in req.facts],
                "last": req.last_question,
                "asked": req.asked,
            },
            output_obj=body,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={**body, "run_id": run_id},
        )

    if not req.ai_processing_cross_border:
        return done(None, [], "no_consent", True, [])
    if not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        return done(None, [], "disabled", True, [])
    resolved = await deps.registry.resolve(REGISTRY_LANE)
    if resolved is None:
        return done(None, [], "degraded", True, [])
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    said = scrub(req.said, req.identifiers)
    user = {
        "bilgiler": [
            {"id": f.id, "etiket": f.label, "deger": scrub(f.value, req.identifiers).text} for f in req.facts
        ],
        "son_soru": req.last_question,
        "hastanin_sozleri": said.text,
        "sorulanlar": req.asked[-40:],
    }
    request = ModelRequest(
        job=JOB,
        instructions=prompt.text,
        input=json.dumps(user, ensure_ascii=False),
        schema=model_schema(),
        max_output_tokens=200,
        priority="interactive",
    )
    budget_ms = min(req.deadline_ms, resolved.config.timeout_ms)
    try:
        result = await asyncio.wait_for(
            deps.llm.complete(resolved, request), timeout=max(0.05, (budget_ms - timer.ms) / 1000.0)
        )
    except TimeoutError:
        return done(None, [], "timeout", True, [], resolved)
    except LlmError as exc:
        return done(None, [], "timeout" if exc.code == "timeout" else "error", True, [], resolved)
    data = result.data if isinstance(result.data, dict) else {}
    question = data.get("question") if isinstance(data.get("question"), str) else None
    cites = [c for c in data.get("fact_ids") or [] if isinstance(c, str) and c in known]
    if not result.schema_valid:
        return done(None, [], "invalid", False, ["schema"], resolved)
    if question is None:
        return done(None, [], "ok", True, [], resolved)
    rejected = guard.check(question, said=req.said, asked=req.asked, identifiers=req.identifiers)
    if not cites:
        rejected.append("no_cited_fact")
    if rejected:
        deps.metrics.extraction_dropped.labels(reason=f"{JOB}_rejected").inc()
        return done(None, [], "ok", True, sorted(set(rejected)), resolved)
    return done(" ".join(question.split()), cites, "ok", True, [], resolved)
