"""The STT relay in front of a request/response endpoint: it buffers the utterance, commits on a pause, on
the client's ``commit`` or on ``end``, and sends one ``final`` per utterance. The booth protocol is the
one of ``test_voice_stt.py``."""

from __future__ import annotations

import json
import logging
import time

import pytest
from onvizit_devtools.audio import tone_pcm
from onvizit_devtools.server import StubServer
from onvizit_devtools.stt import DEFAULT_TRANSCRIPT, TRANSCRIPTIONS_PATH, SttStub
from onvizit_inference.voice.adapters.base import pcm16_wav
from onvizit_inference.voice.stt import SilenceGate

from tests.conftest import AUTH, medlog_bodies


@pytest.fixture
def stt_stub():
    with StubServer(SttStub()) as server:
        yield server


FRAME = 640  # 20 ms of PCM16 at 16 kHz
QUIET = b"\x00" * FRAME
TRANSCRIPT = "üç gündür başım ağrıyor"


def frames(pcm: bytes) -> list[bytes]:
    return [pcm[i : i + FRAME] for i in range(0, len(pcm), FRAME)]


SPEECH = frames(tone_pcm(0.5))  # 25 loud frames


@pytest.fixture
def relay_client(make_client, router, stt_stub):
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


def say(ws, *, lead: int = 10, tail: int = 40) -> None:
    for frame in [QUIET] * lead + SPEECH + [QUIET] * tail:
        ws.send_bytes(frame)


def test_pause_commits_the_buffered_utterance_and_gives_one_final(relay_client, stt_stub, router, caplog):
    caplog.set_level(logging.DEBUG)
    # What must reach the endpoint: the lead-in, the speech and 700 ms of the pause, as one WAV file.
    heard = b"".join([QUIET] * 10 + SPEECH + [QUIET] * 35)
    stt_stub.stub.register(pcm16_wav(heard), TRANSCRIPT)
    client = relay_client()
    with client.websocket_connect("/internal/stt/s-1", headers=AUTH) as ws:
        say(ws)
        first = json.loads(ws.receive_text())
        assert len(stt_stub.stub.received) == 1, "nothing is posted before the pause, then one request"
        say(ws, lead=0)  # always listening: the next utterance needs no button
        second = json.loads(ws.receive_text())
        ws.send_text(json.dumps({"type": "end"}))
    assert first == {"type": "final", "text": TRANSCRIPT, "words": [], "stt_run_id": first["stt_run_id"]}
    assert second["type"] == "final" and second["text"] == DEFAULT_TRANSCRIPT
    assert [r["language"] for r in stt_stub.stub.received] == ["tr", "tr"]
    record = [r for r in medlog_bodies(router) if r["lane"] == "stt"][0]
    assert record["run_id"] == first["stt_run_id"] and record["outcome"] == "ok"
    assert record["model_id"] == "http"
    assert "ağrıyor" not in json.dumps(record, ensure_ascii=False)
    assert "ağrıyor" not in caplog.text and DEFAULT_TRANSCRIPT not in caplog.text


def test_client_going_away_drops_the_utterance_in_flight(relay_client, stt_stub, router):
    stt_stub.stub.faults.slow_s = 3.0
    stt_stub.stub.faults.set("slow")
    client = relay_client()
    started = time.perf_counter()
    with client.websocket_connect("/internal/stt/s-8", headers=AUTH) as ws:
        say(ws)
    assert time.perf_counter() - started < 2.0, "nobody waits for a transcript no one will read"
    record = [r for r in medlog_bodies(router) if r["lane"] == "stt"][0]
    assert record["outcome"] == "ok"


def test_silence_alone_is_never_posted(relay_client, stt_stub):
    client = relay_client()
    with client.websocket_connect("/internal/stt/s-2", headers=AUTH) as ws:
        for _ in range(200):  # four seconds of a quiet room
            ws.send_bytes(QUIET)
        ws.send_text(json.dumps({"type": "commit"}))
        ws.send_text(json.dumps({"type": "end"}))
    assert stt_stub.stub.received == []


