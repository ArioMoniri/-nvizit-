"""Where a booth request spent its time, by cause, in a ``Server-Timing`` response header.

The booth's latency is measured per step ("answer submitted → next question ready") by
``onvizitctl latency-sim``; to split each step by cause it reads this header from every booth answer:

    Server-Timing: total;dur=6213.4, db;dur=41.2;desc="n=63", lane-extraction;dur=6012.0, prefetch;dur=0.0

* ``lane-<lane>``: time waited for an inference lane (``extraction``, ``planner``, ``note``, ``story``,
  ``followup``, ...), as :meth:`InferenceClient.call` waited for it;
* ``prefetch``: time waited for a lane call made ahead of the answer (``prefetch.py``), the part still
  running when the answer came;
* ``tts``: time waited for live speech; ``db``: time in database statements (``n`` statements);
* ``total``: the whole request. What the others leave is the booth's own work (rules, engine, rendering).

Durations and closed names only: never a value, a text, an id or a statement (W3C Server Timing,
https://www.w3.org/TR/server-timing/). A lane call the request did not wait for (a background reading, a
prefetch) is made in a context of its own and is not counted here.
"""

from __future__ import annotations

import contextvars
import re
import time
from collections.abc import Awaitable, Callable, MutableMapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

#: The routes a kiosk calls: ``/api/v1/booth/...`` and ``/api/v1/sessions/...``.
BOOTH_PATHS = ("/api/v1/booth", "/api/v1/sessions")
_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")


@dataclass
class Timing:
    """The time one request spent per cause, in seconds."""

    started: float = field(default_factory=time.perf_counter)
    spent: dict[str, float] = field(default_factory=dict)
    statements: int = 0

    def add(self, name: str, seconds: float) -> None:
        if _NAME.match(name):
            self.spent[name] = self.spent.get(name, 0.0) + max(0.0, seconds)

    def header(self) -> str:
        total = (time.perf_counter() - self.started) * 1000
        parts = [f"total;dur={total:.1f}"]
        for name, seconds in sorted(self.spent.items()):
            desc = f';desc="n={self.statements}"' if name == "db" else ""
            parts.append(f"{name};dur={seconds * 1000:.1f}{desc}")
        return ", ".join(parts)


_CURRENT: contextvars.ContextVar[Timing | None] = contextvars.ContextVar("onvizit_step_timing", default=None)


def add(name: str, seconds: float) -> None:
    """Count ``seconds`` against ``name`` in the request being served (nothing outside one)."""
    timing = _CURRENT.get()
    if timing is not None:
        timing.add(name, seconds)


def detached() -> contextvars.Context:
    """A context for work the request does not wait for (a prefetch, a background reading): its time is
    never counted against the request that started it."""
    context = contextvars.copy_context()
    context.run(_CURRENT.set, None)
    return context


def watch_database(engine: AsyncEngine) -> None:
    """Count every statement's time against the request it ran in."""
    sync = engine.sync_engine

    @event.listens_for(sync, "before_cursor_execute")
    def _start(conn: Any, _cursor: Any, _statement: str, _params: Any, _context: Any, _many: bool) -> None:
        conn.info.setdefault("onvizit_step_t0", []).append(time.perf_counter())

    @event.listens_for(sync, "after_cursor_execute")
    def _end(conn: Any, _cursor: Any, _statement: str, _params: Any, _context: Any, _many: bool) -> None:
        started = conn.info.get("onvizit_step_t0") or [time.perf_counter()]
        timing = _CURRENT.get()
        if timing is not None:
            timing.add("db", time.perf_counter() - started.pop())
            timing.statements += 1
        else:
            started.pop()

    @event.listens_for(sync, "handle_error")
    def _error(context: Any) -> None:
        conn = context.connection
        stack = conn.info.get("onvizit_step_t0") if conn is not None else None
        if stack:
            stack.pop()


Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]


class ServerTimingMiddleware:
    """Adds the ``Server-Timing`` header to the booth's own routes (plain ASGI: no body buffering)."""

    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or not str(scope.get("path", "")).startswith(BOOTH_PATHS):
            await self.app(scope, receive, send)
            return
        timing = Timing()
        token = _CURRENT.set(timing)

        async def timed_send(message: MutableMapping[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                headers = list(message.get("headers") or [])
                headers.append((b"server-timing", timing.header().encode("ascii")))
                message["headers"] = headers
            await send(message)

        try:
            await self.app(scope, receive, timed_send)
        finally:
            _CURRENT.reset(token)
