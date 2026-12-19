"""Relays a WebSocket (the booth's live speech-to-text) to the API on loopback.

Frames go both ways untouched, text and binary; the close code and reason of either side reach the
other. The API authenticates the socket by its cookie, exactly as it does behind the edge proxy today.
The handshake is refused when the page that opened it is not served by this gateway, so another site
open in the same browser cannot ride on the booth's cookie.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from urllib.parse import urlsplit

from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from .proxy import caller_headers

logger = logging.getLogger("onvizit_gateway")

# Handshake headers the API may need; the rest (extensions, keys, versions) belong to each hop.
_PASSED = ("cookie", "authorization", "origin", "accept-language", "user-agent")
MAX_MESSAGE_BYTES = 1 << 20
OPEN_TIMEOUT_S = 10.0
REFUSED = 1008


def same_origin(websocket: WebSocket) -> bool:
    """True when the handshake has no Origin (not a browser) or its Origin is this gateway's own address."""
    origin = websocket.headers.get("origin")
    if origin is None:
        return True
    return urlsplit(origin).netloc.lower() == websocket.headers.get("host", "").lower() != ""


def close_code(code: int | None) -> int:
    """A code that may be sent in a close frame; the reserved ones (no code, lost connection) are mapped."""
    if code is None or code == 1005:
        return 1000
    if code in (1000, 1001, 1003, 1007, 1008, 1009, 1010, 1011, 1012, 1013, 1014) or 3000 <= code <= 4999:
        return code
    return 1011


def upstream_url(api_url: str, websocket: WebSocket) -> str:
    scope = websocket.scope
    raw_path = scope.get("raw_path") or scope["path"].encode("utf-8")
    query = scope.get("query_string", b"").decode("latin-1")
    base = "ws" + api_url.removeprefix("http")
    return base + raw_path.split(b"?", 1)[0].decode("latin-1") + (f"?{query}" if query else "")


async def _browser_to_api(websocket: WebSocket, upstream: ClientConnection) -> None:
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            await upstream.close(code=close_code(message.get("code")), reason=message.get("reason") or "")
            return
        data = message.get("bytes")
        await upstream.send(data if data is not None else message.get("text") or "")


async def _api_to_browser(websocket: WebSocket, upstream: ClientConnection) -> None:
    with contextlib.suppress(ConnectionClosed):
        async for message in upstream:
            if isinstance(message, bytes):
                await websocket.send_bytes(message)
            else:
                await websocket.send_text(message)
    await websocket.close(code=close_code(upstream.close_code), reason=upstream.close_reason or "")


async def relay(websocket: WebSocket, api_url: str, scheme: str) -> None:
    if not same_origin(websocket):
        await websocket.close(code=REFUSED)
        return
    headers = {name: websocket.headers[name] for name in _PASSED if name in websocket.headers}
    headers.update(caller_headers(websocket.scope, scheme))
    try:
        upstream = await connect(
            upstream_url(api_url, websocket),
            additional_headers=headers,
            subprotocols=websocket.scope.get("subprotocols") or None,
            user_agent_header=None,
            compression=None,
            proxy=None,
            open_timeout=OPEN_TIMEOUT_S,
            max_size=MAX_MESSAGE_BYTES,
        )
    except (OSError, TimeoutError, WebSocketException) as exc:
        # Refused by the API (no valid cookie, no consent) or the API is down: the browser sees a refusal.
        logger.info("ws_refused kind=%s", type(exc).__name__)
        await websocket.close(code=REFUSED)
        return
    try:
        await websocket.accept(subprotocol=upstream.subprotocol)
        tasks = {
            asyncio.create_task(_browser_to_api(websocket, upstream)),
            asyncio.create_task(_api_to_browser(websocket, upstream)),
        }
        _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(
                asyncio.CancelledError, WebSocketDisconnect, WebSocketException, RuntimeError, OSError
            ):
                await task
    finally:
        await upstream.close()
        with contextlib.suppress(RuntimeError, WebSocketDisconnect, OSError):
            await websocket.close(code=close_code(upstream.close_code), reason=upstream.close_reason or "")
