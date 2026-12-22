"""Lane calls the api makes ahead of the patient's answer (booth latency, the api's ``prefetch.py``).

Such a request carries ``X-Onvizit-Priority: background``. Its model calls then take the pool's background
class (``model.pool.REQUESTED``): a patient's own call never waits behind one, because background work never
holds the slots kept for interactive calls. When the api cancels it (the patient gave another answer), the
connection closes; the lane's work for it is cancelled here too, which closes the model server's request in
turn (an OpenAI-compatible server such as vLLM aborts a request whose client went away), so the slot is
free again at once. A request without the header is served exactly as before.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from onvizit_inference.model.pool import REQUESTED

HEADER = b"x-onvizit-priority"

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]


class AheadMiddleware:
    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or (dict(scope.get("headers") or []).get(HEADER) != b"background"):
            await self.app(scope, receive, send)
            return
        token = REQUESTED.set("background")
        try:
            await self._cancellable(scope, receive, send)
        finally:
            REQUESTED.reset(token)

    async def _cancellable(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve the request; cancel its work when the client goes away before the answer is sent."""
        body: list[Message] = []
        while True:  # the whole (small, JSON) request body first, so a later receive() means disconnect
            message = await receive()
            body.append(message)
            if message.get("type") != "http.request" or not message.get("more_body"):
                break
        replay = list(body)

        async def again() -> Message:
            if replay:
                return replay.pop(0)
            return await receive()

        work = asyncio.ensure_future(self.app(scope, again, send))
        gone = asyncio.ensure_future(_disconnected(receive))
        try:
            await asyncio.wait({work, gone}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            if not work.done():
                work.cancel()
            gone.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await gone
        with contextlib.suppress(asyncio.CancelledError):
            await work


async def _disconnected(receive: Receive) -> None:
    message = await receive()
    while message.get("type") != "http.disconnect":
        message = await receive()
