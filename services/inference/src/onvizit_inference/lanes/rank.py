"""Ranker lane: choose the next item from the eligible set (P3, P4).

Guided decoding (``structured_outputs.choice``) restricts the model to the eligible ids; the answer
is still checked for membership. Anything else, or a missed deadline, is a non-200 so services/api
falls back to static order.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.llm import LlmError
from onvizit_inference.prompts import Prompt, load_prompt

DEADLINE_MARGIN_MS = 25


class RankRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    eligible: list[str] = Field(min_length=1, max_length=300)
    context: dict[str, Any] = Field(default_factory=dict)
    deadline_ms: int | None = Field(default=None, ge=50, le=10000)
    ai_processing_cross_border: bool = False


async def rank(deps: LaneDeps, req: RankRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("ranker")
    eligible = list(dict.fromkeys(req.eligible))
    input_obj = {"eligible": eligible, "context": req.context}

    def done(code: int, body: dict[str, Any], outcome: str, valid: bool, resolved: Any = None) -> LaneOutcome:
        return finish(
            deps,
            lane="ranker",
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj=input_obj,
            output_obj=body,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=code,
            body={**body, "run_id": run_id},
        )

    if len(eligible) == 1:
        return done(200, {"item_id": eligible[0]}, "short_circuit", True)
    if not req.ai_processing_cross_border:
        return done(503, {"error": {"code": "no_consent", "retryable": False}}, "no_consent", True)
    cfg = await deps.registry.lane("ranker")
    if not cfg.enabled:
        return done(503, {"error": {"code": "lane_disabled", "retryable": False}}, "disabled", True)
    resolved = await deps.registry.resolve("ranker")
    if resolved is None:
        return done(503, {"error": {"code": "gpu_not_ready", "retryable": True}}, "degraded", True)

    deadline_ms = min(req.deadline_ms or deps.settings.rank_default_deadline_ms, cfg.timeout_ms)
    budget_s = max(0.01, (deadline_ms - DEADLINE_MARGIN_MS - timer.ms) / 1000.0)
    messages = [
        {"role": "system", "content": prompt.text},
        {
            "role": "user",
            "content": json.dumps({"uygun_sorular": eligible, "baglam": req.context}, ensure_ascii=False),
        },
    ]
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    try:
        result = await asyncio.wait_for(
            deps.llm.chat(
                resolved,
                messages,
                structured={"choice": eligible},
                max_tokens=24,
                timeout_s=budget_s,
                retries=0,
            ),
            timeout=budget_s,
        )
    except (TimeoutError, LlmError) as exc:
        if isinstance(exc, TimeoutError) or exc.code == "timeout":
            return done(
                504, {"error": {"code": "deadline_exceeded", "retryable": True}}, "timeout", True, resolved
            )
        return done(502, {"error": {"code": exc.code, "retryable": True}}, "error", True, resolved)
    choice = result.text.strip().strip('"')
    if choice not in eligible:
        return done(502, {"error": {"code": "invalid_choice", "retryable": True}}, "invalid", False, resolved)
    return done(200, {"item_id": choice}, "ok", True, resolved)
