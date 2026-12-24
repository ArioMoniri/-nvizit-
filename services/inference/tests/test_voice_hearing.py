"""The hearing service of the STT lane (voice/hearing.py): numbers measured on synthetic audio of known
level, SNR and clipping; the verdict under the ``hearing.*`` thresholds; the ``hearing`` event on the STT
socket for a client that asks for it (and none for one that does not); interim transcripts."""

from __future__ import annotations

import asyncio
import json
import math
import random
import struct
from types import SimpleNamespace

import httpx
import pytest
from onvizit_devtools.audio import tone_pcm
from onvizit_devtools.server import StubServer
from onvizit_devtools.stt import DEFAULT_TRANSCRIPT, TRANSCRIPTIONS_PATH, SttStub
from onvizit_inference.metrics import Metrics
from onvizit_inference.runtime_settings import apply_settings, parse
from onvizit_inference.voice.adapters.base import SttEvent
from onvizit_inference.voice.adapters.http_stt import confidence_of_answer, parse_answer
from onvizit_inference.voice.hearing import (
    HearingMeter,
    HearingThresholds,
    UtteranceQuality,
    assess,
    confidence_of,
)
from onvizit_inference.voice.stt import HearingState, SttRelay

from tests.conftest import AUTH
from tests.test_runtime_settings import _targets

RATE = 16000
FULL = 32767


def _pcm(samples: list[float]) -> bytes:
    return b"".join(struct.pack("<h", max(-32768, min(FULL, round(v)))) for v in samples)


def _noise(seconds: float, dbfs: float, seed: int = 7) -> list[float]:
    """White Gaussian noise whose RMS is ``dbfs``."""
    rng = random.Random(seed)  # noqa: S311 - reproducible test noise, not a secret
    sigma = 32768 * 10 ** (dbfs / 20)
    return [rng.gauss(0.0, sigma) for _ in range(round(seconds * RATE))]


def _sine(seconds: float, dbfs: float, hz: float = 220.0) -> list[float]:
    """A sine whose RMS is ``dbfs`` (its peak is 3 dB higher)."""
    amp = 32768 * 10 ** (dbfs / 20) * math.sqrt(2)
    return [amp * math.sin(2 * math.pi * hz * i / RATE) for i in range(round(seconds * RATE))]


def _mix(*parts: list[float]) -> list[float]:
    return [sum(v) for v in zip(*parts, strict=True)]


def _measure(audio: list[float]) -> UtteranceQuality | None:
    meter = HearingMeter()
    meter.feed(_pcm(audio))
    return meter.take()


def _speech_over_noise(snr_db: float, speech_dbfs: float = -24.0) -> list[float]:
    """One second of the room, then two seconds of a voice ``snr_db`` over it, then the room again."""
    noise_db = speech_dbfs - snr_db
    room = _noise(1.0, noise_db, seed=1)
    voice = _mix(_sine(2.0, speech_dbfs), _noise(2.0, noise_db, seed=2))
    return room + voice + _noise(0.5, noise_db, seed=3)


# --- the numbers, on audio of known level, SNR and clipping -----------------------------------------


@pytest.mark.parametrize("snr", [30.0, 20.0, 10.0])
def test_snr_and_level_are_measured_within_two_db(snr):
    q = _measure(_speech_over_noise(snr))
    assert q is not None
    assert q.snr_db == pytest.approx(snr, abs=2.0)
    assert q.noise_dbfs == pytest.approx(-24.0 - snr, abs=2.0)
    # The level is of the speech windows: the voice and the room under it.
    assert q.rms_dbfs == pytest.approx(10 * math.log10(10 ** (-2.4) + 10 ** ((-24.0 - snr) / 10)), abs=1.0)
    assert q.clipping_pct == 0.0
    assert q.speech_ratio >= 0.95
    assert 1900 <= q.speech_ms <= 2200


def test_clipping_is_the_share_of_samples_at_full_scale():
    # A sine driven 6 dB past full scale is cut flat for a third of every period.
    loud = [max(-FULL, min(FULL, v)) for v in _sine(1.0, 3.0)]
    q = _measure(_noise(0.5, -60.0) + loud + _noise(0.3, -60.0))
    assert q is not None
    assert 25.0 <= q.clipping_pct <= 45.0
    verdict = assess(q, HearingThresholds())
    assert (verdict.quality, verdict.distance, verdict.reason) == ("poor", "close", "clipped")


