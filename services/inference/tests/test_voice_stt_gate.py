"""Mic fix (pod, 24 Dec): the gate in front of a request/response endpoint follows the room.

The pod's booth showed it heard the patient (its meter, Viva's nod, the hearing hint) while the speech
endpoint got nothing and nothing failed: the gate's fixed level, about -36 dBFS, let a quiet voice through to
no one. The level is now ``stt.gate_margin_db`` over the room's noise floor, between -60 and -36 dBFS; a voice
under it is counted and told to a hearing booth; a failure of the relay's own tasks is logged and counted.
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import random
import struct

import pytest
from onvizit_devtools.server import StubServer
from onvizit_devtools.stt import TRANSCRIPTIONS_PATH, SttStub
from onvizit_inference.voice.adapters.http_stt import HttpSttSession
from onvizit_inference.voice.stt import GATE_CEILING_DBFS, GATE_FLOOR_DBFS, SilenceGate, level_dbfs
from starlette.websockets import WebSocketDisconnect

from tests.conftest import AUTH, medlog_bodies

FRAME = 682  # one block of the booth: 1024 samples at 48 kHz, resampled to 16 kHz
_rng = random.Random(24)  # noqa: S311 - test noise, not a secret


def noise(dbfs: float, frames: int) -> list[bytes]:
    """Room noise (gaussian) at an RMS of ``dbfs``."""
    sigma = 32768 * 10 ** (dbfs / 20)
    out = []
    for _ in range(frames):
        out.append(
            b"".join(
                struct.pack("<h", max(-32768, min(32767, round(_rng.gauss(0, sigma)))))
                for _ in range(FRAME // 2)
            )
        )
    return out


def voice(dbfs: float, seconds: float = 1.2, room: float | None = None) -> list[bytes]:
    """A voiced tone (220 Hz) at an RMS of ``dbfs``, over the room's noise when given."""
    amp = 32768 * 10 ** (dbfs / 20) * math.sqrt(2)
    n = round(seconds * 16000)
    sigma = 0.0 if room is None else 32768 * 10 ** (room / 20)
    pcm = b"".join(
        struct.pack(
            "<h",
            max(
                -32768,
                min(
                    32767,
                    round(
                        amp * math.sin(2 * math.pi * 220 * i / 16000) + (_rng.gauss(0, sigma) if sigma else 0)
                    ),
                ),
            ),
        )
        for i in range(n)
    )
    return [pcm[i : i + FRAME] for i in range(0, len(pcm) - FRAME + 1, FRAME)]


@pytest.fixture
def stt_stub():
    with StubServer(SttStub()) as server:
        yield server


@pytest.fixture
def relay(make_client, router, stt_stub):
    router.route(host="127.0.0.1").pass_through()

    def make(**overrides):
        settings = {
            "stt_adapter": "http",
            "stt_url": stt_stub.base_url + TRANSCRIPTIONS_PATH,
            "stt_wire": "multipart",
            "stt_silence_commit_ms": 700,
        }
        return make_client(**{**settings, **overrides})

    return make


def _turns(ws, level: float, room: float, turns: int = 3) -> None:
    for _ in range(turns):
        for f in noise(room, 25) + voice(level, room=room) + noise(room, 40):
            ws.send_bytes(f)


def _drain(ws) -> list[dict]:
    got = []
    ws.send_text(json.dumps({"type": "end"}))
    with contextlib.suppress(WebSocketDisconnect):  # the relay closes after the last final
        while True:
            got.append(json.loads(ws.receive_text()))
    return got


# --- the gate ----------------------------------------------------------------------------------------------


def test_the_level_follows_the_room_between_its_floor_and_its_ceiling():
    quiet = SilenceGate(700, margin_db=9.0)
    for f in noise(-80, 100):
        quiet.feed(f)
    assert quiet.level_dbfs == pytest.approx(GATE_FLOOR_DBFS)  # a silent room: never under -60
    room = SilenceGate(700, margin_db=9.0)
    for f in noise(-55, 150):
        room.feed(f)
    assert room.noise_dbfs == pytest.approx(-55, abs=1.5)
    assert room.level_dbfs == pytest.approx(-46, abs=1.5)
    loud = SilenceGate(700, margin_db=9.0)
    for f in noise(-38, 600):
        loud.feed(f)
    assert loud.level_dbfs == pytest.approx(GATE_CEILING_DBFS)  # a loud room: no worse than the old level
    assert GATE_CEILING_DBFS == pytest.approx(-36.3, abs=0.05)


def test_a_patient_speaking_for_seconds_does_not_become_the_room():
    gate = SilenceGate(700, margin_db=9.0)
    for f in noise(-62, 100):
        gate.feed(f)
    before = gate.noise_dbfs
    for f in voice(-40, seconds=2.5, room=-62):
        gate.feed(f)
    assert gate.noise_dbfs - before < 3  # the room's floor is the quietest moment of the last 3 s


