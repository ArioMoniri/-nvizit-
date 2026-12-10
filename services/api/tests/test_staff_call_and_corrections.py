"""Patient staff call (non-RED alert, rate limited) and mid-interview answer corrections (RED latched)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from prometheus_client import REGISTRY

from tests.conftest import INTERNAL, client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


@pytest.fixture
async def app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    inference.rank_status = 500
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS)),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def to_questions(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid = await start(client, staff_headers)
    await give_consent(client, sid)
    await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    r = await client.post(
        f"/api/v1/sessions/{sid}/narrative", json={"text": "Ağrım var.", "source": "typed", "done": True}
    )
    state = r.json()
    if state["screen"] == "confirm":  # the complaint filled from the narrative
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        state = r.json()
    return sid, state


async def answer(client, sid: str, item_id: str, value: Any, ts: str) -> Any:
    return await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": item_id, "value": value, "mode": "typed", "client_ts": ts},
    )


def staff_calls(outcome: str) -> float:
    return REGISTRY.get_sample_value("onvizit_api_staff_calls_total", {"outcome": outcome}) or 0.0


async def test_staff_call_is_accepted_rate_limited_and_reaches_the_safety_view(app, staff_headers):
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers)
        raised, limited = staff_calls("raised"), staff_calls("rate_limited")
        url = f"/api/v1/sessions/{sid}/staff-call"
        r = await client.post(url, json={"reason": "patient_request"})
        assert r.status_code == 202, r.text
        assert r.json()["status"] == "accepted"
        again = await client.post(url, json={"reason": "patient_request"})
        assert again.status_code == 429 and again.json()["error"]["code"] == "rate_limited"
        assert staff_calls("raised") == raised + 1 and staff_calls("rate_limited") == limited + 1
        assert (await client.post(url, json={"reason": "other"})).status_code == 422
        after = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert after["staff_call"]["reason"] == "patient_request"
        # The interview itself is untouched: same screen and question, triage not raised.
        assert after["screen"] == state["screen"] and after["question"] == state["question"]
        assert after["red"] is None
        safety = (await client.get("/internal/ops/safety", headers=INTERNAL)).json()
        calls = safety["staff_calls_today"]
        assert [c["session_id"] for c in calls] == [sid] and calls[0]["severity"] == "staff_call"
        assert safety["red_events_today"] == []


async def test_staff_call_needs_the_booth_cookie(app, staff_headers):
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        client.cookies.clear()
        r = await client.post(f"/api/v1/sessions/{sid}/staff-call", json={"reason": "patient_request"})
        assert r.status_code == 401


async def test_correcting_a_confirmed_answer_reruns_triage(app, staff_headers):
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers)
        assert state["question"]["item_id"] == "severe_bleeding"
        state = (await answer(client, sid, "severe_bleeding", "no", "a1")).json()
        assert state["screen"] == "question"
        url = f"/api/v1/sessions/{sid}/answers/severe_bleeding"
        r = await client.put(url, json={"value": "yes", "mode": "typed", "client_ts": "c1"})
        assert r.status_code == 200, r.text
        assert r.json()["screen"] == "red"  # a correction that adds a red flag raises RED
        # Idempotent on client_ts.
        again = await client.put(url, json={"value": "yes", "mode": "typed", "client_ts": "c1"})
        assert again.status_code == 200 and again.json()["screen"] == "red"


async def test_correction_removing_a_red_flag_keeps_red_until_staff_acknowledge(app, staff_headers, issuer):
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        red = (await answer(client, sid, "severe_bleeding", "yes", "a1")).json()
        assert red["screen"] == "red"
        url = f"/api/v1/sessions/{sid}/answers/severe_bleeding"
        r = await client.put(url, json={"value": "no", "mode": "typed", "client_ts": "c1"})
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] == "red" and state["red"]["script_id"] == red["red"]["script_id"]
        assert (await client.get(f"/api/v1/sessions/{sid}/state")).json()["screen"] == "red"
        ack = await client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=staff_headers)
        assert ack.status_code == 200, ack.text


async def test_only_answered_items_can_be_corrected(app, staff_headers):
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers)
        item = state["question"]["item_id"]
        r = await client.put(
            f"/api/v1/sessions/{sid}/answers/{item}", json={"value": "no", "mode": "typed", "client_ts": "c"}
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_answered"
        await answer(client, sid, item, "no", "a1")
        r = await client.put(
            f"/api/v1/sessions/{sid}/answers/{item}",
            json={"value": "maybe", "mode": "typed", "client_ts": "c"},
        )
        assert r.status_code == 422
