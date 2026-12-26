"""The speech round trip of ``onvizitctl acceptance`` (:mod:`onvizit_ctl.voice_check`): a WAV clip of the
fixed sentence goes through a stand-in booth speech socket (a real websocket on loopback) and comes back
as a transcript; word overlap, the stand-in rule, the decoders and every place it can stop."""

from __future__ import annotations

import array
import asyncio
import io
import json
import math
import threading
import wave
from collections.abc import Iterator
from typing import Any

import pytest

from onvizit_ctl import voice_check


def _wav(seconds: float = 0.5, rate: int = 22050, channels: int = 2) -> bytes:
    samples = array.array(
        "h", (int(6000 * math.sin(2 * math.pi * 300 * i / rate)) for i in range(int(rate * seconds)))
    )
    if channels == 2:
        samples = array.array("h", (v for s in samples for v in (s, s)))
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(samples.tobytes())
    return out.getvalue()


class SpeechSocket:
    """The booth's /api/v1/sessions/{id}/stt on loopback: counts the bytes it gets, then answers ``said``."""

    def __init__(self, said: list[dict[str, Any]]) -> None:
        self.said, self.received, self.cookie = said, 0, ""
        self.port = 0
        self._ready = threading.Event()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Future[None] | None = None

    async def _handler(self, ws: Any) -> None:
        self.cookie = ws.request.headers.get("Cookie", "")
        async for message in ws:
            if isinstance(message, bytes):
                self.received += len(message)
            elif json.loads(message).get("type") == "end":
                for event in self.said:
                    await ws.send(json.dumps(event))
                await ws.close()
                return

    async def _main(self) -> None:
        from websockets.asyncio.server import serve

        self._loop = asyncio.get_running_loop()
        self._stop = self._loop.create_future()
        async with serve(self._handler, "127.0.0.1", 0) as server:
            self.port = server.sockets[0].getsockname()[1]  # type: ignore[union-attr]
            self._ready.set()
            await self._stop

    def __enter__(self) -> SpeechSocket:
        self.thread = threading.Thread(target=lambda: asyncio.run(self._main()), daemon=True)
        self.thread.start()
        assert self._ready.wait(10)
        return self

    def __exit__(self, *_: Any) -> None:
        assert self._loop is not None and self._stop is not None
        self._loop.call_soon_threadsafe(self._stop.set_result, None)
        self.thread.join(10)


#: The booth's consent texts by sha256 (``GET /booth/consent-texts``).
SHOWN = {
    "health_data_processing": "1" * 64,
    "ai_processing_cross_border": "2" * 64,
    "voice_recording": "3" * 64,
}


class FakeBooth:
    """The booth's HTTP side as voice_check calls it: lookup, session, consent, tts and the clip."""

    def __init__(
        self, base: str, clip: bytes, *, tts_status: int = 200, content_type: str = "audio/wav"
    ) -> None:
        self.base, self.clip, self.tts_status, self.content_type = base, clip, tts_status, content_type
        self.cookies = {"onvizit_booth": "t0k"}
        self.calls: list[tuple[str, str, Any]] = []
        self.resumed = False

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        self.calls.append((method, path, body))
        if path == "/booth/lookup":
            return 200, {"lookup_id": "L", "appointments": [{"choice_id": "c1"}]}
        if path == "/booth/sessions":
            if self.resumed:
                return 200, {"session_id": "OPEN", "state": {"screen": "question"}, "resumed": True}
            return 201, {"session_id": "S", "state": {"screen": "consent"}}
        if path == "/booth/consent-texts?lang=tr":
            return 200, {"terms_version": "kvkk-aydinlatma-v2", "text_sha256": SHOWN}
        if path == "/sessions/S/consent":
            if body["text_sha256"] != {s: SHOWN[s] for s in body["scopes"]}:
                return 422, {"error": {"code": "consent_text_unknown"}}
            return 200, {"screen": "narrative"}
        if path == "/sessions/S/consent/withdraw":
            return 200, {"screen": "done"}
        if path == "/tts":
            return (
                (self.tts_status, {"clip_url": "/api/v1/clips/x"})
                if self.tts_status == 200
                else (self.tts_status, None)
            )
        return 404, None

    def fetch(self, url: str) -> tuple[int, str, bytes]:
        return 200, self.content_type, self.clip


