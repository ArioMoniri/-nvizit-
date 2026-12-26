"""The step tracer in the api process (:mod:`onvizit_obs.steps`): which step each request, outgoing call and
engine write is, the verifiers at the engine's boundaries, and the sink to ``step_spans``.

Steps here: ``api.route`` (each request, its caller's step from ``tracestate``), the engine stage of each call
to the speech service (``engine.extraction`` for ``/internal/extract`` ...), ``adapter.appointments``,
``engine.merge`` (a ``facts_extracted`` event folded by the engine), ``db.write`` (any other event),
``engine.projection`` and the optional enrichment steps (``engine.story`` for the late read ...).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from typing import Any

import httpx
from fastapi import FastAPI
from onvizit_obs import steps, verifiers
from onvizit_obs.step_http import StepMiddleware, StepTransport, contract_hook

from onvizit_api import step_spans

SERVICE = "api"
#: Paths that are not part of a visit: no span.
UNTRACED = ("/healthz", "/readyz", "/metrics", "/version")
#: The engine stage each speech-service path serves.
STAGE_OF_PATH: dict[str, str] = {
    "/internal/extract": "engine.extraction",
    "/internal/interpret": "engine.extraction",
    "/internal/list-name": "engine.extraction",
    "/internal/rank": "engine.planner",
    "/internal/rank/plan": "engine.planner",
    "/internal/plan": "engine.planner",
    "/internal/followup": "engine.planner",
    "/internal/context-questions": "engine.planner",
    "/internal/side-reply": "engine.planner",
    "/internal/translate": "engine.planner",
    "/internal/red-check": "engine.judge",
    "/internal/context-flags": "engine.judge",
    "/internal/summarise": "engine.note",
    "/internal/note": "engine.note",
    "/internal/story": "engine.story",
    "/internal/icd": "engine.note",
    "/tts": "call.tts",
    "/internal/speech/live": "call.tts",
}
#: Optional booth steps (``BoothService.optional``) and the engine stage each is part of.
OPTIONAL_STAGE: dict[str, str] = {
    "late_read": "engine.story",
    "story_terms": "engine.story",
    "rank_plan": "engine.planner",
    "red_flag_rules": "engine.judge",
    "rules_reading": "engine.extraction",
}
#: Engine rejections of a ``facts_extracted`` event that mean the session moved on while the facts were
#: being read: the extraction answered a turn that is no longer current.
STALE_REASONS = frozenset(
    {"narrative_closed", "final_check_started", "red_core_started", "after_red", "story_not_ready"}
)
#: Who produced a ``facts_extracted`` event, by its ``origin``.
PRODUCER = {"narrative": "engine.extraction", "reply": "engine.extraction", "late": "engine.extraction"}


def root_step(path: str) -> str | None:
    return None if path.startswith(UNTRACED) else "api.route"


def classify(endpoint: str | None, request: httpx.Request) -> str | None:
    if endpoint == "inference":
        return STAGE_OF_PATH.get(request.url.path, "call.inference")
    if endpoint == "appointments":
        return "adapter.appointments"
    if endpoint:
        return steps.token(f"call.{endpoint}".replace("-", "_"), None)
    return None


def transport(inner: httpx.AsyncBaseTransport, names: Mapping[str, str]) -> StepTransport:
    """Outgoing requests: a span each (inside a trace), ``traceparent`` sent, the answer's spans taken in."""
    return StepTransport(inner, names, classify)


def install(app: FastAPI, sessionmaker: Any | None) -> step_spans.DbSink | None:
    """The recorder named ``api``, the request middleware and, with a ``sessionmaker`` (the pod), the sink
    to ``step_spans``."""
    recorder = steps.configure(SERVICE)
    app.add_middleware(StepMiddleware, root_step=root_step, on_response=contract_hook, service=SERVICE)
    sink = None if sessionmaker is None else step_spans.DbSink(sessionmaker)
    for old in [s for s in recorder.sinks() if isinstance(s, step_spans.DbSink)]:
        recorder.remove_sink(old)  # one api app per process; a test's earlier app lets go
    if sink is not None:
        recorder.add_sink(sink)
    app.state.step_sink = sink
    return sink


def start(app: FastAPI, sessionmaker: Any) -> list[asyncio.Task[None]]:
    sink: step_spans.DbSink | None = getattr(app.state, "step_sink", None)
    if sink is None:
        return []
    return [
        asyncio.create_task(sink.run()),
        asyncio.create_task(step_spans.run_retention(sessionmaker)),
    ]


def write_step(type_: str) -> steps.step:
    """The span of one event the engine folds in."""
    return steps.step("engine.merge" if type_ == "facts_extracted" else "db.write", event=type_)


def optional_step(name: str) -> steps.step:
    return steps.step(OPTIONAL_STAGE.get(name, "engine.frontier"), outcome=name)


def check_append(type_: str, payload: Mapping[str, Any], rejected: Iterable[Mapping[str, Any]]) -> None:
    """The merge/accept verifiers of one appended event: every rejection the engine made has a reason;
    a rejection of the facts of a turn that moved on blames the extraction (``extraction.turn_current``),
    one of facts the engine cannot take blames it too (``extraction.fact_schema``); any other rejection is
    ``engine.event_accepted`` on this write."""
    rejections = list(rejected)
    if type_ == "facts_extracted":
        facts = payload.get("facts")
        verifiers.merge_accounted(len(facts) if isinstance(facts, list) else 0, rejections, event=type_)
    if not rejections:
        return
    reason = str(rejections[0].get("reason") or "unknown")
    if type_ == "facts_extracted":
        blame = PRODUCER.get(str(payload.get("origin") or "narrative"), "engine.merge")
        if reason in STALE_REASONS:
            verifiers.turn_current(False, blame=blame, reason=reason)
        else:
            verifiers.facts_taken(False, blame=blame, reason=reason)
        return
    verifiers.event_accepted(False, event=type_, reason=reason)


def check_projection(row: Mapping[str, Any]) -> None:
    """The projection's ``clinical_severity`` is red or non_red (absent: not part of this projection)."""
    if "clinical_severity" in row:
        verifiers.severity_binary(row.get("clinical_severity"))
