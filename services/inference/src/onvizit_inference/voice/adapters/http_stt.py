"""Speech-to-text over plain HTTP: one POST per utterance.

The session buffers the samples it is sent; ``commit()`` posts them as a 16-bit mono WAV file and queues
what comes back. Wire shapes (``stt.wire``; the endpoint address is ``stt.url``, used as configured):

- ``contract`` (default, docs/contracts/onprem-v1.md section 7.1): ``POST {url}?language=tr`` with an
  ``audio/wav`` body.
- ``multipart``: a form with ``file`` and ``language``, the shape of the loopback stand-in
  (``onvizit_devtools.stt``) and of the common ``/v1/audio/transcriptions`` services.

The answer is ``{"text", "words"?: [{"w", "start_ms", "end_ms", "p"?}]}``: one ``final``. With
``stt.mode = streaming`` the request also carries ``stream=true`` and the answer may be newline-delimited
``{"type": "partial"|"final", "text"}`` events, forwarded in order; the last event is the final. An
endpoint that takes audio while the patient is still speaking needs its own adapter (see
``adapters/elevenlabs.py`` for one) and must pass the conformance suite.

Audio and transcripts are never logged and never part of an error.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from onvizit_inference.provider_keys import KeyRef, key_value
from onvizit_inference.voice.adapters.base import (
    SAMPLE_RATE,
    AdapterError,
    SttEvent,
    auth_headers,
    pcm16_wav,
    status_error,
    transport_code,
)

WIRES = ("contract", "multipart")
MODES = ("buffered", "streaming")
# One utterance is at most this long; the relay commits long before (its own cap is lower).
MAX_UTTERANCE_BYTES = SAMPLE_RATE * 2 * 60


def _word(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("w"), str):
        return None
    word: dict[str, Any] = {
        "w": raw["w"],
        "start_ms": _ms(raw.get("start_ms")),
        "end_ms": _ms(raw.get("end_ms")),
    }
    p = raw.get("p")
    if isinstance(p, int | float) and not isinstance(p, bool) and 0.0 <= p <= 1.0:
        word["p"] = round(float(p), 3)
    return word


def _ms(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _event(raw: Any, kind: str) -> SttEvent:
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
        raise AdapterError("bad_response")
    words = raw.get("words") if isinstance(raw.get("words"), list) else []
    return SttEvent(
        type="partial" if kind == "partial" else "final",
        text=raw["text"],
        words=tuple(w for w in map(_word, words) if w is not None),
    )


def parse_answer(resp: httpx.Response) -> list[SttEvent]:
    """Events of one utterance: zero or more partials, then exactly one final."""
    try:
        if "ndjson" in resp.headers.get("content-type", ""):
            rows = [json.loads(line) for line in resp.text.splitlines() if line.strip()]
            events = [_event(row, str(row.get("type", ""))) for row in rows if isinstance(row, dict)]
        else:
            events = [_event(resp.json(), "final")]
    except ValueError:
        raise AdapterError("bad_response") from None
    if not events or events[-1].type != "final" or any(e.type == "final" for e in events[:-1]):
        raise AdapterError("bad_response")
    return events


class HttpStt:
    name = "http"
    streaming = False

    def __init__(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        timeout_s: float = 8.0,
        api_key: KeyRef = "",
        wire: str = "contract",
        mode: str = "buffered",
    ) -> None:
        if wire not in WIRES or mode not in MODES:
            raise ValueError("unknown speech-to-text wire or mode")
        self._client = client
        self._url = url
        self._timeout_s = timeout_s
        self._key = api_key
        self.wire = wire
        self.mode = mode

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

    def session(self, *, language: str, sample_rate: int = SAMPLE_RATE) -> HttpSttSession:
        return HttpSttSession(self, language, sample_rate)

    async def transcribe(self, wav: bytes, language: str) -> list[SttEvent]:
        if not self._url:
            raise AdapterError("unreachable")
        fields = {"language": language}
        if self.mode == "streaming":
            fields["stream"] = "true"
        headers = auth_headers(key_value(self._key))
        try:
            if self.wire == "multipart":
                resp = await self._client.post(
                    self._url,
                    files={"file": ("utterance.wav", wav, "audio/wav")},
                    data=fields,
                    headers=headers,
                    timeout=self._timeout_s,
                )
            else:
                resp = await self._client.post(
                    self._url,
                    params=fields,
                    content=wav,
                    headers={**headers, "Content-Type": "audio/wav"},
                    timeout=self._timeout_s,
                )
        except httpx.HTTPError as exc:
            raise AdapterError(transport_code(exc)) from None
        if (error := status_error(resp)) is not None:
            raise error
        return parse_answer(resp)


class HttpSttSession:
    def __init__(self, adapter: HttpStt, language: str, sample_rate: int) -> None:
        self._adapter = adapter
        self._language = language
        self._sample_rate = sample_rate
        self._buffer = bytearray()
        self._queue: asyncio.Queue[SttEvent | None] = asyncio.Queue()
        self._closed = False
        # Finals come back in the order the utterances were spoken, however long each request takes.
        self._order = asyncio.Lock()

    @property
    def buffered_bytes(self) -> int:
        return len(self._buffer)

    async def send(self, pcm16: bytes) -> None:
        if self._closed:
            return
        if not pcm16 or len(pcm16) % 2:
            raise AdapterError("not_audio")
        room = MAX_UTTERANCE_BYTES - len(self._buffer)
        self._buffer += pcm16[: max(0, room)]

    async def commit(self) -> None:
        if self._closed or not self._buffer:
            return
        # Taken before the first await: samples sent while the request runs belong to the next utterance.
        pcm, self._buffer = bytes(self._buffer), bytearray()
        async with self._order:
            events = await self._adapter.transcribe(pcm16_wav(pcm, self._sample_rate), self._language)
            if not self._closed:
                for event in events:
                    self._queue.put_nowait(event)

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._buffer = bytearray()
            self._queue.put_nowait(None)

    async def events(self) -> AsyncIterator[SttEvent]:
        if not self._adapter.configured:
            raise AdapterError("unreachable")
        while (event := await self._queue.get()) is not None:
            yield event
