"""Kit 3c on the pod (thinking off): most waits over 10 s were ``POST /sessions/{id}/confirmations`` (the
check of the story's told facts, 36 times in 8 rounds) and ``POST /answers``, each holding an extraction call
with ``deadline_ms=28000``: the late read of a story turn the model had not read yet (its first reading cut
or failed). Every booth request but the story turn itself (``POST /narrative``, owner decision 159) now
waits for a story reading no longer than ``model.interactive_budget_ms`` (3.5 s); the rules' reading stands,
``interactive_budget_cut`` is logged, and the model's reading is merged when it comes.

The routes: every booth request that runs the end of a step (``BoothService.finish``: the late read, the
queued turns of an ended AI wait, the planner) or reads a reply's other words (``_reply_facts``). Made-up
patients and words."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import case, safe_value
from tests.test_site_late_facts import TEXT, FlakyLane, _events, lane_facts

pytestmark = pytest.mark.integration

BUDGET_S = 3.5
LIMIT_S = 4.0


async def _owed(pod_factory, seed: int, caplog) -> tuple[Any, FlakyLane, str, dict[str, Any]]:
    """A visit whose story turn only the rules read (the model was busy), the model now thinking 20 s."""
    from onvizit_api import booth_service

    inference = FlakyLane()
    inference.down = 1
    inference.extract_facts = lane_facts()
    one = case(IdentityGenerator(seed=seed), "kardiyoloji", age=57, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, TEXT)
    story = [body for path, body in inference.calls if path == "/internal/extract"]
    assert story and "deadline_ms" not in story[0]  # decision 159: the story turn's reading is waited for
    assert not [p for p in await _events(pod, sid, "facts_extracted") if p.get("origin") == "late"]
    booth_service._LATE_FAILED.clear()  # the pause after the failed reading is over: the turn is owed
    inference.extract_delay_s = 20.0
    caplog.set_level(logging.INFO)
    return pod, inference, sid, state


async def _timed(call) -> tuple[Any, float]:
    started = time.monotonic()
    r = await call
    return r, time.monotonic() - started


async def _merged(pod, inference: FlakyLane, sid: str, caplog) -> None:
    """The cut reading was logged, then (the model done thinking) merged as the turn's late read."""
    from onvizit_api import booth_service

    lines = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("interactive_budget_cut lane=extraction path=/internal/extract budget_ms=3500 ")
        for m in lines
    ), lines
    assert not [m for m in lines if "merdiven" in m]  # no patient words in the logs
    inference.extract_delay_s = 0.0
    await asyncio.wait_for(asyncio.gather(*booth_service._LATE_TASKS, return_exceptions=True), 10)
    late = [p for p in await _events(pod, sid, "facts_extracted") if p.get("origin") == "late"]
    assert len(late) == 1 and late[0]["run_id"], late


async def test_answers_waits_no_longer_than_the_budget_for_a_late_story_reading(pod_factory, caplog):
    pod, inference, sid, state = await _owed(pod_factory, 2251, caplog)
    assert state["screen"] == "question", state["screen"]
    q = state["question"]
    body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": "b1"}
    r, took = await _timed(pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body))
    assert r.status_code == 200, r.text
    assert r.json()["screen"] in ("question", "confirm") and took < LIMIT_S, took
    await _merged(pod, inference, sid, caplog)


async def test_confirmations_waits_no_longer_than_the_budget_for_a_late_story_reading(pod_factory, caplog):
    """The check of the story's told facts while the questions go on."""
    pod, inference, sid, state = await _owed(pod_factory, 2252, caplog)
    assert state["screen"] == "question" and state["pending_confirmations"], state["screen"]
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    r, took = await _timed(
        pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    )
    assert r.status_code == 200, r.text
    assert took < LIMIT_S, took
    await _merged(pod, inference, sid, caplog)


async def test_an_edit_at_the_confirmations_naming_a_red_flag_is_waited_for(pod_factory, caplog):
    """An edit's words naming other items are read like a reply's. Owner decision 213 (from decisions 159
    and 209): words that name a red flag (r31 F1; here the pain wakes the patient at night) are waited for
    until the model's reading arrives; the interactive budget does not cut them (it did, in model-guard)."""
    from tests.pod import PodInference

    inference = PodInference()
    one = case(IdentityGenerator(seed=2254), "kardiyoloji", age=49, sex="F")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, TEXT)
    told = [f for f in state["pending_confirmations"] if f["item_id"] == "cp_trigger"]
    assert told, state["pending_confirmations"]
    inference.extract_delay_s = 5.0  # the model thinks past the 3.5 s budget before it reads the edit
    caplog.set_level(logging.INFO)
    before = inference.paths().count("/internal/extract")
    decisions = [
        {
            "fact_id": told[0]["fact_id"],
            "decision": "edit",
            "value": {"text": "merdivende değil yokuşta, bir de geceleri uykumdan uyandırıyor"},
        }
    ]
    r, took = await _timed(
        pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    )
    inference.extract_delay_s = 0.0
    assert r.status_code == 200, r.text
    assert took >= 5.0, took  # its reading was waited for
    assert inference.paths().count("/internal/extract") == before + 1  # the edit's words went to the model
    reply = [b for p, b in inference.calls if p == "/internal/extract"][-1]
    assert "deadline_ms" not in reply  # decision 213: no budget is sent for it
    lines = [rec.getMessage() for rec in caplog.records]
    assert not any(m.startswith("interactive_budget_cut lane=extraction") for m in lines), lines
