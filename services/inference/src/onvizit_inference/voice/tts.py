"""ElevenLabs text-to-speech with a content-addressed clip cache.

Text is first normalised to its spoken form (``to_spoken_tr``: digits and units expanded, P12),
then keyed by sha256 of the normalised text. A clip is synthesised at most once per key.
Endpoint: ``POST {base}/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128`` with
``{"text", "model_id", "seed"}`` and the ``xi-api-key`` header (``language_code`` is not sent:
it is not supported by eleven_multilingual_v2).
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Mapping
from dataclasses import dataclass

import httpx

from onvizit_inference.hashing import clip_key, normalise_for_hash
from onvizit_inference.metrics import Metrics
from onvizit_inference.voice.spoken import SpokenFn
from onvizit_inference.voice.storage import ClipStore

_DIGIT = re.compile(r"\d")


class TtsError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Voice:
    voice_id: str
    model_id: str
    output_format: str = "mp3_44100_128"
    seed: int | None = None


class ElevenLabsTts:
    def __init__(self, client: httpx.AsyncClient, base_url: str, api_key: str) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self._key = api_key

    async def synthesize(self, text: str, voice: Voice) -> bytes:
        if not self._key:
            raise TtsError("no_api_key")
        body: dict[str, object] = {"text": text, "model_id": voice.model_id}
        if voice.seed is not None:
            body["seed"] = voice.seed
        try:
            resp = await self._client.post(
                f"{self._base}/v1/text-to-speech/{voice.voice_id}",
                params={"output_format": voice.output_format},
                json=body,
                headers={"xi-api-key": self._key, "accept": "audio/mpeg"},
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
    ) -> None:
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

    def key_for(self, text: str, language: str = "tr") -> str:
        return clip_key(self.spoken_text(text, language), language)

    async def ensure(self, text_tr: str, voice: Voice, language: str = "tr") -> tuple[str, bool]:
        """Returns (sha256 key, cache_hit). Synthesises and stores on a miss. ``text_tr`` is the text
        in ``language`` (the field name predates other languages)."""
        spoken = self.spoken_text(text_tr, language)
        sha = clip_key(spoken, language)
        lock = self._locks.setdefault(sha, asyncio.Lock())
        async with lock:
            if await self.store.exists(sha):
                self.metrics.clip_cache.labels(result="hit").inc()
                return sha, True
            self.metrics.clip_cache.labels(result="miss").inc()
            audio = await self.tts.synthesize(spoken, voice)
            self.metrics.tts_characters.inc(len(spoken))
            await self.store.put(sha, audio)
        self._locks.pop(sha, None)
        return sha, False
