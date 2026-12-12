"""Staff handoff (sim review r2 2026-12-11, R2-C2): staff see what the patient told in the story,
marked unverified, on the RED screen and through the staff summary; the patient's own summary
(what they read and sign) does not change."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
TOLD = "Hasta anlattı (doğrulanmadı)"
MEDS = "her gün aspirin bi de ağrı kesici içiyorum, şekerim de var metformin kullanıyom"
MELENA = "dışkım kömür gibi kapkaraydı"


@pytest.fixture
async def make_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    created = []

    def factory(**overrides: Any):
        registry = protocols.PackRegistry.load(PACKS)
        net = network(issuer, inference)
        settings = {"packs_dir": str(PACKS), "decision_model": True, **overrides}
        app = create_app(
            make_settings(db_url, tmp_path, **settings),
            engine=protocols.SessionEngine(registry),
            registry=registry,
            http_client=net,
            telemetry=False,
        )
        created.append((app, net))
        return app

    yield factory
    for app, net in created:
        await app.state.services.rank_plans.close()
        await app.state.services.db_engine.dispose()
        await net.aclose()


def fact(item_id: str, value: Any) -> dict[str, Any]:
    return {"item_id": item_id, "value": value, "spans": [{"start": 0, "end": 5}], "label_tr": "x"}


async def at_narrative(client, staff_headers, dept: str) -> str:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.status_code == 200 and r.json()["screen"] == "narrative", r.text
    return sid


async def say(client, sid: str, text: str) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "text": text})
    assert r.status_code == 200, r.text
    return r.json()


async def answer(client, sid: str, item_id: str, value: Any, tag: str) -> dict[str, Any]:
    body = {"item_id": item_id, "value": value, "mode": "typed", "client_ts": tag}
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def melena_to_red(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid = await at_narrative(client, staff_headers, "gastroenteroloji")
    inference.extract_facts = [
        fact("current_medicines", "yes"),
        fact("medicine_list", "aspirin, ağrı kesici, metformin"),
        fact("diabetes", "yes"),
    ]
    state = await say(client, sid, MEDS)
    assert state["screen"] == "narrative"
    inference.extract_facts = []
    state = await say(client, sid, MELENA)
    assert state["narrative"]["closed_reason"] == "red_flag"
    assert state["question"]["item_id"] == "blood_vomit_stool"
    state = await answer(client, sid, "blood_vomit_stool", "yes", "r1")
    assert state["screen"] == "red_core"
    return sid, state


def _by_item(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {e["item_id"]: e for e in entries}


async def test_red_payload_carries_the_staff_handoff(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        _, state = await melena_to_red(client, staff_headers, inference)
        handoff = state["red"]["staff_handoff"]
        assert handoff["level"] == "RED"
        assert handoff["trigger"]["rule_id"] == "r_blood_vomit_stool"
        [trigger] = handoff["trigger"]["items"]
        assert trigger["item_id"] == "blood_vomit_stool" and trigger["value_tr"] == "Evet"
        assert trigger["status"] == "answered"
        meds = _by_item(handoff["medicines"])
        assert "aspirin" in meds["medicine_list"]["value_tr"]
        assert meds["medicine_list"]["value_tr"].startswith(TOLD)
        assert meds["medicine_list"]["status"] == "told_unconfirmed"
        told = _by_item(handoff["told"])
        assert {"current_medicines", "medicine_list", "diabetes"} <= set(told)
        assert all(
            e["status"] == "told_unconfirmed" and e["value_tr"].startswith(TOLD) for e in told.values()
        )
        assert told["diabetes"]["value_tr"] == f"{TOLD}: Evet"
        # The complaint filled from the patient's own words (vaulted) is resolved for staff.
        assert handoff["complaint"] is not None and "aspirin" in handoff["complaint"]["value_tr"]
        assert [a["item_id"] for a in handoff["narrative_alert"]] == ["blood_vomit_stool"]
        assert handoff["conflicts"] == []
        # Sim review r10 m9: staff read the rule's item, the patient's own clause and the staff note;
        # the patient's script is unchanged and never copied into the staff text.
        assert state["red"]["staff_text_tr"] != state["red"]["text_tr"]
        assert state["red"]["staff_text_tr"].startswith(f"{trigger['label_tr']}: Evet")
        assert state["red"]["text_tr"] not in state["red"]["staff_text_tr"]


async def test_staff_summary_needs_a_staff_token_and_shows_told_facts(
    make_app, staff_headers, inference, issuer
):
    async with client_for(make_app()) as client:
        sid, state = await melena_to_red(client, staff_headers, inference)
        assert (await client.get(f"/api/v1/sessions/{sid}/staff-summary")).status_code == 401
        kiosk = {"Authorization": f"Bearer {issuer.token('staff', 'x', ['kiosk'])}"}
        assert (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=kiosk)).status_code == 403
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["session_id"] == sid and body["triage"]["level"] == "RED"
        items = {i["item_id"]: i for s in body["sections"] for i in s["items"]}
        assert items["medicine_list"]["status"] == "told_unconfirmed"
        assert "aspirin" in items["medicine_list"]["value_tr"]
        assert body["handoff"] == state["red"]["staff_handoff"]


async def test_the_patient_summary_does_not_change(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await melena_to_red(client, staff_headers, inference)
        before = (await client.get(f"/api/v1/sessions/{sid}/summary")).content
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200
        after = (await client.get(f"/api/v1/sessions/{sid}/summary")).content
        assert after == before
        # Sim review r8 F2: told facts now show on the patient's summary as "told_unconfirmed" with the
        # patient wording; the staff marker never reaches it.
        assert TOLD not in before.decode()
        items = {i["item_id"]: i for s in json.loads(before)["sections"] for i in s["items"]}
        assert items["medicine_list"]["status"] == "told_unconfirmed"
        assert items["medicine_list"]["value_tr"].startswith("Anlattınız, kontrol edilmedi: ")


async def test_alert_said_then_answered_no_is_a_conflict_for_staff(make_app, staff_headers, inference):
    """TIA: the story closed on a weakness alert, the patient then answered "Hayır". Triage is not
    changed (P2); staff see the conflict."""
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        state = await say(client, sid, "sabah sağ elim tutmadı bardağı düşürdüm ama geçti")
        assert state["narrative"]["closed_reason"] == "red_flag"
        assert state["question"]["item_id"] == "sudden_one_side_weakness"
        state = await answer(client, sid, "sudden_one_side_weakness", "no", "t1")
        assert state["screen"] != "red"
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["triage"]["level"] != "RED"
        [conflict] = body["handoff"]["conflicts"]
        assert conflict["item_id"] == "sudden_one_side_weakness"
        assert conflict["said"] == "alert" and conflict["answer_tr"] == "Hayır"
        assert [a["item_id"] for a in body["handoff"]["narrative_alert"]] == ["sudden_one_side_weakness"]


async def test_a_red_flag_yes_in_the_story_then_no_is_a_conflict(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=False)) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = [fact("sudden_one_side_weakness", "yes")]
        state = await say(client, sid, "sol tarafim bir garip oldu")
        assert state["question"]["item_id"] == "sudden_one_side_weakness"
        await answer(client, sid, "sudden_one_side_weakness", "no", "t1")
        body = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [conflict] = body["handoff"]["conflicts"]
        assert conflict["item_id"] == "sudden_one_side_weakness" and conflict["said"] == "story_yes"
