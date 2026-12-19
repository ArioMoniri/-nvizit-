"""Ranker lane: choose the next item from the eligible set (P3, P4).

From ``ranker.v2`` on, the model reasons over a hidden differential before it picks: it lists up to
five working hypotheses, scores how much each candidate question would split them (or rule a
dangerous one in or out) and then picks. The output is JSON-schema constrained; ``pick`` is an enum
over the allowed candidates. Code then enforces the rules:

* only eligible items, never one already answered or asked, and only from the highest-precedence
  group the frontier marked (red flags / required T0 items keep their precedence);
* the model's own scores decide: the candidate with the highest value wins, a candidate that splits
  no hypothesis counts half; without usable scores the pick stands.

Anything else, or a missed deadline, is a non-200 so services/api falls back to static order. The
hypotheses are internal reasoning: they are returned only for storage with the ranker event, never
reach the patient, the summary or triage (P1), and only a hash of them reaches MEDLOG; nothing
patient-derived reaches logs or metrics.

``ranker.v1`` (rollback with ``ONVIZIT_PROMPT_RANKER=v1``) keeps guided choice over the ids: the
mode follows the prompt text (``is_reasoned``), not the version number.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.model import LlmError, parse_json_object
from onvizit_inference.prompts import Prompt, load_prompt

DEADLINE_MARGIN_MS = 25
MAX_HYPOTHESES = 5
REASONED_MAX_TOKENS = 320
# A candidate that splits none of the hypotheses is worth half as much.
NON_DISCRIMINATING_WEIGHT = 0.5


class RankCandidate(BaseModel):
    item_id: str = Field(min_length=1, max_length=128)
    label_tr: str = Field(default="", max_length=200)
    # Frontier group, lower first (e.g. 0 for red flags / required T0). The ranker orders only within
    # the lowest group present.
    precedence: int | None = Field(default=None, ge=0, le=100)


class RankRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    eligible: list[str] = Field(min_length=1, max_length=300)
    # Signed labels for the eligible ids (optional; ids alone work).
    candidates: list[RankCandidate] = Field(default_factory=list, max_length=300)
    # Keys read here: department, complaint, answered (ids, or id to value), answers and facts (lists of
    # objects with item_id, label_tr and a value), asked (ids). Other keys pass through to the prompt.
    context: dict[str, Any] = Field(default_factory=dict)
    deadline_ms: int | None = Field(default=None, ge=50, le=10000)
    ai_processing_cross_border: bool = False


def _ids(value: Any) -> set[str]:
    if isinstance(value, dict):
        return {str(k) for k in value}
    if isinstance(value, list):
        out = set()
        for v in value:
            if isinstance(v, str):
                out.add(v)
            elif isinstance(v, dict) and isinstance(v.get("item_id"), str):
                out.add(v["item_id"])
        return out
    return set()


def allowed_candidates(req: RankRequest) -> list[str]:
    """Eligible ids, minus anything answered or asked, within the frontier's first precedence group."""
    done = (
        _ids(req.context.get("answered")) | _ids(req.context.get("answers")) | _ids(req.context.get("asked"))
    )
    allowed = [i for i in dict.fromkeys(req.eligible) if i not in done]
    precedence = {c.item_id: c.precedence for c in req.candidates if c.precedence is not None}
    ranks = [precedence[i] for i in allowed if i in precedence]
    if ranks:
        first = min(ranks)
        allowed = [i for i in allowed if precedence.get(i, first) == first]
    return allowed


def is_reasoned(prompt: Prompt) -> bool:
    """A prompt that asks for the hypothesis JSON (ranker.v2+) gets the JSON schema; a bare-id prompt
    (ranker.v1, or a version the optimiser derived from it) keeps guided choice."""
    return '"hypotheses"' in prompt.text and '"pick"' in prompt.text


def ranker_schema(allowed: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "hypotheses": {
                "type": "array",
                "maxItems": MAX_HYPOTHESES,
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string", "maxLength": 80},
                        "why_item_ids": {
                            "type": "array",
                            "maxItems": 5,
                            "items": {"type": "string", "maxLength": 128},
                        },
                    },
                    "required": ["label", "why_item_ids"],
                    "additionalProperties": False,
                },
            },
            "candidates": {
                "type": "array",
                "maxItems": len(allowed),
                "items": {
                    "type": "object",
                    "properties": {
                        "item_id": {"type": "string", "enum": allowed},
                        "discriminates": {
                            "type": "array",
                            "maxItems": MAX_HYPOTHESES,
                            "items": {"type": "integer", "minimum": 0, "maximum": MAX_HYPOTHESES - 1},
                        },
                        "value": {"type": "number", "minimum": 0, "maximum": 1},
                    },
                    "required": ["item_id", "discriminates", "value"],
                    "additionalProperties": False,
                },
            },
            "pick": {"type": "string", "enum": allowed},
        },
        "required": ["hypotheses", "candidates", "pick"],
        "additionalProperties": False,
    }


