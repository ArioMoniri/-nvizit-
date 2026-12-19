from __future__ import annotations

import asyncio
import base64
import json
import threading
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit

import pytest
from onvizit_inference.voice.stt import probability, upstream_url, words_from
from websockets.asyncio.server import serve

from tests.conftest import AUTH, medlog_bodies

PCM = b"\x01\x00" * 16000  # one second of PCM16 mono at 16 kHz


class Upstream:
    """Local stand-in for the ElevenLabs realtime STT WebSocket."""

    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode
        self.received: list[dict] = []
        self.path = ""
        self.headers: dict[str, str] = {}
        self.port = 0
        self._loop = asyncio.new_event_loop()
        self._ready = threading.Event()
        self._stop: asyncio.Future | None = None

    async def handler(self, ws):
        self.path = ws.request.path
        self.headers = dict(ws.request.headers)
        await ws.send(json.dumps({"message_type": "session_started", "session_id": "x"}))
        if self.mode == "error":
            await ws.send(json.dumps({"message_type": "quota_exceeded", "error": "quota"}))
            return
        async for raw in ws:
            msg = json.loads(raw)
            self.received.append(msg)
            if msg["commit"]:
                await ws.send(json.dumps({"message_type": "committed_transcript", "text": "Göğsüm ağrıyor."}))
                await ws.send(
                    json.dumps(
                        {
                            "message_type": "committed_transcript_with_timestamps",
                            "text": "Göğsüm ağrıyor.",
                            "language_code": "tr",
                            "words": [
                                {"text": "Göğsüm", "start": 0.12, "end": 0.6, "type": "word"},
                                {"text": " ", "start": 0.6, "end": 0.62, "type": "spacing"},
                                {"text": "ağrıyor.", "start": 0.62, "end": 1.1, "type": "word"},
                            ],
                        }
                    )
                )
            elif msg["audio_base_64"]:
                await ws.send(json.dumps({"message_type": "partial_transcript", "text": "Göğsüm"}))
                await ws.send("not json")

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)

        async def main():
            async with serve(self.handler, "127.0.0.1", 0) as server:
                self.port = server.sockets[0].getsockname()[1]
                self._stop = self._loop.create_future()
                self._ready.set()
                await self._stop

        self._loop.run_until_complete(main())

    @contextmanager
    def running(self):
        t = threading.Thread(target=self._run, daemon=True)
        t.start()
        self._ready.wait(5)
        try:
            yield f"ws://127.0.0.1:{self.port}/v1/speech-to-text/realtime"
        finally:
            self._loop.call_soon_threadsafe(self._stop.set_result, None)
            t.join(5)


def test_stt_relay_partial_final_and_medlog(make_client, router):
    up = Upstream()
    with up.running() as url:
        client = make_client(elevenlabs_ws_url=url)
        with client.websocket_connect("/internal/stt/s-1", headers=AUTH) as ws:
            ws.send_bytes(PCM)
            partial = json.loads(ws.receive_text())
            assert partial["type"] == "partial" and partial["text"] == "Göğsüm"
            ws.send_bytes(b"\x00")  # odd-length frame is ignored
            ws.send_text("garbage")
            ws.send_text(json.dumps({"type": "end"}))
            final = json.loads(ws.receive_text())
        assert final["type"] == "final" and final["text"] == "Göğsüm ağrıyor."
        assert final["words"] == [
            {"w": "Göğsüm", "start_ms": 120, "end_ms": 600},
            {"w": "ağrıyor.", "start_ms": 620, "end_ms": 1100},
        ]
        assert final["stt_run_id"] == partial["stt_run_id"]
    query = parse_qs(urlsplit(up.path).query)
    assert query["model_id"] == ["scribe_v2_realtime"] and query["language_code"] == ["tr"]
    assert query["audio_format"] == ["pcm_16000"] and query["include_timestamps"] == ["true"]
    assert up.headers["xi-api-key"] == "el-key"
    assert base64.b64decode(up.received[0]["audio_base_64"]) == PCM
    assert up.received[0]["sample_rate"] == 16000 and up.received[-1]["commit"] is True
    record = [r for r in medlog_bodies(router) if r["lane"] == "stt"][0]
    assert record["run_id"] == final["stt_run_id"] and record["schema_valid"] is True
    assert "ağrıyor" not in json.dumps(record, ensure_ascii=False)
    assert "onvizit_inference_stt_rtf_count 1.0" in client.get("/metrics").text


