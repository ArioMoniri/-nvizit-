"""Speech adapter contracts (docs/contracts/onprem-v1.md section 7.1).

A text-to-speech adapter turns one already-normalised line into audio at natural speed. Speaking rate is
a playback property of the booth and is never a synthesis parameter: no adapter takes or sends one.

A speech-to-text adapter opens one session per booth connection. The relay (``voice/stt.py``) drives it:

- ``send(pcm16)``: 16-bit mono samples of the utterance in progress.
- ``commit()``: the utterance is over. An adapter for a request/response endpoint posts the buffered audio
  here and returns once its events are queued; a failure of that one utterance is raised from
  ``commit()`` and the session stays usable. An adapter for a realtime endpoint only tells the endpoint.
- ``close()``: finals of commits already made are delivered first (bounded by the adapter), then
  ``events()`` ends. Cancelling a task that awaits ``commit()`` drops that utterance.
- ``events()``: ``partial`` and ``final`` events in order. An error raised here ends the session.

Errors are :class:`AdapterError` with one code of a closed set. An error never carries text, audio, a
transcript, a URL or a key: the code is all a caller, a log line or a metric label may see.

Required of any endpoint behind an adapter: no retention and no request-body logging.
"""

from __future__ import annotations

import io
import wave
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

ADAPTER_ERROR_CODES = frozenset(
    {
        "unreachable",
        "timeout",
        "http_4xx",
        "http_5xx",
        "not_audio",
        "bad_response",
        "language_unavailable",
        "quota",
    }
)
# Codes an endpoint may name in an error body ({"error": {"code": …}} or {"code": …}) that we keep.
_NAMED_CODES = frozenset({"not_audio", "language_unavailable", "quota"})
SAMPLE_RATE = 16000


class AdapterError(Exception):
    """``code`` is one of :data:`ADAPTER_ERROR_CODES`. ``detail`` is an optional provider code (never
    free text) kept for callers that reported it before the adapters existed."""

    def __init__(self, code: str, *, detail: str | None = None) -> None:
        if code not in ADAPTER_ERROR_CODES:
            raise ValueError("adapter error code outside the closed set")
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class TtsAudio:
    data: bytes
    mime: str
    # Short hash of what shaped the audio besides the text (adapter, voice, format).
    fingerprint: str


@dataclass(frozen=True)
class AdapterHealth:
    ok: bool
    latency_ms: int
    code: str | None = None


@dataclass(frozen=True)
class SttEvent:
    type: Literal["partial", "final"]
    text: str
    # {"w", "start_ms", "end_ms", "p"?}: the booth's wire form of a word.
    words: tuple[dict[str, Any], ...] = ()
    #: The endpoint's own confidence in the whole transcript (0..1), when it gives one (voice/hearing.py).
    confidence: float | None = None


class TtsAdapter(Protocol):
    name: str

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio: ...

    async def health(self) -> AdapterHealth: ...


class SttSession(Protocol):
    async def send(self, pcm16: bytes) -> None: ...

    async def commit(self) -> None: ...

    async def close(self) -> None: ...

    def events(self) -> AsyncIterator[SttEvent]: ...


class SttAdapter(Protocol):
    name: str
    # True: the endpoint takes audio as it arrives and finds the end of an utterance itself.
    # False: the relay finds the pause (energy gate) and commits; one final per utterance.
    streaming: bool

    def session(self, *, language: str, sample_rate: int = SAMPLE_RATE) -> SttSession: ...


def transport_code(exc: httpx.HTTPError) -> str:
    return "timeout" if isinstance(exc, httpx.TimeoutException) else "unreachable"


def status_error(resp: httpx.Response) -> AdapterError | None:
    """The error for a non-200 answer, or None. The body is read for a code only, never kept."""
    status = resp.status_code
    if status == 200:
        return None
    named = None
    try:
        body = resp.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        nested = body.get("error")
        named = nested.get("code") if isinstance(nested, dict) else body.get("code")
    if named in _NAMED_CODES:
        return AdapterError(named)
    if status == 429:
        return AdapterError("quota")
    if status == 415:
        return AdapterError("not_audio")
    if status >= 500:
        return AdapterError("http_5xx")
    if status >= 400:
        return AdapterError("http_4xx")
    return AdapterError("bad_response")


def pcm16_wav(pcm16: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm16)
    return out.getvalue()


def auth_headers(key: str, header: str = "Authorization") -> dict[str, str]:
    """The key in ``header``: ``Authorization: Bearer <key>`` (a key that already names its scheme, such as
    ``Basic …``, is sent as it is), any other header with the bare key. No key: no header."""
    if not key:
        return {}
    if header.lower() == "authorization":
        return {header: key if " " in key else f"Bearer {key}"}
    return {header: key}
