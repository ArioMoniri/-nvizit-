"""Planner lane: add-only suggestions from the pack catalogue (P5).

The JSON schema enumerates only catalogue ids not already planned; the result is re-filtered,
de-duplicated and capped, so removals, reorders and unknown ids are impossible.
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish, within
from onvizit_inference.model import LlmError, parse_json_object
from onvizit_inference.prompts import Prompt, load_prompt


class PlanRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    department: str = Field(min_length=1, max_length=64)
    catalogue: list[CatalogueItem] = Field(max_length=500)
    planned: list[str] = Field(default_factory=list, max_length=500)
    context: dict[str, Any] = Field(default_factory=dict)
    max_additions: int | None = Field(default=None, ge=0, le=20)
    ai_processing_cross_border: bool = False
    # The booth's interactive budget (services/api ``model.interactive_budget_ms``): the patient waits on it.
    deadline_ms: int | None = Field(default=None, ge=100, le=120000)


def plan_schema(candidates: list[str], limit: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "add_items": {
                "type": "array",
                "items": {"type": "string", "enum": candidates},
                "maxItems": limit,
                "uniqueItems": True,
            }
        },
        "required": ["add_items"],
        "additionalProperties": False,
    }


def validate_additions(raw: Any, candidates: list[str], limit: int) -> tuple[list[str], bool]:
    if not isinstance(raw, list):
        return [], False
    allowed = set(candidates)
    out: list[str] = []
    valid = True
    for item in raw:
        if not isinstance(item, str) or item not in allowed or item in out:
            valid = False
            continue
        out.append(item)
    if len(out) > limit:
        valid = False
        out = out[:limit]
    return out, valid


async def plan(deps: LaneDeps, req: PlanRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("planner")
    limit = deps.settings.plan_max_additions if req.max_additions is None else req.max_additions
    planned = set(req.planned)
    candidates = [c.item_id for c in req.catalogue if c.item_id not in planned]
    candidates = list(dict.fromkeys(candidates))
    input_obj = {
        "department": req.department,
        "catalogue": [c.item_id for c in req.catalogue],
        "planned": req.planned,
        "context": req.context,
    }

    def done(
        body: dict[str, Any], outcome: str, valid: bool, resolved: Any = None, code: int = 200
    ) -> LaneOutcome:
        return finish(
            deps,
            lane="planner",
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

    if not candidates or limit == 0:
        return done({"add_items": []}, "short_circuit", True)
    if not req.ai_processing_cross_border:
        return done({"add_items": [], "degraded": True}, "no_consent", True)
    cfg = await deps.registry.lane("planner")
    if not cfg.enabled:
        return done({"add_items": [], "degraded": True}, "disabled", True)
    resolved = await deps.registry.resolve("planner")
    if resolved is None:
        return done({"add_items": [], "degraded": True}, "degraded", True)
    by_id = {c.item_id: c for c in req.catalogue}
    # Booth latency: what changes least first (tests/test_prompt_prefix.py).
    user = {
        "bolum": req.department,
        "en_fazla": limit,
        "katalog": [by_id[c].prompt_view() for c in candidates],
        "plandaki_sorular": req.planned,
        "baglam": req.context,
    }
    messages = [
        {"role": "system", "content": prompt.text},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    try:
        result = await within(
            req.deadline_ms,
            deps.llm.chat(
                resolved, messages, structured={"json": plan_schema(candidates, limit)}, max_tokens=256
            ),
        )
    except LlmError as exc:
        code = 504 if exc.code == "timeout" else 502
        outcome = "timeout" if exc.code == "timeout" else "error"
        return done({"error": {"code": exc.code, "retryable": True}}, outcome, True, resolved, code)
    parsed = parse_json_object(result.text)
    additions, valid = validate_additions(parsed.get("add_items") if parsed else None, candidates, limit)
    return done({"add_items": additions}, "ok" if valid else "invalid", valid, resolved)
