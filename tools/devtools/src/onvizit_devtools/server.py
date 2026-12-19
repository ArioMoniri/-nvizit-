"""Shared runner for the stand-in servers.

Every stand-in is a small ASGI app bound to a loopback address. It answers every request with the
``x-onvizit-stub`` header and describes itself on ``GET /_stub``, so a service can tell a stand-in from
a real endpoint. Nothing is written to stdout, stderr or a log: request bodies may hold synthetic
identity numbers and test text, and the same habits must hold for the real adapters.
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any, Self

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

STUB_HEADER = "x-onvizit-stub"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
COMMON_BEHAVIOURS = frozenset({"ok", "slow", "error", "malformed", "over_ceiling"})
DEFAULT_CEILING = 256

Handler = Callable[[Request, str], Awaitable[Response]]


def error_body(code: str, **extra: Any) -> dict[str, Any]:
    return {"error": {"code": code, **extra}}


def require_loopback(host: str) -> str:
    if host not in LOOPBACK_HOSTS:
        raise ValueError(f"stand-in servers bind to a loopback address only, not {host!r}")
    return host


class Faults:
    """Which behaviour the next request shows: queued one-shot entries first, then the default."""

    def __init__(self, allowed: frozenset[str]) -> None:
        self.allowed = allowed
        self.default = "ok"
        self.latency_s = 0.0  # added to every request
        self.slow_s = 2.0  # extra delay of the "slow" behaviour
        self.error_status = 503  # status of the "error" behaviour
        self._queue: deque[str] = deque()
        self._lock = threading.Lock()

    def set(self, behaviour: str, *, times: int | None = None) -> None:
        """``times=None`` makes it the default; a number queues it for that many requests."""
        if behaviour not in self.allowed:
            raise ValueError(f"unknown behaviour {behaviour!r}; one of {sorted(self.allowed)}")
        if times is not None and times < 1:
            raise ValueError("times must be at least 1")
        with self._lock:
            if times is None:
                self.default = behaviour
            else:
                self._queue.extend([behaviour] * times)

    def take(self) -> str:
        with self._lock:
            return self._queue.popleft() if self._queue else self.default

    def reset(self) -> None:
        with self._lock:
            self._queue.clear()
            self.default = "ok"
            self.latency_s = 0.0
            self.slow_s = 2.0
            self.error_status = 503


@dataclass
class Stats:
    requests: int = 0
    in_flight: int = 0
    peak_in_flight: int = 0
    ceiling_breaches: int = 0
    by_behaviour: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "requests": self.requests,
            "in_flight": self.in_flight,
            "peak_in_flight": self.peak_in_flight,
            "ceiling_breaches": self.ceiling_breaches,
            "by_behaviour": dict(self.by_behaviour),
        }


class _MarkerHeader:
    """Pure ASGI wrapper: adds the marker header to every HTTP answer."""

    def __init__(self, app: ASGIApp, kind: str) -> None:
        self.app = app
        self.header = (STUB_HEADER.encode(), kind.encode())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def marked(message: Message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), self.header]}
            await send(message)

        await self.app(scope, receive, marked)


class StubApp:
    """Base of the four stand-ins: behaviour plan, in-flight ceiling, control routes."""

    kind = "base"
    extra_behaviours: frozenset[str] = frozenset()

    def __init__(self, *, ceiling: int = DEFAULT_CEILING) -> None:
        if ceiling < 1:
            raise ValueError("ceiling must be at least 1")
        self.ceiling = ceiling
        self.faults = Faults(COMMON_BEHAVIOURS | self.extra_behaviours)
        self.stats = Stats()
        self._lock = threading.Lock()
        routes: list[BaseRoute] = [
            Route("/_stub", self._describe, methods=["GET"]),
            Route("/_stub/behaviour", self._set_behaviour, methods=["POST"]),
            Route("/_stub/reset", self._reset, methods=["POST"]),
            *self.routes(),
        ]
        self.asgi: ASGIApp = _MarkerHeader(Starlette(routes=routes), self.kind)

    # ── for subclasses ──────────────────────────────────────────────────────────────────────────────

    def routes(self) -> Sequence[BaseRoute]:
        return []

    def clear(self) -> None:
        """Forget what the stand-in recorded; subclasses extend."""

    def guarded(self, handler: Handler) -> Callable[[Request], Awaitable[Response]]:
        """Wrap a route: count it, apply latency and the common behaviours, then call ``handler``."""

        async def endpoint(request: Request) -> Response:
            behaviour = self.faults.take()
            with self._lock:
                self.stats.requests += 1
                self.stats.in_flight += 1
                self.stats.peak_in_flight = max(self.stats.peak_in_flight, self.stats.in_flight)
                self.stats.by_behaviour[behaviour] = self.stats.by_behaviour.get(behaviour, 0) + 1
                over = self.stats.in_flight > self.ceiling
                if over:
                    self.stats.ceiling_breaches += 1
            try:
                if self.faults.latency_s > 0:
                    await asyncio.sleep(self.faults.latency_s)
                if over or behaviour == "over_ceiling":
                    return JSONResponse(error_body("over_ceiling"), status_code=429)
                if behaviour == "slow":
                    await asyncio.sleep(self.faults.slow_s)
                    behaviour = "ok"
                if behaviour == "error":
                    return JSONResponse(error_body("injected_error"), status_code=self.faults.error_status)
                if behaviour == "malformed":
                    return Response(b'{"cut": "off', media_type="application/json")
                return await handler(request, behaviour)
            finally:
                with self._lock:
                    self.stats.in_flight -= 1

        return endpoint

    # ── for tests ───────────────────────────────────────────────────────────────────────────────────

    def reset(self) -> None:
        self.faults.reset()
        with self._lock:
            in_flight = self.stats.in_flight
            self.stats = Stats(in_flight=in_flight)
        self.clear()

    def assert_ceiling_respected(self) -> None:
        if self.stats.ceiling_breaches:
            raise AssertionError(
                f"{self.kind} stand-in: in-flight ceiling {self.ceiling} exceeded "
                f"{self.stats.ceiling_breaches} time(s), peak {self.stats.peak_in_flight}"
            )

    # ── control routes ──────────────────────────────────────────────────────────────────────────────

    async def _describe(self, request: Request) -> Response:
        return JSONResponse(
            {
                "stub": self.kind,
                "behaviours": sorted(self.faults.allowed),
                "ceiling": self.ceiling,
                "stats": self.stats.as_dict(),
            }
        )

    async def _set_behaviour(self, request: Request) -> Response:
        try:
            body = json.loads(await request.body() or b"{}")
            if "latency_ms" in body:
                self.faults.latency_s = float(body["latency_ms"]) / 1000
            if "slow_ms" in body:
                self.faults.slow_s = float(body["slow_ms"]) / 1000
            if "error_status" in body:
                self.faults.error_status = int(body["error_status"])
            if "behaviour" in body:
                self.faults.set(str(body["behaviour"]), times=body.get("times"))
        except (ValueError, TypeError, AttributeError):
            return JSONResponse(error_body("invalid_request"), status_code=400)
        return JSONResponse({"ok": True})

    async def _reset(self, request: Request) -> Response:
        self.reset()
        return JSONResponse({"ok": True})


async def read_json_object(request: Request) -> dict[str, Any] | None:
    """The request body as a JSON object, or ``None`` when it is anything else."""
    try:
        body = json.loads(await request.body())
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


class StubServer:
    """Runs a stand-in on a loopback port in a background thread. Use as a context manager."""

    def __init__(self, stub: StubApp, *, host: str = "127.0.0.1", port: int = 0) -> None:
        self.stub = stub
        self.host = require_loopback(host)
        self.port = port
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"

    def bind(self) -> socket.socket:
        family = socket.AF_INET6 if self.host == "::1" else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((self.host, self.port))
        sock.listen(1024)  # connections queue from now on, before the event loop is up
        self.port = sock.getsockname()[1]
        return sock

    def make_server(self) -> uvicorn.Server:
        config = uvicorn.Config(
            self.stub.asgi,
            log_config=None,
            log_level="critical",
            access_log=False,
            lifespan="off",
            timeout_graceful_shutdown=1,
        )
        return uvicorn.Server(config)

    def start(self) -> Self:
        if self._thread is not None:
            raise RuntimeError("already started")
        sock = self.bind()
        self._server = self.make_server()
        self._thread = threading.Thread(
            target=self._server.run, kwargs={"sockets": [sock]}, name=f"stub-{self.stub.kind}", daemon=True
        )
        self._thread.start()
        for _ in range(500):
            if self._server.started:
                return self
            if not self._thread.is_alive():
                break
            threading.Event().wait(0.01)
        raise RuntimeError(f"{self.stub.kind} stand-in did not start")

    def stop(self) -> None:
        if self._server is None or self._thread is None:
            return
        self._server.should_exit = True
        self._thread.join(timeout=10)
        self._server = None
        self._thread = None

    def __enter__(self) -> Self:
        return self.start()

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self.stop()
