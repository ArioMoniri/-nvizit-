"""Booth latency: a lane call the api makes ahead of the patient's answer (``X-Onvizit-Priority: background``)
takes the pool's background class and is cancelled when the api goes away."""

from __future__ import annotations

import asyncio
from typing import Any

from onvizit_inference.ahead import AheadMiddleware
from onvizit_inference.model.pool import REQUESTED, priority_of


def _scope(background: bool) -> dict[str, Any]:
    headers = [(b"content-type", b"application/json")]
    if background:
        headers.append((b"x-onvizit-priority", b"background"))
    return {"type": "http", "method": "POST", "path": "/internal/plan", "headers": headers}


async def _serve(app: Any, scope: dict[str, Any], disconnect_after_s: float | None) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []
    first = True

    async def receive() -> dict[str, Any]:
        nonlocal first
        if first:
            first = False
            return {"type": "http.request", "body": b"{}", "more_body": False}
        if disconnect_after_s is None:
            await asyncio.Event().wait()
        await asyncio.sleep(disconnect_after_s or 0)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await AheadMiddleware(app)(scope, receive, send)
    return sent


async def test_a_call_made_ahead_is_background_work_and_others_are_as_before() -> None:
    seen: list[Any] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        seen.append((REQUESTED.get(), priority_of("planner"), priority_of("extraction")))
        await receive()
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    await _serve(app, _scope(background=True), disconnect_after_s=None)
    await _serve(app, _scope(background=False), disconnect_after_s=None)
    assert seen[0] == ("background", "background", "background")
    assert seen[1] == (None, "interactive", "interactive")
    assert REQUESTED.get() is None


async def test_a_call_made_ahead_is_cancelled_when_the_api_goes_away() -> None:
    cancelled = asyncio.Event()

    async def app(scope: Any, receive: Any, send: Any) -> None:
        await receive()
        try:
            await asyncio.sleep(30)  # the model's answer
        except asyncio.CancelledError:
            cancelled.set()
            raise

    sent = await asyncio.wait_for(_serve(app, _scope(background=True), disconnect_after_s=0.05), 5)
    assert cancelled.is_set() and sent == []
