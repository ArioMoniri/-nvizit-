"""Gatekeeper verifiers: small declarative pre/post checks at each stage boundary.

Each verifier looks at one stage's input or output (shapes, field names, counts, codes; never what a
patient said), returns whether it held and, when it did not, marks the current step as the origin of the
trace with the check's id (:func:`onvizit_obs.steps.fail_check`). A verifier never raises and never blocks
the patient's flow: the safety guards that do block are elsewhere and unchanged. :data:`CHECKS` is the
closed list of check ids with the admin panel's words for each.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from typing import Any

from onvizit_obs import steps

#: Every check id and what it means when it fails (Turkish, the admin panel's words).
CHECKS: dict[str, str] = {
    "openapi.route_known": "İstek, sözleşmede (OpenAPI) olmayan bir adrese gitti",
    "openapi.request_shape": "İstek gövdesi sözleşmedeki şekle uymuyor",
    "gateway.route_known": "Kiosk, ağ geçidinin sunmadığı bir sayfayı istedi",
    "wire.fields_allowed": "Bağdaştırıcının gövdesinde bu bağlantının kabul etmediği alanlar var",
    "adapter.matches_config": "Kullanılan bağdaştırıcı ayarlardaki değil",
    "lane.output_schema": "Modelin yanıtı hattın şemasına uymuyor",
    "extraction.fact_schema": "Çıkarılan bilgiler bilgi şemasına uymuyor",
    "extraction.turn_current": "Çıkarım bittiğinde görüşme o turdan ilerlemişti (eski sonuç)",
    "merge.accounted": "Birleştirmede reddedilen bir bilginin nedeni yok",
    "engine.event_accepted": "Kural motoru olayı reddetti",
    "projection.severity_binary": "Klinik önem yalnızca red veya non_red olabilir",
    "tts.audio": "Seslendirme ses döndürmedi (audio/* ve boş olmayan)",
    "log.reachable": "Günlük satırları dosyaya ulaşmıyor",
}

#: The fields each outgoing wire may carry (top-level keys of the JSON body).
WIRES: dict[str, frozenset[str]] = {
    # OpenAI Chat Completions request body (platform.openai.com/docs/api-reference/chat/create).
    "openai.chat_completions": frozenset(
        {
            "model",
            "messages",
            "temperature",
            "top_p",
            "n",
            "stream",
            "stream_options",
            "stop",
            "max_tokens",
            "max_completion_tokens",
            "presence_penalty",
            "frequency_penalty",
            "logit_bias",
            "logprobs",
            "top_logprobs",
            "user",
            "seed",
            "response_format",
            "tools",
            "tool_choice",
            "parallel_tool_calls",
            "reasoning_effort",
            "metadata",
            "store",
            "modalities",
            "prediction",
            "audio",
            "service_tier",
        }
    ),
    # OpenAI Responses request body.
    "openai.responses": frozenset(
        {
            "model",
            "input",
            "instructions",
            "max_output_tokens",
            "temperature",
            "top_p",
            "text",
            "tools",
            "tool_choice",
            "reasoning",
            "metadata",
            "store",
            "stream",
            "truncation",
            "user",
            "previous_response_id",
            "parallel_tool_calls",
            "include",
            "service_tier",
        }
    ),
    # Text to speech, docs/contracts/onprem-v1.md section 7.1 (``tts.wire``); ``model`` / ``speed`` only
    # when the administrator set them (passed as ``extra``).
    "tts.contract": frozenset({"text", "language", "voice", "format"}),
    "tts.audio_speech": frozenset({"input", "language", "voice", "response_format"}),
    # The administrator's own template: its keys are passed as ``extra``.
    "tts.template": frozenset(),
}

#: The clinical severity a projection may hold (owner decision: red or not red, nothing in between).
SEVERITIES = frozenset({"red", "non_red"})


def _check(check: str, ok: bool, *, blame: str | None = None, **attrs: Any) -> bool:
    if ok:
        steps.note_passed()
        return True
    steps.fail_check(check, blame=blame, **attrs)
    return False


def route_known(matched: bool, *, caller: str | None = None) -> bool:
    """Request vs the OpenAPI contract: the path matched a route. A request to an unknown address is the
    caller's mistake, so the caller's step (the booth screen) is blamed."""
    return _check("openapi.route_known", matched, blame=caller)


def request_shape(valid: bool, *, caller: str | None = None, fields: int = 0) -> bool:
    """Request body vs the contract's schema (FastAPI answered 422)."""
    return _check("openapi.request_shape", valid, blame=caller, fields=fields)


