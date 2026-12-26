"""ElevenLabs behind the speech adapter contracts: text-to-speech (REST) and realtime speech-to-text
(WebSocket). Used only where the internet exists; the on-prem pod uses ``http_tts`` / ``http_stt``.

Text-to-speech: ``POST {base}/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128`` (or
``…/{voice_id}/with-timestamps``, the same audio as base64 JSON with the character ``alignment`` the booth's
read-along lights letter by letter, ``voice/alignment.py``) with
``{"text", "model_id", "voice_settings", "seed"}`` and the ``xi-api-key`` header. With eleven_v4 the
request also carries ``language_code`` (the booth language), and ``voice_settings`` holds only stability
and similarity_boost: v4 has no style, speed or speaker-boost controls. Older models get every setting
and no ``language_code``. Every request carries the same explicit ``voice_settings`` and seed, so
separately synthesised lines share one calm delivery. ``previous_text``/``next_text`` are not sent: clips
are played in any order and cached by content, so there is no fixed neighbour to condition on.

Speech-to-text: ``wss://api.elevenlabs.io/v1/speech-to-text/realtime`` with query ``model_id``,
``language_code=tr``, ``audio_format=pcm_16000``, ``commit_strategy=vad``, ``include_timestamps=true``
and the ``xi-api-key`` header. Audio goes up as ``input_audio_chunk`` messages (``audio_base_64``,
``commit``, ``sample_rate``); ``partial_transcript`` and ``committed_transcript_with_timestamps`` come
back. A word's ``p`` is ``exp(logprob)`` of the provider's word (0..1), present only when the provider
sends a ``logprob``.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import math
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import WebSocketException

from onvizit_inference.config import TTS_SEED_MAX, TTS_SPEED_MAX, TTS_SPEED_MIN, Settings
from onvizit_inference.egress import EgressPolicy
from onvizit_inference.hashing import sha256_json
from onvizit_inference.provider_keys import KeyRef, key_value
from onvizit_inference.voice import quality
from onvizit_inference.voice.adapters.base import (
    SAMPLE_RATE,
    AdapterError,
    AdapterHealth,
    SttEvent,
    TtsAudio,
)

UPSTREAM_FAILURES = frozenset(
    {"quota_exceeded", "rate_limited", "resource_exhausted", "session_time_limit_exceeded", "queue_overflow"}
)
# After the booth's "end": how long the last final may take before the connection is closed.
LAST_FINAL_WAIT_S = 3.0


class TtsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class VoiceSettings:
    """ElevenLabs ``voice_settings``, sent on every request. Defaults: calm and even."""

    stability: float = 0.5
    similarity_boost: float = 0.75
    style: float = 0.0
    use_speaker_boost: bool = True
    speed: float = 1.0

    def __post_init__(self) -> None:
        for name in ("stability", "similarity_boost", "style"):
            value = getattr(self, name)
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"voice setting {name}={value} is outside [0, 1]")
        if not TTS_SPEED_MIN <= self.speed <= TTS_SPEED_MAX:
            bounds = f"[{TTS_SPEED_MIN}, {TTS_SPEED_MAX}]"
            raise ValueError(f"voice setting speed={self.speed} is outside {bounds}")

    def as_json(self) -> dict[str, Any]:
        return asdict(self)

    def for_model(self, model_id: str) -> dict[str, Any]:
        """The settings that ``model_id`` actually applies (sent, and fingerprinted)."""
        if is_v4(model_id):
            return {"stability": self.stability, "similarity_boost": self.similarity_boost}
        return self.as_json()


def is_v4(model_id: str) -> bool:
    return model_id.startswith("eleven_v4")


@dataclass(frozen=True)
class Voice:
    voice_id: str
    model_id: str
    output_format: str = "mp3_44100_128"
    seed: int | None = None
    settings: VoiceSettings = field(default_factory=VoiceSettings)

    def __post_init__(self) -> None:
        if self.seed is not None and not 0 <= self.seed <= TTS_SEED_MAX:
            raise ValueError(f"seed={self.seed} is outside [0, {TTS_SEED_MAX}]")

    @property
    def fingerprint(self) -> str:
        """Short hash of everything that shapes the audio besides the text. Part of a clip's
        identity: a stored clip with another fingerprint is stale."""
        return sha256_json(
            {
                "voice_id": self.voice_id,
                "model_id": self.model_id,
                "output_format": self.output_format,
                "seed": self.seed,
                "voice_settings": self.request_settings,
            }
        )[:16]

    @property
    def request_settings(self) -> dict[str, Any]:
        return self.settings.for_model(self.model_id)

    @classmethod
    def from_settings(cls, s: Settings, *, voice_id: str = "", model_id: str = "") -> Voice:
        """The configured voice; ``voice_id``/``model_id`` override it (registry ``tts`` lane)."""
        return cls(
            voice_id=voice_id or s.tts_voice_id,
            model_id=model_id or s.tts_model_id,
            output_format=s.tts_output_format,
            seed=s.tts_seed,
            settings=VoiceSettings(
                stability=s.tts_stability,
                similarity_boost=s.tts_similarity_boost,
                style=s.tts_style,
                use_speaker_boost=s.tts_speaker_boost,
                speed=s.tts_speed,
            ),
        )


class ElevenLabsTts:
    def __init__(self, client: httpx.AsyncClient, base_url: str, api_key: KeyRef) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self._key = api_key

    @property
    def has_key(self) -> bool:
        return bool(key_value(self._key))

    def _body(self, text: str, voice: Voice, language: str) -> dict[str, object]:
        body: dict[str, object] = {
            "text": text,
            "model_id": voice.model_id,
            "voice_settings": voice.request_settings,
        }
        if is_v4(voice.model_id):
            body["language_code"] = language
        if voice.seed is not None:
            body["seed"] = voice.seed
        return body

    async def _post(self, path: str, body: Mapping[str, object], fmt: str, accept: str) -> httpx.Response:
        key = key_value(self._key)
        if not key:
            raise TtsError("no_api_key")
        try:
            resp = await self._client.post(
                f"{self._base}{path}",
                params={"output_format": fmt},
                json=body,
                headers={"xi-api-key": key, "accept": accept},
                timeout=30.0,
            )
        except httpx.HTTPError as exc:
            raise TtsError("unreachable") from exc
        if resp.status_code != 200:
            raise TtsError(f"http_{resp.status_code}")
        return resp

    async def synthesize(
        self, text: str, voice: Voice, language: str = "tr", *, output_format: str = ""
    ) -> bytes:
        """``output_format`` overrides the voice's (a master at a higher quality, owner decision 110); it
        is not part of the voice fingerprint, which names the playback copy."""
        fmt = output_format or voice.output_format
        accept = "audio/mpeg" if fmt.startswith("mp3") else "audio/*"
        resp = await self._post(
            f"/v1/text-to-speech/{voice.voice_id}", self._body(text, voice, language), fmt, accept
        )
        if not resp.headers.get("content-type", "").startswith("audio/") or not resp.content:
            raise TtsError("not_audio")
        return resp.content

    async def synthesize_timed(
        self, text: str, voice: Voice, language: str = "tr", *, output_format: str = ""
    ) -> tuple[bytes, dict[str, Any] | None]:
        """The same audio as :meth:`synthesize`, from ``/with-timestamps``, with the provider's character
        ``alignment`` of ``text`` (``voice/alignment.py``); None when the reply carries none."""
        fmt = output_format or voice.output_format
        path = f"/v1/text-to-speech/{voice.voice_id}/with-timestamps"
        resp = await self._post(path, self._body(text, voice, language), fmt, "application/json")
        try:
            reply = resp.json()
            audio = base64.b64decode(str(reply["audio_base64"]), validate=True)
        except (ValueError, KeyError, TypeError) as exc:
            raise TtsError("not_audio") from exc
        if not audio:
            raise TtsError("not_audio")
        alignment = reply.get("alignment") if isinstance(reply, dict) else None
        return audio, alignment if isinstance(alignment, dict) else None

    async def synthesize_best_timed(
        self, text: str, voice: Voice, language: str, formats: Sequence[str]
    ) -> tuple[bytes, str, dict[str, Any] | None]:
        """:meth:`synthesize_best` with the provider's character alignment (see :meth:`synthesize_timed`)."""
        for i, fmt in enumerate(formats):
            try:
                audio, alignment = await self.synthesize_timed(text, voice, language, output_format=fmt)
                return audio, fmt, alignment
            except TtsError as exc:
                if i == len(formats) - 1 or exc.code not in _FORMAT_REFUSED:
                    raise
        raise TtsError("no_format")

    async def synthesize_best(
        self, text: str, voice: Voice, language: str, formats: Sequence[str]
    ) -> tuple[bytes, str]:
        """(audio, format) in the first of ``formats`` the account allows (best first). A format the
        provider refuses (400, 403, 422: no charge) steps down to the next; any other error stops."""
        for i, fmt in enumerate(formats):
            try:
                return await self.synthesize(text, voice, language, output_format=fmt), fmt
            except TtsError as exc:
                if i == len(formats) - 1 or exc.code not in _FORMAT_REFUSED:
                    raise
        raise TtsError("no_format")


