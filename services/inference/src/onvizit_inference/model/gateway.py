"""The one place every model call goes through.

:class:`ModelGateway` implements :class:`~onvizit_inference.model.base.ModelClient`. It picks the
provider adapter from the lane (``openai_responses`` or ``openai_compatible``), holds calls to a
configurable number in flight (1–256, changeable while running), checks structured output on our
side with one repair call, and records telemetry: counters and latency histograms labelled with the
job name and a closed outcome code, never with prompt or response text, ids, hosts or model names.

Existing lanes keep calling :meth:`chat`; for an ``openai_compatible`` lane that is the unchanged
chat client (same request, same answer), now counted and limited like every other call.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from typing import Any

import httpx

from onvizit_inference.config import Settings
from onvizit_inference.llm import LlmClient, LlmError, LlmResult
from onvizit_inference.metrics import Metrics
from onvizit_inference.model.base import (
    ERROR_CODES,
    MAX_PARALLEL_LIMIT,
    ModelRequest,
    ModelResult,
    ProviderAdapter,
)
from onvizit_inference.model.chat import ChatAdapter
from onvizit_inference.model.jsonout import check, first_object, strip_reasoning
from onvizit_inference.model.responses import ResponsesAdapter
from onvizit_inference.registry import OPENAI_RESPONSES, ResolvedLane


class ConcurrencyLimit:
    """A first-come-first-served limit on calls in flight; the limit can change while calls wait."""

    def __init__(self, limit: int) -> None:
        self._limit = self.clamp(limit)
        self._in_flight = 0
        self._waiters: deque[asyncio.Future[None]] = deque()

    @staticmethod
    def clamp(limit: int) -> int:
        return max(1, min(int(limit), MAX_PARALLEL_LIMIT))

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def in_flight(self) -> int:
        return self._in_flight

    def set_limit(self, limit: int) -> None:
        self._limit = self.clamp(limit)
        self._wake()

    def _wake(self) -> None:
        while self._waiters and self._in_flight < self._limit:
            waiter = self._waiters.popleft()
            if not waiter.done():
                self._in_flight += 1
                waiter.set_result(None)

    async def acquire(self) -> None:
        if self._in_flight < self._limit and not self._waiters:
            self._in_flight += 1
            return
        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiters.append(waiter)
        try:
            await waiter
        except asyncio.CancelledError:
            if waiter.done() and not waiter.cancelled():
                self.release()  # the slot was granted just as the caller gave up
            raise

    def release(self) -> None:
        self._in_flight -= 1
        self._wake()


def outcome_of(code: str) -> str:
    """A closed metric label for an error code (the chat client raises exact ``http_<status>``)."""
    if code in ERROR_CODES:
        return code
    if code.startswith("http_4"):
        return "http_4xx"
    if code.startswith("http_5"):
        return "http_5xx"
    return "error"


def _split_messages(messages: list[dict[str, str]]) -> tuple[str, str]:
    """Chat messages as (instructions, input): system text, then everything else in order."""
    system = [m.get("content", "") for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]
    if len(rest) == 1:
        return "\n\n".join(system), rest[0].get("content", "")
    return "\n\n".join(system), "\n\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}" for m in rest)


class ModelGateway:
    def __init__(self, client: httpx.AsyncClient, settings: Settings, metrics: Metrics) -> None:
        self.metrics = metrics
        self.repair = settings.llm_repair
        self._chat = LlmClient(client)
        self.responses = ResponsesAdapter(
            client, retries=settings.llm_retries, backoff_ms=settings.llm_backoff_ms
        )
        self._adapters: dict[str, ProviderAdapter] = {
            OPENAI_RESPONSES: self.responses,
        }
        self._default: ProviderAdapter = ChatAdapter(self._chat, retries=settings.llm_retries)
        self._limit = ConcurrencyLimit(settings.llm_max_parallel)

    # ---- limits (later set from the admin panel's runtime settings)
    @property
    def max_parallel(self) -> int:
        return self._limit.limit

    @property
    def in_flight(self) -> int:
        return self._limit.in_flight

    def set_max_parallel(self, limit: int) -> None:
        self._limit.set_limit(limit)

    def set_retries(self, retries: int, backoff_ms: int | None = None) -> None:
        self.responses.retries = max(0, min(int(retries), 5))
        if backoff_ms is not None:
            self.responses.backoff_s = max(0, int(backoff_ms)) / 1000.0

    def adapter(self, lane: ResolvedLane) -> ProviderAdapter:
        return self._adapters.get(lane.config.provider, self._default)

    # ---- telemetry helpers
    def _count(self, job: str, outcome: str) -> None:
        self.metrics.model_requests.labels(lane=job, outcome=outcome).inc()

    def _tokens(self, job: str, tokens_in: int | None, tokens_out: int | None) -> None:
        if tokens_in:
            self.metrics.model_tokens.labels(lane=job, kind="input").inc(tokens_in)
        if tokens_out:
            self.metrics.model_tokens.labels(lane=job, kind="output").inc(tokens_out)

    async def _enter(self, job: str) -> float:
        waited = time.perf_counter()
        await self._limit.acquire()
        queue_s = time.perf_counter() - waited
        self.metrics.model_in_flight.set(self._limit.in_flight)
        self.metrics.model_latency.labels(lane=job, stage="queue").observe(queue_s)
        return queue_s

    def _leave(self, job: str, started: float) -> float:
        upstream_s = time.perf_counter() - started
        self._limit.release()
        self.metrics.model_in_flight.set(self._limit.in_flight)
        self.metrics.model_latency.labels(lane=job, stage="upstream").observe(upstream_s)
        return upstream_s

    # ---- the seam
    async def complete(self, lane: ResolvedLane, req: ModelRequest) -> ModelResult:
        job = req.job
        adapter = self.adapter(lane)

        def on_retry(reason: str) -> None:
            self.metrics.model_retries.labels(lane=job, reason=reason).inc()

        queue_s = await self._enter(job)
        started = time.perf_counter()
        attempts = 0
        tokens_in: int | None = None
        tokens_out: int | None = None
        try:
            reject: str | None = None
            repaired = False
            while True:
                out = await adapter.send(lane, req, reject=reject, on_retry=on_retry)
                attempts += out.attempts
                if out.input_tokens is not None:
                    tokens_in = (tokens_in or 0) + out.input_tokens
                if out.output_tokens is not None:
                    tokens_out = (tokens_out or 0) + out.output_tokens
                text = strip_reasoning(out.text)
                data: dict[str, Any] | None = None
                if req.schema is not None:
                    data = first_object(text)
                    reject = check(data, req.schema)
                elif req.choices is not None:
                    text = text.strip().strip('"')
                    reject = None if text in req.choices else "not_in_choices"
                else:
                    reject = None
                if repaired:
                    self.metrics.model_repairs.labels(
                        lane=job, outcome="ok" if reject is None else "failed"
                    ).inc()
                if reject is None or repaired or not self.repair:
                    break
                repaired = True
        except LlmError as exc:
            self._leave(job, started)
            self._tokens(job, tokens_in, tokens_out)
            self._count(job, outcome_of(exc.code))
            raise
        except BaseException:
            # Cancelled (a lane deadline) or an unexpected failure: give the slot back, count once.
            self._leave(job, started)
            self._count(job, "error")
            raise
        upstream_s = self._leave(job, started)
        self._tokens(job, tokens_in, tokens_out)
        self._count(job, "ok" if reject is None else "schema_invalid")
        return ModelResult(
            text=text,
            data=data,
            schema_valid=reject is None,
            model=out.model,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            queue_ms=int(queue_s * 1000),
            upstream_ms=int(upstream_s * 1000),
            attempts=attempts,
        )

    async def chat(
        self,
        lane: ResolvedLane,
        messages: list[dict[str, str]],
        *,
        structured: dict[str, Any] | None = None,
        max_tokens: int = 512,
        timeout_s: float | None = None,
        retries: int | None = None,
    ) -> LlmResult:
        """The call the existing lanes make. Same arguments and result as ``LlmClient.chat``.

        ``retries=None`` means the default: on ``openai_responses`` the configured count
        (``ONVIZIT_LLM_RETRIES`` / :meth:`set_retries`), on ``openai_compatible`` the old client's
        one retry, so today's lanes behave exactly as before. A lane that passes a number keeps it.
        """
        job = lane.config.lane
        if lane.config.provider in self._adapters:
            instructions, user = _split_messages(messages)
            schema = structured.get("json") if structured else None
            choices = structured.get("choice") if structured else None
            result = await self.complete(
                lane,
                ModelRequest(
                    job=job,
                    instructions=instructions,
                    input=user,
                    schema=schema if isinstance(schema, dict) else None,
                    choices=tuple(str(c) for c in choices) if isinstance(choices, list) else None,
                    max_output_tokens=max_tokens,
                    timeout_s=timeout_s,
                    retries=retries,
                ),
            )
            # The lanes parse the text themselves; give them the extracted object when there is one.
            text = json.dumps(result.data, ensure_ascii=False) if result.data is not None else result.text
            return LlmResult(text, result.model, None, result.output_tokens)
        await self._enter(job)
        started = time.perf_counter()
        try:
            answer = await self._chat.chat(
                lane,
                messages,
                structured=structured,
                max_tokens=max_tokens,
                timeout_s=timeout_s,
                retries=1 if retries is None else retries,
            )
        except LlmError as exc:
            self._leave(job, started)
            self._count(job, outcome_of(exc.code))
            raise
        except BaseException:
            self._leave(job, started)
            self._count(job, "error")
            raise
        self._leave(job, started)
        self._tokens(job, None, answer.completion_tokens)
        self._count(job, "ok")
        return answer
