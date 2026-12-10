"""The same booth flow against the real ``onvizit_protocols`` engine and ``content/packs`` (when present)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import INTERNAL, client_for, make_settings
from tests.flows import ATTESTATIONS, PNG, give_consent, start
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
    app.state.test_inference = inference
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
    return "Ek bilgim yok."


async def drive(client, sid: str, state: dict[str, Any], limit: int = 80) -> dict[str, Any]:
    n = 0
    while state["screen"] == "question" and n < limit:
        n += 1
        q = state["question"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"t{n}"},
        )
        assert r.status_code == 200, r.text
        new = r.json()
        assert new["progress"]["fraction"] >= state["progress"]["fraction"]
        state = new
    return state


async def test_full_flow_with_real_engine(real_app, staff_headers, issuer, inference):
    inference.rank_status = 500
    async with client_for(real_app) as client:
        depts = (await client.get("/api/v1/booth/departments")).json()
        assert {
            "code": "kardiyoloji",
            "name_tr": depts[[d["code"] for d in depts].index("kardiyoloji")]["name_tr"],
        } in depts
        sid = await start(client, staff_headers, booked_department="kardiyoloji")
        state = await give_consent(client, sid)
        assert state["screen"] == "department", state
        state = (await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})).json()
        assert state["booked_department"]["code"] == "kardiyoloji"
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative", json={"text": "Göğsümde baskı var.", "source": "typed"}
            )
        ).json()
        assert state["screen"] == "question"
        assert state["question"]["clip_url"].startswith("/api/v1/clips/")
        state = await drive(client, sid, state)
        assert state["screen"] == "summary", state
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        assert summary["readback_text_tr"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/summary/approve",
            json={"section_ids": "all", "document_hash": summary["document_hash"]},
        )
        assert r.json()["screen"] == "readback"
        r = await client.post(
            f"/api/v1/sessions/{sid}/readback",
            files={"audio": ("r.webm", b"\x1aE\xdf\xa3" + b"0" * 64, "audio/webm")},
            data={"document_hash": summary["document_hash"], "duration_ms": "3000"},
        )
        assert r.status_code == 200
        r = await client.post(
            f"/api/v1/sessions/{sid}/signature",
            json={
                "document_hash": summary["document_hash"],
                "attestations": ATTESTATIONS,
                "signature_png_b64": PNG,
                "signed_at_client": "2026-12-10T10:05:00Z",
            },
        )
        assert r.status_code == 200, r.text
        assert (await client.get(f"/api/v1/sessions/{sid}/state")).json()["screen"] == "done"
        his = {"Authorization": f"Bearer {issuer.token('ops', 'svc', ['his_integration'])}"}
        bundle = (await client.get(f"/api/v1/sessions/{sid}/export/fhir", headers=his)).json()
        assert bundle["entry"][1]["resource"]["resourceType"] == "QuestionnaireResponse"
        chains = (await client.get("/internal/ops/chains", headers=INTERNAL)).json()["data"]
        assert all(v["ok"] for v in chains.values())


async def test_ranker_and_red_with_real_engine(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative", json={"text": "Ağrım var.", "source": "typed"}
            )
        ).json()
        rank_calls = [b for p, b in inference.calls if p == "/internal/rank"]
        assert rank_calls and state["question"]["item_id"] == rank_calls[-1]["eligible"][-1]
        # answer every T0 red-flag yes/no item "yes" until the engine raises RED
        n = 0
        while state["screen"] == "question" and n < 40:
            n += 1
            q = state["question"]
            value = "yes" if q["kind"] == "yes_no" and q["tier"] == "T0" else safe_value(q)
            state = (
                await client.post(
                    f"/api/v1/sessions/{sid}/answers",
                    json={"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"x{n}"},
                )
            ).json()
        assert state["screen"] == "red"
        assert state["red"]["text_tr"]
        replayed = real_app.state.services.engine.replay
        del replayed
