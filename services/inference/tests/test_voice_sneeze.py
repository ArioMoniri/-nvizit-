"""«Çok yaşayın!» (owner feature, v1.0.1): an utterance that is only a sneeze is never posted to the STT.

The detector (``voice/sneeze.py``) runs on the utterances the relay's gate cuts, as in the relay; the
sounds are synthetic and seeded (``tests/sounds.py``). Pod ground truth (2026-12-26): the hospital STT
answered ``""`` to a sneeze, so today a sneeze is silently dropped; with the booth asking for sounds it is
told instead, and never reaches the endpoint, whatever a future endpoint would make of it.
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


def test_sneezes_are_heard_as_sneezes():
    assert rate(sounds.sneeze) >= 0.95


def test_a_cough_is_rarely_taken_for_a_sneeze():
    """Most coughs are darker than a sneeze or come in a run; a bright single cough can pass (Viva then
    blesses a cough, nothing else changes). Tuned over 200 seeds: 16 of 200 (8 %); the bound leaves room."""
    assert rate(sounds.cough) <= 0.12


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


def test_a_booth_asking_for_sounds_is_told_of_a_sneeze_and_nothing_is_posted(relay, stt_stub):
    with relay.websocket_connect("/internal/stt/s-sneeze", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "sounds", "on": True}))
        _send(ws, sounds.sneeze(0))
        got = _drain(ws)
    assert [m["type"] for m in got] == ["sound"]
    assert got[0]["kind"] == "sneeze" and got[0]["stt_run_id"]
    assert stt_stub.stub.received == []
    metrics = relay.get("/metrics").text
    assert "onvizit_inference_stt_sneezes_total 1.0" in metrics


def test_speech_is_still_transcribed_and_a_cough_like_a_voice_is_posted(relay, stt_stub):
    with relay.websocket_connect("/internal/stt/s-speech", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "sounds", "on": True}))
        _send(ws, sounds.sneeze(1) + sounds.speech(7, loud=True))
        got = _drain(ws)
    assert [m["type"] for m in got if m["type"] in {"sound", "final"}] == ["sound", "final"]
    assert len(stt_stub.stub.received) == 1  # the sneeze was not posted, the words were


def test_a_booth_that_does_not_ask_gets_the_protocol_unchanged(relay, stt_stub):
    with relay.websocket_connect("/internal/stt/s-old", headers=AUTH) as ws:
        _send(ws, sounds.sneeze(0))
        got = _drain(ws)
    assert "sound" not in [m["type"] for m in got]
    assert len(stt_stub.stub.received) == 1
