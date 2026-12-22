"""Sim review r31 F2 end to end: the api's client, the speech service and a vLLM-style server that takes 6 s
an answer, two at a time, and cuts an answer at the request's ``max_tokens`` (the on-site live settings).

On the live round a reply's extraction ran away to 1,100–1,500 output tokens (median 15), took 20–70 s and
hit the 25 s timeout nine times; the patient waited for it. Here the same runaway answer is cut by the server
at the lane's budget (256 tokens), the complete facts before the cut are kept, and the api has its answer
after one model call."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import replace
from typing import Any

import httpx
import pytest
from onvizit_inference.app import create_app
from onvizit_inference.config import Settings
from onvizit_inference.runtime_settings import apply_settings

from tests.conftest import TOKEN
from tests.fakes.chat_server import VllmLikeServer
from tests.test_onsite_api_e2e import ONSITE, _api, _catalogue, _medlog

api_inference = pytest.importorskip("onvizit_api.inference")

LATENCY_S = 6.0
REPLY = "hayır, bir de bazen başım ağrıyor ve midem bulanıyor"
NAUSEA = "ha_nausea"  # "Bulantı" of the headache module


def _user(body: dict[str, Any]) -> dict[str, Any]:
    return json.loads(next(m["content"] for m in body["messages"] if m["role"] == "user"))


def runaway(body: dict[str, Any]) -> Any:
    """The live round's runaway reply extraction: the same fact again and again, far past what was said."""
    user = _user(body)
    if "metin" not in user:
        return {"facts": [], "yellow_review_candidates": []}
    ids = [c["item_id"] for c in user["katalog"]]
    item = NAUSEA if NAUSEA in ids else ids[0]
    fact = {"item_id": item, "value": "yes", "quote": "midem bulanıyor"}
    return {"facts": [fact] * 40, "yellow_review_candidates": []}


@pytest.fixture
def onsite(settings: Settings):
    model = VllmLikeServer(
        runaway,
        latency_s=LATENCY_S,
        max_concurrent=2,
        unenforced=frozenset({"maxItems"}),
        honour_max_tokens=True,
    ).start()
    api = _api()
    s = replace(
        settings,
        deployment="onprem",
        api_base_url=f"http://127.0.0.1:{api.server_address[1]}",
        llm_base_url=model.base_url,
        llm_model=model.model,
        llm_provider="openai_compatible",
        extract_fanout_items=60,
    )
    app = create_app(s, run_gpu_loop=False)
    svc = app.state.services
    apply_settings(ONSITE, gateway=svc.deps.llm, relay=svc.relay, live=svc.live)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://inference")
    client = api_inference.InferenceClient("http://inference", TOKEN, http)

    async def live() -> dict[str, Any]:
        return ONSITE

    client.settings = live
    yield client, model, api
    model.stop()
    api.shutdown()


async def test_a_runaway_reply_extraction_is_cut_at_the_budget_and_answers_after_one_call(onsite):
    client, model, api = onsite
    open_items = [c for c in _catalogue() if not c.get("red_flag")]
    assert NAUSEA in {c["item_id"] for c in open_items}
    catalogue = [c for c in open_items if c["item_id"] == NAUSEA] + open_items[:39]
    started = time.perf_counter()
    res = await client.extract(uuid.uuid4(), REPLY, "dahiliye", catalogue, [], origin="reply")
    took = time.perf_counter() - started
    assert res.ok, res.outcome
    assert LATENCY_S - 0.5 <= took < LATENCY_S + 2.0, "one model call, never the 25 s timeout"
    sent = [b for b in model.requests if "metin" in _user(b)]
    assert len(sent) == 1 and sent[0]["max_tokens"] == 256
    schema = sent[0]["response_format"]["json_schema"]["schema"]
    assert schema["properties"]["facts"]["maxItems"] == 6
    assert [f["item_id"] for f in res.body["facts"]] == [NAUSEA], "the complete facts before the cut, once"
    row = await _medlog(api, str(res.run_id))
    assert row["outcome"] == "ok"


async def test_the_opening_story_gets_four_times_the_budget(onsite):
    client, model, _ = onsite
    await client.extract(uuid.uuid4(), "İki gündür midem bulanıyor.", "dahiliye", _catalogue()[:60], [])
    sent = [b for b in model.requests if "metin" in _user(b)]
    assert sent and all(b["max_tokens"] == 1024 for b in sent)
