"""``/admin/v1`` routes of the panel's monitoring: the time series of :mod:`onvizit_api.metric_rollup` and the
recent endpoint calls of :mod:`onvizit_api.endpoint_calls`. Reading is open to every signed-in admin: counts,
durations, names and shapes only.

Also :class:`ServedCalls`, the ASGI middleware that records each request this process serves as a call of the
``api`` endpoint (route template, parameter names, status, length, response size, the request and error body
shapes) and names the session step for the outbound calls made while serving it.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs.endpoints import (
    MAX_ERROR_BYTES,
    MAX_SHAPE_BYTES,
    CallDetail,
    EndpointTelemetry,
    calling,
    error_code_of,
    json_shape,
    query_names,
    route_label,
)

from onvizit_api import endpoint_calls, metric_rollup
from onvizit_api.deps import admin_principal, tx

router = APIRouter(prefix="/admin/v1", tags=["admin"])

#: Requests never recorded: probes, scrapes and the monitoring reads themselves.
QUIET = ("/healthz", "/metrics", "/readyz", "/livez", "/admin/v1/metrics/", "/admin/v1/endpoints/calls")


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/metrics/catalog")
async def metrics_catalog(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    _no_store(response)
    return {
        "metrics": metric_rollup.catalog(),
        "steps": list(metric_rollup.STEPS),
        "bucket_s": metric_rollup.BUCKET_S,
        "retention_days": request.app.state.services.settings.metrics_retention_days,
    }


@router.get("/metrics/series")
async def metrics_series(request: Request, response: Response) -> dict[str, Any]:
    """One metric between ``from`` and ``to`` (ISO times; default the last 24 h) at ``step`` seconds (one of
    :data:`metric_rollup.STEPS`; default: about 400 points). ``series`` narrows to a comma-separated list."""
    await admin_principal(request)
    q = request.query_params
    start, end = metric_rollup.time_range(q, datetime.now(UTC))
    step = metric_rollup.pick_step(start, end, q.get("step"))
    only = [s for s in (q.get("series") or "").split(",") if s][:24] or None
    async with tx(request) as db:
        doc = await metric_rollup.series(db, str(q.get("metric") or ""), start, end, step, only)
    _no_store(response)
    return doc


@router.get("/endpoints/calls")
async def endpoints_calls(request: Request, response: Response) -> dict[str, Any]:
    """The recent calls (newest first) filtered by ``endpoint``, ``status`` (``ok``, ``error``, ``2xx`` to
    ``5xx`` or an exact status), ``route`` (a part of the route label), ``from`` and ``to`` (default the last
    24 h; at most the 7 days kept), with the filtered calls' timeline; ``limit`` and ``before_id`` page."""
    await admin_principal(request)
    q = request.query_params
    start, end = metric_rollup.time_range(q, datetime.now(UTC))
    start = max(start, end - endpoint_calls.KEEP - timedelta(hours=1))
    async with tx(request) as db:
        doc = await endpoint_calls.query(db, q, start, end)
    _no_store(response)
    return doc


def step_of(path: str) -> str:
    """The session step of a request path: its last segment that is not an id (``answers``)."""
    parts = [p for p in route_label("GET", path).split(" ", 1)[1].split("/") if p and p != "{id}"]
    return parts[-1][:48] if parts else "root"


class ServedCalls:
    """Pure ASGI: each HTTP request this process serves, as one call of the ``api`` endpoint."""

    def __init__(self, app: Any, telemetry: EndpointTelemetry) -> None:
        self.app = app
        self.telemetry = telemetry

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        path = str(scope.get("path") or "")
        if scope["type"] != "http" or path.startswith(QUIET):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
        is_json = "json" in headers.get("content-type", "")
        body = bytearray()
        status = 500
        size = 0
        error_raw = bytearray()

        async def receive_wrapper() -> Any:
            message = await receive()
            if is_json and message.get("type") == "http.request" and len(body) <= MAX_SHAPE_BYTES:
                body.extend(message.get("body", b"")[: MAX_SHAPE_BYTES + 1 - len(body)])
            return message

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status, size
            if message["type"] == "http.response.start":
                status = int(message["status"])
            elif message["type"] == "http.response.body":
                chunk = message.get("body", b"")
                size += len(chunk)
                if status >= 400 and len(error_raw) <= MAX_ERROR_BYTES:
                    error_raw.extend(chunk[: MAX_ERROR_BYTES + 1 - len(error_raw)])
            await send(message)

        started = time.perf_counter()
        step = step_of(path)
        try:
            with calling(step):
                await self.app(scope, receive_wrapper, send_wrapper)
        finally:
            template = getattr(scope.get("route"), "path", None)
            if template is not None:
                method = str(scope.get("method", "GET")).upper()[:8]
                error_shape, parsed = (
                    json_shape(bytes(error_raw), MAX_ERROR_BYTES) if error_raw else (None, None)
                )
                detail = CallDetail(
                    method=method,
                    query=query_names(scope.get("query_string") or b""),
                    bytes=size,
                    caller=step,
                    error_code=error_code_of(parsed),
                    error_shape=error_shape,
                    request_shape=json_shape(bytes(body))[0] if body else None,
                )
                ms = (time.perf_counter() - started) * 1000
                self.telemetry.record("api", f"{method} {template}"[:96], status, ms, detail)
