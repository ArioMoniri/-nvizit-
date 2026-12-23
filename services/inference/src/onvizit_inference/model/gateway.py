"""The one place every model call goes through.

:class:`ModelGateway` implements :class:`~onvizit_inference.model.base.ModelClient`. It picks the
provider adapter from the lane (``openai_responses`` or ``openai_compatible``), takes a slot in the
endpoint's :class:`~onvizit_inference.model.pool.ModelPool` (1–256 in flight, priority classes,
bounded waits, circuit breaker; all changeable while running), checks structured output on our side
with one repair call, and records telemetry: counters and latency histograms labelled with the job
name and a closed outcome code, and (when switched on) one usage row per call. Never prompt or
response text, ids, hosts or model names.

It is also the last line before text leaves: a TC identity number still in a lane's payload is
replaced by a tag here (``pii.scrub_tc``), whatever the lane did or did not scrub. And no call leaves for a
model name that is empty, or not on ``model.allowed_names`` when that list is set
(:mod:`~onvizit_inference.model.guard`): it is refused before it takes a slot, with nothing sent. The guard
also sets each call's thinking switch, extra body fields and output budget.

Existing lanes keep calling :meth:`chat`; for an ``openai_compatible`` lane that is the unchanged
chat client (same request, same answer), now counted and limited like every other call.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

import httpx

from onvizit_inference.config import Settings
from onvizit_inference.llm import LlmClient, LlmError, LlmResult
from onvizit_inference.metrics import ROUTE, Metrics
from onvizit_inference.model.base import (
    ERROR_CODES,
    GUARD_CODES,
    JOBS,
    MAX_RETRIES_LIMIT,
    POOL_CODES,
    ModelRequest,
    ModelResult,
    ProviderAdapter,
)
from onvizit_inference.model.chat import ChatAdapter
from onvizit_inference.model.guard import DEFAULT_MAX_TOKENS, GUARD_JOBS, ModelGuard
from onvizit_inference.model.jsonout import check, failure, first_object, strip_reasoning
from onvizit_inference.model.pool import (
    BREAKER_STATES,
    PRIORITIES,
    Breaker,
    ModelPool,
    Priority,
    Slot,
    priority_of,
)
from onvizit_inference.model.responses import ResponsesAdapter
from onvizit_inference.pii import scrub_tc
from onvizit_inference.registry import OPENAI_RESPONSES, ResolvedLane

log = logging.getLogger("onvizit.inference.model")

#: Per-lane call timeouts (``model.timeout_ms.<lane>``): the jobs each one covers. A job of none of them
#: takes its priority class's timeout (``model.timeout_ms.interactive`` / ``.background``).
LANE_TIMEOUT_JOBS: dict[str, frozenset[str]] = {
    "planner": frozenset({"planner"}),
    "extraction": frozenset({"extraction", "interpret", "list_name"}),
    "summary": frozenset({"summary", "note", "story", "judge"}),
}


def log_schema_failure(job: str, data: Any, schema: dict[str, Any] | None) -> None:
    """Where an answer broke its schema: a JSON pointer and the keyword, never the answer."""
    where = failure(data, schema)
    if where is not None:
        log.warning(
            "model_schema_invalid", extra={"lane": job, "pointer": where[0] or "/", "keyword": where[1]}
        )


def outcome_of(code: str) -> str:
    """A closed metric label for an error code (the chat client raises exact ``http_<status>``)."""
    if code in ERROR_CODES or code in POOL_CODES or code in GUARD_CODES:
        return code
    if code.startswith("http_4"):
        return "http_4xx"
    if code.startswith("http_5"):
        return "http_5xx"
    return "error"


def job_label(job: str) -> str:
    """The job as a metric label and usage-row value: a name from the closed set, or ``other``."""
    return job if job in JOBS else "other"


def _split_messages(messages: list[dict[str, str]]) -> tuple[str, str]:
    """Chat messages as (instructions, input): system text, then everything else in order."""
    system = [m.get("content", "") for m in messages if m.get("role") == "system"]
    rest = [m for m in messages if m.get("role") != "system"]
    if len(rest) == 1:
        return "\n\n".join(system), rest[0].get("content", "")
    return "\n\n".join(system), "\n\n".join(f"{m.get('role', 'user')}: {m.get('content', '')}" for m in rest)


#: A usage row: job, outcome code, times and token counts. Never text.
UsageSink = Callable[[dict[str, Any]], None]
MAX_POOLS = 16
# Failures that count against an endpoint's breaker; any other outcome means it answered.
BREAKER_FAILURES = frozenset({"timeout", "unreachable", "http_5xx"})


def guard_from_settings(settings: Settings) -> ModelGuard:
    """The guard's start values: ``ONVIZIT_LLM_ALLOWED_NAMES`` and ``ONVIZIT_LLM_THINKING``; the panel's
    ``model.*`` keys replace them while running (runtime_settings.apply_settings)."""
    return ModelGuard(
        allowed=frozenset(settings.llm_allowed_names),
        thinking=settings.llm_thinking if settings.llm_thinking in ("off", "on") else "off",
        max_tokens=dict(DEFAULT_MAX_TOKENS),
    )


@dataclass
class _Ticket:
    """One admitted call: its slot, and what was measured so far."""

    pool: ModelPool
    slot: Slot
    job: str
    queue_s: float
    started: float


class ModelGateway:
    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings,
        metrics: Metrics,
        *,
        on_usage: UsageSink | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.metrics = metrics
        self.repair = settings.llm_repair
        #: Which names may be called, thinking, extra body fields, output budgets (model/guard.py).
        self.guard = guard_from_settings(settings)
        self._chat = LlmClient(client, json_mode=settings.llm_json_mode)
        self.responses = ResponsesAdapter(
            client, retries=settings.llm_retries, backoff_ms=settings.llm_backoff_ms
        )
        self._adapters: dict[str, ProviderAdapter] = {
            OPENAI_RESPONSES: self.responses,
        }
        self._default: ProviderAdapter = ChatAdapter(self._chat, retries=settings.llm_retries)
        # None = a background call retries like any other (the adapter's own count).
        self.retries_background: int | None = None
        if settings.llm_retries_background is not None:
            self.retries_background = max(0, min(int(settings.llm_retries_background), MAX_RETRIES_LIMIT))
        self.timeout_retry_background = settings.llm_timeout_retry_background
        #: Per priority class, the timeout of a call that names none (``model.timeout_ms.*``, set in the admin
        #: panel); None = the lane's own.
        self.call_timeout_s: dict[str, float | None] = {"interactive": None, "background": None}
        #: Per job, the timeout of a call that names none, set in the panel (``model.timeout_ms.planner`` /
        #: ``.extraction`` / ``.summary``): ahead of the priority class's.
        self.job_timeout_s: dict[str, float] = {}
        #: Per job, the start value of the same (``ONVIZIT_LLM_TIMEOUT_MS_<LANE>``): after the class's.
        self.job_default_s: dict[str, float] = self._by_job(
            settings.llm_timeout_ms_planner,
            settings.llm_timeout_ms_extraction,
            settings.llm_timeout_ms_summary,
        )
        self._clock = clock
        self._on_usage = on_usage if settings.llm_usage_rows else None
        # The limits every pool starts with; the setters below change these and every live pool.
        self._template = ModelPool(
            max_parallel=settings.llm_max_parallel,
            reserve=settings.llm_background_reserve,
            queue_timeout_ms={
                "interactive": settings.llm_queue_timeout_ms_interactive,
                "background": settings.llm_queue_timeout_ms_background,
            },
            breaker=Breaker(settings.llm_breaker_failures, settings.llm_breaker_open_s),
        )
        self._pools: dict[str, ModelPool] = {}
        # Gauges are read when scraped, so they are right however a call ends.
        metrics.model_in_flight.set_function(lambda: self.in_flight)
        metrics.model_breaker_open.set_function(lambda: 1 if self.live()["breaker"] == "open" else 0)
        for priority in PRIORITIES:
            metrics.model_queue_depth.labels(kind=priority).set_function(
                lambda p=priority: sum(pool.queued[p] for pool in self._pools.values())
            )

    # ---- pools: one per endpoint
    def pool(self, lane: ResolvedLane) -> ModelPool:
        key = lane.base_url.rstrip("/")
        pool = self._pools.get(key)
        if pool is None:
            if len(self._pools) >= MAX_POOLS:  # endpoints that are no longer configured
                for old in [k for k, p in self._pools.items() if p.idle]:
                    del self._pools[old]
            t = self._template
            pool = ModelPool(
                max_parallel=t.max_parallel,
                reserve=t.reserve,
                queue_timeout_ms=t.queue_timeout_ms,
                breaker=Breaker(t.breaker.failures, t.breaker.open_s, clock=self._clock),
            )
            self._pools[key] = pool
        return pool

    def _all(self) -> list[ModelPool]:
        return [self._template, *self._pools.values()]

    def live(self) -> dict[str, Any]:
        """In flight, queue depth and breaker now, over every endpoint (the worst breaker state)."""
        pools = list(self._pools.values())
        states = [p.breaker.state for p in pools] or ["closed"]
        return {
            "in_flight": sum(p.in_flight for p in pools),
            "queue": {pr: sum(p.queued[pr] for p in pools) for pr in PRIORITIES},
            "breaker": max(states, key=BREAKER_STATES.index),
            "max_parallel": self._template.max_parallel,
        }

    # ---- limits, set from the admin panel's runtime settings (runtime_settings.py); no restart needed
    @property
    def max_parallel(self) -> int:
        return self._template.max_parallel

    @property
    def in_flight(self) -> int:
        return sum(p.in_flight for p in self._pools.values())

    def set_max_parallel(self, limit: int) -> None:
        for pool in self._all():
            pool.set_limit(limit)

    def set_background_reserve(self, reserve: int) -> None:
        for pool in self._all():
            pool.set_reserve(reserve)

    def set_queue_timeouts(
        self, *, interactive_ms: int | None = None, background_ms: int | None = None
    ) -> None:
        for pool in self._all():
            pool.set_queue_timeouts(interactive_ms=interactive_ms, background_ms=background_ms)

    def set_call_timeouts(
        self, *, interactive_ms: int | None = None, background_ms: int | None = None
    ) -> None:
        """``model.timeout_ms.interactive`` / ``.background``: a call's timeout when its lane names none."""
        for name, ms in (("interactive", interactive_ms), ("background", background_ms)):
            if ms is not None:
                self.call_timeout_s[name] = max(0.1, ms / 1000.0)

    def set_lane_timeouts(
        self,
        *,
        planner_ms: int | None = None,
        extraction_ms: int | None = None,
        summary_ms: int | None = None,
    ) -> None:
        """``model.timeout_ms.<lane>``: the timeout of every call of the lane's jobs that names none."""
        self.job_timeout_s.update(self._by_job(planner_ms, extraction_ms, summary_ms))

    @staticmethod
    def _by_job(
        planner_ms: int | None, extraction_ms: int | None, summary_ms: int | None
    ) -> dict[str, float]:
        out: dict[str, float] = {}
        for lane, ms in (("planner", planner_ms), ("extraction", extraction_ms), ("summary", summary_ms)):
            if ms is not None:
                out.update(dict.fromkeys(LANE_TIMEOUT_JOBS[lane], max(0.1, ms / 1000.0)))
        return out

    def set_guard(self, **values: Any) -> None:
        """``model.allowed_names``, ``model.thinking``, ``model.thinking_lanes``, ``model.extra_body`` and
        ``model.max_output`` set in the panel (a key that is absent or does not fit changes nothing)."""
        self.guard.set(**values, jobs=GUARD_JOBS)

    def set_json_mode(self, mode: str) -> None:
        """``model.json_mode`` of the ``chat_completions`` style (see ``llm.py``)."""
        self._chat.set_json_mode(mode)

    @property
    def json_mode(self) -> str:
        return self._chat.json_mode

    def default_timeout_s(self, job: str, priority: str) -> float | None:
        """A call's timeout when it names none: its lane's (``model.timeout_ms.<lane>`` set in the panel, else
        its start value), else its priority class's set in the panel, else None (the lane registry's own).
        A lane with a key of its own always takes it: the api waits for the lane by that key, so a shorter
        class timeout would cut a call the api still waits for."""
        return self.job_timeout_s.get(job) or self.job_default_s.get(job) or self.call_timeout_s.get(priority)

    @property
    def breaker_limits(self) -> tuple[int, int]:
        """(failures before it opens, seconds it stays open) as every pool has them now."""
        return self._template.breaker.failures, self._template.breaker.open_s

    def set_breaker(self, *, failures: int, open_s: float) -> None:
        for pool in self._all():
            pool.breaker.configure(failures, open_s)

    def set_retries(
        self, retries: int, backoff_ms: int | None = None, *, background: int | None = None
    ) -> None:
        self.responses.retries = max(0, min(int(retries), MAX_RETRIES_LIMIT))
        if backoff_ms is not None:
            self.responses.backoff_s = max(0, int(backoff_ms)) / 1000.0
        if background is not None:
            self.retries_background = max(0, min(int(background), MAX_RETRIES_LIMIT))

    def adapter(self, lane: ResolvedLane) -> ProviderAdapter:
        return self._adapters.get(lane.config.provider, self._default)

    # ---- telemetry helpers
    def _count(self, job: str, outcome: str) -> None:
        self.metrics.model_requests.labels(lane=job, outcome=outcome).inc()

    def _tokens(
        self, job: str, tokens_in: int | None, tokens_out: int | None, thought: int | None = None
    ) -> None:
        route = ROUTE.get()
        if tokens_in:
            self.metrics.model_tokens.labels(lane=job, kind="input").inc(tokens_in)
            self.metrics.model_call_tokens.labels(lane=job, kind="input", route=route).observe(tokens_in)
        if tokens_out:
            self.metrics.model_tokens.labels(lane=job, kind="output").inc(tokens_out)
            self.metrics.model_call_tokens.labels(lane=job, kind="output", route=route).observe(tokens_out)
        if thought:  # of the output, the tokens spent thinking: a count only, the thinking is never kept
            self.metrics.model_tokens.labels(lane=job, kind="reasoning").inc(thought)

    def _check(self, lane: ResolvedLane, job: str) -> None:
        """Refuse, before a slot is taken and with nothing sent, a call whose model name is empty or (the list
        set) not on ``model.allowed_names``. Counted, a usage row and one log line (codes only, never the
        name)."""
        code = self.guard.refusal(lane.config.model)
        if code is None:
            return
        log.warning("model_call_refused", extra={"lane": job, "error": code, "latency_ms": 0})
        self._count(job, code)
        self._usage(job, code, 0.0, None)
        raise LlmError(code)

    def _usage(
        self,
        job: str,
        outcome: str,
        queue_s: float,
        upstream_s: float | None,
        tokens_in: int | None = None,
        tokens_out: int | None = None,
    ) -> None:
        """One row per call for the admin panel: closed-set words and numbers only."""
        if self._on_usage is None:
            return
        self._on_usage(
            {
                "line": "model",
                "purpose": job_label(job),
                "outcome": outcome,
                "latency_ms": None if upstream_s is None else int(upstream_s * 1000),
                "queue_ms": int(queue_s * 1000),
                "tokens_in": tokens_in,
                "tokens_out": tokens_out,
                "at": datetime.now(UTC).isoformat(),
            }
        )

    async def _enter(self, lane: ResolvedLane, job: str, priority: Priority) -> _Ticket:
        """Wait for a slot in the endpoint's pool. A refusal (``queue_timeout``, ``breaker_open``)
        is counted and recorded here; a caller that gives up while waiting leaves no trace."""
        pool = self.pool(lane)
        waited = time.perf_counter()
        try:
            slot = await pool.acquire(priority)
        except LlmError as exc:
            queue_s = time.perf_counter() - waited
            # Refused before any model call (an open breaker, a full queue): no model_call line is written.
            log.warning(
                "model_call_refused",
                extra={"lane": job, "error": exc.code, "latency_ms": int(queue_s * 1000)},
            )
            self.metrics.model_latency.labels(lane=job, stage="queue", route=ROUTE.get()).observe(queue_s)
            self._count(job, outcome_of(exc.code))
            self._usage(job, outcome_of(exc.code), queue_s, None)
            raise
        queue_s = time.perf_counter() - waited
        self.metrics.model_latency.labels(lane=job, stage="queue", route=ROUTE.get()).observe(queue_s)
        return _Ticket(pool, slot, job, queue_s, time.perf_counter())

    def _leave(
        self,
        ticket: _Ticket,
        outcome: str,
        tokens_in: int | None = None,
        tokens_out: int | None = None,
        *,
        cancelled: bool = False,
        thought: int | None = None,
    ) -> float:
        """Give the slot back and record the call once. A cancelled call (a lane deadline) is no
        verdict on the endpoint, so the breaker is not told anything."""
        upstream_s = time.perf_counter() - ticket.started
        before = ticket.pool.breaker.state
        ticket.pool.release(ticket.slot, ok=None if cancelled else outcome not in BREAKER_FAILURES)
        if before != "open" and ticket.pool.breaker.state == "open":
            # Every lane on this endpoint is refused for model.breaker.open_s from now: say why.
            log.error(
                "model_breaker_opened",
                extra={"lane": ticket.job, "error": outcome, "attempts": ticket.pool.breaker.failures},
            )
        job = ticket.job
        self.metrics.model_latency.labels(lane=job, stage="upstream", route=ROUTE.get()).observe(upstream_s)
        self._tokens(job, tokens_in, tokens_out, thought)
        self._count(job, outcome)
        self._usage(job, outcome, ticket.queue_s, upstream_s, tokens_in, tokens_out)
        return upstream_s

    def _guard(self, text: str) -> str:
        """The payload without TC numbers (counted; a payload without one is returned as it is)."""
        clean, removed = scrub_tc(text)
        if removed:
            self.metrics.pii_redactions.inc(removed)
        return clean

    # ---- the seam
    async def complete(self, lane: ResolvedLane, req: ModelRequest) -> ModelResult:
        job = job_label(req.job)
        self._check(lane, job)
        req = replace(
            req,
            max_output_tokens=self.guard.output_tokens(job, req.max_output_tokens),
            body_extra=self.guard.body_extra(job),
        )
        guarded = self._guard(req.input)
        if guarded != req.input:
            req = replace(req, input=guarded)
        adapter = self.adapter(lane)
        priority: Priority = req.priority or priority_of(req.job)
        background = priority == "background"
        # A deadline of the caller's own (shorter than the lane's) is no verdict on the endpoint.
        own_deadline = req.timeout_s is not None
        if req.timeout_s is None and (default := self.default_timeout_s(job, priority)) is not None:
            req = replace(req, timeout_s=default)
        if background and req.retries is None and self.retries_background is not None:
            req = replace(req, retries=self.retries_background)
        timeout_retry = background and self.timeout_retry_background and req.retries != 0

        def on_retry(reason: str) -> None:
            self.metrics.model_retries.labels(lane=job, reason=reason).inc()

        ticket = await self._enter(lane, job, priority)
        attempts = 0
        tokens_in: int | None = None
        tokens_out: int | None = None
        thought: int | None = None
        try:
            reject: str | None = None
            repaired = False
            timeout_retried = False
            while True:
                try:
                    out = await adapter.send(lane, req, reject=reject, on_retry=on_retry)
                except LlmError as exc:
                    # Report writing can wait: one more try after a timeout. A patient cannot.
                    if exc.code != "timeout" or not timeout_retry or timeout_retried:
                        raise
                    timeout_retried = True
                    attempts += 1
                    on_retry("timeout")
                    await asyncio.sleep(self.responses.backoff_s * random.random())  # noqa: S311
                    continue
                attempts += out.attempts
                if out.input_tokens is not None:
                    tokens_in = (tokens_in or 0) + out.input_tokens
                if out.output_tokens is not None:
                    tokens_out = (tokens_out or 0) + out.output_tokens
                if out.reasoning_tokens is not None:
                    thought = (thought or 0) + out.reasoning_tokens
                text = strip_reasoning(out.text)
                data: dict[str, Any] | None = None
                if req.schema is not None:
                    data = first_object(text)
                    checked = req.check_schema or req.schema
                    reject = check(data, checked)
                    if reject is not None:
                        log_schema_failure(job, data, checked)
                elif req.choices is not None:
                    text = text.strip().strip('"')
                    reject = None if text in req.choices else "not_in_choices"
                    if reject is not None:
                        log.warning(
                            "model_schema_invalid", extra={"lane": job, "pointer": "/", "keyword": "enum"}
                        )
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
            self._leave(
                ticket,
                outcome_of(exc.code),
                tokens_in,
                tokens_out,
                cancelled=exc.code == "timeout" and own_deadline,
                thought=thought,
            )
            raise
        except BaseException as exc:
            # Cancelled (a lane deadline) or an unexpected failure: give the slot back, count once.
            self._leave(ticket, "error", cancelled=isinstance(exc, asyncio.CancelledError))
            raise
        upstream_s = self._leave(
            ticket, "ok" if reject is None else "schema_invalid", tokens_in, tokens_out, thought=thought
        )
        return ModelResult(
            text=text,
            data=data,
            schema_valid=reject is None,
            model=out.model,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            queue_ms=int(ticket.queue_s * 1000),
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
        priority: Priority | None = None,
    ) -> LlmResult:
        """The call the existing lanes make. Same arguments and result as ``LlmClient.chat``.

        ``retries=None`` means the default: on ``openai_responses`` the configured count
        (``ONVIZIT_LLM_RETRIES`` / :meth:`set_retries`), on ``openai_compatible`` the old client's
        one retry, so today's lanes behave exactly as before. A lane that passes a number keeps it.
        ``priority=None`` means the class of the lane's name (see ``pool.priority_of``).
        """
        job = job_label(lane.config.lane)
        if lane.config.provider in self._adapters:  # complete() checks the name and sets the budget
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
                    priority=priority,
                ),
            )
            # The lanes parse the text themselves; give them the extracted object when there is one.
            text = json.dumps(result.data, ensure_ascii=False) if result.data is not None else result.text
            return LlmResult(text, result.model, result.output_tokens)
        self._check(lane, job)
        max_tokens = self.guard.output_tokens(job, max_tokens)
        messages = [
            m if m.get("role") == "system" else {**m, "content": self._guard(m.get("content", ""))}
            for m in messages
        ]
        klass = priority or priority_of(job)
        own_deadline = timeout_s is not None  # the ranker's: a timeout then is no verdict on the endpoint
        if timeout_s is None:
            timeout_s = self.default_timeout_s(job, klass)
        ticket = await self._enter(lane, job, klass)
        try:
            answer = await self._chat.chat(
                lane,
                messages,
                structured=structured,
                max_tokens=max_tokens,
                timeout_s=timeout_s,
                retries=1 if retries is None else retries,
                job=job,
                body_extra=self.guard.body_extra(job),
            )
        except LlmError as exc:
            self._leave(ticket, outcome_of(exc.code), cancelled=exc.code == "timeout" and own_deadline)
            raise
        except BaseException as exc:
            self._leave(ticket, "error", cancelled=isinstance(exc, asyncio.CancelledError))
            raise
        schema = structured.get("json") if structured else None
        if isinstance(schema, dict):
            log_schema_failure(job, first_object(answer.text), schema)
        self._leave(
            ticket, "ok", answer.prompt_tokens, answer.completion_tokens, thought=answer.reasoning_tokens
        )
        return answer
