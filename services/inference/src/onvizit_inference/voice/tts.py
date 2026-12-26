"""Content-addressed clip cache in front of text-to-speech.

Text is first normalised to its spoken form (``to_spoken_tr``: digits and units expanded, P12),
then keyed by sha256 of the normalised text. A clip is synthesised at most once per key.

A stored clip records the fingerprint of the voice that rendered it (``Voice.fingerprint``: voice,
model, output format, seed and voice settings). A clip with another fingerprint is treated as missing
and re-synthesised, so changed settings never reuse old audio.

The provider follows ``tts.adapter``: ElevenLabs (the cloud), or the adapter the speech settings built (the
hospital's own endpoint, ``http``, or the silent ``fake``), set as :attr:`ClipService.adapter` and swapped
with the live speech one when the panel changes it. An on-prem pod never calls ElevenLabs for a clip.

The ElevenLabs code lives in ``voice/adapters/elevenlabs.py`` and is re-exported here for its callers.
Lines that have no clip and are spoken once (model-phrased follow-ups, the patient story) do not come
through this cache: see ``voice/live.py``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable, Mapping

from onvizit_inference.hashing import clip_key, normalise_for_hash
from onvizit_inference.metrics import Metrics
from onvizit_inference.voice import alignment as char_alignment
from onvizit_inference.voice.adapters.base import AdapterError, TtsAdapter
from onvizit_inference.voice.adapters.elevenlabs import (
    ElevenLabsTts,
    TtsError,
    Voice,
    VoiceSettings,
)
from onvizit_inference.voice.adapters.shapes import normalise, sniff
from onvizit_inference.voice.spoken import SpokenFn
from onvizit_inference.voice.storage import ClipStore

__all__ = ["ClipService", "ElevenLabsTts", "TtsError", "Voice", "VoiceSettings"]

_DIGIT = re.compile(r"\d")
logger = logging.getLogger(__name__)


class ClipService:
    def __init__(
        self,
        tts: ElevenLabsTts,
        store: ClipStore,
        spoken: SpokenFn,
        metrics: Metrics,
        spoken_by_language: Mapping[str, SpokenFn] | None = None,
        on_synth: Callable[[str, int, int], None] | None = None,
        adapter: TtsAdapter | None = None,
        voice_of: Callable[[], str] = lambda: "default",
        timestamps: bool = False,
    ) -> None:
        #: The configured speech adapter when it is not ElevenLabs (None: ElevenLabs, with ``voice``).
        self.adapter: TtsAdapter | None = None
        self.set_adapter(adapter)
        #: The voice name the adapter is asked for (``tts.voice``, as the live speech uses it).
        self.voice_of = voice_of
        # With ``timestamps`` a clip is asked for with the provider's letter timing, kept next to it
        # (``<sha>.align.json``, voice/alignment.py) for the booth's read-along.
        self.timestamps = timestamps
        # Usage record per synthesis call (outcome, characters, latency ms) for the ops panel; counts
        # only, never the text.
        self.on_synth = on_synth
        self.tts = tts
        self.store = store
        self.spoken = spoken
        self.spoken_by_language = dict(spoken_by_language or {})
        self.metrics = metrics
        self._locks: dict[str, asyncio.Lock] = {}

    def set_adapter(self, adapter: TtsAdapter | None) -> None:
        """``tts.adapter`` as built or changed in the panel: ElevenLabs keeps the provider path below."""
        self.adapter = None if adapter is None or getattr(adapter, "name", "") == "elevenlabs" else adapter

    def fingerprint(self, voice: Voice) -> str:
        """What a clip rendered now would be fingerprinted with (``?v=`` of its URL)."""
        if self.adapter is None:
            return voice.fingerprint
        known = getattr(self.adapter, "fingerprint_for", None)
        name = self.voice_of()
        return str(known(name, "mp3")) if known is not None else f"{self.adapter.name}:{name}"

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

    async def ensure(self, text_tr: str, voice: Voice, language: str = "tr") -> tuple[str, bool]:
        """Returns (sha256 key, cache_hit). Synthesises and stores on a miss, or when the stored clip
        was rendered with another voice fingerprint (stale). ``text_tr`` is the text in ``language``
        (the field name predates other languages)."""
        sha, hit, _ = await self.ensure_clip(text_tr, voice, language)
        return sha, hit

    async def ensure_clip(self, text_tr: str, voice: Voice, language: str = "tr") -> tuple[str, bool, str]:
        """:meth:`ensure` with the fingerprint the clip was stored under (``?v=`` of its URL). ``voice`` is
        the ElevenLabs voice; with another adapter it is not used."""
        spoken = self.spoken_text(text_tr, language)
        sha = clip_key(spoken, language)
        fingerprint = self.fingerprint(voice)
        lock = self._locks.setdefault(sha, asyncio.Lock())
        async with lock:
            stored = await self.store.fingerprint(sha)
            if stored == fingerprint:
                self.metrics.clip_cache.labels(result="hit").inc()
                return sha, True, fingerprint
            self.metrics.clip_cache.labels(result="miss" if stored is None else "stale").inc()
            started = time.perf_counter()
            timing: dict[str, object] | None = None
            try:
                if self.adapter is not None:
                    audio, fingerprint = await self._from_adapter(self.adapter, spoken, language)
                elif self.timestamps:
                    audio, timing = await self.tts.synthesize_timed(spoken, voice, language)
                else:
                    audio = await self.tts.synthesize(spoken, voice, language)
            except TtsError as exc:
                self._usage(exc.code, 0, started)
                raise
            self._usage("ok", len(spoken), started)
            self.metrics.tts_characters.inc(len(spoken))
            await self.store.put(sha, audio, fingerprint, session=True)
            await keep_alignment(self.store, sha, spoken, timing, voice.model_id)
        self._locks.pop(sha, None)
        return sha, False, fingerprint

    async def _from_adapter(self, adapter: TtsAdapter, spoken: str, language: str) -> tuple[bytes, str]:
        """An MP3 clip from the configured adapter (converted when it answers in another format) and
        the fingerprint it gave; its closed error code as :class:`TtsError`."""
        try:
            audio = await adapter.synthesize(spoken, language=language, voice=self.voice_of(), fmt="mp3")
            data = audio.data if sniff(audio.data) == "mp3" else (await normalise(audio.data, "mp3"))[0]
        except AdapterError as exc:
            raise TtsError(exc.code) from None
        return data, audio.fingerprint


async def keep_alignment(
    store: ClipStore, sha: str, spoken: str, timing: object, model: str | None = None
) -> bool:
    """Store the provider's letter timing of a clip next to it; False when there is none or it does not
    fit the text (the booth then estimates it). A clip is never refused for its timing."""
    if not isinstance(timing, dict) or not hasattr(store, "put_alignment"):
        return False
    try:
        aligned = char_alignment.from_elevenlabs(timing, spoken, model)
    except char_alignment.AlignmentError as exc:
        logger.warning("clip_alignment_unusable reason=%s", exc)
        return False
    body = json.dumps(aligned.as_json(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    await store.put_alignment(sha, body)
    return True
