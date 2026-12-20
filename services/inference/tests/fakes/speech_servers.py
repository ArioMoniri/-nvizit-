"""A loopback speech service of any shape, for the generic HTTP adapters' tests.

``SpeechServer`` runs a Starlette app on a free loopback port in a thread; each route is a plain function of
the parsed request (``Seen``) that returns a Starlette response, so a test writes the service's exact shape
in a few lines. Every request is recorded (method, path, headers, query, form fields, file names, body).
"""

from __future__ import annotations

import io
import json
import wave
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from onvizit_devtools.server import StubApp, StubServer
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route


@dataclass
class Seen:
    method: str
    path: str
    headers: dict[str, str]
    query: dict[str, str]
    form: dict[str, str] = field(default_factory=dict)
    #: field name -> (file name, content type, bytes)
    files: dict[str, tuple[str, str, bytes]] = field(default_factory=dict)
    body: bytes = b""
    json: Any = None


Handler = Callable[[Seen], Response]


class _App(StubApp):
    kind = "speech"

    def __init__(self, handlers: dict[str, Handler]) -> None:
        self.handlers = handlers
        self.seen: list[Seen] = []
        super().__init__()

    def routes(self) -> list[Route]:
        return [Route(path, self._endpoint(path), methods=["GET", "POST"]) for path in self.handlers]

    def _endpoint(self, path: str) -> Callable[[Request], Any]:
        async def endpoint(request: Request) -> Response:
            seen = Seen(request.method, request.url.path, dict(request.headers), dict(request.query_params))
            ctype = request.headers.get("content-type", "")
            if ctype.startswith("multipart/form-data"):
                form = await request.form()
                for key, value in form.multi_items():
                    if isinstance(value, str):
                        seen.form[key] = value
                    else:
                        seen.files[key] = (value.filename or "", value.content_type or "", await value.read())
            else:
                seen.body = await request.body()
                if ctype.startswith("application/json"):
                    seen.json = json.loads(seen.body or b"null")
            self.seen.append(seen)
            return self.handlers[path](seen)

        return endpoint


class SpeechServer:
    def __init__(self, handlers: dict[str, Handler]) -> None:
        self.app = _App(handlers)
        self._server = StubServer(self.app)

    def __enter__(self) -> SpeechServer:
        self._server.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.stop()

    def url(self, path: str) -> str:
        return self._server.base_url + path

    @property
    def seen(self) -> list[Seen]:
        return self.app.seen


def wav_bytes(seconds: float = 0.5, rate: int = 16000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(rate * seconds))
    return out.getvalue()