_FORMAT_REFUSED = frozenset({"http_400", "http_403", "http_422"})


def closed_code(code: str) -> str:
    """A :class:`TtsError` code as one of the closed adapter codes."""
    if code in {"not_audio", "language_unavailable"}:
        return code
    if code == "http_429":
        return "quota"
    if code.startswith("http_5"):
        return "http_5xx"
    if code.startswith("http_"):
        return "http_4xx"
    return "unreachable"


class ElevenLabsTtsAdapter:
    """:class:`ElevenLabsTts` as a ``TtsAdapter``. ``voice`` names the provider voice; an empty name or
    ``default`` is the configured one. The format is the configured MP3 output whatever ``fmt`` says."""

    name = "elevenlabs"

    def __init__(
        self,
        tts: ElevenLabsTts,
        voice: Callable[[], Voice],
        formats: Callable[[], Mapping[str, str]] | None = None,
    ) -> None:
        self._tts = tts
        self._voice = voice
        #: quality → provider output format (``voice/quality.py``), read when asked.
        self._formats = formats or (lambda: quality.parse_formats(quality.DEFAULT_FORMATS))

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        configured = self._voice()
        if voice and voice != "default":
            configured = Voice(
                voice, configured.model_id, configured.output_format, configured.seed, configured.settings
            )
        try:
            data = await self._tts.synthesize(text, configured, language)
        except TtsError as exc:
            raise AdapterError(closed_code(exc.code)) from None
        return TtsAudio(data=data, mime="audio/mpeg", fingerprint=configured.fingerprint)

    async def master(self, text: str, *, language: str, voice: str, quality_name: str) -> tuple[Any, str]:
        """(:class:`quality.Master`, voice fingerprint): the best audio the account allows for
        ``quality_name``. The fingerprint names the voice of the playback copy, as for ``synthesize``."""
        configured = self._voice()
        if voice and voice != "default":
            configured = Voice(
                voice, configured.model_id, configured.output_format, configured.seed, configured.settings
            )
        formats = quality.ladder(quality_name, self._formats())
        try:
            data, fmt = await self._tts.synthesize_best(text, configured, language, formats)
        except TtsError as exc:
            raise AdapterError(closed_code(exc.code)) from None
        described = quality.describe(fmt)
        return quality.Master(quality.as_file(data, described), described), configured.fingerprint

    async def health(self) -> AdapterHealth:
        """Whether a key is set. Nothing is synthesised: that would be a paid call."""
        ok = self._tts.has_key
        return AdapterHealth(ok=ok, latency_ms=0, code=None if ok else "unreachable")


