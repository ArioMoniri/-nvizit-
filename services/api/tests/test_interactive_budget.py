"""Site round 16 (2026-12-23): on a model that thinks before it answers, 18 of 553 booth steps waited
more than 10 s (at most 21.1 s; rules-only rounds at most 1.2 s): the booth waited for the planner's 20 s
timeout before it went on. A call the patient waits on between answers is now cut at
``model.interactive_budget_ms`` (3.5 s) and the booth goes on with its rules; the cut is one log line, codes
and numbers only."""

from __future__ import annotations

import logging
import time

from tests.flows import give_consent, start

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