def test_client_commit_and_end_commit_without_waiting_for_a_pause(relay_client, stt_stub):
    client = relay_client()
    with client.websocket_connect("/internal/stt/s-3", headers=AUTH) as ws:
        for frame in SPEECH:
            ws.send_bytes(frame)
        ws.send_text(json.dumps({"type": "commit"}))
        assert json.loads(ws.receive_text())["type"] == "final"
        for frame in SPEECH:
            ws.send_bytes(frame)
        ws.send_text(json.dumps({"type": "end"}))
        assert json.loads(ws.receive_text())["type"] == "final"
    assert len(stt_stub.stub.received) == 2


def test_streaming_mode_forwards_partials_before_the_final(relay_client, stt_stub):
    heard = b"".join(SPEECH)
    stt_stub.stub.register(pcm16_wav(heard), TRANSCRIPT)
    client = relay_client(stt_mode="streaming")
    with client.websocket_connect("/internal/stt/s-4", headers=AUTH) as ws:
        for frame in SPEECH:
            ws.send_bytes(frame)
        ws.send_text(json.dumps({"type": "end"}))
        events = [json.loads(ws.receive_text()) for _ in range(len(TRANSCRIPT.split()))]
    assert [e["type"] for e in events] == ["partial", "partial", "partial", "final"]
    assert events[0]["text"] == "üç" and events[-1]["text"] == TRANSCRIPT


def test_a_failed_utterance_is_a_closed_code_and_listening_goes_on(relay_client, stt_stub):
    stt_stub.stub.faults.set("error", times=1)
    client = relay_client()
    with client.websocket_connect("/internal/stt/s-5", headers=AUTH) as ws:
        say(ws)
        error = json.loads(ws.receive_text())
        say(ws, lead=0)
        final = json.loads(ws.receive_text())
    assert error == {"type": "error", "code": "http_5xx", "stt_run_id": error["stt_run_id"]}
    assert final["type"] == "final"


def test_a_session_whose_every_utterance_failed_is_recorded_as_failed(relay_client, stt_stub, router):
    """Issue 15: the pod's STT burn (``onvizitctl slo``) reads these records; one failed utterance among
    good ones stays ``ok``, a session with no transcript at all because the provider failed does not."""
    stt_stub.stub.faults.set("error", times=5)
    client = relay_client()
    with client.websocket_connect("/internal/stt/s-8", headers=AUTH) as ws:
        say(ws)
        error = json.loads(ws.receive_text())
        ws.send_text(json.dumps({"type": "end"}))
    assert error["code"] == "http_5xx"
    (record,) = [b for b in medlog_bodies(router) if b["session_id"] == "s-8"]
    assert record["outcome"] == "upstream_error" and record["schema_valid"] is False


def test_no_endpoint_set_is_reported_at_once(make_client, router):
    client = make_client(stt_adapter="http", stt_url="")
    with client.websocket_connect("/internal/stt/s-6", headers=AUTH) as ws:
        assert json.loads(ws.receive_text())["code"] == "unreachable"


def test_in_process_adapter_hears_nothing_and_makes_nothing_up(make_client, router):
    client = make_client(stt_adapter="fake")
    with client.websocket_connect("/internal/stt/s-7", headers=AUTH) as ws:
        say(ws)
        final = json.loads(ws.receive_text())
    assert final["type"] == "final" and final["text"] == ""


def test_gate_keeps_a_short_lead_in_and_caps_a_long_utterance():
    gate = SilenceGate(silence_ms=700, max_utterance_ms=1000)
    out, commit = gate.feed(b"".join([QUIET] * 50))
    assert out == b"" and not commit and not gate.in_speech
    out, commit = gate.feed(b"".join(SPEECH))
    # 300 ms of lead-in at most, then the speech itself
    assert out == b"".join([QUIET] * 15 + SPEECH) and not commit and gate.in_speech
    out, commit = gate.feed(b"".join(SPEECH))
    assert commit and not gate.in_speech, "an utterance over the cap is committed without a pause"
    # one loud 20 ms click is not speech
    click = SilenceGate(silence_ms=700)
    assert click.feed(SPEECH[0] + QUIET * 40) == (b"", False)
    # a frame that is not a whole number of 20 ms windows: the rest waits for the next frame
    ragged = SilenceGate(silence_ms=700)
    out, _ = ragged.feed(b"".join(SPEECH)[:-2])
    assert ragged.in_speech and len(out) == 24 * FRAME
    assert ragged.flush() == SPEECH[-1][:-2]
