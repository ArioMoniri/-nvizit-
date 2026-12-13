"""Pack revision 13 (sim review r12 M9; owner decision 2026-12-13): a red flag the story told, not yet
confirmed by the patient, alerts the staff at once (staff only, triage unchanged until the patient
confirms)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import INTERNAL, client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
WORDING = "Doğrulanmamış kırmızı bayrak (hikâyeden): "


@pytest.fixture
async def app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    yield app
    await app.state.services.rank_plans.close()
    await app.state.services.db_engine.dispose()
    await net.aclose()


def fact(item_id: str, value: Any) -> dict[str, Any]:
    return {"item_id": item_id, "value": value, "spans": [{"start": 0, "end": 5}], "label_tr": "x"}


async def story(client, staff_headers, dept: str, text: str) -> tuple[str, dict[str, Any]]:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    assert (await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})).status_code == 200
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "text": text})
    assert r.status_code == 200, r.text
    return sid, r.json()


async def safety(client) -> dict[str, Any]:
    r = await client.get("/internal/ops/safety", headers=INTERNAL)
    assert r.status_code == 200, r.text
    return r.json()


async def test_a_told_red_flag_alerts_the_staff_before_the_patient_confirms(app, staff_headers, inference):
    label = protocols.PackRegistry.load(PACKS).pack("noroloji").items["sudden_one_side_weakness"].label_tr
    async with client_for(app) as client:
        inference.extract_facts = [fact("sudden_one_side_weakness", "yes")]
        sid, state = await story(client, staff_headers, "noroloji", "sol tarafim bir garip oldu")
        # Triage is unchanged: nothing is RED until the patient confirms (P2).
        assert state["red"] is None and state["screen"] == "question"
        assert state["question"]["item_id"] == "sudden_one_side_weakness"
        flags = (await safety(client))["story_red_flags_today"]
        assert len(flags) == 1
        assert flags[0]["session_id"] == sid and flags[0]["severity"] == "story_red_flag"
        assert flags[0]["item_id"] == "sudden_one_side_weakness"
        assert flags[0]["department"] == "noroloji"
        assert flags[0]["text_tr"] == WORDING + label
        # The patient confirms: RED as before, and the pre-alert is not written again.
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "sudden_one_side_weakness", "value": "yes", "mode": "typed", "client_ts": "a1"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["red"] is not None
        after = await safety(client)
        assert len(after["story_red_flags_today"]) == 1
        assert [e["session_id"] for e in after["red_events_today"]] == [sid]


async def test_a_told_no_or_a_plain_item_alerts_nobody(app, staff_headers, inference):
    async with client_for(app) as client:
        inference.extract_facts = [fact("sudden_one_side_weakness", "no")]
        await story(client, staff_headers, "noroloji", "basim agriyo, kolum bacagim normal")
        inference.extract_facts = [fact("chief_complaint", "baş ağrısı")]
        await story(client, staff_headers, "noroloji", "basim agriyo")
        assert (await safety(client))["story_red_flags_today"] == []
