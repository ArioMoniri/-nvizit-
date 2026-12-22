"""Rank plan lane (``POST /internal/rank/plan``): the ranker.v2 hidden differential, off the deadline path.

``ranker.v2`` reasons well but generates a few hundred tokens, far beyond the 800 ms question deadline
on the A10. The plan keeps the reasoning and moves it out of the question path: services/api calls it
in the background after an answer, the end of the narrative or new reply facts, with a generous
deadline (``ONVIZIT_RANK_PLAN_DEADLINE_MS``, default 15 s, at most 30 s; the registry's ranker timeout
does not cap it). At question time services/api picks the highest-scored item of the frontier slice
from the cached plan without a model call (``onvizit_protocols.rank_plan.plan_pick``).

Compact by construction, because output tokens are what costs time:

* at most five hypotheses, each a short label (``LABEL_MAX_CHARS``), no "why" lists, no prose;
* items are scored by their index in the offered list, values are one digit (0..9), and hypotheses by
  index: ``{"h": [...], "s": [{"i": 3, "v": 8, "d": [0, 2]}, ...]}``;
* ``max_tokens`` follows the item count (``max_tokens_for``), at most ``MAX_PLAN_ITEMS`` items offered;
* the system prompt is a fixed file and the user message starts with the slowest-changing context
  (department, then the append-only answers), so vLLM prefix caching reuses the prefill.

The response scores *every* allowed item (eligible minus answered and asked, in follow-up order):
``{"hypotheses": [labels], "scores": [{"item_id", "value" 0..1, "discriminates": [hypothesis
indices]}], "completion_tokens"}``; an item the model did not score, or beyond the cap, has value 0.
The hypotheses are internal reasoning: services/api stores them only in the ``question_presented``
event that used the plan; they never reach the patient, the summary, triage (P1), logs or metrics,
and MEDLOG (lane ``ranker``, prompt ``rank_plan.v<N>``) keeps only hashes.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.lanes.rank import RankCandidate, _ids
from onvizit_inference.model import LlmError, parse_json_object
from onvizit_inference.prompts import Prompt, load_prompt

MEDLOG_LANE = "ranker"
METRIC_LANE = "ranker_plan"
PROMPT_LANE = "rank_plan"
MAX_HYPOTHESES = 5
LABEL_MAX_CHARS = 40
MAX_PLAN_ITEMS = 40
VALUE_DIGITS = 9
# Output token budget: the opening and five maximum-length labels, then one entry per item (worst
# case: a two-digit index, every hypothesis listed). Measured with the fake model in
# tests/test_rank_plan.py against the longest output the schema allows.
PLAN_BASE_TOKENS = 100
PLAN_ITEM_TOKENS = 24
DEADLINE_MARGIN_MS = 50
MAX_DEADLINE_MS = 30000
# Context keys in prefix-cache order: stable first, append-only next, volatile last.
_CONTEXT_ORDER = ("department", "complaint", "answers", "answered", "facts", "asked")


class RankPlanRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    eligible: list[str] = Field(min_length=1, max_length=300)
    candidates: list[RankCandidate] = Field(default_factory=list, max_length=300)
    context: dict[str, Any] = Field(default_factory=dict)
    deadline_ms: int | None = Field(default=None, ge=1000, le=MAX_DEADLINE_MS)
    ai_processing_cross_border: bool = False


def max_tokens_for(n_items: int) -> int:
    return PLAN_BASE_TOKENS + PLAN_ITEM_TOKENS * max(1, min(n_items, MAX_PLAN_ITEMS))


def plan_items(req: RankPlanRequest) -> list[str]:
    """Every eligible id not yet answered or asked, in follow-up order (all precedence groups: the
    slice at question time may differ from today's first group)."""
    ctx = req.context
    done = _ids(ctx.get("answered")) | _ids(ctx.get("answers")) | _ids(ctx.get("asked"))
    return [i for i in dict.fromkeys(req.eligible) if i not in done]


def plan_schema(n: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "h": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_HYPOTHESES,
                "items": {"type": "string", "maxLength": LABEL_MAX_CHARS},
            },
            "s": {
                "type": "array",
                "minItems": n,
                "maxItems": n,
                "items": {
                    "type": "object",
                    "properties": {
                        "i": {"type": "integer", "minimum": 0, "maximum": n - 1},
                        "v": {"type": "integer", "minimum": 0, "maximum": VALUE_DIGITS},
                        "d": {
                            "type": "array",
                            "maxItems": MAX_HYPOTHESES,
                            "items": {"type": "integer", "minimum": 0, "maximum": MAX_HYPOTHESES - 1},
                        },
                    },
                    "required": ["i", "v", "d"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["h", "s"],
        "additionalProperties": False,
    }


def ordered_context(ctx: dict[str, Any]) -> dict[str, Any]:
    head = {k: ctx[k] for k in _CONTEXT_ORDER if k in ctx}
    return head | {k: ctx[k] for k in sorted(ctx) if k not in head}


def _int(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def expand(
    parsed: dict[str, Any] | None, items: list[str], offered: int
) -> tuple[dict[str, Any] | None, bool]:
    """Compact model output → (``{"hypotheses", "scores"}`` for every item, schema-valid?).
    ``None`` when nothing usable came back (no hypothesis or no valid entry)."""
    if not isinstance(parsed, dict):
        return None, False
    raw_h = parsed.get("h")
    raw_s = parsed.get("s")
    valid = isinstance(raw_h, list) and isinstance(raw_s, list)
    hypotheses: list[str] = []
    index: dict[int, int] = {}  # model's hypothesis index → cleaned index
    for k, h in enumerate(raw_h if isinstance(raw_h, list) else []):
        label = h.strip()[:LABEL_MAX_CHARS] if isinstance(h, str) else ""
        if not label or len(hypotheses) == MAX_HYPOTHESES:
            valid = False
            continue
        index[k] = len(hypotheses)
        hypotheses.append(label)
    scored: dict[int, dict[str, Any]] = {}
    for entry in raw_s if isinstance(raw_s, list) else []:
        i = _int(entry.get("i")) if isinstance(entry, dict) else None
        v = _int(entry.get("v")) if isinstance(entry, dict) else None
        d = entry.get("d") if isinstance(entry, dict) else None
        if i is None or v is None or not 0 <= i < offered or not 0 <= v <= VALUE_DIGITS or i in scored:
            valid = False
            continue
        splits = (
            sorted({index[h] for h in d if _int(h) is not None and h in index}) if isinstance(d, list) else []
        )
        if not isinstance(d, list) or len(splits) != len(d):
            valid = False
        scored[i] = {"value": round(v / VALUE_DIGITS, 3), "discriminates": splits}
    if not hypotheses or not scored:
        return None, False
    valid = valid and len(scored) == offered
    scores = [
        {"item_id": item, **scored.get(k, {"value": 0.0, "discriminates": []})}
        for k, item in enumerate(items)
    ]
    return {"hypotheses": hypotheses, "scores": scores}, valid


async def rank_plan(deps: LaneDeps, req: RankPlanRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt(PROMPT_LANE)
    items = plan_items(req)
    context = ordered_context(req.context)
    input_obj = {"eligible": items, "context": context}

    def done(code: int, body: dict[str, Any], outcome: str, valid: bool, resolved: Any = None) -> LaneOutcome:
        return finish(
            deps,
            lane=MEDLOG_LANE,
            metric_lane=METRIC_LANE,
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

    if not items:
        return done(409, {"error": {"code": "no_rankable_item", "retryable": False}}, "invalid", True)
    if len(items) == 1:
        body = {
            "hypotheses": [],
            "scores": [{"item_id": items[0], "value": 1.0, "discriminates": []}],
            "completion_tokens": 0,
        }
        return done(200, body, "short_circuit", True)
    if not req.ai_processing_cross_border:
        return done(503, {"error": {"code": "no_consent", "retryable": False}}, "no_consent", True)
    cfg = await deps.registry.lane(MEDLOG_LANE)
    if not cfg.enabled:
        return done(503, {"error": {"code": "lane_disabled", "retryable": False}}, "disabled", True)
    resolved = await deps.registry.resolve(MEDLOG_LANE)
    if resolved is None:
        return done(503, {"error": {"code": "gpu_not_ready", "retryable": True}}, "degraded", True)

    deadline_ms = min(req.deadline_ms or deps.settings.rank_plan_deadline_ms, MAX_DEADLINE_MS)
    budget_s = max(0.01, (deadline_ms - DEADLINE_MARGIN_MS - timer.ms) / 1000.0)
    offered = items[:MAX_PLAN_ITEMS]
    labels = {c.item_id: c.label_tr for c in req.candidates if c.label_tr}
    questions = [
        {"i": k, "item_id": i, **({"label_tr": labels[i]} if i in labels else {})}
        for k, i in enumerate(offered)
    ]
    # Booth latency: the questions (they change least between steps) before the context
    # (tests/test_prompt_prefix.py).
    user = json.dumps(
        {"uygun_sorular": questions, "baglam": context}, ensure_ascii=False, separators=(",", ":")
    )
    messages = [{"role": "system", "content": prompt.text}, {"role": "user", "content": user}]
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    try:
        result = await asyncio.wait_for(
            deps.llm.chat(
                resolved,
                messages,
                structured={"json": plan_schema(len(offered))},
                max_tokens=max_tokens_for(len(offered)),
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
    plan, valid = expand(parse_json_object(result.text), items, len(offered))
    if plan is None:
        return done(502, {"error": {"code": "invalid_plan", "retryable": True}}, "invalid", False, resolved)
    # A partial or repeated answer still plans (missing items score 0); schema_valid records it.
    body = {**plan, "completion_tokens": result.completion_tokens}
    return done(200, body, "ok", valid, resolved)