def test_silence_and_hiss_are_not_speech():
    assert _measure([0.0] * RATE) is None
    # Broadband hiss crosses zero on about every other sample: not a voice, however loud.
    assert _measure(_noise(2.0, -20.0)) is None


def test_a_voice_that_keeps_dropping_out_is_choppy():
    on, off = _sine(0.12, -24.0), [0.0] * round(0.3 * RATE)
    q = _measure(off + (on + off) * 6)
    assert q is not None
    assert q.speech_ratio < 0.35
    assert assess(q, HearingThresholds()).reason == "choppy"


@pytest.mark.parametrize("snr", [32.0, 20.0])
def test_a_long_answer_with_its_commas_and_breaths_is_not_choppy(snr):
    """C-SIM finding 1: a well-said answer of 12+ words, phrases with comma pauses between them, came out
    "poor / choppy" on the pod. Its pauses after phrases no longer count against it."""
    noise_db = -24.0 - snr
    phrase = lambda n: _mix(_sine(1.1, -24.0), _noise(1.1, noise_db, seed=10 + n))  # noqa: E731
    pause = lambda n, s: _noise(s, noise_db, seed=20 + n)  # noqa: E731
    audio = pause(0, 1.0) + phrase(1) + pause(1, 0.45) + phrase(2) + pause(2, 0.6) + phrase(3)
    audio += pause(3, 0.35) + phrase(4) + pause(4, 0.5)
    q = _measure(audio)
    assert q is not None
    assert q.speech_ratio >= 0.9
    assert assess(q, HearingThresholds()).quality == "good"


def _phrases(snr_db: float, *, phrases: int = 4, words: int = 3, pause_s: float = 0.9) -> list[float]:
    """A long answer said in phrases over a room ``snr_db`` under it: words of 160 ms of voice with 140 ms
    between them (the consonants the gate does not take), and a pause after each phrase (a comma)."""
    noise_db = -24.0 - snr_db
    audio = _noise(0.5, noise_db, seed=11)
    for p in range(phrases):
        for w in range(words):
            audio += _mix(_sine(0.16, -24.0), _noise(0.16, noise_db, seed=100 + 10 * p + w))
            if w < words - 1:
                audio += _noise(0.14, noise_db, seed=200 + 10 * p + w)
        if p < phrases - 1:
            audio += _noise(pause_s, noise_db, seed=300 + p)
    return audio + _noise(0.5, noise_db, seed=12)


@pytest.mark.parametrize("snr", [20.0, 32.0])
def test_a_long_answer_with_comma_pauses_is_not_choppy(snr):
    """C-SIM finding 1: 12 words in four phrases, three comma pauses of 0.9 s. Counting the pauses, a third of
    the span is voice and the verdict was "choppy"; the pauses between phrases are left out of the span."""
    q = _measure(_phrases(snr))
    assert q is not None
    assert q.speech_ratio >= 0.5
    assert assess(q, HearingThresholds()).reason == "ok"


def test_a_voice_that_breaks_up_inside_a_phrase_stays_choppy():
    """The pause rule needs a phrase before the gap: short bursts with long gaps are still the voice
    breaking up, with or without a room under them."""
    on, off = _mix(_sine(0.1, -24.0), _noise(0.1, -44.0, seed=5)), _noise(0.35, -44.0, seed=6)
    q = _measure(_noise(0.5, -44.0, seed=4) + (on + off) * 10)
    assert q is not None
    assert q.speech_ratio < 0.35
    assert assess(q, HearingThresholds()).reason == "choppy"


def test_the_floor_follows_a_room_that_got_louder():
    # A fan switched on during speech: the floor is re-anchored, not taken for ten seconds of speech.
    meter = HearingMeter()
    meter.feed(_pcm(_noise(0.5, -70.0)))
    meter.feed(_pcm(_sine(11.0, -40.0)))
    assert meter.noise_dbfs > -50.0


# --- the verdict -------------------------------------------------------------------------------------


