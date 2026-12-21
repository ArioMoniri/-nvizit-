"""Translation lane (owner decision 118): the patient's questions for the doctor, in Turkish.

A session that did not run in Turkish keeps the patient's questions (``_onvizit.patient_questions``,
decision 106) in the patient's own words; this lane gives the doctor a Turkish translation of each,
stored beside them and marked ``machine_translated``. Doctor-facing only: the model never writes a text
a patient sees. A translation only: nothing added, no answer, no explanation, no correction. Every
translation passes :func:`onvizit_protocols.translation.check` here and again in the api; one that
fails, or is late or missing, is no translation (``null``) and the record keeps the patient's words.
The patient's identifiers are masked before the text leaves the service (``pii.scrub``).
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Literal

from onvizit_protocols import translation as guard
from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish
from onvizit_inference.model import LlmError, ModelRequest
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

JOB = "translate"
REGISTRY_LANE = "summary"
MAX_TEXTS = 10


class TranslateRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    # The session's language; a Turkish session needs no translation.
    language: Literal["en", "ar", "ru"]
    # The patient's questions, in their own words: the only patient words the lane sees.
    texts: list[str] = Field(min_length=1, max_length=MAX_TEXTS)
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    deadline_ms: int = Field(default=2500, ge=100, le=5000)


def model_schema(count: int) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["items"],
        "properties": {
            "items": {
                "type": "array",
                "maxItems": count,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["n", "tr"],
                    "properties": {
                        "n": {"type": "integer", "minimum": 1, "maximum": count},
                        "tr": {"type": ["string", "null"], "maxLength": guard.MAX_LENGTH},
                    },
                },
            }
        },
    }


async def translate(deps: LaneDeps, req: TranslateRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt(JOB)
    texts = [t[:2000] for t in req.texts]
    none: list[str | None] = [None] * len(texts)

    def done(
        translations: list[str | None],
        outcome: str,
        valid: bool,
        rejected: list[list[str]],
        resolved: Any = None,
    ) -> LaneOutcome:
        body = {"translations": translations, "validator": guard.VERSION, "rejected": rejected}
        return finish(
            deps,
            lane=REGISTRY_LANE,
            metric_lane=JOB,
            run_id=run_id,
            session_id=req.session_id,
            resolved=resolved,
            prompt=prompt,
            input_obj={"language": req.language, "texts": texts},
            output_obj=body,
            schema_valid=valid,
            outcome=outcome,
            timer=timer,
            status_code=200,
            body={**body, "run_id": run_id},
        )

    if not req.ai_processing_cross_border:
        return done(none, "no_consent", True, [])
    if not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        return done(none, "disabled", True, [])
    resolved = await deps.registry.resolve(REGISTRY_LANE)
    if resolved is None:
        return done(none, "degraded", True, [])
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    sent = [scrub(text, req.identifiers).text for text in texts]
    user = {"dil": req.language, "sorular": [{"n": n, "metin": text} for n, text in enumerate(sent, start=1)]}
    request = ModelRequest(
        job=JOB,
        instructions=prompt.text,
        input=json.dumps(user, ensure_ascii=False),
        schema=model_schema(len(sent)),
        max_output_tokens=min(1500, 40 + sum(len(text) for text in sent)),
        priority="background",
    )
    budget_ms = min(req.deadline_ms, resolved.config.timeout_ms)
    try:
        result = await asyncio.wait_for(
            deps.llm.complete(resolved, request), timeout=max(0.05, (budget_ms - timer.ms) / 1000.0)
        )
    except TimeoutError:
        return done(none, "timeout", True, [], resolved)
    except LlmError as exc:
        return done(none, "timeout" if exc.code == "timeout" else "error", True, [], resolved)
    if not result.schema_valid:
        return done(none, "invalid", False, [["schema"]] * len(sent), resolved)
    items = result.data.get("items") if isinstance(result.data, dict) else None
    proposed: dict[int, Any] = {}
    for item in items if isinstance(items, list) else []:
        n = item.get("n") if isinstance(item, dict) else None
        if isinstance(n, int) and 1 <= n <= len(sent) and n not in proposed:
            proposed[n] = item.get("tr")
    translations: list[str | None] = []
    rejected: list[list[str]] = []
    for n, original in enumerate(sent, start=1):
        text = proposed.get(n)
        reasons = (
            guard.check(original, text, identifiers=req.identifiers) if isinstance(text, str) else ["empty"]
        )
        rejected.append(reasons)
        translations.append(None if reasons else guard.clean(text))  # type: ignore[arg-type]
    if any(rejected):
        deps.metrics.extraction_dropped.labels(reason=f"{JOB}_rejected").inc()
    return done(translations, "ok", True, rejected, resolved)
