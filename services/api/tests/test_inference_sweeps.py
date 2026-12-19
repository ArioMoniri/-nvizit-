"""InferenceClient.red_check / context_flags (RB-23): the two sweeps never hold a session up."""

from __future__ import annotations

import asyncio
import json
import time
import uuid

import httpx

from onvizit_api.inference import InferenceClient

TEXT = "Dünden beri göğsümde baskı var."
CATALOGUE = [{"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "kind": "yes_no", "red_flag": True}]
TOPICS = [{"topic_id": "dusme", "label_tr": "Düşme öyküsü"}]


class Lanes:
    def __init__(self, delay_s: float = 0.0, status: int = 200) -> None:
        self.delay_s = delay_s
        self.status = status
        self.calls: list[tuple[str, dict]] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append((request.url.path, body))
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"code": "x"}})
        run_id = str(uuid.uuid4())
        if request.url.path == "/internal/red-check":
            span = {"start": TEXT.index("göğsümde"), "end": len(TEXT) - 1}
            items = [{"item_id": "chest_pain", "spans": [span]}]
            return httpx.Response(200, json={"items": items, "degraded": False, "run_id": run_id})
        flags = [{"topic_id": "dusme", "spans": [{"start": 0, "end": 5}]}]
        return httpx.Response(200, json={"flags": flags, "degraded": False, "run_id": run_id})


async def test_red_check_posts_the_lane_contract_and_hashes_the_text():
    lanes = Lanes()
    sid = uuid.uuid4()
    async with httpx.AsyncClient(transport=httpx.MockTransport(lanes)) as http:
        client = InferenceClient("http://inference.test", "tok", http)
        res = await client.red_check(sid, TEXT, "kardiyoloji", CATALOGUE, ["Deneme", "", "Hasta-001"])
    assert res.ok and res.lane == "extraction" and res.remote_run
    assert res.body["items"][0]["item_id"] == "chest_pain"
    path, body = lanes.calls[0]
    assert path == "/internal/red-check"
    assert body["session_id"] == str(sid) and body["text"] == TEXT and body["department"] == "kardiyoloji"
    assert body["catalogue"] == CATALOGUE and body["identifiers"] == ["Deneme", "Hasta-001"]
    assert body["ai_processing_cross_border"] is True and body["language"] == "tr"
    assert body["deadline_ms"] == client.sweep_deadline_ms
    # The MEDLOG input reference is a hash: no text, no identifier.
    assert res.input_ref.startswith("sha256:") and "göğsüm" not in res.input_ref


async def test_only_red_flag_items_travel_and_none_means_no_call():
    lanes = Lanes()
    mixed = [*CATALOGUE, {"item_id": "pain_severity", "label_tr": "Ağrının şiddeti", "kind": "scale"}]
    async with httpx.AsyncClient(transport=httpx.MockTransport(lanes)) as http:
        client = InferenceClient("http://inference.test", "tok", http)
        await client.red_check(uuid.uuid4(), TEXT, "kardiyoloji", mixed, [])
        assert [c["item_id"] for c in lanes.calls[0][1]["catalogue"]] == ["chest_pain"]
        res = await client.red_check(uuid.uuid4(), TEXT, "kardiyoloji", mixed[1:], [])
        blank = await client.red_check(uuid.uuid4(), "   ", "kardiyoloji", mixed, [])
    assert len(lanes.calls) == 1
    for skipped in (res, blank):
        assert skipped.ok and skipped.outcome == "skipped"
        assert skipped.body == {"items": [], "degraded": False}
        assert not skipped.remote_run


async def test_context_flags_posts_the_contract_and_an_empty_context_makes_no_call():
    lanes = Lanes()
    sid = uuid.uuid4()
    async with httpx.AsyncClient(transport=httpx.MockTransport(lanes)) as http:
        client = InferenceClient("http://inference.test", "tok", http, sweep_deadline_ms=1500)
        res = await client.context_flags(sid, "Düşme öyküsü var.", TOPICS, ["Deneme"])
        empty = await client.context_flags(sid, "  \n", TOPICS, ["Deneme"])
        none = await client.context_flags(sid, None, TOPICS, [])
        no_topics = await client.context_flags(sid, "Düşme öyküsü var.", [], [])
    assert res.ok and res.body["flags"][0]["topic_id"] == "dusme"
    assert len(lanes.calls) == 1
    path, body = lanes.calls[0]
    assert path == "/internal/context-flags"
    assert body == {
        "session_id": str(sid),
        "context_text": "Düşme öyküsü var.",
        "topics": TOPICS,
        "identifiers": ["Deneme"],
        "ai_processing_cross_border": True,
        "deadline_ms": 1500,
        "run_id": body["run_id"],
    }
    for skipped in (empty, none, no_topics):
        assert skipped.ok and skipped.outcome == "skipped"
        assert skipped.body == {"flags": [], "degraded": False}


async def test_a_slow_sweep_arrives_late_and_never_blocks():
    lanes = Lanes(delay_s=3.0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lanes)) as http:
        client = InferenceClient("http://inference.test", "tok", http, sweep_deadline_ms=200)
        started = time.perf_counter()
        red = await client.red_check(uuid.uuid4(), TEXT, "kardiyoloji", CATALOGUE, [])
        ctx = await client.context_flags(uuid.uuid4(), "Düşme öyküsü var.", TOPICS, [])
        elapsed = time.perf_counter() - started
    assert elapsed < 2.5
    for late in (red, ctx):
        assert not late.ok and late.outcome == "deadline" and late.body is None


async def test_inference_down_is_a_plain_miss():
    lanes = Lanes(status=503)
    async with httpx.AsyncClient(transport=httpx.MockTransport(lanes)) as http:
        client = InferenceClient("http://inference.test", "tok", http)
        res = await client.red_check(uuid.uuid4(), TEXT, "kardiyoloji", CATALOGUE, [])
    assert not res.ok and res.outcome == "http_5xx"
