"""Interpret lane: one free-text answer to one scripted question → candidate values to confirm.

Same guard as extraction: a candidate survives only if its verbatim quote is in the answer and holds
the words that state the value (``answer_support.supports``); a yes/no "no" (or a multiple-choice
"none") also needs one of the item's own terms in the negated clause (``guards.negated_term_score``):
"şu an yok" beside "merdivende sıkışıyor" names no item and is no answer (sim-review r2, R2-C1).
The lane proposes; the patient confirms; triage runs on confirmed codes only (P1, P2). Without consent
or a model it returns ``degraded`` and services/api answers from the deterministic keyword reader
instead.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from onvizit_protocols.answer_support import supports
from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish, within
from onvizit_inference.lanes.extract import locate, normalise_value
from onvizit_inference.lanes.guards import has_terms, is_negative, negated_term_score
from onvizit_inference.model import LlmError, parse_json_object
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

MAX_CANDIDATES = 3


class InterpretRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    item: CatalogueItem
    text: str = Field(min_length=1, max_length=2000)
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    # The booth's interactive budget (services/api ``model.interactive_budget_ms``): the patient waits on it.
    deadline_ms: int | None = Field(default=None, ge=100, le=120000)


def interpret_schema(item: CatalogueItem) -> dict[str, Any]:
    if item.kind in {"single_choice", "multi_choice"}:
        value: dict[str, Any] = {"type": "string", "enum": [o.code for o in item.options]}
    elif item.kind == "yes_no":
        value = {"type": "string", "enum": ["yes", "no", "unknown"]}
    elif item.kind in {"number", "scale"}:
        value = {"type": "number"}
    else:
        value = {"type": "string", "maxLength": 200}
    return {
        "type": "object",
        "properties": {
            "candidates": {
                "type": "array",
                "maxItems": MAX_CANDIDATES,
                "items": {
                    "type": "object",
                    "properties": {
                        "value": value,
                        "quote": {"type": "string", "minLength": 1, "maxLength": 300},
                    },
                    "required": ["value", "quote"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["candidates"],
        "additionalProperties": False,
    }


def validate_candidates(
    parsed: dict[str, Any] | None, item: CatalogueItem, text: str, language: str = "tr"
) -> tuple[list[dict[str, Any]], bool]:
    if parsed is None or not isinstance(parsed.get("candidates"), list):
        return [], False
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    terms = item.terms()
    for raw in parsed["candidates"][:MAX_CANDIDATES]:
        if not isinstance(raw, dict) or not isinstance(raw.get("quote"), str):
            continue
        found = locate(text, raw["quote"])
        norm = normalise_value(item, raw.get("value"))
        if found is None or norm is None:
            continue
        quote = text[found[0] : found[1]]
        support = supports(terms, norm[0], quote, text)
        key = json.dumps(norm[0], ensure_ascii=False)
        if support is None or key in seen:
            continue
        if (
            is_negative(item, norm[0])
            and has_terms(item, language)
            and not negated_term_score(item, quote, language)
        ):
            continue  # a "no" whose negated clause names no term of the item

        seen.add(key)
        out.append(
            {
                "value": norm[0],
                "value_tr": norm[1],
                "quote": quote,
                "confirm_explicitly": support.confirm_explicitly or item.red_flag,
            }
        )
    return out, True


async def interpret(deps: LaneDeps, req: InterpretRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("interpret")
    scrubbed = scrub(req.text, req.identifiers)
    deps.metrics.pii_redactions.inc(scrubbed.redaction_count)
    input_obj = {"text": scrubbed.text, "item": req.item.item_id, "language": req.language}

    def done(body: dict[str, Any], outcome: str, valid: bool, resolved: Any = None) -> LaneOutcome:
        # MEDLOG lane "extraction": the same model and consent; the prompt tag tells them apart.
        return finish(
            deps,
            lane="extraction",
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj=input_obj,
            output_obj={k: v for k, v in body.items() if k != "run_id"},
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={**body, "run_id": run_id},
        )

    degraded = {"candidates": [], "degraded": True}
    if not req.ai_processing_cross_border:
        return done(degraded, "no_consent", True)
    if not (await deps.registry.lane("extraction")).enabled:
        return done(degraded, "disabled", True)
    resolved = await deps.registry.resolve("extraction")
    if resolved is None:
        return done(degraded, "degraded", True)
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    # Booth latency: the patient's words last (tests/test_prompt_prefix.py).
    user = {"madde": req.item.prompt_view(), "dil": req.language, "metin": scrubbed.text}
    messages = [
        {"role": "system", "content": prompt.text},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]
    try:
        result = await within(
            req.deadline_ms,
            deps.llm.chat(
                resolved, messages, structured={"json": interpret_schema(req.item)}, max_tokens=400
            ),
        )
    except LlmError as exc:
        return done(degraded, "timeout" if exc.code == "timeout" else "error", True, resolved)
    # Quotes are checked against the anonymised text the model saw.
    candidates, valid = validate_candidates(
        parse_json_object(result.text), req.item, scrubbed.text, req.language
    )
    return done({"candidates": candidates, "degraded": False}, "ok" if valid else "invalid", valid, resolved)