def gateway_route_known(found: bool, *, caller: str | None = None) -> bool:
    return _check("gateway.route_known", found, blame=caller)


def wire_fields(wire: str, keys: Iterable[str], extra: Collection[str] = ()) -> bool:
    """An adapter's outgoing body names only the fields its wire allows (``extra``: fields this
    deployment's settings add on purpose). Unknown wires pass: they have no declared field list."""
    allowed = WIRES.get(wire)
    if allowed is None:
        return True
    unknown = sorted(k for k in keys if k not in allowed and k not in extra)
    return _check("wire.fields_allowed", not unknown, wire=wire, fields=len(unknown))


def adapter_matches(configured: str, used: str, *, kind: str) -> bool:
    """The adapter that served a call is the one the settings name (``tts.adapter`` http, not the cloud's)."""
    return _check(
        "adapter.matches_config", configured == used, adapter=used, configured=configured, endpoint=kind
    )


def output_schema(valid: bool, *, lane: str) -> bool:
    """Structured output validation per step: a lane's parsed answer matches its JSON schema."""
    return _check("lane.output_schema", valid, lane=lane)


def fact_schema(facts: Any, *, required: Collection[str] = ("item_id",), blame: str | None = None) -> bool:
    """Extraction output: a list of objects, each with the required keys."""
    ok = isinstance(facts, list) and all(
        isinstance(f, Mapping) and all(k in f for k in required) for f in facts
    )
    return _check(
        "extraction.fact_schema", ok, blame=blame, offered=len(facts) if isinstance(facts, list) else 0
    )


def facts_taken(taken: bool, *, blame: str | None = None, reason: str | None = None) -> bool:
    """The engine took the extracted facts as they came (a refusal for their shape or their items, not
    for the turn having moved on, which is :func:`turn_current`)."""
    return _check("extraction.fact_schema", taken, blame=blame, reason=reason)


def turn_current(current: bool, *, blame: str | None = None, reason: str | None = None) -> bool:
    """The turn (or session version) an extraction answered is still the session's current one."""
    return _check("extraction.turn_current", current, blame=blame, reason=reason)


def merge_accounted(
    offered: int,
    rejections: Iterable[Mapping[str, Any]],
    known_reasons: Collection[str] | None = None,
    *,
    event: str,
) -> bool:
    """The merge accepted ``offered - rejected`` facts and every rejection carries a reason: a closed code,
    one of ``known_reasons`` when given."""
    rejected = list(rejections)
    reasons = [steps.token(r.get("reason"), None) for r in rejected]
    ok = all(r is not None and (known_reasons is None or r in known_reasons) for r in reasons)
    steps.set_attrs(
        event=event, offered=offered, rejected=len(rejected), accepted=max(0, offered - len(rejected))
    )
    return _check("merge.accounted", ok)


def event_accepted(
    accepted: bool, *, event: str, reason: str | None = None, blame: str | None = None
) -> bool:
    return _check("engine.event_accepted", accepted, event=event, reason=reason, blame=blame)


def severity_binary(value: Any) -> bool:
    """A projection's ``clinical_severity`` is ``red`` or ``non_red`` (None: not yet decided)."""
    ok = value is None or value in SEVERITIES
    return _check("projection.severity_binary", ok, value=value if ok else "other")


def tts_audio(mime: str | None, length: int) -> bool:
    """Text to speech returned audio: an ``audio/*`` type and a non-zero length."""
    ok = bool(mime) and str(mime).startswith("audio/") and length > 0
    return _check("tts.audio", ok, mime=(mime or "none").split(";")[0], bytes=length)


def log_reachable(name: str, level: int = logging.INFO) -> bool:
    """A line at ``level`` from logger ``name`` reaches at least one real handler (a file or a stream):
    the logger is enabled for the level and a handler on its chain accepts it."""
    log = logging.getLogger(name)
    ok = log.isEnabledFor(level) and _has_handler(log, level)
    return _check("log.reachable", ok, logger=name)


def _has_handler(log: logging.Logger, level: int) -> bool:
    current: logging.Logger | None = log
    while current is not None:
        for handler in current.handlers:
            if handler.level <= level and not isinstance(handler, logging.NullHandler):
                return True
        if not current.propagate:
            return False
        current = current.parent
    return False
