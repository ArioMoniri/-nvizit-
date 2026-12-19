"""Stand-ins that speak the default wire shapes of docs/contracts/onprem-v1.md section 7.1.

The devtools stand-ins use another shape (``input`` / ``response_format``, multipart upload); these two
keep their behaviour plan and counters and change only the wire, so the same contract kits run against
both shapes.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from onvizit_devtools.audio import tone_wav
from onvizit_devtools.server import error_body, read_json_object
from onvizit_devtools.stt import DEFAULT_TRANSCRIPT, SttStub
from onvizit_devtools.tts import RATE_FIELDS, TtsStub, speech_seconds
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route

CONTRACT_TTS_PATH = "/speech"
CONTRACT_STT_PATH = "/transcribe"
MIME = {"mp3": "audio/mpeg", "wav": "audio/wav"}


class ContractTtsStub(TtsStub):
    """``POST {tts.url}`` with ``{"text", "language", "voice", "format"}``; audio bytes back."""

    def routes(self) -> Sequence[BaseRoute]:
        return [Route(CONTRACT_TTS_PATH, self.guarded(self._contract_speak), methods=["POST"])]

    async def _contract_speak(self, request: Request, behaviour: str) -> Response:
        body = await read_json_object(request)
        text = body.get("text") if body else None
        if body is None or not isinstance(text, str) or not text.strip():
            return JSONResponse(error_body("invalid_request"), status_code=400)
        fmt = body.get("format", "mp3")
        self.received.append(
            {"keys": sorted(body), "chars": len(text), "voice": body.get("voice"), "format": fmt}
        )
        if any(name in body for name in RATE_FIELDS):
            return JSONResponse(error_body("rate_not_supported"), status_code=400)
        if fmt not in MIME:
            return JSONResponse(error_body("unsupported_format"), status_code=400)
        if body.get("language") != "tr":
            return JSONResponse(error_body("language_unavailable"), status_code=422)
        if any(ch.isdigit() for ch in text):
            return JSONResponse(error_body("numeral_in_text"), status_code=422)
        if behaviour == "not_audio":
            return JSONResponse({"status": "queued"})
        self.served += 1
        # The bytes are a tone in a WAV container whatever the format: only length and type matter here.
        return Response(tone_wav(speech_seconds(text)), media_type=MIME[fmt])


class ContractSttStub(SttStub):
    """``POST {stt.url}?language=tr`` with an ``audio/wav`` body; ``{"text", "words"}`` back."""

    def routes(self) -> Sequence[BaseRoute]:
        return [Route(CONTRACT_STT_PATH, self.guarded(self._contract_transcribe), methods=["POST"])]

    async def _contract_transcribe(self, request: Request, behaviour: str) -> Response:
        audio = await request.body()
        wav = audio[:4] == b"RIFF" and audio[8:12] == b"WAVE"
        if request.headers.get("content-type") != "audio/wav" or not wav:
            return JSONResponse(error_body("not_audio"), status_code=415)
        language = request.query_params.get("language", "")
        self.received.append({"bytes": len(audio), "language": language, "model": None, "stream": False})
        if behaviour == "silence":
            return JSONResponse({"text": "", "words": []})
        text = self._registered.get(hashlib.sha256(audio).hexdigest(), DEFAULT_TRANSCRIPT)
        words = [
            {"w": w, "start_ms": 100 * i, "end_ms": 100 * i + 90, "p": 0.9}
            for i, w in enumerate(text.split())
        ]
        return JSONResponse({"text": text, "words": words})
