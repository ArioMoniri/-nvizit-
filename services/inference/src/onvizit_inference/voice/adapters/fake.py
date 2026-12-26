"""In-process speech adapters selected with ``stt.adapter = fake`` / ``tts.adapter = fake``: the state
of a pod before the real endpoints are handed over, and of the simulator loop.

They call nothing. The text-to-speech one returns silence whose length follows the text. The
speech-to-text one answers with the transcript registered for the exact audio (tests register pairs)
and otherwise with an empty text: nothing heard stays empty, a word is never made up. Either can be told
to fail with any closed code.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import AsyncIterator

from onvizit_inference.hashing import sha256_json
from onvizit_inference.voice.adapters.base import (
    SAMPLE_RATE,
    AdapterError,
    AdapterHealth,
    SttEvent,
    TtsAudio,
    pcm16_wav,
)

SECONDS_PER_CHAR = 0.05
MAX_SECONDS = 20.0


class SilentTts:
    name = "fake"

    def __init__(self) -> None:
        self.fail_with: str | None = None
        self.delay_s = 0.0

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.fail_with:
            raise AdapterError(self.fail_with)
        seconds = min(MAX_SECONDS, max(0.2, SECONDS_PER_CHAR * len(text)))
        data = pcm16_wav(b"\x00\x00" * round(seconds * SAMPLE_RATE))
        # Always a WAV file, whatever ``fmt`` asks for: the type says so.
        return TtsAudio(data=data, mime="audio/wav", fingerprint=self.fingerprint_for(voice, fmt))

    def fingerprint_for(self, voice: str, fmt: str) -> str:
        return sha256_json({"adapter": self.name, "voice": voice})[:16]

    async def health(self) -> AdapterHealth:
        return AdapterHealth(ok=self.fail_with is None, latency_ms=0, code=self.fail_with)


class ScriptedStt:
    name = "fake"
    streaming = False

    def __init__(self) -> None:
        self.fail_with: str | None = None
        self._transcripts: dict[str, str] = {}

    def register(self, pcm16: bytes, transcript: str) -> None:
        self._transcripts[hashlib.sha256(pcm16).hexdigest()] = transcript

    def transcript_for(self, pcm16: bytes) -> str:
        return self._transcripts.get(hashlib.sha256(pcm16).hexdigest(), "")

    def session(self, *, language: str, sample_rate: int = SAMPLE_RATE) -> ScriptedSttSession:
        return ScriptedSttSession(self)


class ScriptedSttSession:
    def __init__(self, adapter: ScriptedStt) -> None:
        self._adapter = adapter
        self._buffer = bytearray()
        self._queue: asyncio.Queue[SttEvent | None] = asyncio.Queue()
        self._closed = False

    async def send(self, pcm16: bytes) -> None:
        if not pcm16 or len(pcm16) % 2:
            raise AdapterError("not_audio")
        if not self._closed:
            self._buffer += pcm16

    async def commit(self) -> None:
        if self._closed or not self._buffer:
            return
        pcm, self._buffer = bytes(self._buffer), bytearray()
        if self._adapter.fail_with:
            raise AdapterError(self._adapter.fail_with)
        text = self._adapter.transcript_for(pcm)
        words = text.split()
        for n in range(1, len(words)):
            self._queue.put_nowait(SttEvent("partial", " ".join(words[:n])))
        self._queue.put_nowait(SttEvent("final", text))

    def discard(self) -> None:
        """Drop the utterance buffered so far, unposted: it was only a sneeze (``voice/sneeze.py``)."""
        self._buffer = bytearray()

    async def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._queue.put_nowait(None)

    async def events(self) -> AsyncIterator[SttEvent]:
        while (event := await self._queue.get()) is not None:
            yield event
