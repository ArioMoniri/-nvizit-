"""The step tracer on the wire: an ASGI middleware for incoming requests, an ``httpx`` transport for
outgoing ones (:mod:`onvizit_obs.steps`).

:class:`StepMiddleware` reads the caller's ``traceparent`` / ``tracestate``, opens the request's own span
(``api.route``, ``lane.extract`` ...), runs the request verifiers when the response starts (a path no route
matched, a body FastAPI refused), answers ``traceresponse`` and, with ``collect``, hands the spans it
recorded back in ``onvizit-steps``.

:class:`StepTransport` opens a span for each outgoing request made inside a trace (``engine.extraction`` for
the api's call to the extraction lane, ``adapter.model`` for the speech service's call to the model),
sends ``traceparent`` / ``tracestate``, checks the body against its wire's field list
(:func:`onvizit_obs.verifiers.wire_fields`), takes in the spans the answer carries and records an error
status. Outside a trace (a background job) it only passes the request on.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping, MutableMapping
from typing import Any

import httpx

from onvizit_obs import steps, verifiers

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]
#: Called when the response starts, inside the request's span: ``(scope, status)``.
ResponseHook = Callable[[Scope, int], None]


def _headers(scope: Scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}


def route_template(scope: Scope) -> str | None:
    """The matched route's template (``/booth/sessions/{session_id}/answers``), None when none matched."""
    route = scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else None


def contract_hook(scope: Scope, status: int) -> None:
    """Request vs the OpenAPI contract: a 404 no route answered (the caller asked for an address the API
    does not have) and a 422 the body validation gave are the caller's; the caller's step is blamed."""
    caller = steps.caller_step()
    matched = route_template(scope) is not None
    if status == 404 and not matched:
        verifiers.route_known(False, caller=caller)
    elif status == 422 and matched:
        verifiers.request_shape(False, caller=caller)
    else:
        verifiers.route_known(True)


class StepMiddleware:
    """Pure ASGI (no ``BaseHTTPMiddleware``): the request's context lives in the request's own task."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        root_step: Callable[[str], str | None],
        collect: bool = False,
        on_response: ResponseHook | None = None,
        service: str | None = None,
    ) -> None:
        self.app = app
        self.root_step = root_step
        self.collect = collect
        self.on_response = on_response
        self.service = service

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        step_id = self.root_step(scope.get("path") or "/")
        if step_id is None:
            await self.app(scope, receive, send)
            return
        headers = _headers(scope)
        request_scope = steps.enter_request(
            steps.incoming_from_headers(headers), collect=self.collect, service=self.service
        )
        method = scope.get("method", "GET")
        handle = steps.begin(step_id, method=method if method.isalpha() else "OTHER")

        async def send_noted(message: Message) -> None:
            if message.get("type") == "http.response.start":
                status = int(message.get("status") or 0)
                record = handle.record
                record.attrs["status_code"] = status
                template = route_template(scope)
                # The matched route's template only (code, not the caller's path): never what was asked for.
                record.attrs["route"] = f"{method}:{template}"[:96] if template else f"{method}:unmatched"
                if self.on_response is not None:
                    try:
                        self.on_response(scope, status)
                    except Exception:  # noqa: BLE001 - a verifier never costs the request
                        steps.logger.warning("step_hook_failed step=%s", step_id)
                if status >= 500:
                    handle.error_status(f"http_{status}")
                handle.end()
                extra = [
                    (b"traceresponse", steps.format_traceparent(record.trace_id, record.span_id).encode())
                ]
                if self.collect and (value := steps.collected_header()):
                    extra.append((steps.HEADER.encode(), value.encode("ascii")))
                message = {**message, "headers": [*message.get("headers", []), *extra]}
            await send(message)

        try:
            await self.app(scope, receive, send_noted)
        except BaseException as exc:
            handle.end(exc)
            raise
        finally:
            handle.end()
            handle.detach()
            steps.leave_request(request_scope)


def _body_keys(request: httpx.Request) -> list[str] | None:
    if "json" not in request.headers.get("content-type", ""):
        return None
    try:
        content = request.content
    except httpx.RequestNotRead:
        return None
    if not content or len(content) > 4_000_000:
        return None
    try:
        body = json.loads(content)
    except ValueError:
        return None
    return list(body) if isinstance(body, dict) else None


def wire_of_path(path: str) -> str | None:
    if path.endswith("/chat/completions"):
        return "openai.chat_completions"
    if path.endswith("/responses"):
        return "openai.responses"
    return None


class StepTransport(httpx.AsyncBaseTransport):
    """Wraps a transport. ``classify(endpoint, request)`` names the step of a request; ``endpoint`` is the
    ``onvizit_endpoint`` extension, else the name ``table`` gives its ``host:port`` or host (see
    :func:`onvizit_obs.endpoints.address_of`), else None."""

    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        table: Mapping[str, str],
        classify: Callable[[str | None, httpx.Request], str | None],
    ) -> None:
        self._inner = inner
        self._table = table
        self._classify = classify

    def _endpoint(self, url: httpx.URL) -> str | None:
        host = url.host.lower()
        named = self._table.get(f"{host}:{url.port}") if url.port is not None else None
        return named or self._table.get(host)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if steps.current_trace_id() is None:
            return await self._inner.handle_async_request(request)
        endpoint = request.extensions.get("onvizit_endpoint") or self._endpoint(request.url)
        step_id = request.extensions.get("onvizit_step") or self._classify(endpoint, request)
        here = steps.current()
        if step_id is None or (here is not None and here.step == step_id):
            # Not ours to name, or the adapter already opened its own span.
            return await self._send(request, here)
        # The endpoint's fixed name only: an outgoing path may hold an id the label would not mask.
        with steps.step(step_id, endpoint=endpoint or "other", method=request.method) as record:
            return await self._send(request, record)

    async def _send(self, request: httpx.Request, record: steps.SpanRecord | None) -> httpx.Response:
        if record is not None:
            request.headers["traceparent"] = steps.format_traceparent(record.trace_id, record.span_id)
            request.headers["tracestate"] = steps.format_tracestate(record.step)
            wire = request.extensions.get("onvizit_wire") or wire_of_path(request.url.path)
            if wire:
                keys = _body_keys(request)
                if keys is not None:
                    extra = request.extensions.get("onvizit_wire_extra") or ()
                    verifiers.wire_fields(str(wire), keys, tuple(extra))
        response = await self._inner.handle_async_request(request)
        if record is not None:
            record.attrs["status_code"] = response.status_code
            spans = steps.decode_header(response.headers.get(steps.HEADER))
            if spans:
                steps.ingest(spans)
            if response.status_code >= 400 and record.status != "error":
                active = steps.current()
                if active is record:
                    steps.mark_status(f"http_{response.status_code}")
        return response

    async def aclose(self) -> None:
        await self._inner.aclose()
