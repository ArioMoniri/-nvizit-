"""Text-to-speech over plain HTTP: one POST per line, audio bytes back.

Wire shapes (``tts.wire``; the endpoint address is ``tts.url``, used exactly as configured):

- ``contract`` (default, docs/contracts/onprem-v1.md section 7.1):
  ``{"text", "language", "voice", "format"}``.
- ``audio_speech``: ``{"input", "language", "voice", "response_format"}``, the shape of the loopback
  stand-in (``onvizit_devtools.tts``) and of the common ``/v1/audio/speech`` services.

Both answer ``200`` with the audio and an ``audio/*`` content type. A real endpoint with another shape
needs one more entry in :data:`WIRES`, or its own adapter file, and must pass the conformance suite.
No speaking rate is ever sent. The text is never logged and never part of an error.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import httpx

from onvizit_inference.hashing import sha256_json
from onvizit_inference.provider_keys import KeyRef, key_value
from onvizit_inference.voice.adapters.base import (
    AdapterError,
    AdapterHealth,
    TtsAudio,
    auth_headers,
    status_error,
    transport_code,
)

# Fixed probe line: no patient-like text (contract section 6.3).
PROBE_TEXT = "merhaba"


@dataclass(frozen=True)
class TtsWire:
    text_field: str
    format_field: str


WIRES = {
    "contract": TtsWire(text_field="text", format_field="format"),
    "audio_speech": TtsWire(text_field="input", format_field="response_format"),
}


class HttpTts:
    name = "http"

    def __init__(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        timeout_s: float = 4.0,
        api_key: KeyRef = "",
        wire: str = "contract",
        language: str = "tr",
        voice: str = "default",
        fmt: str = "mp3",
    ) -> None:
        self._client = client
        self._url = url
        self._timeout_s = timeout_s
        self._key = api_key
        self.wire_name = wire
        self._wire = WIRES[wire]
        self._probe = (language, voice, fmt)

    @property
    def timeout_s(self) -> float:
        return self._timeout_s

    def set_timeout(self, timeout_s: float) -> None:
        """Changed from the admin panel (``runtime_settings``); applies to the next request."""
        self._timeout_s = float(timeout_s)

    def set_url(self, url: str) -> None:
        """Changed from the admin panel (``runtime_settings``); applies to the next request."""
        self._url = url

    @property
    def configured(self) -> bool:
        return bool(self._url)

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        if not self._url:
            raise AdapterError("unreachable")
        body = {
            self._wire.text_field: text,
            "language": language,
            "voice": voice,
            self._wire.format_field: fmt,
        }
        try:
            resp = await self._client.post(
                self._url, json=body, headers=auth_headers(key_value(self._key)), timeout=self._timeout_s
            )
        except httpx.HTTPError as exc:
            raise AdapterError(transport_code(exc)) from None
        if (error := status_error(resp)) is not None:
            raise error
        mime = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        if not mime.startswith("audio/") or not resp.content:
            raise AdapterError("not_audio")
        fingerprint = sha256_json({"adapter": self.name, "wire": self.wire_name, "voice": voice, "fmt": fmt})
        return TtsAudio(data=resp.content, mime=mime, fingerprint=fingerprint[:16])

    async def health(self) -> AdapterHealth:
        language, voice, fmt = self._probe
        started = time.perf_counter()
        code = None
        try:
            await self.synthesize(PROBE_TEXT, language=language, voice=voice, fmt=fmt)
        except AdapterError as exc:
            code = exc.code
        return AdapterHealth(
            ok=code is None, latency_ms=int((time.perf_counter() - started) * 1000), code=code
        )
