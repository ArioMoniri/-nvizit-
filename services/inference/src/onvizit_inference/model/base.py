"""The model client seam: one interface for every model call, whatever the provider.

A lane hands a :class:`ModelRequest` to a :class:`ModelClient` and gets a :class:`ModelResult` or an
``LlmError`` whose ``code`` is one of :data:`ERROR_CODES`. Errors carry codes only: never prompt or
response text, ids or hosts.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from onvizit_inference.registry import ResolvedLane

# Codes a provider adapter may raise (the existing chat client also raises exact ``http_<status>``).
ERROR_CODES = frozenset({"timeout", "unreachable", "http_4xx", "http_5xx", "bad_response"})
# Label values of onvizit_inference_model_requests_total{outcome}.
OUTCOMES = frozenset({"ok", "schema_invalid", "error", *ERROR_CODES})
# Why a structured answer was rejected; named in the repair instruction (a code, never the answer).
REJECT_CODES = frozenset({"not_json", "schema_mismatch", "not_in_choices"})

MAX_PARALLEL_LIMIT = 256
MAX_RETRIES_LIMIT = 5


@dataclass(frozen=True)
class ModelRequest:
    job: str  # the lane or task name; a metric label, so a short fixed word
    instructions: str  # the prompt file text
    input: str  # the user payload (already scrubbed), usually a JSON string
    schema: dict[str, Any] | None = None  # JSON Schema the answer must satisfy
    choices: tuple[str, ...] | None = None  # or: the answer must be exactly one of these
    max_output_tokens: int = 512
    timeout_s: float | None = None  # default: the lane's timeout
    retries: int | None = None  # default: the configured retry count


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


@dataclass(frozen=True)
class Upstream:
    """One provider answer, before validation."""

    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    attempts: int = 1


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
