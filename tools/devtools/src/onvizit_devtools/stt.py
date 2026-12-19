"""Stand-in for a speech-to-text endpoint (``POST /v1/audio/transcriptions``, multipart).

Form: ``file`` (audio), optional ``language``, ``model`` and ``stream``. Answer: ``{"text", "language"}``,
or with ``stream=true`` newline-delimited JSON events ``partial`` … ``final``.

The transcript is, in this order: the text registered for the audio's SHA-256, the text carried in the
file name (see :func:`filename_for`), or :data:`DEFAULT_TRANSCRIPT`. The audio itself is not kept.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any
from urllib.parse import quote, unquote

from starlette.datastructures import UploadFile
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route

from onvizit_devtools.server import DEFAULT_CEILING, StubApp, error_body

TRANSCRIPTIONS_PATH = "/v1/audio/transcriptions"
DEFAULT_TRANSCRIPT = "evet"
RAW_AUDIO_TYPES = frozenset({"audio/pcm", "audio/l16"})
_NAME_PREFIX = "say--"


def filename_for(text: str, *, extension: str = "wav") -> str:
    """A file name that makes the stand-in answer with ``text``."""
    return f"{_NAME_PREFIX}{quote(text, safe='')}.{extension}"


def _text_from_filename(name: str) -> str | None:
    if not name.startswith(_NAME_PREFIX):
        return None
    return unquote(name[len(_NAME_PREFIX) :].rsplit(".", 1)[0])


def _looks_like_audio(data: bytes, content_type: str) -> bool:
    """A WAV file, or raw 16-bit samples sent under a raw-audio content type."""
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return True
    return content_type in RAW_AUDIO_TYPES and len(data) >= 2 and len(data) % 2 == 0


class SttStub(StubApp):
    kind = "stt"
    extra_behaviours = frozenset({"silence"})

    def __init__(self, *, ceiling: int = DEFAULT_CEILING) -> None:
        self._registered: dict[str, str] = {}
        self.received: list[dict[str, Any]] = []
        super().__init__(ceiling=ceiling)

    def register(self, audio: bytes, transcript: str) -> None:
        self._registered[hashlib.sha256(audio).hexdigest()] = transcript

    def routes(self) -> Sequence[BaseRoute]:
        return [Route(TRANSCRIPTIONS_PATH, self.guarded(self._transcribe), methods=["POST"])]

    def clear(self) -> None:
        self.received.clear()

    async def _transcribe(self, request: Request, behaviour: str) -> Response:
        try:
            form = await request.form()
        except Exception:  # any unreadable form is the caller's bad request
            return JSONResponse(error_body("invalid_request"), status_code=400)
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            return JSONResponse(error_body("invalid_request"), status_code=400)
        audio = await upload.read()
        if not _looks_like_audio(audio, upload.content_type or ""):
            return JSONResponse(error_body("not_audio"), status_code=415)

        language = str(form.get("language") or "tr")
        stream = str(form.get("stream") or "").lower() == "true"
        self.received.append(
            {"bytes": len(audio), "language": language, "model": form.get("model"), "stream": stream}
        )
        if behaviour == "silence":
            text = ""
        else:
            text = self._registered.get(hashlib.sha256(audio).hexdigest())
            if text is None:
                text = _text_from_filename(upload.filename or "")
            if text is None:
                text = DEFAULT_TRANSCRIPT

        if not stream:
            return JSONResponse({"text": text, "language": language})
        words = text.split()
        events = [{"type": "partial", "text": " ".join(words[:n])} for n in range(1, len(words))]
        events.append({"type": "final", "text": text})
        lines = "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events)
        return Response(lines, media_type="application/x-ndjson")
