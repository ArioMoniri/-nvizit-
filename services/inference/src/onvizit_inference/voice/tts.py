"""ElevenLabs text-to-speech with a content-addressed clip cache.

Text is first normalised to its spoken form (``to_spoken_tr``: digits and units expanded, P12),
then keyed by sha256 of the normalised text. A clip is synthesised at most once per key.
Endpoint: ``POST {base}/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128`` with
``{"text", "model_id", "voice_settings", "seed"}`` and the ``xi-api-key`` header. With eleven_v4 the
request also carries ``language_code`` (the booth language), and ``voice_settings`` holds only stability
and similarity_boost: v4 has no style, speed or speaker-boost controls. Older models get every setting
and no ``language_code``.

Every request carries the same explicit ``voice_settings`` (stability, similarity_boost, style,
use_speaker_boost, speed) and seed, so separately synthesised lines share one calm delivery instead of
drifting with the voice's stored defaults. ``previous_text``/``next_text`` are not sent: clips are
played in any order and cached by content, so there is no fixed neighbour to condition on.

A stored clip records the fingerprint of the voice that rendered it (``Voice.fingerprint``: voice,
model, output format, seed and voice settings). A clip with another fingerprint is treated as missing
and re-synthesised, so changed settings never reuse old audio.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from onvizit_inference.config import TTS_SEED_MAX, TTS_SPEED_MAX, TTS_SPEED_MIN, Settings
from onvizit_inference.hashing import clip_key, normalise_for_hash, sha256_json
from onvizit_inference.metrics import Metrics
from onvizit_inference.provider_keys import KeyRef, key_value
from onvizit_inference.voice.spoken import SpokenFn
from onvizit_inference.voice.storage import ClipStore

_DIGIT = re.compile(r"\d")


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

    async def synthesize(self, text: str, voice: Voice, language: str = "tr") -> bytes:
        key = key_value(self._key)
        if not key:
            raise TtsError("no_api_key")
        body: dict[str, object] = {
            "text": text,
            "model_id": voice.model_id,
            "voice_settings": voice.request_settings,
        }
        if is_v4(voice.model_id):
            body["language_code"] = language
        if voice.seed is not None:
            body["seed"] = voice.seed
        try:
            resp = await self._client.post(
                f"{self._base}/v1/text-to-speech/{voice.voice_id}",
                params={"output_format": voice.output_format},
                json=body,
                headers={"xi-api-key": key, "accept": "audio/mpeg"},
                timeout=30.0,
            )
        except httpx.HTTPError as exc:
            raise TtsError("unreachable") from exc
        if resp.status_code != 200:
            raise TtsError(f"http_{resp.status_code}")
        if not resp.headers.get("content-type", "").startswith("audio/") or not resp.content:
            raise TtsError("not_audio")
        return resp.content


class ClipService:
    def __init__(
        self,
        tts: ElevenLabsTts,
        store: ClipStore,
        spoken: SpokenFn,
        metrics: Metrics,
        spoken_by_language: Mapping[str, SpokenFn] | None = None,
        on_synth: Callable[[str, int, int], None] | None = None,
    ) -> None:
        # Usage record per synthesis call (outcome, characters, latency ms) for the ops panel; counts
        # only, never the text.
        self.on_synth = on_synth
        self.tts = tts
        self.store = store
        self.spoken = spoken
        self.spoken_by_language = dict(spoken_by_language or {})
        self.metrics = metrics
        self._locks: dict[str, asyncio.Lock] = {}

    def spoken_text(self, text_tr: str, language: str = "tr") -> str:
        fn = self.spoken if language == "tr" else self.spoken_by_language.get(language)
        if fn is None:
            raise TtsError("language_unavailable")
        spoken = normalise_for_hash(fn(text_tr))
        if _DIGIT.search(spoken):
            raise TtsError("numeral_after_normalisation")
        return spoken

    def _usage(self, outcome: str, characters: int, started: float) -> None:
        if self.on_synth is not None:
            self.on_synth(outcome, characters, int((time.perf_counter() - started) * 1000))

    def key_for(self, text: str, language: str = "tr") -> str:
        return clip_key(self.spoken_text(text, language), language)

    async def ensure(self, text_tr: str, voice: Voice, language: str = "tr") -> tuple[str, bool]:
        """Returns (sha256 key, cache_hit). Synthesises and stores on a miss, or when the stored clip
        was rendered with another voice fingerprint (stale). ``text_tr`` is the text in ``language``
        (the field name predates other languages)."""
        spoken = self.spoken_text(text_tr, language)
        sha = clip_key(spoken, language)
        fingerprint = voice.fingerprint
        lock = self._locks.setdefault(sha, asyncio.Lock())
        async with lock:
            stored = await self.store.fingerprint(sha)
            if stored == fingerprint:
                self.metrics.clip_cache.labels(result="hit").inc()
                return sha, True
            self.metrics.clip_cache.labels(result="miss" if stored is None else "stale").inc()
            started = time.perf_counter()
            try:
                audio = await self.tts.synthesize(spoken, voice, language)
            except TtsError as exc:
                self._usage(exc.code, 0, started)
                raise
            self._usage("ok", len(spoken), started)
            self.metrics.tts_characters.inc(len(spoken))
            await self.store.put(sha, audio, fingerprint, session=True)
        self._locks.pop(sha, None)
        return sha, False
