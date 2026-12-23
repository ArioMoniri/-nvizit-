"""OpenAI-compatible chat client (``POST …/chat/completions``) with structured output.

The request carries the fields of the OpenAI chat API: ``model``, ``messages``, ``temperature``,
``max_tokens`` and, for structured output, ``response_format``; and what the model guard adds
(``model/guard.py``): ``chat_template_kwargs.enable_thinking`` (off unless ``model.thinking`` says on) and
``model.extra_body``. How a schema is asked for is the JSON mode
(``model.json_mode``):

* ``json_schema`` (default): ``response_format`` ``{"type": "json_schema", "json_schema": {"name", "schema",
  "strict": true}}``. A closed choice (the ranker's id, the judge's word) is the object ``{"answer": <one
  of the choices>}``. The schema on the wire leaves out keywords guided decoding refuses or ignores
  (``jsonout.WIRE_DROPPED``: ``uniqueItems`` and others); the whole schema is still checked on our side.
* ``json_object``: ``response_format`` ``{"type": "json_object"}``, the schema stated in the system message.
* ``off``: no ``response_format``; the schema (or the list of choices) stated in the system message.

An HTTP 400 to a request with ``response_format`` steps that endpoint down one mode (json_schema ->
json_object -> off) and the call is sent again at once; the endpoint keeps the lower mode until the
setting changes. The answer is read after any ``<think>`` block, a code fence or prose around the JSON
object (the first complete object is taken), and a choice is read from ``{"answer": ...}``, a quoted or
fenced word, any letter case. Only ``message.content`` is the answer: a ``reasoning_content`` (or
``reasoning``) field is never read, logged or kept; only its token count is (``usage.completion_tokens_details
.reasoning_tokens``, a metric).

Retries only on connection failures and 502/503 (the request did not reach a model), never on timeouts.
Every call is logged once (``model_call``): lane, mode, HTTP status, error class, latency, attempts, the
output tokens the server counted (``completion_tokens``) and why it stopped (``finish_reason``: ``length``
means the answer was cut at ``max_tokens``), never prompt or answer text.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from onvizit_inference.registry import ResolvedLane, lane_headers

log = logging.getLogger("onvizit.inference.model")

#: ``model.json_mode`` values, strongest first: the order an endpoint is stepped down in after a 400.
JSON_MODES = ("json_schema", "json_object", "off")
#: ``finish_reason`` values kept (a closed set: anything else is not logged).
FINISH_REASONS = frozenset({"stop", "length", "content_filter", "tool_calls"})
#: Output tokens a wrapped closed choice is given at least (``{"answer": ...}`` plus the choice itself).
CHOICE_MIN_TOKENS = 32


class LlmError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class LlmResult:
    text: str
    model: str
    # Output tokens as the server counted them (vLLM ``usage.completion_tokens``), when reported.
    completion_tokens: int | None = None
    #: Why the server stopped (``stop``; ``length`` = cut at ``max_tokens``), when reported.
    finish_reason: str | None = None
    # Of those, the tokens spent thinking (``usage.completion_tokens_details.reasoning_tokens``), when
    # reported.
    reasoning_tokens: int | None = None


def _name(job: str) -> str:
    """``json_schema.name``: letters, digits, ``_`` and ``-`` only (1–64)."""
    cleaned = "".join(c if c.isalnum() or c in "_-" else "_" for c in job)[:64]
    return cleaned or "answer"


class LlmClient:
    def __init__(self, client: httpx.AsyncClient, *, json_mode: str = "json_schema") -> None:
        self._client = client
        self.json_mode = json_mode if json_mode in JSON_MODES else "json_schema"
        #: Per endpoint and lane, the mode a 400 stepped it down to and that then answered (cleared when the
        #: setting changes). A 400 no mode avoids (an over-long prompt) changes nothing.
        self._stepped: dict[tuple[str, str], str] = {}
        #: Endpoints that refused the model guard's fields (``chat_template_kwargs``, ``model.extra_body``)
        #: with a 400: they are not sent there again.
        self._no_extra: set[str] = set()

    def set_json_mode(self, mode: str) -> None:
        if mode in JSON_MODES and mode != self.json_mode:
            self.json_mode = mode
            self._stepped.clear()

    def mode_for(self, base_url: str, job: str = "") -> str:
        stepped = self._stepped.get((base_url.rstrip("/"), job))
        if stepped is None:
            return self.json_mode
        return max(self.json_mode, stepped, key=JSON_MODES.index)

    @staticmethod
    def body(
        lane: ResolvedLane,
        messages: list[dict[str, str]],
        *,
        structured: dict[str, Any] | None,
        max_tokens: int,
        mode: str,
        job: str,
        body_extra: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """The request body for ``mode`` (see the module text), with ``body_extra`` merged in last."""
        from onvizit_inference.model.guard import merge

        body = LlmClient._body(
            lane, messages, structured=structured, max_tokens=max_tokens, mode=mode, job=job
        )
        return merge(body, body_extra) if body_extra else body

    @staticmethod
    def _body(
        lane: ResolvedLane,
        messages: list[dict[str, str]],
        *,
        structured: dict[str, Any] | None,
        max_tokens: int,
        mode: str,
        job: str,
    ) -> dict[str, Any]:
        from onvizit_inference.model.jsonout import choice_schema, choices_hint, schema_hint, wire_schema

        body: dict[str, Any] = {
            "model": lane.config.model,
            "messages": [dict(m) for m in messages],
            "temperature": 0.0,
            "max_tokens": max_tokens,
        }
        schema = structured.get("json") if structured else None
        choices = structured.get("choice") if structured else None
        wire: dict[str, Any] | None = None
        hint = ""
        if isinstance(schema, dict):
            wire = wire_schema(schema)
            hint = schema_hint(wire)
        elif isinstance(choices, list):
            wire = choice_schema([str(c) for c in choices])
            hint = (
                schema_hint(wire) if mode == "json_object" else choices_hint(tuple(str(c) for c in choices))
            )
        if wire is None:
            return body
        if isinstance(choices, list) and mode != "off":
            # The choice comes wrapped ({"answer": "..."}): room for the braces, the key and any spaces
            # guided decoding allows, so a short budget (the judge's 8) never cuts it off.
            body["max_tokens"] = max(max_tokens, CHOICE_MIN_TOKENS + max(len(str(c)) for c in choices) // 2)
        if mode == "json_schema":
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": _name(job), "schema": wire, "strict": True},
            }
            return body
        if mode == "json_object":
            body["response_format"] = {"type": "json_object"}
        msgs = body["messages"]
        for m in msgs:
            if m.get("role") == "system":
                m["content"] = m.get("content", "") + hint
                break
        else:
            msgs.insert(0, {"role": "system", "content": hint.strip()})
        return body

    async def chat(
        self,
        lane: ResolvedLane,
        messages: list[dict[str, str]],
        *,
        structured: dict[str, Any] | None = None,
        max_tokens: int = 512,
        timeout_s: float | None = None,
        retries: int = 1,
        job: str | None = None,
        body_extra: Mapping[str, Any] | None = None,
    ) -> LlmResult:
        job = job or lane.config.lane
        base = lane.base_url.rstrip("/")
        url = base + "/chat/completions"
        headers = lane_headers(lane)
        timeout = timeout_s if timeout_s is not None else lane.config.timeout_ms / 1000.0
        mode = first = self.mode_for(base, job)
        attempt = 0
        calls = 0
        started = time.perf_counter()
        status: int | None = None
        try:
            while True:
                calls += 1
                sent_extra = body_extra if body_extra and base not in self._no_extra else None
                body = self.body(
                    lane,
                    messages,
                    structured=structured,
                    max_tokens=max_tokens,
                    mode=mode,
                    job=job,
                    body_extra=sent_extra,
                )
                try:
                    resp = await self._client.post(url, json=body, headers=headers, timeout=timeout)
                except httpx.TimeoutException as exc:
                    raise LlmError("timeout") from exc
                except httpx.TransportError as exc:
                    if attempt < retries:
                        attempt += 1
                        continue
                    raise LlmError("unreachable") from exc
                status = resp.status_code
                if status == 400 and sent_extra and (names_field(resp, sent_extra) or mode == JSON_MODES[-1]):
                    # The endpoint refused the guard's fields (it named one, or no JSON mode is left to
                    # blame): not sent there again, and the same request once more without them.
                    self._no_extra.add(base)
                    log.warning("model_extra_fields_refused", extra={"lane": job, "http_status": status})
                    continue
                if status == 400 and "response_format" in body:
                    # The endpoint refused how the schema was asked for: one mode down, at once.
                    lower = JSON_MODES[JSON_MODES.index(mode) + 1]
                    log.warning(
                        "model_json_mode_stepped_down",
                        extra={"lane": job, "from_mode": mode, "to_mode": lower, "http_status": status},
                    )
                    mode = lower
                    continue
                if status in (502, 503) and attempt < retries:
                    attempt += 1
                    continue
                break
            if status != 200:
                raise LlmError(f"http_{status}")
            if mode != first:
                self._stepped[(base, job)] = mode  # this lane answers at the lower mode on this endpoint
            result = self._read(resp, lane, structured)
        except LlmError as exc:
            self._log(job, mode, status, exc.code, started, calls)
            raise
        self._log(job, mode, status, None, started, calls, result.completion_tokens, result.finish_reason)
        return result

    @staticmethod
    def _read(resp: httpx.Response, lane: ResolvedLane, structured: dict[str, Any] | None) -> LlmResult:
        from onvizit_inference.model.jsonout import first_object, strip_reasoning, unwrap_choice

        try:
            data = resp.json()
            choice = data["choices"][0]
            usage = data.get("usage")
            tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
            details = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
            thought = details.get("reasoning_tokens") if isinstance(details, dict) else None
            # The answer is ``content`` only; ``reasoning_content`` / ``reasoning`` are never read.
            text = str(choice["message"]["content"] or "")
            model = str(data.get("model", lane.config.model))
            finish = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            raise LlmError("bad_response") from exc
        text = strip_reasoning(text)
        choices = structured.get("choice") if structured else None
        cut = finish == "length"
        if structured and isinstance(structured.get("json"), dict) and not cut:
            # A ```json fence or prose around the object. Not for an answer cut at max_tokens: its first
            # complete object is a fragment (one fact of the list); the lane reads the cut text itself.
            obj = first_object(text)
            if obj is not None:
                text = json.dumps(obj, ensure_ascii=False)
        elif isinstance(choices, list):
            text = unwrap_choice(text, [str(c) for c in choices])
        return LlmResult(
            text=text,
            model=model,
            completion_tokens=_count(tokens),
            finish_reason=finish if finish in FINISH_REASONS else None,
            reasoning_tokens=_count(thought),
        )

    @staticmethod
    def _log(
        job: str,
        mode: str,
        status: int | None,
        error: str | None,
        started: float,
        calls: int,
        completion_tokens: int | None = None,
        finish_reason: str | None = None,
    ) -> None:
        extra = {
            "lane": job,
            "json_mode": mode,
            "http_status": status,
            "error": error,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "attempts": calls,
            "completion_tokens": completion_tokens,
            "finish_reason": finish_reason,
        }
        if error is None:
            log.info("model_call", extra=extra)
        else:
            log.warning("model_call", extra=extra)


def names_field(resp: httpx.Response, extra: Mapping[str, Any]) -> bool:
    """A 400 whose error text names a top-level field of ``extra`` (the text is read here only, never
    kept)."""
    try:
        text = resp.text[:4000]
    except (UnicodeDecodeError, httpx.ResponseNotRead):
        return False
    return any(f'"{key}"' in text or f"'{key}'" in text or f" {key}" in text for key in extra)


def _count(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def parse_json_object(text: str) -> dict[str, Any] | None:
    """The JSON object of an answer: the whole text, or else the first complete object in it (after any
    ``<think>`` block, inside a code fence or prose)."""
    try:
        value = json.loads(text)
    except ValueError:
        from onvizit_inference.model.jsonout import first_object, strip_reasoning

        return first_object(strip_reasoning(text))
    return value if isinstance(value, dict) else None
