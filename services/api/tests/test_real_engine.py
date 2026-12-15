"""The same booth flow against the real ``onvizit_protocols`` engine and ``content/packs`` (when present)."""

from __future__ import annotations

import json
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
        # Static/ranker order under test: the decision model (tested in test_decision_gate.py) is off.
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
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


async def confirm_all(client, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    """The batched check at the end: confirm every pending fact."""
    if state["screen"] != "confirm":
        return state
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    assert r.status_code == 200, r.text
    return r.json()


async def drive(
    client, sid: str, state: dict[str, Any], limit: int = 80, confirm: bool = True
) -> dict[str, Any]:
    """Answer the questions; with ``confirm``, also pass the single batched check at the end."""
    n = 0
    while state["screen"] in ("question", "confirm") and n < limit:
        n += 1
        if state["screen"] == "confirm":
            if not confirm:
                break
            state = await confirm_all(client, sid, state)
            continue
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
        cardio = depts[[d["code"] for d in depts].index("kardiyoloji")]
        assert cardio["name_tr"] and cardio["names"]["en"] == "Cardiology"
        sid = await start(client, staff_headers, booked_department="kardiyoloji")
        state = await give_consent(client, sid)
        assert state["screen"] == "department", state
        state = (await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})).json()
        assert state["booked_department"]["code"] == "kardiyoloji"
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": "Göğsümde baskı var.", "source": "typed", "done": True},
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
        chains = (await client.get("/internal/ops/chains", headers=INTERNAL)).json()["data"]
        assert all(v["ok"] for v in chains.values())


async def test_ranker_and_red_with_real_engine(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": "Ağrım var.", "source": "typed", "done": True},
            )
        ).json()
        rank_calls = [b for p, b in inference.calls if p == "/internal/rank"]
        assert rank_calls
        first = [c["item_id"] for c in rank_calls[-1]["candidates"] if c["precedence"] == 0]
        assert state["question"]["item_id"] == first[-1]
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
        assert state["screen"] == "red_core"
        assert state["red"]["text_tr"]
        replayed = real_app.state.services.engine.replay
        del replayed


async def test_presented_item_dropped_from_eligible_does_not_deadlock(real_app, staff_headers, inference):
    """Review finding 1: ranker picks a T2 item, the patient finishes early, the engine now shows a T0
    red-flag item. The API must present and accept the engine's question (no 409 question_mismatch)."""
    inference.rank_item = "digestive_symptoms"
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "dahiliye"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                # Not "Midem bulanıyor": since sim review r11b M1 nausea is a told digestive_symptoms.
                json={"text": "Midem ağrıyor.", "source": "typed", "done": True},
            )
        ).json()
        n = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "digestive_symptoms":
            n += 1
            assert n < 40
            q = state["question"]
            state = (
                await client.post(
                    f"/api/v1/sessions/{sid}/answers",
                    json={
                        "item_id": q["item_id"],
                        "value": safe_value(q),
                        "mode": "typed",
                        "client_ts": f"a{n}",
                    },
                )
            ).json()
        assert state["question"]["item_id"] == "digestive_symptoms"
        inference.rank_item = None
        state = (await client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": "tired"})).json()
        assert state["screen"] == "question", state
        q = state["question"]
        assert q["item_id"] != "digestive_symptoms"
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": "after"},
        )
        assert r.status_code == 200, r.text
        state = await drive(client, sid, r.json())
        assert state["screen"] == "summary"