def _q(**kw) -> UtteranceQuality:
    base = dict(
        duration_ms=2000,
        speech_ms=1800,
        rms_dbfs=-24.0,
        noise_dbfs=-50.0,
        snr_db=26.0,
        clipping_pct=0.0,
        speech_ratio=0.9,
        confidence=0.9,
    )
    return UtteranceQuality(**{**base, **kw})


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({}, ("good", "good", "ok")),
        ({"rms_dbfs": -50.0, "snr_db": 25.0}, ("poor", "far", "quiet")),
        ({"rms_dbfs": -30.0, "snr_db": 6.0}, ("poor", "far", "noisy")),
        ({"rms_dbfs": -20.0, "snr_db": 6.0}, ("poor", "good", "noisy")),
        ({"rms_dbfs": -4.0}, ("poor", "close", "loud")),
        ({"clipping_pct": 3.0}, ("poor", "close", "clipped")),
        ({"confidence": 0.3}, ("poor", "good", "low_confidence")),
        ({"confidence": None}, ("good", "good", "ok")),
    ],
)
def test_the_verdict_reads_level_snr_clipping_and_confidence(changes, expected):
    v = assess(_q(**changes), HearingThresholds())
    assert (v.quality, v.distance, v.reason) == expected


def test_thresholds_are_the_settings():
    q = _q(snr_db=15.0)
    assert assess(q, HearingThresholds()).quality == "good"
    assert assess(q, HearingThresholds(min_snr_db=18.0)).reason == "noisy"


def test_confidence_from_the_answer_or_the_words():
    assert confidence_of_answer({"text": "x", "confidence": 0.8}) == 0.8
    verbose = {"text": "x", "segments": [{"avg_logprob": -0.1}, {"avg_logprob": -0.3}]}
    assert confidence_of_answer(verbose) == pytest.approx(math.exp(-0.2), abs=0.001)
    assert confidence_of_answer({"text": "x"}) is None
    assert confidence_of([{"w": "a", "p": 0.5}, {"w": "b", "p": 0.7}, {"w": "c"}]) == pytest.approx(0.6)
    assert confidence_of([{"w": "a"}]) is None
    resp = httpx.Response(200, json={"text": "evet", "segments": [{"text": "evet", "avg_logprob": -0.05}]})
    assert parse_answer(resp)[-1].confidence == pytest.approx(math.exp(-0.05), abs=0.001)


def test_a_failed_utterance_does_not_shift_the_numbers_onto_the_next_final():
    h = HearingState(on=True)
    first, second = _q(rms_dbfs=-30.0), _q(rms_dbfs=-20.0)
    h.pending = {0: first, 1: second}
    h.failed = {0}
    assert h.next_pending() == (1, second)
    assert h.next_pending() is None


# --- the settings ------------------------------------------------------------------------------------


async def test_hearing_settings_parse_and_apply():
    good, bad = parse({"hearing.min_snr_db": 15, "hearing.quiet_dbfs": -10.0, "hearing.interim_ms": 2000})
    assert good == {"hearing.min_snr_db": 15, "hearing.interim_ms": 2000}
    assert bad == ["hearing.quiet_dbfs"]
    relay = SimpleNamespace(silence_commit_ms=700, hearing=HearingThresholds(), interim_ms=0)
    async with httpx.AsyncClient() as client:
        gateway = _targets(client).gateway
        apply_settings({**good, "hearing.min_confidence": 0.7}, gateway=gateway, relay=relay, live=None)
    assert relay.hearing.min_snr_db == 15.0 and relay.hearing.min_confidence == 0.7
    assert relay.hearing.quiet_dbfs == HearingThresholds().quiet_dbfs
    assert relay.interim_ms == 2000


# --- on the STT socket -------------------------------------------------------------------------------

FRAME = 640
QUIET = b"\x00" * FRAME
SPEECH = [tone_pcm(0.5)[i : i + FRAME] for i in range(0, 16000, FRAME)]


@pytest.fixture
def stt_stub():
    with StubServer(SttStub()) as server:
        yield server


@pytest.fixture
def relay_client(make_client, router, stt_stub):
    router.route(host="127.0.0.1").pass_through()
    return make_client(
        stt_adapter="http",
        stt_url=stt_stub.base_url + TRANSCRIPTIONS_PATH,
        stt_wire="multipart",
        stt_silence_commit_ms=700,
    )