@pytest.fixture
def socket_said() -> Iterator[Any]:
    servers: list[SpeechSocket] = []

    def start(said: list[dict[str, Any]]) -> SpeechSocket:
        server = SpeechSocket(said).__enter__()
        servers.append(server)
        return server

    yield start
    for server in servers:
        server.__exit__()


def test_the_sentence_comes_back_through_the_speech_socket(socket_said) -> None:
    said = [
        {"type": "partial", "text": "üç gün"},
        {"type": "final", "text": "Üç gündür BAŞIM ağrıyor,"},
        {"type": "final", "text": "ve biraz ateşim var"},
    ]
    socket = socket_said(said)
    booth = FakeBooth(f"http://127.0.0.1:{socket.port}", _wav())
    assert voice_check.round_trip(booth, "99000000000", stand_in=False) == "ok"
    consent = next(b for m, p, b in booth.calls if p == "/sessions/S/consent")
    assert "voice_recording" in consent["scopes"]
    assert consent["terms_version"] == "kvkk-aydinlatma-v2" and consent["text_sha256"] == SHOWN
    start = next(b for m, p, b in booth.calls if p == "/booth/sessions")
    assert start["mode"] == "voice"
    # 12-24 review: the check's own visit is closed when it is done, never left open on the row.
    assert booth.calls[-1] == (
        "POST",
        "/sessions/S/consent/withdraw",
        {"scopes": list(voice_check.VOICE_SCOPES)},
    )
    # 0.5 s of stereo 22.05 kHz became 16 kHz mono, plus a second of silence
    assert abs(socket.received - (8000 + 16000) * 2) <= 3200
    assert socket.cookie == "onvizit_booth=t0k"


def test_a_transcript_of_something_else_or_nothing_fails_and_the_stand_in_only_needs_words(
    socket_said,
) -> None:
    other = socket_said([{"type": "final", "text": "hava bugün güzel"}])
    booth = FakeBooth(f"http://127.0.0.1:{other.port}", _wav())
    assert voice_check.round_trip(booth, "99000000000", stand_in=False) == "mismatch:0%"
    assert voice_check.round_trip(booth, "99000000000", stand_in=True) == "stand_in"
    silent = socket_said([])
    booth = FakeBooth(f"http://127.0.0.1:{silent.port}", _wav())
    assert voice_check.round_trip(booth, "99000000000", stand_in=True) == "no_transcript"
    broken = socket_said([{"type": "error", "code": "stt_unavailable"}])
    booth = FakeBooth(f"http://127.0.0.1:{broken.port}", _wav())
    assert voice_check.round_trip(booth, "99000000000", stand_in=False) == "stt:stt_unavailable"


def test_where_it_stops_before_the_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    assert (
        voice_check.round_trip(FakeBooth("http://127.0.0.1:9", _wav(), tts_status=503), "1", stand_in=False)
        == "tts_503"
    )
    monkeypatch.setattr(voice_check, "ffmpeg_pcm16", lambda _data: None)
    mp3 = FakeBooth("http://127.0.0.1:9", b"ID3 not a wav", content_type="audio/mpeg")
    assert voice_check.round_trip(mp3, "1", stand_in=False) == "no_decoder:audio/mpeg"


def test_words_fold_turkish_case_and_punctuation() -> None:
    assert voice_check.words("İSTANBUL'da Işık, ılık.") == ["istanbul", "da", "işik", "ilik"]
    assert voice_check.overlap(voice_check.PHRASE, "üç gündür başım ağrıyor") == pytest.approx(4 / 8)
    mono = voice_check.wav_pcm16(_wav(seconds=1.0, rate=16000, channels=1))
    assert len(mono) == 32000
    with pytest.raises(ValueError):
        voice_check.wav_pcm16(b"not a wav")


def test_a_visit_the_pod_gives_back_is_never_used_for_the_check() -> None:
    """12-24 review: the check opens its own visit; a start that comes back ``resumed`` (the patient's open
    visit) stops there, with no consent and no speech in it."""
    booth = FakeBooth("http://127.0.0.1:9", _wav())
    booth.resumed = True
    assert voice_check.round_trip(booth, "99000000000", stand_in=False) == "start:resumed_open_visit"
    assert [p for _m, p, _b in booth.calls] == ["/booth/lookup", "/booth/sessions"]