async def test_fact_edit_maps_text_to_typed_value(real_app, staff_headers, inference):
    """Review finding 2: an edited fact reaches the engine as a typed value for the item kind."""
    fact = {"item_id": "palpitations", "value": "yes", "label_tr": "Çarpıntı", "value_tr": "Var"}
    inference.extract_facts = [{**fact, "spans": [{"start": 0, "end": 5}]}]
    inference.rank_status = 500
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": "Kalbim çarpıyor", "source": "typed", "done": True},
            )
        ).json()
        assert state["screen"] == "question" and "palpitations" in state["deferred"]
        state = await drive(client, sid, state, confirm=False)
        assert state["screen"] == "confirm"  # the single check, at the end
        fid = next(f["fact_id"] for f in state["pending_confirmations"] if f["item_id"] == "palpitations")
        # Text the deterministic reader cannot map ("belki" now reads as "unknown", like an answer):
        # that fact alone stays to check (sim review round 2, R2-M1), nothing is recorded for it.
        bad = {"decisions": [{"fact_id": fid, "decision": "edit", "value": {"text": "mavi bulut"}}]}
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json=bad)
        assert r.status_code == 200, r.text
        [res] = r.json()["edit_results"]
        assert res["fact_id"] == fid and res["status"] == "needs_clarification"
        assert fid in [f["fact_id"] for f in r.json()["pending_confirmations"]]
        # The complaint, and since sim review r8 F13 the "no" diabetes and blood pressure implied by
        # "no long-term illness", are confirmed as they are.
        complaint = [
            {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
            if f["item_id"] != "palpitations"
        ]
        edit = {"decisions": [{"fact_id": fid, "decision": "edit", "value": {"text": "Hayır"}}, *complaint]}
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json=edit)
        assert r.status_code == 200, r.text
        assert r.json()["pending_confirmations"] == []
        # Pack revision 16 (item 17): palpitations = yes opened the palpitation questions, which used part
        # of the question budget; with the edit to "no" they close, so the engine may ask what is left.
        state = await drive(client, sid, r.json())
        assert state["pending_confirmations"] == [] and state["screen"] == "summary"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        items = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        assert items["palpitations"]["status"] == "answered"
        assert items["palpitations"]["value_tr"] == "Hayır"


async def test_summary_edit_keeps_typed_values_and_vaults_only_free_text(real_app, staff_headers, inference):
    """Review finding 3."""
    from sqlalchemy import select

    from onvizit_api.models import Event

    inference.rank_status = 500
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative", json={"text": "Ağrı", "source": "typed", "done": True}
            )
        ).json()
        state = await drive(client, sid, state)
        assert state["screen"] == "summary"
        r = await client.post(
            f"/api/v1/sessions/{sid}/summary/edits",
            json={"item_id": "chief_complaint", "value": "Başım da ağrıyor"},
        )
        assert r.status_code == 200, r.text
        bad = {"item_id": "chest_pain_present", "value": "belki"}
        assert (await client.post(f"/api/v1/sessions/{sid}/summary/edits", json=bad)).status_code == 422
        r = await client.post(
            f"/api/v1/sessions/{sid}/summary/edits", json={"item_id": "chest_pain_present", "value": "Evet"}
        )
        assert r.status_code == 200, r.text
        items = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        assert items["chest_pain_present"]["value_tr"] == "Evet"
    async with real_app.state.services.sessionmaker() as db:
        rows = (
            await db.execute(
                select(Event.payload).where(Event.session_id == sid, Event.type == "summary_edited")
            )
        ).scalars()
        values = {p["item_id"]: p["value"] for p in rows}
    assert values["chest_pain_present"] == "yes"
    assert values["chief_complaint"].startswith("txt_")


async def sign_from_summary(client, sid: str) -> None:
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    r = await client.post(
        f"/api/v1/sessions/{sid}/summary/approve",
        json={"section_ids": "all", "document_hash": summary["document_hash"]},
    )
    assert r.json()["screen"] == "readback", r.text
    r = await client.post(
        f"/api/v1/sessions/{sid}/readback",
        files={"audio": ("r.webm", b"\x1aE\xdf\xa3" + b"0" * 64, "audio/webm")},
        data={"document_hash": summary["document_hash"], "duration_ms": "3000"},
    )
    assert r.status_code == 200, r.text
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


