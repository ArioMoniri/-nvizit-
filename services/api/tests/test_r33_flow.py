"""Pack revision 33 (signed by the owner in the clinician role, decision 160), over the API with the real
engine and content/packs:

* on-site sim item 6: "Konuşmak istemiyorum" in psikiyatri takes the gentle path (booth switch on since
  decision 160): the safety questions only, then the end, and the staff line; with the switch off the visit
  is as before;
* decision 152: a told red flag is put to the patient as its own confirmation (``question.confirm_tr``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


@pytest.fixture
async def make_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    created = []

    def factory(**overrides: Any):
        registry = protocols.PackRegistry.load(PACKS)
        net = network(issuer, inference)
        settings = {"packs_dir": str(PACKS), "decision_model": False, **overrides}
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
    assert r.status_code == 200, r.text
    return sid


async def say(client, sid: str, **body: Any) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", **body})
    assert r.status_code == 200, r.text
    return r.json()


def safe_value(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][-1]["code"]]
    if kind in ("number", "scale"):
        return 35 if q["item_id"] == "age_years" else (q.get("min") if q.get("min") is not None else 1)
    return "Ek bilgim yok."


async def answer_all(client, sid: str, state: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    asked: list[str] = []
    while state["screen"] == "question" and len(asked) < 80:
        q = state["question"]
        asked.append(q["item_id"])
        body = {
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": f"t{len(asked)}",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return asked, state


async def test_the_gentle_path_is_on_and_asks_the_safety_questions_only(
    make_app, staff_headers, inference
) -> None:
    from onvizit_api import booth_service

    assert booth_service.R33_DECLINED_PATH is True  # signed in decision 160
    registry = protocols.PackRegistry.load(PACKS)
    pack = registry.pack("psikiyatri")
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "psikiyatri")
        inference.extract_facts = []
        state = await say(client, sid, text="Konuşmak istemiyorum.")
        asked, state = await answer_all(client, sid, state)
        assert asked and all(pack.items[i].red_flag or i in ("age_years", "sex") for i in asked), asked
        assert "self_harm_thoughts" in asked
        assert state["screen"] != "question"
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        notes = r.json()["handoff"]["prompts"]
        from onvizit_protocols.declined import STAFF_LINE_TR

        assert any(n.get("text_tr") == STAFF_LINE_TR for n in notes), notes


async def test_with_the_switch_off_the_visit_is_as_before(
    make_app, staff_headers, inference, monkeypatch
) -> None:
    from onvizit_api import booth_service

    monkeypatch.setattr(booth_service, "R33_DECLINED_PATH", False)
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "psikiyatri")
        inference.extract_facts = []
        state = await say(client, sid, text="Konuşmak istemiyorum.", done=True)
        asked, _ = await answer_all(client, sid, state)
        registry = protocols.PackRegistry.load(PACKS)
        assert any(not registry.pack("psikiyatri").items[i].red_flag for i in asked), asked


async def test_a_told_red_flag_is_put_as_its_confirmation(make_app, staff_headers, inference) -> None:
    registry = protocols.PackRegistry.load(PACKS)
    item = registry.pack("noroloji").items["sudden_one_side_weakness"]
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = [fact("sudden_one_side_weakness", "yes")]
        state = await say(client, sid, text="Sağ kolum birden uyuştu, tutmuyor.", done=True)
        for _ in range(10):
            if state["screen"] != "question" or state["question"]["item_id"] == "sudden_one_side_weakness":
                break
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": "x"},
            )
            state = r.json()
        q = state["question"]
        assert q["item_id"] == "sudden_one_side_weakness"
        assert q["confirm_tr"] == item.text_told_tr
