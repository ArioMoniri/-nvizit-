"""Provider ``openai_responses``: ``POST …/responses`` with ``{model, instructions, input}``.

This is the request shape of the on-prem endpoint. Only those three fields are sent unless a probe
has shown that the endpoint accepts more (see :class:`Capabilities`); an HTTP 400 on a request that
used an optional field switches the optional fields off for that endpoint and retries once.

The model guard's fields (``chat_template_kwargs.enable_thinking``, ``model.extra_body``) are sent too; an
HTTP 400 to a request that carried them drops them for that endpoint (logged once, codes only) and retries
once, so an endpoint that refuses them still answers.

The answer is read from the top-level ``output_text``, or else from the ``output_text`` parts of
``output[].content[]``. Reasoning items (``type: reasoning``), ``reasoning`` / ``reasoning_content`` fields
and ``reasoning_text`` parts are never read, logged or kept; only their token count is
(``usage.output_tokens_details.reasoning_tokens``, a metric). Retries are bounded and happen only when the
request did not produce an answer: connection errors and 429/502/503, with jittered exponential
backoff. A timeout is never retried here.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

from onvizit_inference.llm import LlmError, names_field
from onvizit_inference.model.base import MAX_RETRIES_LIMIT, ModelRequest, RetryHook, Upstream
from onvizit_inference.model.jsonout import choices_hint, repair_hint, schema_hint
from onvizit_inference.registry import ResolvedLane, lane_headers

log = logging.getLogger("onvizit.inference.model")

RETRY_STATUSES = frozenset({429, 502, 503})
RETRY_AFTER_CAP_S = 2.0
BACKOFF_CAP_S = 5.0


@dataclass(frozen=True)
class Capabilities:
    """What an endpoint accepts beyond the three base fields. All off until a probe says otherwise."""

    token_limit: bool = False  # max_output_tokens and temperature
    native_schema: bool = False  # text.format json_schema

    @property
    def any(self) -> bool:
        return self.token_limit or self.native_schema


def responses_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    return base if base.endswith("/responses") else base + "/responses"


def _tokens(usage: Any, key: str) -> int | None:
    value = usage.get(key) if isinstance(usage, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def parse_response(data: Any, default_model: str) -> Upstream:
    """Text, model name and usage from a Responses body; ``LlmError('bad_response')`` otherwise."""
    if not isinstance(data, dict):
        raise LlmError("bad_response")
    text = data.get("output_text")
    if not isinstance(text, str):
        output = data.get("output")
        if not isinstance(output, list):
            raise LlmError("bad_response")
        parts: list[str] = []
        for item in output:
            content = item.get("content") if isinstance(item, dict) else None
            if not isinstance(content, list) or item.get("type") == "reasoning":
                continue
            for part in content:
                if (
                    isinstance(part, dict)
                    and part.get("type", "output_text") == "output_text"
                    and isinstance(part.get("text"), str)
                ):
                    parts.append(part["text"])
        if not parts:
            raise LlmError("bad_response")
        text = "".join(parts)
    usage = data.get("usage")
    model = data.get("model")
    details = data.get("incomplete_details")
    cut = (
        data.get("status") == "incomplete"
        and isinstance(details, dict)
        and details.get("reason") == "max_output_tokens"
    )
    thought_details = usage.get("output_tokens_details") if isinstance(usage, dict) else None
    return Upstream(
        text=text,
        model=model if isinstance(model, str) and model else default_model,
        input_tokens=_tokens(usage, "input_tokens"),
        output_tokens=_tokens(usage, "output_tokens"),
        finish_reason="length" if cut else None,
        reasoning_tokens=_tokens(thought_details, "reasoning_tokens"),
    )


def _retry_after(resp: httpx.Response) -> float | None:
    raw = resp.headers.get("retry-after", "").strip()
    try:
        seconds = float(raw)
    except ValueError:
        return None
    return min(max(seconds, 0.0), RETRY_AFTER_CAP_S)


class ResponsesAdapter:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        retries: int = 1,
        backoff_ms: int = 200,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        self._client = client
        self.retries = max(0, min(int(retries), MAX_RETRIES_LIMIT))
        self.backoff_s = max(0, int(backoff_ms)) / 1000.0
        self._sleep = sleep
        self._jitter = jitter
        self._capabilities: dict[str, Capabilities] = {}
        #: Endpoints that answered 400 to the guard's fields: they are not sent there again.
        self._no_extra: set[str] = set()

    def capabilities(self, base_url: str) -> Capabilities:
        return self._capabilities.get(responses_url(base_url), Capabilities())

    def set_capabilities(self, base_url: str, capabilities: Capabilities) -> None:
        self._capabilities[responses_url(base_url)] = capabilities

    def _body(
        self,
        lane: ResolvedLane,
        req: ModelRequest,
        reject: str | None,
        caps: Capabilities,
        extra: bool = True,
    ) -> dict[str, Any]:
        instructions = req.instructions
        if req.schema is not None and not caps.native_schema:
            instructions += schema_hint(req.schema)
        elif req.choices is not None:
            instructions += choices_hint(req.choices)
        if reject is not None:
            instructions += repair_hint(reject)
        body: dict[str, Any] = {"model": lane.config.model, "instructions": instructions, "input": req.input}
        if caps.token_limit:
            body["max_output_tokens"] = req.max_output_tokens
            body["temperature"] = 0
        if caps.native_schema and req.schema is not None:
            body["text"] = {
                "format": {"type": "json_schema", "name": "out", "schema": req.schema, "strict": True}
            }
        if extra and req.body_extra:
            from onvizit_inference.model.guard import merge

            merge(body, req.body_extra)
        return body

    def _delay(self, attempt: int, resp: httpx.Response | None) -> float:
        hinted = _retry_after(resp) if resp is not None else None
        if hinted is not None:
            return hinted
        # Full jitter: a random share of 200 ms x 2^attempt (the first retry is attempt 0).
        return min(self.backoff_s * (2**attempt), BACKOFF_CAP_S) * self._jitter()

    async def send(
        self,
        lane: ResolvedLane,
        req: ModelRequest,
        *,
        reject: str | None = None,
        on_retry: RetryHook | None = None,
    ) -> Upstream:
        url = responses_url(lane.base_url)
        caps = self._capabilities.get(url, Capabilities())
        headers = lane_headers(lane)
        timeout = req.timeout_s if req.timeout_s is not None else lane.config.timeout_ms / 1000.0
        limit = self.retries if req.retries is None else max(0, min(req.retries, MAX_RETRIES_LIMIT))
        retried = 0
        calls = 0
        while True:
            calls += 1
            resp: httpx.Response | None = None
            reason = ""
            extra = bool(req.body_extra) and url not in self._no_extra
            try:
                resp = await self._client.post(
                    url,
                    json=self._body(lane, req, reject, caps, extra),
                    headers=headers,
                    timeout=timeout,
                    extensions={"onvizit_attempt": retried},
                )
            except httpx.TimeoutException as exc:
                raise LlmError("timeout") from exc
            except httpx.TransportError as exc:
                if retried >= limit:
                    raise LlmError("unreachable") from exc
                reason = "unreachable"
            if resp is not None:
                if (
                    resp.status_code == 400
                    and extra
                    and (not caps.any or names_field(resp, req.body_extra or {}))
                ):
                    # The endpoint refused the guard's fields (it named one, or there is no optional field
                    # left to blame): not sent there again, try once more.
                    self._no_extra.add(url)
                    log.warning("model_extra_fields_refused", extra={"lane": req.job, "http_status": 400})
                    continue
                if resp.status_code == 400 and caps.any:
                    # The endpoint refused an optional field: stop sending them, try once more.
                    caps = Capabilities()
                    self._capabilities[url] = caps
                    continue
                if resp.status_code in RETRY_STATUSES and retried < limit:
                    reason = f"http_{resp.status_code}"
                else:
                    break
            if on_retry is not None:
                on_retry(reason)
            await self._sleep(self._delay(retried, resp))
            retried += 1
        if resp.status_code != 200:
            raise LlmError("http_5xx" if resp.status_code >= 500 else "http_4xx")
        try:
            data = resp.json()
        except ValueError as exc:
            raise LlmError("bad_response") from exc
        out = parse_response(data, lane.config.model)
        return Upstream(
            out.text,
            out.model,
            out.input_tokens,
            out.output_tokens,
            attempts=calls,
            finish_reason=out.finish_reason,
            reasoning_tokens=out.reasoning_tokens,
        )