def _score(entry: Any, allowed: list[str], n_hypotheses: int) -> tuple[str, float] | None:
    if not isinstance(entry, dict) or entry.get("item_id") not in allowed:
        return None
    value = entry.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
        return None
    splits = entry.get("discriminates")
    useful = isinstance(splits, list) and any(
        isinstance(h, int) and not isinstance(h, bool) and 0 <= h < max(n_hypotheses, 1) for h in splits
    )
    return entry["item_id"], float(value) * (1.0 if useful else NON_DISCRIMINATING_WEIGHT)


def decide(parsed: dict[str, Any] | None, allowed: list[str]) -> str | None:
    """The final pick: the highest-scored allowed candidate, the model's pick on ties or without
    usable scores; ``None`` when the output is invalid (no allowed pick)."""
    if not isinstance(parsed, dict):
        return None
    pick = parsed.get("pick")
    if not isinstance(pick, str) or pick not in allowed:
        return None
    hypotheses = parsed.get("hypotheses")
    n = len(hypotheses) if isinstance(hypotheses, list) else 0
    raw = parsed.get("candidates")
    scores: dict[str, float] = {}
    for entry in raw if isinstance(raw, list) else []:
        scored = _score(entry, allowed, n)
        if scored is not None and scored[0] not in scores:
            scores[scored[0]] = scored[1]
    if not scores:
        return pick
    best = max(scores.values())
    if scores.get(pick, -1.0) >= best:
        return pick
    return next(i for i in allowed if scores.get(i) == best)


def _reasoning(parsed: dict[str, Any]) -> dict[str, Any]:
    """Internal reasoning to store with the ranker event (never shown, never used by triage)."""
    hypotheses = parsed.get("hypotheses") if isinstance(parsed.get("hypotheses"), list) else []
    candidates = parsed.get("candidates") if isinstance(parsed.get("candidates"), list) else []
    return {"hypotheses": hypotheses[:MAX_HYPOTHESES], "candidates": candidates}


async def rank(deps: LaneDeps, req: RankRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("ranker")
    reasoned = is_reasoned(prompt)
    eligible = allowed_candidates(req) if reasoned else list(dict.fromkeys(req.eligible))
    input_obj = {"eligible": eligible, "context": req.context}

    def done(
        code: int,
        body: dict[str, Any],
        outcome: str,
        valid: bool,
        resolved: Any = None,
        output: Any = None,
    ) -> LaneOutcome:
        return finish(
            deps,
            lane="ranker",
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj=input_obj,
            output_obj=body if output is None else output,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=code,
            body={**body, "run_id": run_id},
        )

    if not eligible:
        return done(409, {"error": {"code": "no_rankable_item", "retryable": False}}, "invalid", True)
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
    labels = {c.item_id: c.label_tr for c in req.candidates if c.label_tr}
    offered: list[Any] = (
        [{"item_id": i, "label_tr": labels[i]} if i in labels else {"item_id": i} for i in eligible]
        if reasoned
        else eligible
    )
    messages = [
        {"role": "system", "content": prompt.text},
        {
            "role": "user",
            "content": json.dumps({"uygun_sorular": offered, "baglam": req.context}, ensure_ascii=False),
        },
    ]
    structured = {"json": ranker_schema(eligible)} if reasoned else {"choice": eligible}
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    try:
        result = await asyncio.wait_for(
            deps.llm.chat(
                resolved,
                messages,
                structured=structured,
                max_tokens=REASONED_MAX_TOKENS if reasoned else 24,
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
    invalid = {"error": {"code": "invalid_choice", "retryable": True}}
    if not reasoned:
        choice = result.text.strip().strip('"')
        if choice not in eligible:
            return done(502, invalid, "invalid", False, resolved)
        return done(200, {"item_id": choice}, "ok", True, resolved)
    parsed = parse_json_object(result.text)
    choice = decide(parsed, eligible)
    if parsed is None or choice is None:
        return done(502, invalid, "invalid", False, resolved, output=parsed or {"raw": "unparseable"})
    body = {"item_id": choice, "reasoning": _reasoning(parsed)}
    return done(200, body, "ok", True, resolved, output={**body, "model_pick": parsed.get("pick")})