def test_stt_upstream_error_is_reported(make_client, router):
    up = Upstream(mode="error")
    with up.running() as url:
        client = make_client(elevenlabs_ws_url=url)
        with client.websocket_connect("/internal/stt/s-2", headers=AUTH) as ws:
            msg = json.loads(ws.receive_text())
        assert msg == {"type": "error", "code": "quota_exceeded", "stt_run_id": msg["stt_run_id"]}


def test_stt_refuses_unauthenticated_and_unreachable(make_client, router):
    client = make_client()
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/internal/stt/s-3") as ws:
        ws.receive_text()

    # Upstream host allowed (default ElevenLabs) but the connector fails: client gets an error event.
    async def refuse(url, headers):
        raise OSError("connection refused")

    failing = make_client(stt_connector=lambda url, headers: _Raising())
    with failing.websocket_connect("/internal/stt/s-4", headers=AUTH) as ws:
        assert json.loads(ws.receive_text())["code"] == "upstream_unavailable"
    nokey = make_client(elevenlabs_api_key="")
    with nokey.websocket_connect("/internal/stt/s-5", headers=AUTH) as ws:
        assert json.loads(ws.receive_text())["code"] == "no_api_key"


class _Raising:
    async def __aenter__(self):
        raise OSError("connection refused")

    async def __aexit__(self, *exc):
        return False


def test_words_and_url_helpers():
    assert words_from({"words": [{"text": "a", "type": "audio_event"}, {"text": "b"}]}) == [
        {"w": "b", "start_ms": None, "end_ms": None}
    ]
    # the provider's logprob becomes a probability the booth can check names and numbers with
    words = [{"text": "metformin", "logprob": -1.2}, {"text": "kullanıyorum", "logprob": 0.0}]
    assert words_from({"words": words}) == [
        {"w": "metformin", "start_ms": None, "end_ms": None, "p": 0.301},
        {"w": "kullanıyorum", "start_ms": None, "end_ms": None, "p": 1.0},
    ]
    assert probability(None) is None and probability(True) is None and probability(float("nan")) is None
    assert probability(float("-inf")) == 0.0 and probability(0.4) == 1.0
    assert upstream_url("wss://h/p", "m", "tr").startswith("wss://h/p?model_id=m&language_code=tr")


def test_stt_relay_writes_its_record_when_the_upstream_closes_slowly(make_client, router, monkeypatch):
    """The medlog record must not depend on how long the upstream takes to close (seen in CI: the
    client had gone and the handler was torn down before the record was written)."""
    from onvizit_inference.voice.adapters import elevenlabs

    real_close = elevenlabs.ElevenLabsSttSession.close

    async def slow_close(self) -> None:
        await asyncio.sleep(0.4)
        await real_close(self)

    monkeypatch.setattr(elevenlabs.ElevenLabsSttSession, "close", slow_close)
    up = Upstream()
    with up.running() as url:
        client = make_client(elevenlabs_ws_url=url)
        with client.websocket_connect("/internal/stt/s-2", headers=AUTH) as ws:
            ws.send_bytes(PCM)
            json.loads(ws.receive_text())
            ws.send_text(json.dumps({"type": "end"}))
            final = json.loads(ws.receive_text())
    records = [r for r in medlog_bodies(router) if r["lane"] == "stt"]
    assert [r["run_id"] for r in records] == [final["stt_run_id"]]
