"""Shared lane plumbing: dependencies, outcome type and MEDLOG record construction."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from onvizit_inference.config import Settings
from onvizit_inference.hashing import sha256_json
from onvizit_inference.medlog import MedlogRecord
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway
from onvizit_inference.prompts import Prompt
from onvizit_inference.registry import ModelRegistry, ResolvedLane


class GpuActivity(Protocol):
    def touch(self) -> None: ...

    @property
    def state_name(self) -> str: ...

    def model_version(self) -> str | None: ...


@dataclass
class LaneDeps:
    settings: Settings
    registry: ModelRegistry
    # The model client seam: every model call of every lane goes through it.
    llm: ModelGateway
    metrics: Metrics
    gpu: GpuActivity | None = None


@dataclass
class LaneOutcome:
    status_code: int
    body: dict[str, Any]
    record: MedlogRecord
    extra_headers: dict[str, str] = field(default_factory=dict)


class Timer:
    def __init__(self) -> None:
        self.start = time.perf_counter()

    @property
    def ms(self) -> int:
        return int((time.perf_counter() - self.start) * 1000)

    @property
    def seconds(self) -> float:
        return time.perf_counter() - self.start


def model_version(resolved: ResolvedLane | None, prompt: Prompt, gpu: GpuActivity | None) -> str:
    checkpoint = None
    if resolved is not None and resolved.managed and gpu is not None:
        checkpoint = gpu.model_version()
    base = checkpoint or (resolved.config.model if resolved else "none")
    return f"{base}+prompt:{prompt.tag}"


def finish(
    deps: LaneDeps,
    *,
    lane: str,
    run_id: str,
    session_id: str | None,
    resolved: ResolvedLane | None,
    prompt: Prompt,
    input_obj: Any,
    output_obj: Any,
    schema_valid: bool,
    outcome: str,
    timer: Timer,
    status_code: int,
    body: dict[str, Any],
    metric_lane: str | None = None,
) -> LaneOutcome:
    """``lane`` is the MEDLOG lane; ``metric_lane`` (default ``lane``) labels the metrics, so a mode
    of a lane (the rank plan) is measured apart from it."""
    metric = metric_lane or lane
    deps.metrics.lane_latency.labels(lane=metric, outcome=outcome).observe(timer.seconds)
    deps.metrics.lane_calls.labels(lane=metric, schema_valid=str(schema_valid).lower()).inc()
    if outcome == "degraded":
        deps.metrics.degraded.labels(lane=metric).inc()
    if outcome in {"degraded", "timeout", "error", "invalid", "disabled", "no_consent"}:
        deps.metrics.fallback.labels(lane=metric, reason=outcome).inc()
    record = MedlogRecord(
        run_id=run_id,
        lane=lane,
        model_id=resolved.config.model if resolved else "none",
        model_version=model_version(resolved, prompt, deps.gpu),
        input_ref=sha256_json(input_obj),
        output_ref=sha256_json(output_obj),
        schema_valid=schema_valid,
        latency_ms=timer.ms,
        outcome=outcome,
        session_id=session_id,
    )
    return LaneOutcome(status_code, body, record)