async def test_research_codes_come_from_replayed_answers(real_app, staff_headers, inference, tmp_path):
    """Answers from confirmed facts are coded in the research record too."""
    services = real_app.state.services
    services.settings = services.settings.model_copy(
        update={"research_enabled": True, "ethics_approval_ref": "ETK-1"}
    )
    fact = {"item_id": "palpitations", "value": "yes", "label_tr": "Çarpıntı", "value_tr": "Var"}
    inference.extract_facts = [{**fact, "spans": [{"start": 0, "end": 5}]}]
    inference.rank_status = 500
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": "Göğsüm ağrıyor", "source": "typed", "done": True},
            )
        ).json()
        state = await drive(client, sid, state)
        assert state["screen"] == "summary", state
        await sign_from_summary(client, sid)
        r = await client.post(
            f"/api/v1/sessions/{sid}/research",
            json={"consent": True, "terms_version": "r1", "text_sha256": "a" * 64},
        )
        assert r.status_code == 200, r.text
    (path,) = (tmp_path / "objects" / "research").rglob("record.json")
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["coded_answers"]["palpitations"] == "yes"
    assert record["dsl_version"] == 2 and len(record["pack_hash"]) == 64


async def test_sign_requires_full_approval(real_app, staff_headers, inference):
    """Review finding 11: one approved section is not enough; signing needs the readback screen."""
    inference.rank_status = 500
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative", json={"text": "Ağrı", "source": "typed", "done": True}
            )
        ).json()
        state = await drive(client, sid, state)
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        assert len(summary["sections"]) > 1
        first = summary["sections"][0]["section_id"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/summary/approve",
            json={"section_ids": [first], "document_hash": summary["document_hash"]},
        )
        assert r.json()["screen"] == "summary"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        r = await client.post(
            f"/api/v1/sessions/{sid}/signature",
            json={
                "document_hash": summary["document_hash"],
                "attestations": ATTESTATIONS,
                "signature_png_b64": PNG,
                "signed_at_client": "2026-12-10T10:05:00Z",
            },
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_screen", r.text
        await sign_from_summary(client, sid)


async def signed_session(client, staff_headers, inference, research_interest: bool | None) -> str:
    inference.rank_status = 500
    sid = await start(client, staff_headers)
    await give_consent(client, sid, research_interest=research_interest)
    await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    state = (
        await client.post(
            f"/api/v1/sessions/{sid}/narrative",
            json={"text": "Göğsüm ağrıyor", "source": "typed", "done": True},
        )
    ).json()
    state = await drive(client, sid, state)
    assert state["screen"] == "summary", state
    await sign_from_summary(client, sid)
    return sid


async def screen_of(client, sid: str) -> str:
    return str((await client.get(f"/api/v1/sessions/{sid}/state")).json()["screen"])


async def test_research_screen_follows_signing_when_the_patient_asked(real_app, staff_headers, inference):
    """Live bug: the research question never showed. The real engine routes to it only for a
    consent that carries the research wish; the booth's tick must reach the engine."""
    services = real_app.state.services
    services.settings = services.settings.model_copy(
        update={"research_enabled": True, "ethics_approval_ref": "ETK-1"}
    )
    async with client_for(real_app) as client:
        sid = await signed_session(client, staff_headers, inference, research_interest=True)
        assert await screen_of(client, sid) == "research"
        r = await client.post(f"/api/v1/sessions/{sid}/research", json={"consent": False})
        assert r.status_code == 200, r.text
        assert await screen_of(client, sid) == "done"
        # No tick on the consent screen: no research question.
        sid = await signed_session(client, staff_headers, inference, research_interest=False)
        assert await screen_of(client, sid) == "done"
        # The tick is a wish, not a consent: the ledger holds no research grant.
        r = await client.get(f"/api/v1/sessions/{sid}/state")
        assert "research" not in r.json()["consents"]


async def test_research_wish_is_ignored_while_research_is_off(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await signed_session(client, staff_headers, inference, research_interest=True)
        assert await screen_of(client, sid) == "done"
