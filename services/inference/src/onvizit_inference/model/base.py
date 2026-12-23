"""The model client seam: one interface for every model call, whatever the provider.

A lane hands a :class:`ModelRequest` to a :class:`ModelClient` and gets a :class:`ModelResult` or an
``LlmError`` whose ``code`` is one of :data:`ERROR_CODES`. Errors carry codes only: never prompt or
response text, ids or hosts.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable

from onvizit_inference.registry import ResolvedLane

# Codes a provider adapter may raise (the existing chat client also raises exact ``http_<status>``).
ERROR_CODES = frozenset({"timeout", "unreachable", "http_4xx", "http_5xx", "bad_response"})
# Codes the pool raises before any provider is called: the wait for a slot was too long, or the
# endpoint's circuit breaker is open.
POOL_CODES = frozenset({"queue_timeout", "breaker_open"})
# Codes the model guard raises before anything is sent (model/guard.py): no model name, or a name that is not
# on ``model.allowed_names``.
GUARD_CODES = frozenset({"model_not_configured", "model_not_allowed"})
# Label values of onvizit_inference_model_requests_total{outcome} and of a usage row's outcome.
OUTCOMES = frozenset({"ok", "schema_invalid", "error", *ERROR_CODES, *POOL_CODES, *GUARD_CODES})
# The closed set of job names a usage row may carry; any other job is recorded as "other".
# services/api accepts exactly this set (schemas.UsageEventIn.purpose): change both together.
JOBS = frozenset(
    {
        "ranker",
        "rank_plan",
        "planner",
        "extraction",
        "interpret",
        "list_name",
        "context_flags",
        "context_questions",
        "red_check",
        "followup",
        "side_reply",
        "translate",
        "why",
        "summary",
        "note",
        "story",
        "judge",
        "icd",
        "icd_verify",
        "probe",
        "other",
    }
)
# Why a structured answer was rejected; named in the repair instruction (a code, never the answer).
REJECT_CODES = frozenset({"not_json", "schema_mismatch", "not_in_choices"})

MAX_PARALLEL_LIMIT = 256
MAX_RETRIES_LIMIT = 5


@dataclass(frozen=True)
class ModelRequest:
    job: str  # the lane or task name; a metric label, so a short fixed word
    instructions: str  # the prompt file text
    input: str  # the user payload (already scrubbed), usually a JSON string
    schema: dict[str, Any] | None = None  # JSON Schema the answer must satisfy (also sent to the endpoint)
    # What our side checks instead of ``schema``, when the lane's own checks cover the rest (the note and the
    # story check every sentence's length themselves, so one long sentence does not void the answer).
    check_schema: dict[str, Any] | None = None
    choices: tuple[str, ...] | None = None  # or: the answer must be exactly one of these
    max_output_tokens: int = 512
    timeout_s: float | None = None  # default: the lane's timeout
    retries: int | None = None  # default: the configured retry count of the priority class
    # interactive = a patient is waiting; background = report writing. Default: by job name.
    priority: Literal["interactive", "background"] | None = None
    # Fields merged into the request body (thinking on or off, ``model.extra_body``); set by the gateway from
    # the model guard, never by a lane.
    body_extra: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class ModelResult:
    text: str
    data: dict[str, Any] | None
    schema_valid: bool
    model: str
    input_tokens: int | None  # None = the endpoint did not report it (never estimated)
    output_tokens: int | None
    queue_ms: int
    upstream_ms: int
    attempts: int  # upstream HTTP calls made, retries and the repair call included
    #: ``length`` when the answer was cut at the output token limit; None = not reported.
    finish_reason: str | None = None


@dataclass(frozen=True)
class Upstream:
    """One provider answer, before validation."""

    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    attempts: int = 1
    #: ``length`` when the answer was cut at the output token limit; None = not reported.
    finish_reason: str | None = None
    # Of ``output_tokens``, those the model spent thinking (counted in metrics only; the thinking itself is
    # never read, logged or kept).
    reasoning_tokens: int | None = None


RetryHook = Callable[[str], None]


@runtime_checkable
class ModelClient(Protocol):
    async def complete(self, lane: ResolvedLane, req: ModelRequest) -> ModelResult: ...


class ProviderAdapter(Protocol):
    """One provider's wire format. ``reject`` is set on the repair call (a :data:`REJECT_CODES` code)."""

    async def send(
        self,
        lane: ResolvedLane,
        req: ModelRequest,
        *,
        reject: str | None = None,
        on_retry: RetryHook | None = None,
    ) -> Upstream: ...
