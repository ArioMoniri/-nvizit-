"""``WS /api/v1/sessions/{id}/stt``: booth-cookie authenticated relay to the inference STT lane.

The browser streams 16 kHz PCM16 frames; ``services/inference`` relays them to the STT provider,
returns partial/final transcripts and writes the STT MEDLOG record itself. This endpoint only
authenticates, enforces consent (voice recording, and in the cloud cross-border AI processing) and relays
frames.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import WebSocketException

from onvizit_api import consent
from onvizit_api.deps import booth_token, check_booth_cookie, services
from onvizit_api.metrics import CONSENT_DENIED, INFERENCE_CALLS
from onvizit_api.projections import session_language

router = APIRouter(prefix="/api/v1", tags=["voice"])
logger = logging.getLogger("onvizit.stt")
CLOSE_UNAUTHORIZED = 4401
CLOSE_CONSENT = 4403
CLOSE_UPSTREAM = 4502


def connect_upstream(url: str, headers: dict[str, str]) -> Any:
    return ws_connect(url, additional_headers=headers, max_size=2**20, open_timeout=5)


def upstream_url(base: str, session_id: uuid.UUID, language: str = "tr") -> str:
    scheme, rest = base.split("://", 1)
    host = f"{'wss' if scheme == 'https' else 'ws'}://{rest.rstrip('/')}"
    # The relay transcribes in the session language (the browser does not send one).
    return f"{host}/internal/stt/{session_id}?language={language}"


async def _client_to_upstream(ws: WebSocket, upstream: Any) -> None:
    while True:
        message = await ws.receive()
        if message["type"] == "websocket.disconnect":
            return
        if message.get("bytes") is not None:
            await upstream.send(message["bytes"])
        elif message.get("text") is not None:
            await upstream.send(message["text"])


async def _upstream_to_client(ws: WebSocket, upstream: Any) -> None:
    async for message in upstream:
        if isinstance(message, bytes):
            await ws.send_bytes(message)
        else:
            await ws.send_text(message)


@router.websocket("/sessions/{session_id}/stt")
async def stt(websocket: WebSocket, session_id: uuid.UUID) -> None:
    svc = services(websocket)
    error = await check_booth_cookie(
        svc, session_id, booth_token(websocket.cookies, svc.settings.cookie_secure)
    )
    if error is not None:
        INFERENCE_CALLS.labels(lane="stt", outcome="unauthorized").inc()
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return
    async with svc.sessionmaker() as db:
        scopes = await consent.current_scopes(db, session_id)
        language = await session_language(db, session_id)
    # The AI consent only where speech goes abroad (the cloud); on the pod speech to text is the hospital's.
    needed = (consent.HEALTH_DATA, consent.VOICE) + (
        (consent.AI_CROSS_BORDER,) if consent.speech_needs_ai(svc.settings) else ()
    )
    for scope in needed:
        if scope not in scopes:
            CONSENT_DENIED.labels(scope=scope).inc()
            INFERENCE_CALLS.labels(lane="stt", outcome="consent").inc()
            await websocket.close(code=CLOSE_CONSENT)
            return
    await websocket.accept()
    url = upstream_url(svc.settings.inference_url, session_id, language)
    headers = {"Authorization": f"Bearer {svc.settings.inference_token}"}
    outcome = "ok"
    try:
        async with svc.stt_connect(url, headers) as upstream:
            up = asyncio.create_task(_client_to_upstream(websocket, upstream))
            down = asyncio.create_task(_upstream_to_client(websocket, upstream))
            done, pending = await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, WebSocketException):
                    await task
            for task in done:
                task.result()
    except (OSError, WebSocketException, TimeoutError):
        outcome = "upstream_error"
        logger.warning("stt_upstream_failed session_id=%s", session_id)
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await websocket.send_json({"type": "error", "code": "stt_unavailable", "stt_run_id": None})
    except WebSocketDisconnect:
        outcome = "client_closed"
    INFERENCE_CALLS.labels(lane="stt", outcome=outcome).inc()
    with contextlib.suppress(RuntimeError, WebSocketDisconnect):
        await websocket.close(code=1000 if outcome in ("ok", "client_closed") else CLOSE_UPSTREAM)
