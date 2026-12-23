"""The step tracer in the speech service (:mod:`onvizit_obs.steps`).

Each lane request is ``lane.<name>`` (``/internal/extract`` -> ``lane.extract``, ``/tts`` -> ``lane.tts``),
under the api's step from ``traceparent``; each outgoing call is ``adapter.model``, ``adapter.tts``,
``adapter.stt`` or ``call.<endpoint>``, its JSON body checked against its wire (``/chat/completions`` and
``/responses`` by path, text to speech by the ``onvizit_wire`` extension). Every lane request also checks
that its log lines reach a handler (``log.write``: the inference log going silent). The spans go back to the
api in the ``onvizit-steps`` response header; this service keeps none.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import httpx
from fastapi import FastAPI
from onvizit_obs import steps, verifiers
from onvizit_obs.step_http import StepMiddleware, StepTransport, contract_hook

SERVICE = "inference"
#: The logger whose lines make ``var/log/inference.log`` (model calls, lane outcomes).
LOGGER = "onvizit.inference"
_ADAPTER = {
    "model": "adapter.model",
    "lambda": "adapter.model",
    "stt": "adapter.stt",
    "tts": "adapter.tts",
    "tts_secondary": "adapter.tts",
}


def root_step(path: str) -> str | None:
    if path == "/tts":
        return "lane.tts"
    if not path.startswith("/internal/"):
        return None
    name = path.removeprefix("/internal/").split("/", 1)[0].replace("-", "_")
    return steps.token(f"lane.{name}", None) if name.isidentifier() else None


def classify(endpoint: str | None, request: httpx.Request) -> str | None:
    if endpoint in _ADAPTER:
        return _ADAPTER[endpoint]
    if endpoint == "elevenlabs":
        path = request.url.path
        return "adapter.stt" if "speech-to-text" in path else "adapter.tts"
    return None if endpoint in (None, "other") else steps.token(f"call.{endpoint}", None)


def transport(inner: httpx.AsyncBaseTransport, names: Mapping[str, str]) -> StepTransport:
    return StepTransport(inner, names, classify)


def on_response(scope: Any, status: int) -> None:
    contract_hook(scope, status)
    with steps.step("log.write", logger=LOGGER):
        verifiers.log_reachable(LOGGER)


def install(app: FastAPI) -> None:
    steps.configure(SERVICE)
    app.add_middleware(
        StepMiddleware, root_step=root_step, collect=True, on_response=on_response, service=SERVICE
    )


def wire_tag(wire: str, extra: tuple[str, ...]) -> dict[str, Any]:
    """The extensions that name a text-to-speech body's wire for the field check."""
    return {"onvizit_wire": f"tts.{wire}", "onvizit_wire_extra": extra}