def test_without_a_margin_the_gate_is_the_old_fixed_one():
    gate = SilenceGate(700)
    assert gate.level_dbfs == pytest.approx(GATE_CEILING_DBFS)
    assert level_dbfs(b"\x00" * 640) == -100.0


# --- the relay ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize("level", [-42.0, -48.0])
def test_a_quiet_patient_in_a_quiet_room_is_transcribed(relay, stt_stub, level):
    """The pod's case: a voice of -42 dBFS (about where the fixed gate stopped) over a -62 dBFS room."""
    with relay().websocket_connect("/internal/stt/s-q", headers=AUTH) as ws:
        _turns(ws, level, -62)
        got = _drain(ws)
    assert [m["type"] for m in got].count("final") == 3
    assert len(stt_stub.stub.received) == 3


def test_room_noise_alone_is_never_posted(relay, stt_stub):
    with relay().websocket_connect("/internal/stt/s-n", headers=AUTH) as ws:
        for f in noise(-50, 400):
            ws.send_bytes(f)
        got = _drain(ws)
    assert got == [] and stt_stub.stub.received == []


def test_a_voice_under_the_level_is_counted_and_told_to_a_hearing_booth(relay, stt_stub, router):
    """With the margin at its top (30 dB) the level stays at the ceiling: a -42 dBFS voice is under it."""
    client = relay(stt_gate_margin_db=30.0)
    with client.websocket_connect("/internal/stt/s-m", headers=AUTH) as ws:
        ws.send_text(json.dumps({"type": "hearing", "on": True}))
        _turns(ws, -42, -62, turns=2)
        heard = [json.loads(ws.receive_text()), json.loads(ws.receive_text())]
        got = _drain(ws)
    assert stt_stub.stub.received == [] and not [m for m in got if m["type"] == "final"]
    for event in heard:
        assert event["type"] == "hearing" and event["utterance"] == -1
        assert event["distance"] == "far" and event["reason"] == "quiet" and event["quality"] == "poor"
    metrics = client.get("/metrics").text
    assert "onvizit_inference_stt_gate_missed_total 2.0" in metrics
    dropped = next(
        line
        for line in metrics.splitlines()
        if line.startswith("onvizit_inference_stt_gate_dropped_seconds_total ")
    )
    assert float(dropped.split()[-1]) >= 2.0  # two voices of 1.2 s
    record = [r for r in medlog_bodies(router) if r["lane"] == "stt"][-1]
    assert record["outcome"] == "ok"


def test_a_booth_that_does_not_ask_for_hearing_gets_nothing_new(relay, stt_stub):
    client = relay(stt_gate_margin_db=30.0)
    with client.websocket_connect("/internal/stt/s-m2", headers=AUTH) as ws:
        _turns(ws, -42, -62, turns=1)
        got = _drain(ws)
    assert got == []
    assert "onvizit_inference_stt_gate_missed_total 1.0" in client.get("/metrics").text


def test_the_margin_is_a_live_setting(relay):
    from types import SimpleNamespace

    from onvizit_inference.runtime_settings import apply_settings, parse

    client = relay()
    assert client.app.state.services.relay.gate_margin_db == 9.0
    good, bad = parse({"stt.gate_margin_db": 15, "stt.silence_commit_ms": 700})
    assert good["stt.gate_margin_db"] == 15 and not bad
    assert parse({"stt.gate_margin_db": 2})[1] == ["stt.gate_margin_db"]
    assert parse({"stt.gate_margin_db": 31})[1] == ["stt.gate_margin_db"]
    target = SimpleNamespace(silence_commit_ms=700, gate_margin_db=9.0)
    gateway = SimpleNamespace(set_queue_timeouts=lambda **kw: None)
    apply_settings(good, gateway=gateway, relay=target, live=SimpleNamespace(), icd=SimpleNamespace(live={}))
    assert target.gate_margin_db == 15.0


def test_a_failure_of_the_relays_own_reading_is_logged_counted_and_recorded(
    relay, router, monkeypatch, caplog
):
    caplog.set_level(logging.WARNING)

    async def broken(self, pcm16: bytes) -> None:
        raise ValueError("boom")

    monkeypatch.setattr(HttpSttSession, "send", broken)
    client = relay()
    with client.websocket_connect("/internal/stt/s-e", headers=AUTH) as ws:
        _turns(ws, -30, -62, turns=1)
        _drain(ws)
    assert 'onvizit_inference_stt_relay_errors_total{stage="reader"} 1.0' in client.get("/metrics").text
    assert "stt_relay_task_failed stage=reader error=ValueError" in caplog.text
    assert "boom" not in caplog.text
    record = [r for r in medlog_bodies(router) if r["lane"] == "stt"][-1]
    assert record["outcome"] == "error"
