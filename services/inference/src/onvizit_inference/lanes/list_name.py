"""List-name lane: a patient's unmatched word(s) → one name of the signed lexicon, or none.

services/api sends the words of a bare reply to a list-opening yes/no item that the deterministic
reader could not name ("dolorex", "diyabetus") with the lexicon's nearest names; the model may only
pick one of those names (a JSON-schema enum) or none. The answer is checked again here (the name must be
one of the names sent) and by services/api (in the lexicon, close enough to the words:
``onvizit_protocols.medicines.model_entry``). The model never writes text for the patient: the booth
shows a lexicon name or the patient's own words, marked unverified, and records nothing until the
patient confirms (P2). Without consent or a model it returns ``degraded``.
"""

from __future__ import annotations

import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome, Timer, finish, within
from onvizit_inference.model import LlmError, parse_json_object
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt

MAX_NAMES = 30


class ListNameRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    words: str = Field(min_length=1, max_length=80)
    kind: Literal["medicines", "allergies", "conditions"] = "medicines"
    names: list[str] = Field(min_length=1, max_length=MAX_NAMES)
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    ai_processing_cross_border: bool = False
    # The booth's interactive budget (services/api ``model.interactive_budget_ms``): the patient waits on it.
    deadline_ms: int | None = Field(default=None, ge=100, le=120000)


def list_name_schema(names: list[str]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "name": {"anyOf": [{"type": "string", "enum": names}, {"type": "null"}]},
            "looks_like_name": {"type": "boolean"},
        },
        "required": ["name", "looks_like_name"],
        "additionalProperties": False,
    }


def validate_name(parsed: dict[str, Any] | None, names: list[str]) -> tuple[dict[str, Any], bool]:
    """The model's pick, kept only when it is one of ``names``; ``looks_like_name`` a strict bool."""
    if parsed is None or "name" not in parsed:
        return {"name": None, "looks_like_name": False}, False
    name = parsed.get("name")
    looks = parsed.get("looks_like_name") is True
    if name is not None and name not in names:
        return {"name": None, "looks_like_name": looks}, False
    return {"name": name, "looks_like_name": looks or name is not None}, True


async def list_name(deps: LaneDeps, req: ListNameRequest, prompt: Prompt | None = None) -> LaneOutcome:
    timer = Timer()
    run_id = uuid7()
    prompt = prompt or load_prompt("list_name")
    scrubbed = scrub(req.words, req.identifiers)
    deps.metrics.pii_redactions.inc(scrubbed.redaction_count)
    names = list(dict.fromkeys(n for n in req.names if n.strip()))[:MAX_NAMES]
    input_obj = {"words": scrubbed.text, "kind": req.kind, "names": names, "language": req.language}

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

    degraded = {"name": None, "looks_like_name": False, "degraded": True}
    if not req.ai_processing_cross_border:
        return done(degraded, "no_consent", True)
    if not (await deps.registry.lane("extraction")).enabled:
        return done(degraded, "disabled", True)
    resolved = await deps.registry.resolve("extraction")
    if resolved is None:
        return done(degraded, "degraded", True)
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    # Booth latency: what is the same for every call first and the patient's words last, so the model
    # server's prefix cache holds the prompt and the name list (tests/test_prompt_prefix.py).
    user = {"tur": req.kind, "adlar": names, "dil": req.language, "kelime": scrubbed.text}
    messages = [
        {"role": "system", "content": prompt.text},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]
    try:
        result = await within(
            req.deadline_ms,
            deps.llm.chat(resolved, messages, structured={"json": list_name_schema(names)}, max_tokens=80),
        )
    except LlmError as exc:
        return done(degraded, "timeout" if exc.code == "timeout" else "error", True, resolved)
    body, valid = validate_name(parse_json_object(result.text), names)
    return done({**body, "degraded": False}, "ok" if valid else "invalid", valid, resolved)
