"""Free text typed without Turkish letters or in spoken forms ("basim catliyo") is shown, read back and
summarised in standard spelling ("başım çatlıyor"), deterministically and with the GPU cold; the
patient's verbatim words stay the evidence (the quote). A bare "he" is a yes, never a free-text answer."""

from __future__ import annotations

import uuid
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
async def real_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS)),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    inference.rank_status = 500  # static order
    inference.interpret_status = 503  # GPU cold
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


def safe_value(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][0]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") if q.get("min") is not None else 1
    return "Yok."


async def to_chief_complaint(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid = await start(client, staff_headers, booked_department="kardiyoloji")
    await give_consent(client, sid)
    await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "done": True})
    state = r.json()
    n = 0
    while state["question"]["item_id"] != "chief_complaint":
        n += 1
        assert n < 60 and state["screen"] == "question", state
        q = state["question"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"a{n}"},
        )
        state = r.json()
    return sid, state


async def test_interpret_shows_free_text_in_standard_spelling_without_the_model(
    real_app, staff_headers, inference
):
    async with client_for(real_app) as client:
        sid, _ = await to_chief_complaint(client, staff_headers)
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/chief_complaint/interpret", json={"text": "basim catliyo"}
        )
        body = r.json()
        assert body["display"] == "başım çatlıyor" and body["yes_no"] is None
        (cand,) = body["candidates"]
        assert cand["value"] == cand["label"] == "başım çatlıyor"
        assert cand["quote"] == "basim catliyo"  # the verbatim words are the evidence
        body = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers/chief_complaint/interpret", json={"text": "he"}
            )
        ).json()
        assert body["yes_no"] == "yes"
        body = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers/chief_complaint/interpret",
                json={"text": "dün he dedim ama başım ağrıyor"},
            )
        ).json()
        assert body["yes_no"] is None


async def test_model_orthographic_value_is_kept(real_app, staff_headers, inference):
    inference.interpret_status = 200
    inference.interpret_out = {
        "candidates": [{"value": "Başım çatlıyor", "quote": "basim catliyo", "confirm_explicitly": False}]
    }
    async with client_for(real_app) as client:
        sid, _ = await to_chief_complaint(client, staff_headers)
        body = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers/chief_complaint/interpret", json={"text": "basim catliyo"}
            )
        ).json()
        assert body["source"] == "llm"
        assert [c["value"] for c in body["candidates"]] == ["Başım çatlıyor"]


async def test_free_text_answer_is_stored_normalised_with_the_verbatim_quote(
    real_app, staff_headers, inference
):
    from onvizit_api import eventstore

    async with client_for(real_app) as client:
        sid, _ = await to_chief_complaint(client, staff_headers)
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "chief_complaint", "value": "basim catliyo", "mode": "typed", "client_ts": "cc"},
        )
        assert r.status_code == 200, r.text
        # Extraction over the reply sees the patient's own words.
        extracts = [b for p, b in inference.calls if p == "/internal/extract"]
        assert extracts and extracts[-1]["text"] == "basim catliyo"
        services = real_app.state.services
        async with services.sessionmaker() as db:
            events = await eventstore.load(db, uuid.UUID(sid))
            (payload,) = [
                e.payload
                for e in events
                if e.type == "answer_recorded" and e.payload["item_id"] == "chief_complaint"
            ]
            assert await services.vault.resolve_refs(db, payload["value"]) == "başım çatlıyor"
            assert await services.vault.resolve_refs(db, payload["quote"]) == "basim catliyo"
        # A correction is normalised the same way.
        r = await client.put(
            f"/api/v1/sessions/{sid}/answers/chief_complaint",
            json={"value": "gogsum sikisiyo", "mode": "typed", "client_ts": "fix"},
        )
        assert r.status_code == 200, r.text
        async with services.sessionmaker() as db:
            events = await eventstore.load(db, uuid.UUID(sid))
            (edit,) = [e.payload for e in events if e.type == "summary_edited"]
            assert await services.vault.resolve_refs(db, edit["value"]) == "göğsüm sıkışıyor"


async def test_already_normalised_value_with_text_keeps_the_text_as_quote(real_app, staff_headers):
    from onvizit_api import eventstore

    async with client_for(real_app) as client:
        sid, _ = await to_chief_complaint(client, staff_headers)
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "chief_complaint",
                "value": "başım çatlıyor",
                "text": "basim catliyo",
                "mode": "typed",
                "client_ts": "cc",
            },
        )
        assert r.status_code == 200, r.text
        services = real_app.state.services
        async with services.sessionmaker() as db:
            events = await eventstore.load(db, uuid.UUID(sid))
            (payload,) = [
                e.payload
                for e in events
                if e.type == "answer_recorded" and e.payload["item_id"] == "chief_complaint"
            ]
            assert await services.vault.resolve_refs(db, payload["value"]) == "başım çatlıyor"
            assert await services.vault.resolve_refs(db, payload["quote"]) == "basim catliyo"
