"""Conformance suite of the speech adapters (docs/contracts/onprem-v1.md section 7.1).

The kits come from ``onvizit_devtools.contracts``; each class below wires one adapter and one wire
shape into a kit. Without ``ONVIZIT_TEST_TTS_URL`` / ``ONVIZIT_TEST_STT_URL`` a kit starts its own
loopback stand-in; with one it calls that endpoint and skips the tests that need a fault injected. A new
adapter for a real endpoint is added here as one more class and must pass unchanged.
"""

from __future__ import annotations

import io
import wave
from typing import Any

import httpx
from onvizit_devtools.contracts.stt import AUDIO, TRANSCRIPT, SttAdapterContract
from onvizit_devtools.contracts.tts import TtsAdapterContract
from onvizit_inference.voice.adapters.base import AdapterError, SttAdapter, SttEvent, TtsAudio
from onvizit_inference.voice.adapters.http_stt import HttpStt
from onvizit_inference.voice.adapters.http_tts import HttpTts

from tests.adapters.contract_servers import (
    CONTRACT_STT_PATH,
    CONTRACT_TTS_PATH,
    ContractSttStub,
    ContractTtsStub,
)


def pcm_of(audio: bytes) -> bytes:
    """The samples of a WAV file; anything else is handed on as it is (the adapter must refuse it)."""
    try:
        with wave.open(io.BytesIO(audio)) as wav:
            return wav.readframes(wav.getnframes())
    except (wave.Error, EOFError):
        return audio


async def one_utterance(adapter: SttAdapter, audio: bytes, language: str) -> list[SttEvent]:
    """Drive one session the way the relay does: send, commit, close, read every event."""
    session = adapter.session(language=language)
    try:
        await session.send(pcm_of(audio))
        await session.commit()
    finally:
        await session.close()
    return [event async for event in session.events()]


def final_text(events: list[SttEvent]) -> str:
    finals = [event for event in events if event.type == "final"]
    assert len(finals) == 1, "one utterance gives exactly one final"
    assert events[-1] is finals[0], "the final is the last event of the utterance"
    return finals[0].text


class _Tts(TtsAdapterContract):
    wire = "contract"
    fmt = "mp3"

    async def synthesize(
        self, url: str, *, text: str, language: str, voice: str, timeout_s: float
    ) -> TtsAudio:
        async with httpx.AsyncClient() as client:
            adapter = HttpTts(client, url, timeout_s=timeout_s, wire=self.wire)
            return await adapter.synthesize(text, language=language, voice=voice, fmt=self.fmt)

    def error_code(self, exc: BaseException) -> str:
        assert isinstance(exc, AdapterError)
        return exc.code


class TestHttpTtsContractWire(_Tts):
    path = CONTRACT_TTS_PATH

    def make_stub(self) -> ContractTtsStub:
        return ContractTtsStub()

    def test_sends_exactly_the_contract_body(self, target: Any) -> None:
        stub = target.require_stub()
        self.attempt(lambda: self.call(target.url))
        assert stub.received[-1]["keys"] == ["format", "language", "text", "voice"]
        assert stub.received[-1]["voice"] == "kit-voice"


class TestHttpTtsStandInWire(_Tts):
    wire = "audio_speech"
    fmt = "wav"


class _Stt(SttAdapterContract):
    wire = "contract"
    mode = "buffered"

    async def events(self, url: str, audio: bytes, language: str, timeout_s: float) -> list[SttEvent]:
        async with httpx.AsyncClient() as client:
            adapter = HttpStt(client, url, timeout_s=timeout_s, wire=self.wire, mode=self.mode)
            return await one_utterance(adapter, audio, language)

    async def transcribe(self, url: str, *, audio: bytes, language: str, timeout_s: float) -> str:
        return final_text(await self.events(url, audio, language, timeout_s))

    def error_code(self, exc: BaseException) -> str:
        assert isinstance(exc, AdapterError)
        return exc.code


class TestHttpSttContractWire(_Stt):
    path = CONTRACT_STT_PATH

    def make_stub(self) -> ContractSttStub:
        stub = ContractSttStub()
        stub.register(AUDIO, TRANSCRIPT)
        return stub

    async def test_buffered_mode_gives_one_final_with_word_times(self, target: Any) -> None:
        target.require_stub()
        events = await self.events(target.url, AUDIO, "tr", 5.0)
        assert [event.type for event in events] == ["final"]
        assert [word["w"] for word in events[0].words] == TRANSCRIPT.split()
        assert events[0].words[0] == {"w": "üç", "start_ms": 0, "end_ms": 90, "p": 0.9}


class TestHttpSttStandInWire(_Stt):
    wire = "multipart"


class TestHttpSttStandInWireStreaming(_Stt):
    wire = "multipart"
    mode = "streaming"

    async def test_streaming_mode_gives_partials_then_the_final(self, target: Any) -> None:
        stub = target.require_stub()
        events = await self.events(target.url, AUDIO, "tr", 5.0)
        assert stub.received[-1]["stream"] is True
        assert [event.type for event in events] == ["partial"] * (len(TRANSCRIPT.split()) - 1) + ["final"]
        assert events[0].text == "üç" and events[-1].text == TRANSCRIPT
