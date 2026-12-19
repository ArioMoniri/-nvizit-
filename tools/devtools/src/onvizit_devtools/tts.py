"""Stand-in for a text-to-speech endpoint (``POST /v1/audio/speech``, JSON).

Body: ``{"input", "voice"?, "response_format"?: "wav"|"pcm", "language"?, "model"?}``. Answer: audio
bytes, a tone whose length follows the text. Text with a digit is refused (numbers are written out
before synthesis), and so is a speaking-rate field: rate is a playback property, never a synthesis one.
The text itself is not kept.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route

from onvizit_devtools.audio import tone_pcm, tone_wav
from onvizit_devtools.server import DEFAULT_CEILING, StubApp, error_body, read_json_object

SPEECH_PATH = "/v1/audio/speech"
FORMATS = {"wav": "audio/wav", "pcm": "audio/pcm"}
RATE_FIELDS = ("speed", "rate", "speaking_rate")
SECONDS_PER_CHAR = 0.05


def speech_seconds(text: str) -> float:
    return min(20.0, max(0.2, SECONDS_PER_CHAR * len(text)))


class TtsStub(StubApp):
    kind = "tts"
    extra_behaviours = frozenset({"not_audio"})

    def __init__(self, *, ceiling: int = DEFAULT_CEILING) -> None:
        self.received: list[dict[str, Any]] = []
        self.served = 0
        super().__init__(ceiling=ceiling)

    def routes(self) -> Sequence[BaseRoute]:
        return [Route(SPEECH_PATH, self.guarded(self._speak), methods=["POST"])]

    def clear(self) -> None:
        self.received.clear()
        self.served = 0

    async def _speak(self, request: Request, behaviour: str) -> Response:
        body = await read_json_object(request)
        text = body.get("input") if body else None
        if body is None or not isinstance(text, str) or not text.strip():
            return JSONResponse(error_body("invalid_request"), status_code=400)
        fmt = body.get("response_format", "wav")
        self.received.append(
            {"keys": sorted(body), "chars": len(text), "voice": body.get("voice"), "format": fmt}
        )
        if any(name in body for name in RATE_FIELDS):
            return JSONResponse(error_body("rate_not_supported"), status_code=400)
        if fmt not in FORMATS:
            return JSONResponse(error_body("unsupported_format"), status_code=400)
        if any(ch.isdigit() for ch in text):
            return JSONResponse(error_body("numeral_in_text"), status_code=422)
        if behaviour == "not_audio":
            return JSONResponse({"status": "queued"})
        seconds = speech_seconds(text)
        data = tone_wav(seconds) if fmt == "wav" else tone_pcm(seconds)
        self.served += 1
        return Response(data, media_type=FORMATS[fmt])
