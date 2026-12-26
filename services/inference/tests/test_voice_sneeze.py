"""«Çok yaşayın!» (owner feature, v1.0.1): a sneeze the STT heard no words in is told to the booth.

The detector (``voice/sneeze.py``) runs on the utterances the relay's gate cuts, as in the relay; the
sounds are synthetic and seeded (``tests/sounds.py``). Every utterance is still posted (orchestrator and
C-MED, #271: no audio is ever dropped, so no answer can be lost to the detector); the booth is told of a
sneeze only when the detector took the utterance for one and the endpoint's text is empty, as the hospital
STT answered every sneeze tried on the pod (2026-12-26).
"""

from __future__ import annotations

import contextlib
import json

import pytest
from onvizit_devtools.server import StubServer
from onvizit_devtools.stt import TRANSCRIPTIONS_PATH, SttStub
from onvizit_inference.voice.sneeze import SneezeDetector, SneezeVerdict
from onvizit_inference.voice.stt import SilenceGate
from starlette.websockets import WebSocketDisconnect

from tests import sounds
from tests.conftest import AUTH

SEEDS = range(60)
FRAME = 682


def verdicts(samples: list[float]) -> list[SneezeVerdict]:
    """The verdict on each utterance the gate cuts from ``samples``, with the room as the gate had it."""
    pcm = sounds.pcm16(samples)
    gate, detector, out, open_ = SilenceGate(700, margin_db=9.0), SneezeDetector(), [], False
    for i in range(0, len(pcm), 640):
        room = gate.noise_dbfs
        heard, ended = gate.feed(pcm[i : i + 640])
        if heard:
            if not open_:
                detector.reset(room)
                open_ = True
            detector.feed(heard)
        if ended:
            out.append(detector.verdict())
            open_ = False
    if open_:
        out.append(detector.verdict())
    return out


def rate(make) -> float:
    return sum(any(v.sneeze for v in verdicts(make(seed))) for seed in SEEDS) / len(SEEDS)


# --- the detector ------------------------------------------------------------------------------------------


def test_sneezes_without_a_voiced_breath_in_are_heard_as_sneezes():
    assert rate(lambda seed: sounds.sneeze(seed, inhale=False)) >= 0.9


def test_a_sneeze_after_a_voiced_haa_is_not_taken_for_one():
    """C-MED, #271: voice before the burst may be an answer; such an utterance is never blessed."""
    assert rate(lambda seed: sounds.sneeze(seed, inhale=True)) == 0


def test_a_cough_is_rarely_taken_for_a_sneeze():
    """Most coughs are darker than a sneeze, come in a run or have a voice in them; a bright single cough can
    pass (Viva then blesses a cough, nothing else changes). Over 200 seeds: 2 of 200 (1 %)."""
    assert rate(sounds.cough) <= 0.05


@pytest.mark.parametrize("syllables", [1, 2, 3])
@pytest.mark.parametrize("gap", [0.0, 0.2, 0.5])
def test_a_short_answer_just_before_a_sneeze_is_never_a_sneeze(syllables, gap):
    """«var», «evet», «hayır» said within 0.7 s before a sneeze, in one utterance: never blessed."""
    for seed in range(20):
        joined = sounds.silence(0.3) + sounds.word(seed, syllables) + sounds.silence(gap)
        joined += sounds.sneeze(seed, inhale=False)[int(0.3 * sounds.SR) :]
        assert not any(v.sneeze for v in verdicts(joined)), (seed, syllables, gap)


@pytest.mark.parametrize("name", sorted(sounds.NEGATIVES))
def test_speech_and_room_sounds_are_never_a_sneeze(name):
    assert rate(sounds.NEGATIVES[name]) == 0


def test_a_word_after_a_sneeze_makes_the_utterance_speech():
    for seed in range(10):
        rng_word = sounds.speech(100 + seed)
        joined = sounds.sneeze(seed)[: -int(0.6 * sounds.SR)] + rng_word[int(0.3 * sounds.SR) :]
        assert not any(v.sneeze for v in verdicts(joined)), seed


def test_an_empty_or_quiet_utterance_is_no_sneeze():
    detector = SneezeDetector()
    assert detector.verdict() == SneezeVerdict(False, "empty")
    detector.feed(sounds.pcm16(sounds.room(sounds._rng(1), sounds.silence(0.5), -50)))
    assert detector.verdict().reason == "quiet"


# --- the relay ---------------------------------------------------------------------------------------------


@pytest.fixture
def stt_stub():
    with StubServer(SttStub()) as server:
        yield server


