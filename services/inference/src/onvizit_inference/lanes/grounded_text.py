"""What the note and story lanes share: the request, the one model call and the judge.

The model is asked once for sentences that each cite fact ids. Whatever goes wrong (no consent, the
lane switched off, no endpoint, a timeout, an open breaker, an answer that is not the schema after
the repair call) ends in ``sentences=None``: the caller then assembles the template text and still
answers 200. The judge is a second, optional layer over sentences that already passed every
deterministic check; it answers one closed question and can only delete.
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Self

from pydantic import BaseModel, Field, model_validator

from onvizit_inference.lanes.common import LaneDeps
from onvizit_inference.lanes.grounding import (
    MAX_SENTENCE,
    Audience,
    GroundFact,
    ModelSentence,
    TemplateLine,
    check_sentence,
    check_templates,
    template_only_reason,
)
from onvizit_inference.model import LlmError, ModelRequest
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import Prompt, load_prompt
from onvizit_inference.registry import ResolvedLane

#: The registry lane whose endpoint writes reports (the note, the story and the judge use it).
REGISTRY_LANE = "summary"
JUDGE_YES, JUDGE_NO = "evet", "hayir"
MAX_FACTS = 300
_STATE = {"yes": "evet", "no": "hayır", "unknown": "bilmiyor", "value": "değer"}
#: Outcomes after which the answer is marked degraded (the model was wanted and did not help).
DEGRADED = frozenset({"degraded", "disabled", "no_consent", "timeout", "error", "invalid", "rejected"})
log = logging.getLogger("onvizit.inference.text")


def log_rejections(job: str, outcome: str, rejected: dict[str, int], kept: int, total: int) -> None:
    """Why model sentences were replaced by templates: the guards' codes and counts, never the text.
    ``kept`` model sentences of ``total`` survived; above the share limit every one is dropped."""
    if not rejected and outcome == "ok":
        return
    codes = ",".join(f"{code}:{n}" for code, n in sorted(rejected.items())) or "-"
    level = logging.WARNING if outcome in {"rejected", "invalid"} else logging.INFO
    log.log(
        level,
        "text_sentences_rejected",
        extra={"lane": job, "outcome": outcome, "codes": codes, "kept": kept, "total": total},
    )


class TextRequest(BaseModel):
    """Confirmed facts only: the caller never sends a fact the patient told but has not confirmed."""

    session_id: str = Field(min_length=1, max_length=64)
    facts: list[GroundFact] = Field(max_length=MAX_FACTS)
    #: The signed template sentences of these facts, in reading order (``template_sentences``).
    templates: list[TemplateLine] = Field(max_length=MAX_FACTS)
    #: The patient's name tokens and numbers, sent only so the scrubber knows them: never stored,
    #: logged, hashed into MEDLOG or passed to the model.
    identifiers: list[str] = Field(default_factory=list, max_length=10, repr=False)
    #: Judge calls per model sentence; 0 turns the judge off.
    judge_votes: int = Field(default=1, ge=0, le=5)
    #: Skip the model: the caller wants the template text (note and story disagreed, or a replay).
    force_template: bool = False
    department: str | None = None
    ai_processing_cross_border: bool = False

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        ids = [f.id for f in self.facts]
        if len(ids) != len(set(ids)):
            raise ValueError("a fact id is sent twice")
        check_templates(self.templates, self.by_id)
        return self

    @property
    def by_id(self) -> dict[str, GroundFact]:
        return {f.id: f for f in self.facts}


@dataclass
class Draft:
    #: The model's sentences, or None when there is no usable model output.
    sentences: list[ModelSentence] | None
    #: ok | short_circuit | forced | no_consent | disabled | degraded | timeout | error | invalid
    outcome: str
    resolved: ResolvedLane | None = None
    #: The whole validated answer (the note lane reads its complaint line from it).
    data: dict[str, Any] = field(default_factory=dict)


def sentence_schema(ids: list[str], max_len: int = MAX_SENTENCE) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "fact_ids": {"type": "array", "minItems": 1, "items": {"type": "string", "enum": ids}},
            "text": {"type": "string", "minLength": 1, "maxLength": max_len},
        },
        "required": ["fact_ids", "text"],
        "additionalProperties": False,
    }


def without_text_limits(schema: Any) -> Any:
    """``schema`` without ``maxLength`` on the sentence texts (``text``), at every level."""
    if isinstance(schema, list):
        return [without_text_limits(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: without_text_limits(v) for k, v in schema.items() if k != "properties"}
    if isinstance(schema.get("properties"), dict):
        out["properties"] = {
            name: (
                {k: v for k, v in sub.items() if k != "maxLength"}
                if name == "text" and isinstance(sub, dict)
                else without_text_limits(sub)
            )
            for name, sub in schema["properties"].items()
        }
    return out


def model_input(req: TextRequest, *, wordable_only: bool = False) -> dict[str, Any]:
    """The user payload: every confirmed fact as data, the template-only ones marked ``sabit``. With
    ``wordable_only`` (the note, sim review r31 F3) only the facts a model sentence may state are sent, so
    it never writes a sentence the guards replace by its template (``template_only``)."""
    if wordable_only:
        return {
            "bilgiler": [
                {
                    "id": f.id,
                    "baslik": f.label_tr,
                    "deger": scrub(f.value_tr, req.identifiers).text,
                    "durum": _STATE[f.polarity],
                }
                for f in wordable(req)
            ]
        }
    return {
        "bilgiler": [
            {
                "id": f.id,
                "baslik": f.label_tr,
                "deger": scrub(f.value_tr, req.identifiers).text,
                "durum": _STATE[f.polarity],
                "sabit": template_only_reason(f) is not None,
            }
            for f in req.facts
        ]
    }


def wordable(req: TextRequest) -> list[GroundFact]:
    """The confirmed facts a model sentence may state (no template-only class)."""
    return [f for f in req.facts if template_only_reason(f) is None]


async def draft(
    deps: LaneDeps,
    req: TextRequest,
    *,
    job: str,
    prompt: Prompt,
    schema: dict[str, Any],
    max_tokens: int = 1500,
    wordable_only: bool = False,
    use_model: bool = True,
    check_schema: dict[str, Any] | None = None,
) -> Draft:
    """One model call for the sentences; never raises for a model failure. ``use_model`` False: the
    template text without a model call (``model.note.model_text``), outcome ``forced``. ``check_schema``:
    what our side checks, when wider than what is sent (a citation the wire schema leaves out is the
    guards' to replace, sentence by sentence, not a reason to void the answer)."""
    if req.force_template or not use_model:
        return Draft(None, "forced")
    if not any(template_only_reason(f) is None for f in req.facts):
        return Draft(None, "short_circuit")  # nothing a model may word
    if not req.ai_processing_cross_border:
        return Draft(None, "no_consent")
    if not (await deps.registry.lane(REGISTRY_LANE)).enabled:
        return Draft(None, "disabled")
    resolved = await deps.registry.resolve(REGISTRY_LANE)
    if resolved is None:
        return Draft(None, "degraded")
    if deps.gpu is not None and resolved.managed:
        deps.gpu.touch()
    try:
        result = await deps.llm.complete(
            resolved,
            ModelRequest(
                job=job,
                instructions=prompt.text,
                input=json.dumps(model_input(req, wordable_only=wordable_only), ensure_ascii=False),
                schema=schema,
                # Each sentence's length is checked by the guards (check_sentence): a sentence that is too
                # long is dropped there, and the others stay.
                check_schema=without_text_limits(check_schema or schema),
                max_output_tokens=deps.llm.max_tokens(REGISTRY_LANE, max_tokens),
                priority="background",
            ),
        )
    except LlmError as exc:
        return Draft(None, "timeout" if exc.code == "timeout" else "error", resolved)
    if not result.schema_valid or result.data is None:
        return Draft(None, "invalid", resolved)
    sentences = [ModelSentence(text=s["text"], fact_ids=s["fact_ids"]) for s in result.data["sentences"]]
    return Draft(sentences, "ok", resolved, result.data)


async def _vote(deps: LaneDeps, resolved: ResolvedLane, prompt: Prompt, payload: str) -> bool:
    """True when this vote says the sentence is supported. No answer is a "no"."""
    try:
        result = await deps.llm.complete(
            resolved,
            ModelRequest(
                job="judge",
                instructions=prompt.text,
                input=payload,
                choices=(JUDGE_YES, JUDGE_NO),
                max_output_tokens=8,
                priority="background",
            ),
        )
    except LlmError:
        return False
    return result.schema_valid and result.text == JUDGE_YES


async def judged_down(
    deps: LaneDeps,
    req: TextRequest,
    resolved: ResolvedLane | None,
    sentences: list[ModelSentence],
    audience: Audience,
    *,
    max_len: int = MAX_SENTENCE,
) -> set[int]:
    """Indices of ``sentences`` the judge deletes. Only sentences that passed every deterministic
    check are judged; a sentence goes when "no" votes are the majority (one vote: one "no")."""
    if resolved is None or req.judge_votes <= 0:
        return set()
    facts = req.by_id
    prompt = load_prompt("judge")
    asked: list[int] = []
    calls = []
    for n, s in enumerate(sentences):
        if check_sentence(s.text, s.fact_ids, facts, audience, identifiers=req.identifiers, max_len=max_len):
            continue
        payload = json.dumps(
            {
                "cumle": s.text,
                "bilgiler": [
                    {
                        "baslik": facts[i].label_tr,
                        "deger": scrub(facts[i].value_tr, req.identifiers).text,
                        "durum": _STATE[facts[i].polarity],
                    }
                    for i in dict.fromkeys(s.fact_ids)
                ],
            },
            ensure_ascii=False,
        )
        asked.append(n)
        calls += [_vote(deps, resolved, prompt, payload) for _ in range(req.judge_votes)]
    votes = await asyncio.gather(*calls)
    down: set[int] = set()
    for k, n in enumerate(asked):
        mine = votes[k * req.judge_votes : (k + 1) * req.judge_votes]
        if mine.count(False) * 2 > len(mine):
            down.add(n)
    return down


def prompt_name(prompt: Prompt) -> str:
    """``note.v1``: the prompt as it is named in the stored row (no hash, no model name)."""
    return f"{prompt.lane}.v{prompt.version}"
