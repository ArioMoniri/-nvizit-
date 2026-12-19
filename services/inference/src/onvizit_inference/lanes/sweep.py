"""What the red check and context flag lanes share: both read one text and may only answer with ids
from a signed list, each with a verbatim quote that is found in the text the model was sent."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.lanes.extract import MAX_QUOTE, locate
from onvizit_inference.model import LlmError, ModelRequest
from onvizit_inference.pii import ScrubResult
from onvizit_inference.prompts import Prompt

# Registry lane (endpoint, model, switch) and MEDLOG lane of both sweeps: the extraction model.
REGISTRY_LANE = "extraction"


def id_quote_schema(list_key: str, id_key: str, ids: list[str], max_items: int) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            list_key: {
                "type": "array",
                "maxItems": max_items,
                "items": {
                    "type": "object",
                    "properties": {
                        id_key: {"type": "string", "enum": ids},
                        "quote": {"type": "string", "minLength": 1, "maxLength": MAX_QUOTE},
                    },
                    "required": [id_key, "quote"],
                    "additionalProperties": False,
                },
            }
        },
        "required": [list_key],
        "additionalProperties": False,
    }


@dataclass
class Picked:
    """Ids that passed, in the model's order, each with the span of its quote in the original text."""

    entries: list[dict[str, Any]] = field(default_factory=list)
    dropped: dict[str, int] = field(default_factory=dict)
    schema_valid: bool = True


def pick(
    parsed: dict[str, Any] | None,
    *,
    list_key: str,
    id_key: str,
    allowed: list[str],
    scrubbed: ScrubResult,
    max_items: int,
    reject: Callable[[str, tuple[int, int]], str | None] | None = None,
) -> Picked:
    """Keep an entry only when its id is in ``allowed`` and its quote is found in the scrubbed text,
    away from every redaction. Anything else the model wrote (levels, comments, other keys) is not
    read. ``reject`` may name one more drop reason for an id and its located quote."""
    out = Picked()

    def drop(reason: str) -> None:
        out.dropped[reason] = out.dropped.get(reason, 0) + 1

    if parsed is None or not isinstance(parsed.get(list_key), list):
        out.schema_valid = False
        drop("unparseable")
        return out
    if set(parsed) - {list_key}:
        out.schema_valid = False
    seen: set[str] = set()
    for raw in parsed[list_key][:max_items]:
        if not isinstance(raw, dict) or set(raw) - {id_key, "quote"}:
            out.schema_valid = False
        entry_id = raw.get(id_key) if isinstance(raw, dict) else None
        if not isinstance(entry_id, str) or entry_id not in allowed:
            out.schema_valid = False
            drop("unknown_id")
            continue
        quote = raw.get("quote")
        if not isinstance(quote, str) or not quote.strip():
            out.schema_valid = False
            drop("no_quote")
            continue
        found = locate(scrubbed.text, quote)
        if found is None:
            drop("span_not_found")
            continue
        if scrubbed.span_touches_redaction(*found):
            drop("span_pii")
            continue
        start, end = scrubbed.to_original(*found)
        if end <= start:
            drop("span_not_found")
            continue
        extra = reject(entry_id, found) if reject is not None else None
        if extra is not None:
            drop(extra)
            continue
        if entry_id in seen:
            drop("duplicate")
            continue
        seen.add(entry_id)
        out.entries.append({id_key: entry_id, "spans": [{"start": start, "end": end}]})
    return out


async def run_sweep(
    deps: LaneDeps,
    *,
    job: str,
    session_id: str,
    prompt: Prompt,
    input_obj: Any,
    list_key: str,
    consent: bool,
    nothing_to_ask: bool,
    user: dict[str, Any],
    schema: dict[str, Any],
    deadline_ms: int | None,
    validate: Callable[[dict[str, Any] | None], Picked],
) -> LaneOutcome:
    """One sweep: gates, one model call under a deadline, validation, MEDLOG. Always a 200: without
    consent, a model or an answer in time the list is empty and ``degraded`` is true, and the caller
    carries on with the rules it already ran."""
    timer = Timer()
    run_id = uuid7()

    def done(entries: list[dict[str, Any]], outcome: str, valid: bool, resolved: Any = None) -> LaneOutcome:
        body = {list_key: entries, "degraded": outcome not in {"ok", "invalid", "skipped"}}
        return finish(
            deps,
            lane=REGISTRY_LANE,
            metric_lane=job,
            run_id=run_id,
            session_id=session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj=input_obj,
            output_obj=body,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={**body, "run_id": run_id},
        )

    if nothing_to_ask:
        return done([], "skipped", True)
    if not consent:
        return done([], "no_consent", True)
    if not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        return done([], "disabled", True)
    resolved = await deps.registry.resolve(REGISTRY_LANE)
    if resolved is None:
        return done([], "degraded", True)
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    budget_ms = min(deadline_ms or deps.settings.sweep_deadline_ms, resolved.config.timeout_ms)
    request = ModelRequest(
        job=job,
        instructions=prompt.text,
        input=json.dumps(user, ensure_ascii=False),
        schema=schema,
        max_output_tokens=600,
        priority="interactive",
    )
    try:
        result = await asyncio.wait_for(
            deps.llm.complete(resolved, request), timeout=max(0.05, (budget_ms - timer.ms) / 1000.0)
        )
    except TimeoutError:
        return done([], "timeout", True, resolved)
    except LlmError as exc:
        return done([], "timeout" if exc.code == "timeout" else "error", True, resolved)
    picked = validate(result.data)
    for reason, count in picked.dropped.items():
        deps.metrics.extraction_dropped.labels(reason=f"{job}_{reason}").inc(count)
    valid = picked.schema_valid and result.schema_valid
    return done(picked.entries, "ok" if valid else "invalid", valid, resolved)