def _say(ws) -> None:
    for frame in [QUIET] * 10 + SPEECH + [QUIET] * 40:
        ws.send_bytes(frame)


def test_a_client_that_asks_gets_a_hearing_event_after_each_final(relay_client):
    with relay_client.websocket_connect("/internal/stt/s-1", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "hearing", "on": True}))
        _say(ws)
        final = json.loads(ws.receive_text())
        heard = json.loads(ws.receive_text())
        ws.send_text(json.dumps({"type": "end"}))
    assert final["type"] == "final" and final["text"] == DEFAULT_TRANSCRIPT
    assert heard["type"] == "hearing" and heard["stt_run_id"] == final["stt_run_id"]
    assert heard["utterance"] == 0
    # The tone is 6000 peak: −17.8 dBFS RMS over digital silence.
    assert heard["rms_dbfs"] == pytest.approx(-17.8, abs=0.5)
    assert heard["snr_db"] == 60.0 and heard["clipping_pct"] == 0.0
    assert (heard["quality"], heard["distance"], heard["reason"]) == ("good", "good", "ok")
    assert heard["confidence"] is None  # the stand-in states none
    assert set(heard) == {
        "type",
        "stt_run_id",
        "utterance",
        "rms_dbfs",
        "noise_dbfs",
        "snr_db",
        "clipping_pct",
        "speech_ratio",
        "speech_ms",
        "confidence",
        "quality",
        "distance",
        "reason",
    }
    metrics = relay_client.get("/metrics").text
    assert 'onvizit_inference_stt_hearing_total{reason="ok",result="good"} 1.0' in metrics


def test_a_client_that_does_not_ask_gets_the_protocol_unchanged(relay_client):
    with relay_client.websocket_connect("/internal/stt/s-1", headers=AUTH) as ws:
        _say(ws)
        first = json.loads(ws.receive_text())
        _say(ws)
        second = json.loads(ws.receive_text())
        ws.send_text(json.dumps({"type": "end"}))
    assert [first["type"], second["type"]] == ["final", "final"]


# --- interim transcripts of a request/response endpoint ----------------------------------------------


class _Clock:
    """Virtual time for the relay tests: it moves only when the test feeds a 20 ms frame (or waits one), so
    the endpoint's service times and the booth's frames share one clock and no wall-clock timing enters."""

    def __init__(self) -> None:
        self.now = 0.0
        self._waiters: list[tuple[float, asyncio.Future[None]]] = []

    async def until(self, at: float) -> None:
        if at <= self.now:
            return
        fut: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiters.append((at, fut))
        await fut

    async def advance(self, dt: float) -> None:
        self.now = round(self.now + dt, 6)
        due = [w for w in self._waiters if w[0] <= self.now]
        self._waiters = [w for w in self._waiters if w[0] > self.now]
        for _, fut in due:
            if not fut.done():
                fut.set_result(None)
        await _settle()


async def _settle() -> None:
    """Let every task that can run, run (the relay takes a frame, a request starts or ends)."""
    for _ in range(50):
        await asyncio.sleep(0)


class _Upstream:
    """A request/response endpoint: ``base_s`` + ``rtf`` × audio seconds per request, on the test's virtual
    clock; ``serial`` endpoints take one request at a time (a single model worker), others any number at once.
    Each request's call time and start time are kept, so a final queued behind an interim shows as such."""

    name = "http"
    streaming = False

    def __init__(self, *, base_s: float, rtf: float, serial: bool, clock: _Clock) -> None:
        self.base_s, self.rtf, self.clock = base_s, rtf, clock
        self.lock = asyncio.Lock() if serial else None
        self.requests = 0
        #: (seconds of audio, called at, started at, done at), in virtual seconds.
        self.log: list[tuple[float, float, float, float]] = []

    def service_s(self, seconds: float) -> float:
        return self.base_s + self.rtf * seconds

    async def transcribe(self, wav: bytes, language: str) -> list[SttEvent]:
        self.requests += 1
        seconds = (len(wav) - 44) / (2 * RATE)
        called = self.clock.now

        async def work() -> float:
            started = self.clock.now
            await self.clock.until(started + self.service_s(seconds))
            return started

        if self.lock is None:
            started = await work()
        else:
            async with self.lock:
                started = await work()
        self.log.append((seconds, called, started, self.clock.now))
        return [SttEvent(type="final", text=f"{seconds:.1f}")]

    @property
    def configured(self) -> bool:
        return True

    def session(self, *, language: str, sample_rate: int = RATE):
        from onvizit_inference.voice.adapters.http_stt import HttpSttSession

        return HttpSttSession(self, language, sample_rate)  # type: ignore[arg-type]


