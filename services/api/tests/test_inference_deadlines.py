"""How long the api waits for a model lane: the lane's model timeout (a live setting) and a margin.

On the pod the api gave up on extraction after its fixed 8 s while the model call itself (about 6 s, longer
for a long account) was still running: the lane's own answer never arrived. The wait now follows
``model.timeout_ms.<lane>``, so the lane always answers first (its result, or its fallback)."""

from __future__ import annotations

import json
import re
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


async def test_the_reading_of_the_story_waits_for_the_extraction_timeout():
    """Owner decision 159: the reading after the story is waited for (the extraction deadline), never cut at
    the interactive budget."""
    seen: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        assert "deadline_ms" not in json.loads(request.content)
        return httpx.Response(200, json={"run_id": json.loads(request.content)["run_id"]})

    client = _client(handler)

    async def live() -> dict[str, Any]:
        return {"model.timeout_ms.extraction": 30000, "model.interactive_budget_ms": 3500}

    client.settings = live
    await client.extract(uuid.uuid4(), "metin", "dahiliye", [], [])
    assert seen == [(30000 + LANE_MARGIN_MS) / 1000]


@pytest.mark.parametrize("lane", ["interpret", "list_name"])
async def test_the_reading_of_one_answer_waits_the_extraction_timeout_or_the_budget(lane: str):
    """The patient waits on these between answers: the shorter of the lane's wait and the budget."""
    seen: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, json={"run_id": json.loads(request.content)["run_id"]})

    client = _client(handler)
    budget = {"model.interactive_budget_ms": 30000 + LANE_MARGIN_MS + 1}

    async def live() -> dict[str, Any]:
        return {"model.timeout_ms.extraction": 30000, **budget}

    client.settings = live
    sid = uuid.uuid4()

    async def once() -> None:
        if lane == "interpret":
            await client.interpret(sid, {"item_id": "x"}, "metin", "tr", [])
        else:
            await client.list_name(sid, "kelime", "medicine", [], "tr", [])

    await once()
    budget["model.interactive_budget_ms"] = 3500
    await once()
    assert seen == [(30000 + LANE_MARGIN_MS) / 1000, 3.5]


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
        m.startswith("inference_call lane=planner path=/internal/plan deadline_ms=3500 outcome=responded")
        for m in lines
    )
    assert any(
        "lane=extraction" in m and "deadline_ms=28000 outcome=timeout detail=deadline" in m for m in lines
    )
    assert "canary" not in " ".join(lines)


# --- the interactive budget (site round 16, 2026-12-23) ---------------------------------------------------


async def test_a_call_the_patient_waits_on_is_cut_at_the_budget_and_the_cut_is_logged(caplog):
    """A model that thinks for 20 s: the planner's answer is given up at the budget (3.5 s), the speech
    service was told to stop 0.3 s earlier, and one line says so (codes and numbers only)."""
    import asyncio
    import logging
    import time

    from onvizit_api.inference import INTERACTIVE_MARGIN_MS

    sent: list[dict[str, Any]] = []

    async def thinking(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        await asyncio.sleep(20)
        return httpx.Response(200, json={"add_items": []})

    client = _client(thinking)
    caplog.set_level(logging.INFO, logger="onvizit.api.inference")
    started = time.monotonic()
    res = await client.plan(uuid.uuid4(), "dahiliye", [], [], {"canary": "hasta metni"})
    took = time.monotonic() - started
    assert res.ok is False and res.outcome == "deadline"
    assert took < 3.5 + 0.5
    assert sent[0]["deadline_ms"] == 3500 - INTERACTIVE_MARGIN_MS
    cut = [r.getMessage() for r in caplog.records if r.getMessage().startswith("interactive_budget_cut")]
    # The planner's cut is logged with its own lane, path and budget. Another call's cut may be logged
    # beside it (since FLOW's merge an extraction's cut can come first); no log reader depends on the
    # order, and every cut line names its own lane, path and budget.
    assert any(
        m.startswith("interactive_budget_cut lane=planner path=/internal/plan budget_ms=3500 ") for m in cut
    ), cut
    line = r"interactive_budget_cut lane=\w+ path=/internal/\S+ budget_ms=\d+ latency_ms=\d+$"
    assert all(re.match(line, m) for m in cut), cut
    assert "hasta" not in " ".join(r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("method", ["followup", "side_reply", "translate"])
async def test_the_short_lanes_keep_their_own_deadline_inside_the_budget(method: str):
    seen: list[tuple[float, int]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.extensions["timeout"]["read"], body["deadline_ms"]))
        return httpx.Response(200, json={"run_id": body["run_id"]})

    client = _client(handler)
    budget = {"model.interactive_budget_ms": 3500}

    async def live() -> dict[str, Any]:
        return budget

    client.settings = live
    sid = uuid.uuid4()

    async def once(deadline_ms: int) -> None:
        if method == "followup":
            facts = [{"id": "a", "label": "x", "value": "y"}]
            await client.followup(
                sid,
                facts=facts,
                last_question="q",
                said="s",
                asked=[],
                identifiers=[],
                deadline_ms=deadline_ms,
            )
        elif method == "side_reply":
            await client.side_reply(
                sid, topic="t", question="q", said="s", lines=["l"], identifiers=[], deadline_ms=deadline_ms
            )
        else:
            await client.translate(sid, language="en", texts=["x"], identifiers=[], deadline_ms=deadline_ms)

    await once(2000)  # its own deadline fits: unchanged
    await once(8000)  # longer than the budget: cut to it
    margin = 300 if method == "followup" else 200
    assert seen[0] == ((2000 + margin) / 1000, 2000)
    assert seen[1] == (3.5, 3200)
