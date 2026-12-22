"""How long the api waits for a model lane: the lane's model timeout (a live setting) and a margin.

On the pod the api gave up on extraction after its fixed 8 s while the model call itself (about 6 s, longer
for a long account) was still running: the lane's own answer never arrived. The wait now follows
``model.timeout_ms.<lane>``, so the lane always answers first (its result, or its fallback)."""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx
import pytest

from onvizit_api import settings_registry as reg
from onvizit_api.inference import LANE_MARGIN_MS, InferenceClient


def _client(handler: Any) -> InferenceClient:
    return InferenceClient(
        "http://inference.internal:8001", "t", httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )


async def test_the_wait_is_the_lane_timeout_and_a_margin_never_less_than_before():
    client = _client(lambda request: httpx.Response(200, json={}))
    defaults = {
        k: reg.REGISTRY[f"model.timeout_ms.{k}"].default for k in ("planner", "extraction", "summary")
    }
    assert await client.lane_deadline_ms("planner", 8000) == defaults["planner"] + LANE_MARGIN_MS
    assert await client.lane_deadline_ms("extraction", 8000) == defaults["extraction"] + LANE_MARGIN_MS
    # The note and the story: the draft and the judge, two model calls.
    assert await client.lane_deadline_ms("summary", 90000) == max(
        90000, 2 * defaults["summary"] + LANE_MARGIN_MS
    )

    async def live() -> dict[str, Any]:
        return {"model.timeout_ms.planner": 2000, "model.timeout_ms.extraction": 40000}

    client.settings = live
    assert await client.lane_deadline_ms("planner", 8000) == 8000, "never shorter than the start value"
    assert await client.lane_deadline_ms("extraction", 8000) == 40000 + LANE_MARGIN_MS


async def test_a_settings_table_that_cannot_be_read_leaves_the_default():
    async def broken() -> dict[str, Any]:
        raise RuntimeError("database down")

    client = _client(lambda request: httpx.Response(200, json={}))
    client.settings = broken
    assert await client.lane_deadline_ms("extraction", 8000) == 25000 + LANE_MARGIN_MS


@pytest.mark.parametrize("lane", ["extract", "interpret", "list_name"])
async def test_extraction_calls_wait_for_the_extraction_timeout(lane: str):
    seen: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, json={"run_id": json.loads(request.content)["run_id"]})

    client = _client(handler)

    async def live() -> dict[str, Any]:
        return {"model.timeout_ms.extraction": 30000}

    client.settings = live
    sid = uuid.uuid4()
    if lane == "extract":
        await client.extract(sid, "metin", "dahiliye", [], [])
    elif lane == "interpret":
        await client.interpret(sid, {"item_id": "x"}, "metin", "tr", [])
    else:
        await client.list_name(sid, "kelime", "medicine", [], "tr", [])
    assert seen == [(30000 + LANE_MARGIN_MS) / 1000]
