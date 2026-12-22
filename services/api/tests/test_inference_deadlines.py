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


def test_a_partial_extraction_and_a_rejected_text_are_responses_in_medlog():
    """A ``partial`` extraction (some chunk late) carries facts the visit uses; a ``rejected`` note or
    story fitted its schema and was replaced by templates. Both responded; before, ``partial`` stopped
    at ``requested`` (the site's extraction rows at ~7002 ms)."""
    from onvizit_api.routes_internal import _medlog_stages
    from onvizit_api.schemas import MedlogBody

    def stages(outcome: str) -> list[str]:
        return _medlog_stages(
            MedlogBody(
                run_id="r", lane="extraction", outcome=outcome, model_id="m", model_version="v", input_ref="i"
            )
        )

    assert stages("partial") == stages("rejected") == ["requested", "responded", "validated"]
    assert stages("timeout") == stages("error") == ["requested"]


async def test_each_lane_call_is_one_log_line_with_its_deadline_and_outcome(caplog):
    import logging

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/extract"):
            return httpx.Response(504, json={"error": {"code": "timeout"}})
        return httpx.Response(200, json={"run_id": json.loads(request.content)["run_id"], "add_items": []})

    client = _client(handler)
    caplog.set_level(logging.INFO, logger="onvizit.api.inference")
    sid = uuid.uuid4()
    await client.plan(sid, "dahiliye", [], [], {})
    await client.extract(sid, "metin canary", "dahiliye", [], [])
    lines = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("inference_call lane=planner path=/internal/plan deadline_ms=23000 outcome=responded")
        for m in lines
    )
    assert any(
        "lane=extraction" in m and "deadline_ms=28000 outcome=timeout detail=deadline" in m for m in lines
    )
    assert "canary" not in " ".join(lines)
