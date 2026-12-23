"""What a model call may be: which model names, thinking on or off, extra request fields, output budgets.

Site P0 2026-12-23: the hospital's model "thinks" before it answers, and every lane ran into its timeout.
Every call through :class:`~onvizit_inference.model.gateway.ModelGateway` passes this guard first:

* **No name, no call.** ``model.name`` empty: nothing is sent (``model_not_configured``); the lanes take
  their rules path as when the model is down. There is no built-in model name anywhere.
* **Allow list, when set.** ``model.allowed_names`` is optional: empty (the default) puts no limit on the
  name. Once it lists names, a name not on it is refused before any request is made
  (``model_not_allowed``), whatever the registry or the panel say.
* **Thinking off by default.** ``model.thinking`` (``off``) and per lane ``model.thinking_lanes``
  (``{"note": "on"}``). The request body carries ``chat_template_kwargs: {"enable_thinking": <bool>}``.
* **Extra body.** ``model.extra_body``, a JSON object merged into every request (one level deep for
  objects); the fields the client itself writes (model, messages, instructions, input, stream) are refused.
  Shown in logs only with every value under a key named like a key, token, secret or password redacted.
* **Output budget per lane.** ``model.max_output`` (``{"extraction": 1500, ...}``): the ``max_tokens`` a
  lane's call is sent with, so a runaway think ends at a known length, well before the timeout.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from onvizit_inference.model.base import JOBS

THINKING = ("off", "on")
#: The fields the client writes itself: an extra body may not replace them (the model name above all).
RESERVED_FIELDS = frozenset({"model", "messages", "instructions", "input", "stream", "prompt"})
#: The most of ``model.allowed_names`` and the longest name.
MAX_NAMES = 16
MAX_NAME_LEN = 128
#: The longest extra body, as compact JSON.
MAX_EXTRA_BYTES = 4096
MAX_TOKENS_RANGE = (8, 16384)
_NAME = re.compile(r"[^\s{}<>]+")
_SECRET_KEY = re.compile(r"key|token|secret|passw|auth|credential", re.IGNORECASE)
REDACTED = "***"
#: The jobs ``model.thinking_lanes`` and ``model.max_output`` may name.
GUARD_JOBS = JOBS - {"probe", "other"}

#: The output tokens each lane's call is sent with unless ``model.max_output`` says otherwise: the sizes the
#: lanes ask for today (their prompts' longest expected answer, with room). The ranker, the rank plan and the
#: translation size theirs per request (a short budget for a short answer) and are not listed: a value set
#: for one of them replaces its own sizing. services/api ``settings_registry`` has the same map as the
#: default of ``model.max_output``.
DEFAULT_MAX_TOKENS: dict[str, int] = {
    "planner": 256,
    "extraction": 1500,
    "interpret": 400,
    "list_name": 80,
    "context_flags": 600,
    "context_questions": 900,
    "red_check": 600,
    "followup": 200,
    "side_reply": 120,
    "summary": 900,
    "note": 1500,
    "story": 1500,
    "judge": 8,
    "icd": 700,
    "icd_verify": 200,
}


def valid_names(value: Any) -> bool:
    return (
        isinstance(value, list)
        and len(value) <= MAX_NAMES
        and all(isinstance(n, str) and len(n) <= MAX_NAME_LEN and _NAME.fullmatch(n) for n in value)
    )


def valid_thinking_lanes(value: Any, jobs: frozenset[str]) -> bool:
    return (
        isinstance(value, dict)
        and len(value) <= len(jobs)
        and all(k in jobs and v in THINKING for k, v in value.items())
    )


def valid_max_tokens(value: Any, jobs: frozenset[str]) -> bool:
    low, high = MAX_TOKENS_RANGE
    return (
        isinstance(value, dict)
        and len(value) <= len(jobs)
        and all(k in jobs and type(v) is int and low <= v <= high for k, v in value.items())
    )


def valid_extra_body(value: Any) -> bool:
    """A JSON object of at most :data:`MAX_EXTRA_BYTES` that names none of :data:`RESERVED_FIELDS`."""
    if not isinstance(value, dict) or any(not isinstance(k, str) or k in RESERVED_FIELDS for k in value):
        return False
    try:
        text = json.dumps(value, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError):
        return False
    return len(text.encode()) <= MAX_EXTRA_BYTES


def redact(value: Any) -> Any:
    """``value`` with every value under a key named like a key, token, secret or password replaced."""
    if isinstance(value, dict):
        return {k: REDACTED if _SECRET_KEY.search(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    return value


def merge(body: dict[str, Any], extra: Mapping[str, Any]) -> dict[str, Any]:
    """``extra`` over ``body``: an object merged one level deep, anything else replaced. A reserved field is
    never replaced (it was refused when set; this is the last line)."""
    for key, value in extra.items():
        if key in RESERVED_FIELDS:
            continue
        old = body.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            body[key] = {**old, **value}
        else:
            body[key] = value
    return body


@dataclass
class ModelGuard:
    """The settings above as this process holds them now (start values, then the panel's)."""

    allowed: frozenset[str] = frozenset()
    thinking: str = "off"
    thinking_lanes: dict[str, str] = field(default_factory=dict)
    extra_body: dict[str, Any] = field(default_factory=dict)
    max_tokens: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_MAX_TOKENS))

    def refusal(self, name: str) -> str | None:
        """None when ``name`` may be called; else the code of the refusal."""
        if not name:
            return "model_not_configured"
        if self.allowed and name not in self.allowed:
            return "model_not_allowed"
        return None

    def state(self, name: str) -> str:
        """``ok``, ``not_configured`` or ``not_allowed``: what "Bağlantılar" says of the model row."""
        code = self.refusal(name)
        return "ok" if code is None else code.removeprefix("model_")

    def thinks(self, job: str) -> bool:
        return self.thinking_lanes.get(job, self.thinking) == "on"

    def output_tokens(self, job: str, requested: int) -> int:
        """The ``max_tokens`` of a call: the lane's setting, else what the lane asked for."""
        return self.max_tokens.get(job, requested)

    def body_extra(self, job: str) -> dict[str, Any]:
        """What every request of ``job`` carries beyond the client's own fields."""
        return merge({"chat_template_kwargs": {"enable_thinking": self.thinks(job)}}, self.extra_body)

    # ---- set from the panel (runtime_settings.apply_settings); a value that does not fit is passed over
    def set(
        self,
        *,
        allowed: Any = None,
        thinking: Any = None,
        thinking_lanes: Any = None,
        extra_body: Any = None,
        max_tokens: Any = None,
        jobs: frozenset[str] = GUARD_JOBS,
    ) -> None:
        if allowed is not None and valid_names(allowed):
            self.allowed = frozenset(allowed)
        if thinking in THINKING:
            self.thinking = thinking
        if thinking_lanes is not None and valid_thinking_lanes(thinking_lanes, jobs):
            self.thinking_lanes = dict(thinking_lanes)
        if extra_body is not None and valid_extra_body(extra_body):
            self.extra_body = dict(extra_body)
        if max_tokens is not None and valid_max_tokens(max_tokens, jobs):
            self.max_tokens = dict(max_tokens)

    def public(self) -> dict[str, Any]:
        """For a log line or a status answer: the extra body redacted, never the names' list in full."""
        return {
            "allowed_count": len(self.allowed),
            "thinking": self.thinking,
            "thinking_lanes": dict(self.thinking_lanes),
            "extra_body": redact(self.extra_body),
            "max_tokens": dict(self.max_tokens),
        }
