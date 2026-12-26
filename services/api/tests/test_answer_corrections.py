"""Mid-interview answer corrections (RED latched); there is no patient staff call (owner decision)."""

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
        # Static/ranker order under test: the decision model (tested in test_decision_gate.py) is off.
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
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
    return sid, r.json()


async def answer(client, sid: str, item_id: str, value: Any, ts: str) -> Any:
    return await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": item_id, "value": value, "mode": "typed", "client_ts": ts},
    )


async def test_there_is_no_staff_call(app, staff_headers):
    """Owner decision: the hospital has no staff-call feature. No route, no state field, no metric."""
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        r = await client.post(f"/api/v1/sessions/{sid}/staff-call", json={"reason": "patient_request"})
        assert r.status_code in (404, 405)
        after = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert "staff_call" not in after
        safety = (await client.get("/internal/ops/safety", headers=INTERNAL)).json()
        assert "staff_calls_today" not in safety
    assert REGISTRY.get_sample_value("onvizit_api_staff_calls_total", {"outcome": "raised"}) is None


async def test_correcting_a_confirmed_answer_reruns_triage(app, staff_headers):
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers)
        # Pack revision 10 (F18): the department's own red flag before the bleeding screen.
        assert state["question"]["item_id"] == "syncope"
        state = (await answer(client, sid, "syncope", "no", "a1")).json()
        assert state["screen"] == "question"
        url = f"/api/v1/sessions/{sid}/answers/syncope"
        r = await client.put(url, json={"value": "yes", "mode": "typed", "client_ts": "c1"})
        assert r.status_code == 200, r.text
        assert r.json()["screen"] == "red_core"  # a correction that adds a red flag raises RED
        # Idempotent on client_ts.
        again = await client.put(url, json={"value": "yes", "mode": "typed", "client_ts": "c1"})
        assert again.status_code == 200 and again.json()["screen"] == "red_core"


async def test_correction_removing_a_red_flag_keeps_red_until_staff_acknowledge(app, staff_headers, issuer):
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        red = (await answer(client, sid, "syncope", "yes", "a1")).json()
        assert red["screen"] == "red_core"
        url = f"/api/v1/sessions/{sid}/answers/syncope"
        r = await client.put(url, json={"value": "no", "mode": "typed", "client_ts": "c1"})
        assert r.status_code == 200, r.text
        state = r.json()
        # RED stays latched: the core questions go on (owner instruction 2026-12-12).
        assert state["screen"] == "red_core" and state["red"]["script_id"] == red["red"]["script_id"]
        assert (await client.get(f"/api/v1/sessions/{sid}/state")).json()["screen"] == "red_core"
        ack = await client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=staff_headers)
        assert ack.status_code == 200, ack.text
        assert ack.json()["screen"] == "red"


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
