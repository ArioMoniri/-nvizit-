"""Content-addressed clip cache in front of text-to-speech.

Text is first normalised to its spoken form (``to_spoken_tr``: digits and units expanded, P12),
then keyed by sha256 of the normalised text. A clip is synthesised at most once per key.

A stored clip records the fingerprint of the voice that rendered it (``Voice.fingerprint``: voice,
model, output format, seed and voice settings). A clip with another fingerprint is treated as missing
and re-synthesised, so changed settings never reuse old audio.

The provider code lives in ``voice/adapters/elevenlabs.py`` and is re-exported here for its callers.
Lines that have no clip and are spoken once (model-phrased follow-ups, the patient story) do not come
through this cache: see ``voice/live.py``.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable, Mapping

from onvizit_inference.hashing import clip_key, normalise_for_hash
from onvizit_inference.metrics import Metrics
from onvizit_inference.voice.adapters.elevenlabs import (
    ElevenLabsTts,
    TtsError,
    Voice,
    VoiceSettings,
    is_v4,
)
from onvizit_inference.voice.spoken import SpokenFn
from onvizit_inference.voice.storage import ClipStore

__all__ = ["ClipService", "ElevenLabsTts", "TtsError", "Voice", "VoiceSettings", "is_v4"]

_DIGIT = re.compile(r"\d")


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