class _Socket:
    """The booth side of the relay's socket, on the test's virtual clock."""

    def __init__(self, clock: _Clock) -> None:
        self.clock = clock
        self.inbox: asyncio.Queue[dict] = asyncio.Queue()
        self.outbox: list[tuple[float, dict]] = []

    async def accept(self) -> None:
        return None

    async def receive(self) -> dict:
        return await self.inbox.get()

    async def send_text(self, text: str) -> None:
        self.outbox.append((self.clock.now, json.loads(text)))

    async def close(self) -> None:
        return None


async def _run(*, interim_ms: int, serial: bool, speech_s: float = 6.0):
    clock = _Clock()
    upstream = _Upstream(base_s=0.25, rtf=0.1, serial=serial, clock=clock)

    async def record(_: object) -> None:
        return None

    relay = SttRelay(
        adapter=upstream,  # type: ignore[arg-type]
        model_id="http",
        language="tr",
        metrics=Metrics(),
        record=record,
        silence_commit_ms=700,
        interim_ms=interim_ms,
    )
    sock = _Socket(clock)
    task = asyncio.create_task(relay.serve(sock, "s-1"))  # type: ignore[arg-type]
    await _settle()
    loud = tone_pcm(0.02)
    frames = [QUIET] * 5 + [loud] * round(speech_s / 0.02) + [QUIET] * 45
    spoken_end = 0.0
    for n, frame in enumerate(frames):
        await sock.inbox.put({"type": "websocket.receive", "bytes": frame})
        await clock.advance(0.02)
        if n == 5 + round(speech_s / 0.02) - 1:
            spoken_end = clock.now
    for _ in range(400):
        if any(m["type"] == "final" for _, m in sock.outbox):
            break
        await clock.advance(0.02)
    await sock.inbox.put({"type": "websocket.receive", "text": json.dumps({"type": "end"})})
    await asyncio.wait_for(task, 5)
    final_at = next(t for t, m in sock.outbox if m["type"] == "final")
    partials = [t for t, m in sock.outbox if m["type"] == "partial"]
    # The final is the request of the whole utterance: the longest audio (an interim has the audio so far).
    final_req = max(upstream.log, key=lambda r: r[0])
    return {
        "final_after_speech_s": round(final_at - spoken_end, 6),
        "partials": len(partials),
        "requests": upstream.requests,
        "final_queued_s": round(final_req[2] - final_req[1], 6),
        "final_service_s": upstream.service_s(final_req[0]),
    }


async def test_interim_transcripts_arrive_while_speaking_and_the_final_replaces_them():
    off = await _run(interim_ms=0, serial=False)
    on = await _run(interim_ms=2000, serial=False)
    assert off["partials"] == 0 and off["requests"] == 1
    assert on["partials"] >= 2 and on["requests"] >= 3
    # A parallel endpoint: the final is not held up by the interim requests.
    assert on["final_after_speech_s"] == pytest.approx(off["final_after_speech_s"], abs=0.35)


async def test_on_a_one_worker_endpoint_interim_requests_cost_final_latency():
    # The pod's STT answers one request at a time: an interim in flight when the utterance ends
    # delays its final. This is why ``hearing.interim_ms`` is off by default (docs/speech-adapters.md).
    # On the virtual clock (no wall-clock timing): with interim requests the final waits for the worker
    # behind the interim in flight, and comes that much later; without them it never waits.
    off = await _run(interim_ms=0, serial=True)
    on = await _run(interim_ms=2000, serial=True)
    assert on["partials"] >= 1
    assert off["final_queued_s"] == 0
    assert on["final_queued_s"] > 0
    assert on["final_after_speech_s"] >= on["final_queued_s"] + on["final_service_s"]
    assert on["final_after_speech_s"] > off["final_after_speech_s"]
