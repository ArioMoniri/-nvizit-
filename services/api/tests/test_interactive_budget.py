"""Site round 16 (2026-12-23): on a model that thinks before it answers, 18 of 553 booth steps waited
more than 10 s (at most 21.1 s; rules-only rounds at most 1.2 s): the booth waited for the planner's 20 s
timeout before it went on. A call the patient waits on between answers is now cut at
``model.interactive_budget_ms`` (3.5 s) and the booth goes on with its rules; the cut is one log line, codes
and numbers only."""

from __future__ import annotations

import asyncio
import logging
import time

import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests.flows import give_consent, start
from tests.pod import PodInference, case, safe_value

BUDGET_S = 3.5


async def test_a_planner_that_thinks_for_20_s_keeps_the_patient_no_longer_than_the_budget(
    client, staff_headers, inference, caplog
):
    inference.plan_items = ["palpitations", "edema"]
    inference.plan_delay_s = 20.0  # the model thinks; it would answer after the planner's 20 s timeout
    caplog.set_level(logging.INFO, logger="onvizit.api.inference")
    sid = await start(client, staff_headers)
    await give_consent(client, sid, None)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    assert r.status_code == 200, r.text
    steps: list[float] = []

    async def step(path: str, body: dict) -> dict:
        started = time.monotonic()
        r = await client.post(f"/api/v1/sessions/{sid}/{path}", json=body)
        steps.append(time.monotonic() - started)
        assert r.status_code == 200, r.text
        return r.json()

    state = await step("narrative", {"text": "Göğsümde iki gündür ağrı var.", "source": "typed"})
    if state["screen"] == "confirm":
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        state = await step("confirmations", {"decisions": decisions})
    # The next question came from the rules, within the budget and half a second.
    assert state["screen"] == "question" and state["question"]["item_id"]
    assert max(steps) < BUDGET_S + 0.5, steps
    assert any(path == "/internal/plan" for path, _ in inference.calls), "the planner was asked"
    plan_body = next(body for path, body in inference.calls if path == "/internal/plan")
    assert plan_body["deadline_ms"] == 3200  # the speech service stops its model call before the budget
    lines = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("interactive_budget_cut lane=planner path=/internal/plan budget_ms=3500 ") for m in lines
    )
    assert "Göğsümde" not in " ".join(lines)


@pytest.mark.integration
async def test_a_reply_reading_that_thinks_for_20_s_gives_the_next_question_within_the_budget(
    pod_factory, caplog
):
    """Cloud sims: the reading of a reply's other words (the next question depends on it) kept its 28 s
    extraction deadline, and one answer waited 11.7 s. It is cut at the interactive budget now and the
    rules read the reply; the story's reading (owner decision 159) keeps its own wait."""
    inference = PodInference()
    one = case(IdentityGenerator(seed=2241), "ortopedi", age=46, sex="F")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "üç gündür sağ dizim ağrıyor")
    story = next(body for path, body in inference.calls if path == "/internal/extract")
    assert "deadline_ms" not in story  # decision 159: the story's reading is waited for
    for n in range(20):  # on to a yes/no question, answered without words
        if state["screen"] != "question" or state["question"]["kind"] == "yes_no":
            break
        q = state["question"]
        body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"a{n}"}
        r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    q = state["question"]
    assert state["screen"] == "question" and q["kind"] == "yes_no", q
    inference.extract_delay_s = 20.0  # the model thinks before it reads the reply
    caplog.set_level(logging.INFO, logger="onvizit.api.inference")
    before = inference.paths().count("/internal/extract")
    started = time.monotonic()
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": "b1",
            "text": "hayır ama geceleri de uykumdan uyandırıyor",
        },
    )
    took = time.monotonic() - started
    assert r.status_code == 200, r.text
    assert inference.paths().count("/internal/extract") == before + 1, "the reply was sent to the model"
    assert r.json()["screen"] in ("question", "confirm") and took < 4.0, took
    reply = [body for path, body in inference.calls if path == "/internal/extract"][-1]
    assert reply["deadline_ms"] == 3200  # the speech service stops its call before the budget
    lines = [rec.getMessage() for rec in caplog.records]
    assert any(
        m.startswith("interactive_budget_cut lane=extraction path=/internal/extract budget_ms=3500 ")
        for m in lines
    ), lines
    assert "uykumdan" not in " ".join(lines)
    # The cut call is still on its way (the api's own wait ends at the budget): let it end here, so its
    # line is never logged into the next test.
    inference.extract_delay_s = 0.0
    await asyncio.sleep(0.5)