@pytest.fixture
def relay(make_client, router, stt_stub):
    router.route(host="127.0.0.1").pass_through()
    return make_client(
        stt_adapter="http",
        stt_url=stt_stub.base_url + TRANSCRIPTIONS_PATH,
        stt_wire="multipart",
        stt_silence_commit_ms=700,
    )


def _send(ws, samples: list[float]) -> None:
    pcm = sounds.pcm16(samples)
    for i in range(0, len(pcm) - FRAME + 1, FRAME):
        ws.send_bytes(pcm[i : i + FRAME])


def _drain(ws) -> list[dict]:
    got = []
    ws.send_text(json.dumps({"type": "end"}))
    with contextlib.suppress(WebSocketDisconnect):
        while True:
            got.append(json.loads(ws.receive_text()))
    return got


def test_a_sneeze_the_stt_hears_nothing_in_is_posted_then_told(relay, stt_stub):
    """As on the pod: the endpoint answers a sneeze with no words. It is posted all the same."""
    stt_stub.stub.faults.set("silence")
    with relay.websocket_connect("/internal/stt/s-sneeze", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "sounds", "on": True}))
        _send(ws, sounds.sneeze(0, inhale=False))
        got = _drain(ws)
    assert [m["type"] for m in got] == ["final", "sound"]
    assert got[0]["text"] == ""
    assert got[1]["kind"] == "sneeze" and got[1]["stt_run_id"]
    assert len(stt_stub.stub.received) == 1
    assert "onvizit_inference_stt_sneezes_total 1.0" in relay.get("/metrics").text


def test_words_the_stt_hears_are_never_a_sneeze(relay, stt_stub):
    """No audio is dropped: even an utterance the detector takes for a sneeze is an answer when the endpoint
    hears words in it, and the booth is not told of a sneeze."""
    with relay.websocket_connect("/internal/stt/s-words", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "sounds", "on": True}))
        _send(ws, sounds.sneeze(0, inhale=False))
        got = _drain(ws)
    finals = [m for m in got if m["type"] == "final"]
    assert len(finals) == 1 and finals[0]["text"].strip()
    assert "sound" not in [m["type"] for m in got]
    assert len(stt_stub.stub.received) == 1


@pytest.mark.parametrize(
    ("where", "syllables"),
    [("before", 2), ("after", 2), ("after", 1)],
    ids=["evet-before", "hayir-after", "short-syllable-after"],
)
def test_a_word_within_0_7_s_of_a_sneeze_is_always_kept(relay, stt_stub, where, syllables):
    """The word and the sneeze are one utterance (a pause under the 700 ms commit): it is posted whole and its
    words come back as the answer, with no sneeze told."""
    sneeze = sounds.sneeze(3, inhale=False)[int(0.3 * sounds.SR) : -int(0.6 * sounds.SR)]
    word = sounds.word(3, syllables)
    body = word + sounds.silence(0.3) + sneeze if where == "before" else sneeze + sounds.silence(0.3) + word
    samples = sounds.room(sounds._rng(3), sounds.silence(0.3) + body + sounds.silence(0.9), -55)
    with relay.websocket_connect("/internal/stt/s-near", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "sounds", "on": True}))
        _send(ws, samples)
        got = _drain(ws)
    finals = [m for m in got if m["type"] == "final"]
    assert len(finals) == 1 and finals[0]["text"].strip()
    assert "sound" not in [m["type"] for m in got]
    assert len(stt_stub.stub.received) == 1


def test_an_empty_transcript_of_no_sneeze_is_todays_empty_final(relay, stt_stub):
    """No words heard in something that is not a sneeze (a mumble): an empty final, as before, no sound."""
    stt_stub.stub.faults.set("silence")
    with relay.websocket_connect("/internal/stt/s-mumble", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "sounds", "on": True}))
        _send(ws, sounds.speech(7, loud=True))
        got = _drain(ws)
    assert [m["type"] for m in got] == ["final"]
    assert got[0]["text"] == ""
    assert "onvizit_inference_stt_sneezes_total 0.0" in relay.get("/metrics").text


def test_a_booth_that_does_not_ask_gets_the_protocol_unchanged(relay, stt_stub):
    stt_stub.stub.faults.set("silence")
    with relay.websocket_connect("/internal/stt/s-old", headers=AUTH) as ws:
        _send(ws, sounds.sneeze(0, inhale=False))
        got = _drain(ws)
    assert [m["type"] for m in got] == ["final"]
    assert len(stt_stub.stub.received) == 1
