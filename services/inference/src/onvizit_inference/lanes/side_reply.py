"""Side-reply lane (owner decisions 98 and 99): the model may vary the booth's signed reply to a side
question ("bu ciddi mi?", "ilacımı içebilir miyim?") so the booth does not sound fixed.

The variation stays within the signed line's intent: one short Turkish sentence that guides the patient
to the doctor (the queue: to the staff) and says the question was noted. It never answers the substance:
no severity, outcome, diagnosis, medicine, dose or waiting time, no reassurance, no advice. Every
proposal passes :func:`onvizit_protocols.dialogue.check_side_reply` here and again in the api; a refused,
late or missing proposal is no proposal (``reply: null``) and the booth says the signed line.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from onvizit_protocols import dialogue as guard
from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.model import LlmError, ModelRequest
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

JOB = "side_reply"
REGISTRY_LANE = "summary"


class SideReplyRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    topic: Literal["doctor", "medicine", "wait"]
    question: str = Field(default="", max_length=600)
    # The patient's side question: the only patient words the lane sees.
    said: str = Field(default="", max_length=600)
    # The signed lines of the topic: the wording the model may vary.
    lines: list[str] = Field(min_length=1, max_length=6)
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    language: Literal["tr"] = "tr"
    deadline_ms: int = Field(default=1500, ge=100, le=5000)


def model_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["reply"],
        "properties": {"reply": {"type": ["string", "null"], "maxLength": 300}},
    }


async def side_reply(deps: LaneDeps, req: SideReplyRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt(JOB)

    def done(
        reply: str | None, outcome: str, valid: bool, rejected: list[str], resolved: Any = None
    ) -> LaneOutcome:
        body = {"reply": reply, "validator": guard.SIDE_VERSION, "rejected": rejected}
        return finish(
            deps,
            lane=REGISTRY_LANE,
            metric_lane=JOB,
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj={"topic": req.topic, "question": req.question, "lines": req.lines},
            output_obj=body,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={**body, "run_id": run_id},
        )

    if not req.ai_processing_cross_border:
        return done(None, "no_consent", True, [])
    if not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        return done(None, "disabled", True, [])
    resolved = await deps.registry.resolve(REGISTRY_LANE)
    if resolved is None:
        return done(None, "degraded", True, [])
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    user = {
        "konu": req.topic,
        "son_soru": req.question,
        "hastanin_sorusu": scrub(req.said, req.identifiers).text,
        "imzali_cumleler": req.lines,
    }
    request = ModelRequest(
        job=JOB,
        instructions=prompt.text,
        input=json.dumps(user, ensure_ascii=False),
        schema=model_schema(),
        max_output_tokens=120,
        priority="interactive",
    )
    budget_ms = min(req.deadline_ms, resolved.config.timeout_ms)
    try:
        result = await asyncio.wait_for(
            deps.llm.complete(resolved, request), timeout=max(0.05, (budget_ms - timer.ms) / 1000.0)
        )
    except TimeoutError:
        return done(None, "timeout", True, [], resolved)
    except LlmError as exc:
        return done(None, "timeout" if exc.code == "timeout" else "error", True, [], resolved)
    if not result.schema_valid:
        return done(None, "invalid", False, ["schema"], resolved)
    data = result.data if isinstance(result.data, dict) else {}
    reply = data.get("reply") if isinstance(data.get("reply"), str) else None
    if reply is None:
        return done(None, "ok", True, [], resolved)
    reply = " ".join(reply.split())
    rejected = guard.check_side_reply(reply, said=req.said)
    folded = guard.fold(reply)
    if any(len(i.strip()) >= 2 and guard.fold(i.strip()) in folded for i in req.identifiers):
        rejected.append("identifier")
    if rejected:
        deps.metrics.extraction_dropped.labels(reason=f"{JOB}_rejected").inc()
        return done(None, "ok", True, sorted(set(rejected)), resolved)
    return done(reply, "ok", True, [], resolved)
