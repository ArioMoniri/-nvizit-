"""A stand-in for services/api: answers every path, records what it was sent, echoes the speech socket."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect

CLIP = b"ID3" + bytes(range(256)) * 4
CLIP_ETAG = '"clip-1"'


@dataclass
class Seen:
    method: str
    path: str
    query: str
    headers: dict[str, str]
    body: bytes


@dataclass
class StubApi:
    seen: list[Seen] = field(default_factory=list)
    app: Starlette = field(init=False)

    def __post_init__(self) -> None:
        methods = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]
        self.app = Starlette(
            routes=[
                WebSocketRoute("/api/v1/sessions/{sid}/stt", self.stt),
                Route("/{path:path}", self.http, methods=methods),
            ]
        )

    async def http(self, request: Request) -> Response:
        body = await request.body()
        path = request.url.path
        self.seen.append(
            Seen(
                request.method,
                path,
                request.url.query,
                {k.lower(): v for k, v in request.headers.items()},
                body,
            )
        )
        if path == "/api/v1/booth/sessions" and request.method == "POST":
            res = JSONResponse(
                {"session_id": "s1", "resume_until": "2026-12-19T10:00:00+03:00"}, status_code=201
            )
            res.set_cookie(
                "__Host-onvizit_booth", "tok-1", secure=True, httponly=True, samesite="strict", path="/"
            )
            res.set_cookie("second", "two", path="/")
            return res
        if path.startswith("/api/v1/sessions/gone/"):
            body_401 = {
                "error": {"code": "session_expired", "message_tr": "Oturum sona erdi.", "retryable": False}
            }
            return JSONResponse(body_401, status_code=401)
        if path.endswith("/done"):
            return Response(status_code=204)
        if path == "/api/v1/tts" and not body:
            body_422 = {"error": {"code": "validation_error", "message_tr": "Geçersiz.", "retryable": False}}
            return JSONResponse(body_422, status_code=422)
        if path.startswith("/api/v1/clips/"):
            if request.headers.get("if-none-match") == CLIP_ETAG:
                return Response(status_code=304, headers={"ETag": CLIP_ETAG})
            headers = {"ETag": CLIP_ETAG, "Cache-Control": "private, max-age=3600"}
            return Response(CLIP, media_type="audio/mpeg", headers=headers)
        if path == "/readyz":
            return JSONResponse({"status": "ok"})
        echo = {
            "method": request.method,
            "path": path,
            "query": request.url.query,
            "body_sha256": hashlib.sha256(body).hexdigest(),
        }
        return JSONResponse({"echo": echo}, headers={"Server": "stub", "X-Powered-By": "stub"})

    async def stt(self, ws: WebSocket) -> None:
        if ws.query_params.get("deny") == "1":
            await ws.close(code=4401)
            return
        offered = ws.scope.get("subprotocols") or []
        await ws.accept(subprotocol=offered[0] if offered else None)
        hello = {
            "path": ws.url.path,
            "query": ws.url.query,
            "cookie": ws.headers.get("cookie"),
            "forwarded_proto": ws.headers.get("x-forwarded-proto"),
            "listener": ws.headers.get("x-onvizit-listener"),
        }
        await ws.send_text(json.dumps(hello))
        try:
            while True:
                message = await ws.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if message.get("bytes") is not None:
                    await ws.send_bytes(message["bytes"])
                elif message["text"] == "bye":
                    await ws.close(code=4000, reason="done")
                    return
                else:
                    await ws.send_text(message["text"])
        except WebSocketDisconnect:
            return
