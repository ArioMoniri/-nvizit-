"""Speech-to-text over plain HTTP: one POST per utterance.

The session buffers the samples it is sent; ``commit()`` posts them and queues what comes back. The request
shape is :class:`SttShape`, every field a setting of the admin panel (docs/contracts/onprem-v1.md 7.4);
the endpoint address is ``stt.url``, used as configured:

- ``contract`` (default, section 7.1): ``POST {url}?language=tr`` with the audio as the body;
- ``multipart``: a form with the audio under ``stt.file_field`` (``file``), ``language`` and the extra
  ``stt.form_fields``: the shape of the loopback stand-in (``onvizit_devtools.stt``), of the common
  ``/v1/audio/transcriptions`` services and of most self-hosted ``/transcribe`` services;
- ``raw``: the audio as the body with ``stt.content_type``, the extra fields as query parameters.

The audio is 16 kHz mono 16-bit WAV unless ``stt.audio_format`` names another (converted with ffmpeg).
The transcript is read from ``stt.text_path`` or, unset, from the first common key present
(``shapes.TEXT_PATHS``: ``text``, ``transcript``, ``result.text``, ``segments[].text`` joined, …); a
``text/plain`` answer is the transcript itself; ``words`` (``[{"w", "start_ms", "end_ms", "p"?}]``) is used
when present. With ``stt.mode = streaming`` the request also carries ``stream=true`` and the answer may be
newline-delimited ``{"type": "partial"|"final", "text"}`` events, forwarded in order; the last is the final.

Audio and transcripts are never logged and never part of an error.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import math
import time
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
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
from onvizit_inference.voice.adapters.shapes import MIME, convert, find_text, keys_of, visit_language

WIRES = ("contract", "multipart", "raw")
#: ``stt.audio_format``: what the endpoint is sent (``wav16k`` is what the booth records, sent unchanged).
AUDIO_FORMATS = ("wav16k", "wav44k", "flac", "mp3", "ogg")
_FORMAT_MIME = {"wav16k": MIME["wav"], "wav44k": MIME["wav"], "flac": MIME["flac"], "mp3": MIME["mp3"]}
_FORMAT_EXT = {"wav16k": "wav", "wav44k": "wav", "flac": "flac", "mp3": "mp3", "ogg": "ogg"}
MODES = ("buffered", "streaming")
# One utterance is at most this long; the relay commits long before (its own cap is lower).
MAX_UTTERANCE_BYTES = SAMPLE_RATE * 2 * 60
#: The endpoint name telemetry records a call under: every local service may share one loopback host.
_TAG = {"onvizit_endpoint": "stt"}


@dataclass(frozen=True)
class SttShape:
    """How a request is built and its answer read; each field is the ``stt.*`` setting of the same name."""

    wire: str = "contract"
    file_field: str = "file"
    form_fields: Mapping[str, str] = field(default_factory=dict)
    #: ``raw`` wire only; empty: the MIME type of ``audio_format``.
    content_type: str = ""
    audio_format: str = "wav16k"
    auth_header: str = "Authorization"
    #: Dotted path of the transcript; empty: found among the common keys.
    text_path: str = ""
    #: Sent as ``model`` / ``response_format`` when set (over a form field of the same name); empty: not sent.
    model: str = ""
    response_format: str = ""
    #: A regional code for visits in its own language (``tr-TR`` for Turkish visits); empty: none.
    language: str = ""
    #: ``stt.languages``: the code sent per visit language (``{"en": "en-GB"}``); a language not listed
    #: sends ``language`` when that is of its language, else its own code (``shapes.visit_language``).
    languages: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.wire not in WIRES or self.audio_format not in AUDIO_FORMATS:
            raise ValueError("unknown speech-to-text wire or audio format")

    @property
    def mime(self) -> str:
        return _FORMAT_MIME.get(self.audio_format, "audio/ogg")

    def public(self) -> dict[str, Any]:
        """The request shape as the probe shows it (no key, no address)."""
        out: dict[str, Any] = {"wire": self.wire, "audio_format": self.audio_format}
        if self.wire == "multipart":
            out["file_field"] = self.file_field
        if self.wire == "raw":
            out["content_type"] = self.content_type or self.mime
        if self.form_fields:
            out["form_fields"] = sorted(self.form_fields)
        for name in ("model", "response_format", "language"):
            if getattr(self, name):
                out[name] = getattr(self, name)
        if self.languages:
            out["languages"] = dict(sorted(self.languages.items()))
        return out

    def fields(self) -> dict[str, str]:
        """The extra fields of a request: ``form_fields``, then ``model`` and ``response_format`` when set."""
        extra = dict(self.form_fields)
        if self.model:
            extra["model"] = self.model
        if self.response_format:
            extra["response_format"] = self.response_format
        return extra


#: Shapes the probe tries, in order, when the configured one is refused (``stt.wire`` / ``stt.file_field``).
PROBE_SHAPES = (
    {"wire": "multipart", "file_field": "file"},
    {"wire": "multipart", "file_field": "audio"},
    {"wire": "raw"},
    {"wire": "contract"},
)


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


def _unit(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and 0.0 <= value <= 1.0:
        return float(value)
    return None


def confidence_of_answer(raw: dict[str, Any]) -> float | None:
    """The transcript's confidence as the endpoint states it: a top-level ``confidence`` (0..1), else
    ``exp`` of the mean ``avg_logprob`` of its ``segments`` (the ``verbose_json`` answer of the common
    ``/v1/audio/transcriptions`` services). None when it states none (most plain ``json`` answers)."""
    if (given := _unit(raw.get("confidence"))) is not None:
        return given
    segments = raw.get("segments")
    if isinstance(segments, list):
        logs = [
            s["avg_logprob"]
            for s in segments
            if isinstance(s, dict)
            and isinstance(s.get("avg_logprob"), int | float)
            and not isinstance(s.get("avg_logprob"), bool)
            and s["avg_logprob"] <= 0
        ]
        if logs:
            return round(math.exp(sum(logs) / len(logs)), 3)
    return None


def _event(raw: Any, kind: str, text_path: str = "") -> SttEvent:
    if not isinstance(raw, dict):
        raise AdapterError("bad_response")
    text, _ = find_text(raw, text_path)
    words = raw.get("words") if isinstance(raw.get("words"), list) else []
    return SttEvent(
        type="partial" if kind == "partial" else "final",
        text=text,
        words=tuple(w for w in map(_word, words) if w is not None),
        confidence=confidence_of_answer(raw),
    )


def parse_answer(resp: httpx.Response, text_path: str = "") -> list[SttEvent]:
    """Events of one utterance: zero or more partials, then exactly one final."""
    content_type = resp.headers.get("content-type", "")
    try:
        if "ndjson" in content_type:
            rows = [json.loads(line) for line in resp.text.splitlines() if line.strip()]
            events = [_event(row, str(row.get("type", ""))) for row in rows if isinstance(row, dict)]
        elif content_type.startswith("text/plain"):
            events = [SttEvent(type="final", text=resp.text.strip())]
        else:
            events = [_event(resp.json(), "final", text_path)]
    except ValueError:
        raise AdapterError("bad_response") from None
    if not events or events[-1].type != "final" or any(e.type == "final" for e in events[:-1]):
        raise AdapterError("bad_response")
    return events


def describe_answer(resp: httpx.Response, text_path: str = "") -> dict[str, Any]:
    """What the probe shows of an answer: status, content type, keys and where the transcript was found
    (``text_path``; None when it was not). The transcript is of the probe's own silence, never a patient's."""
    content_type = resp.headers.get("content-type", "").split(";")[0].strip()
    out: dict[str, Any] = {
        "status": resp.status_code,
        "content_type": content_type,
        "keys": [],
        "text_path": None,
    }
    if content_type.startswith("text/plain"):
        out |= {"text_path": "", "text": resp.text.strip()[:200]}
        return out
    try:
        body = resp.json()
    except ValueError:
        return out
    out["keys"] = keys_of(body)
    try:
        text, path = find_text(body, text_path)
    except AdapterError:
        return out
    return out | {"text_path": path, "text": text[:200]}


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
        shape: SttShape | None = None,
    ) -> None:
        if wire not in WIRES or mode not in MODES:
            raise ValueError("unknown speech-to-text wire or mode")
        self._client = client
        self._url = url
        self._timeout_s = timeout_s
        self._key = api_key
        self.shape = shape or SttShape(wire=wire)
        self.mode = mode

    @property
    def wire(self) -> str:
        return self.shape.wire

    @property
    def timeout_s(self) -> float:
        return self._timeout_s

    def set_timeout(self, timeout_s: float) -> None:
        """Changed from the admin panel (``runtime_settings``); applies to the next request."""
        self._timeout_s = float(timeout_s)

    def set_url(self, url: str) -> None:
        """Changed from the admin panel (``runtime_settings``); applies to the next request."""
        self._url = url

    def set_shape(self, **changes: Any) -> None:
        """Fields of :class:`SttShape` changed in the admin panel; a bad combination raises ``ValueError``."""
        self.shape = dataclasses.replace(self.shape, **changes)

    @property
    def configured(self) -> bool:
        return bool(self._url)

    def session(self, *, language: str, sample_rate: int = SAMPLE_RATE) -> HttpSttSession:
        return HttpSttSession(self, language, sample_rate)

    async def _post(self, wav: bytes, language: str, shape: SttShape) -> httpx.Response:
        if not self._url:
            raise AdapterError("unreachable")
        audio = wav if shape.audio_format == "wav16k" else await convert(wav, shape.audio_format)
        language = visit_language(language, shape.languages, shape.language)
        extra = shape.fields()
        if self.mode == "streaming":
            extra["stream"] = "true"
        headers = auth_headers(key_value(self._key), shape.auth_header)
        try:
            if shape.wire == "multipart":
                name = f"utterance.{_FORMAT_EXT[shape.audio_format]}"
                return await self._client.post(
                    self._url,
                    files={shape.file_field: (name, audio, shape.mime)},
                    data={"language": language, **extra},
                    headers=headers,
                    timeout=self._timeout_s,
                    extensions=_TAG,
                )
            params = extra if shape.wire == "raw" else {"language": language, **extra}
            return await self._client.post(
                self._url,
                params=params,
                content=audio,
                headers={**headers, "Content-Type": shape.content_type or shape.mime},
                timeout=self._timeout_s,
                extensions=_TAG,
            )
        except httpx.HTTPError as exc:
            raise AdapterError(transport_code(exc)) from None

    async def transcribe(self, wav: bytes, language: str) -> list[SttEvent]:
        shape = self.shape
        resp = await self._post(wav, language, shape)
        if (error := status_error(resp)) is not None:
            raise error
        return parse_answer(resp, shape.text_path)

    async def inspect(self, wav: bytes, language: str) -> dict[str, Any]:
        """The admin probe: send ``wav`` with the configured shape and, when the endpoint refuses that shape
        (``4xx`` other than a refused key), with each of :data:`PROBE_SHAPES`. Answers ``{ok, code,
        latency_ms, request, response}`` for the first shape the endpoint took (else the configured one)."""
        tried: list[SttShape] = [self.shape]
        tried += [s for s in (dataclasses.replace(self.shape, **c) for c in PROBE_SHAPES) if s not in tried]
        first: dict[str, Any] | None = None
        for shape in tried:
            started = time.perf_counter()
            code: str | None = None
            response: dict[str, Any] | None = None
            try:
                resp = await self._post(wav, language, shape)
            except AdapterError as exc:
                code = exc.code
            else:
                response = describe_answer(resp, shape.text_path)
                if resp.status_code in (401, 403):
                    code = "unauthorized"
                elif (error := status_error(resp)) is not None:
                    code = error.code
                elif response["text_path"] is None:
                    code = "bad_response"
            report = {
                "ok": code is None,
                "code": code,
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "request": shape.public(),
                "configured": shape == self.shape,
                "response": response,
            }
            first = first or report
            if code is None:
                return report
            if code in ("unauthorized", "unreachable", "timeout", "http_5xx", "quota", "bad_response"):
                break  # not a matter of shape: another shape would fail the same way
        assert first is not None
        return first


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

    def discard(self) -> None:
        """Drop the utterance buffered so far, unposted: it was only a sneeze (``voice/sneeze.py``)."""
        self._buffer = bytearray()

    async def interim(self) -> SttEvent | None:
        """The utterance so far, transcribed as a separate request (``hearing.interim_ms``). It does not
        take the utterance queue: a final is never held up by it. None when nothing is buffered."""
        if self._closed or not self._buffer:
            return None
        wav = pcm16_wav(bytes(self._buffer), self._sample_rate)
        events = await self._adapter.transcribe(wav, self._language)
        return events[-1] if events else None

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