# ── realtime speech-to-text ─────────────────────────────────────────────────────────────────────────


def upstream_url(base: str, model_id: str, language: str) -> str:
    query = {
        "model_id": model_id,
        "language_code": language,
        "audio_format": "pcm_16000",
        "commit_strategy": "vad",
        "include_timestamps": "true",
    }
    return f"{base}?{urlencode(query)}"


def words_from(event: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for w in event.get("words") or []:
        if w.get("type", "word") != "word":
            continue
        start, end = w.get("start"), w.get("end")
        word: dict[str, Any] = {
            "w": str(w.get("text", "")),
            "start_ms": int(round(float(start) * 1000)) if start is not None else None,
            "end_ms": int(round(float(end) * 1000)) if end is not None else None,
        }
        p = probability(w.get("logprob"))
        if p is not None:
            word["p"] = p
        out.append(word)
    return out


def probability(logprob: Any) -> float | None:
    """A word's ``logprob`` (-inf..0) as a probability rounded to 3 places, or None."""
    if isinstance(logprob, bool) or not isinstance(logprob, int | float) or math.isnan(logprob):
        return None
    return round(min(1.0, max(0.0, math.exp(min(0.0, float(logprob))))), 3)


Connector = Callable[[str, dict[str, str]], Any]


def default_connector(url: str, headers: dict[str, str]) -> Any:
    return ws_connect(url, additional_headers=headers, max_size=2**20, open_timeout=5)


def chunk(data: bytes, *, commit: bool) -> str:
    return json.dumps(
        {
            "message_type": "input_audio_chunk",
            "audio_base_64": base64.b64encode(data).decode("ascii"),
            "commit": commit,
            "sample_rate": SAMPLE_RATE,
        }
    )


class ElevenLabsStt:
    name = "elevenlabs"
    streaming = True

    def __init__(
        self,
        *,
        ws_url: str,
        api_key: KeyRef,
        model_id: str,
        policy: EgressPolicy,
        connector: Connector = default_connector,
    ) -> None:
        self.ws_url = ws_url
        self._api_key = api_key
        self.model_id = model_id
        self.policy = policy
        self.connector = connector

    def session(self, *, language: str, sample_rate: int = SAMPLE_RATE) -> ElevenLabsSttSession:
        return ElevenLabsSttSession(self, language)

    def key(self) -> str:
        return key_value(self._api_key)


class ElevenLabsSttSession:
    """One realtime connection. It opens when ``events()`` is first read; ``send`` waits for it."""

    def __init__(self, adapter: ElevenLabsStt, language: str) -> None:
        self._adapter = adapter
        self._language = language
        self._upstream: Any = None
        self._ready = asyncio.Event()
        self._final = asyncio.Event()
        self._final.set()  # nothing committed yet: no final is owed
        self._over = False

    async def _send(self, data: bytes, *, commit: bool) -> None:
        await self._ready.wait()
        if self._over or self._upstream is None:
            return
        with contextlib.suppress(WebSocketException, OSError):
            await self._upstream.send(chunk(data, commit=commit))

    async def send(self, pcm16: bytes) -> None:
        await self._send(pcm16, commit=False)

    async def commit(self) -> None:
        self._final.clear()
        await self._send(b"", commit=True)

    async def close(self) -> None:
        if not self._over and self._upstream is not None:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._final.wait(), timeout=LAST_FINAL_WAIT_S)
        self._over = True
        if self._upstream is not None:
            with contextlib.suppress(WebSocketException, OSError):
                await self._upstream.close()

    async def events(self) -> AsyncIterator[SttEvent]:
        adapter = self._adapter
        url = upstream_url(adapter.ws_url, adapter.model_id, self._language)
        try:
            try:
                adapter.policy.check_url(url)
                key = adapter.key()
                if not key:
                    raise AdapterError("unreachable", detail="no_api_key")
                connection = adapter.connector(url, {"xi-api-key": key})
                upstream = await connection.__aenter__()
            except (OSError, WebSocketException, TimeoutError, httpx.TransportError):
                raise AdapterError("unreachable", detail="upstream_unavailable") from None
            try:
                self._upstream = upstream
                self._ready.set()
                try:
                    async for raw in upstream:
                        try:
                            event = json.loads(raw)
                        except (ValueError, TypeError):
                            continue
                        kind = event.get("message_type", "")
                        if kind == "partial_transcript":
                            yield SttEvent("partial", str(event.get("text", "")))
                        elif kind == "committed_transcript_with_timestamps":
                            self._final.set()
                            yield SttEvent("final", str(event.get("text", "")), tuple(words_from(event)))
                        elif kind.endswith("error") or kind in UPSTREAM_FAILURES:
                            detail = str(event.get("error_type") or kind)
                            quota = detail in {"quota_exceeded", "rate_limited", "resource_exhausted"}
                            raise AdapterError("quota" if quota else "http_5xx", detail=detail)
                except WebSocketException:
                    return  # the connection is gone: the session is over, as before the adapters existed
            finally:
                self._over = True
                with contextlib.suppress(WebSocketException, OSError):
                    await connection.__aexit__(None, None, None)
        finally:
            self._over = True
            self._ready.set()
            self._final.set()
