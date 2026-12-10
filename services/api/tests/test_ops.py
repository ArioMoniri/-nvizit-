"""Ops internal endpoints, four-eyes actions, model registry and FHIR export."""

from __future__ import annotations

import uuid

import asyncpg
import pytest

from tests.conftest import INTERNAL, ops_headers
from tests.flows import start, to_signed

pytestmark = pytest.mark.integration
MODEL = {
    "provider": "anthropic",
    "endpoint": "https://llm.internal/v1",
    "model": "ranker-small",
    "timeout_ms": 800,
    "enabled": True,
}


async def test_internal_token_required(client):
    assert (await client.get("/internal/models")).status_code == 401
    assert (await client.get("/internal/models", headers={"X-Internal-Token": "wrong"})).status_code == 401
    r = await client.get("/internal/models", headers=INTERNAL)
    assert r.status_code == 200 and r.json() == []


async def test_four_eyes_model_registry(client, issuer, raw_dsn):
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    r = await client.put("/internal/ops/models/ranker", json=MODEL, headers=alice)
    assert r.status_code == 202
    action_id = r.json()["action_id"]
    pending = (await client.get("/internal/ops/actions/pending", headers=INTERNAL)).json()["data"]
    assert [p["action_id"] for p in pending] == [action_id]
    r = await client.post(f"/internal/ops/actions/{action_id}/approve", headers=alice)
    assert r.status_code == 403 and r.json()["error"]["code"] == "four_eyes_same_user"
    bob_same_key = ops_headers(issuer, "bob", ["platform_operator"], cred="key-alice")
    r = await client.post(f"/internal/ops/actions/{action_id}/approve", headers=bob_same_key)
    assert r.json()["error"]["code"] == "four_eyes_same_authenticator"
    viewer = ops_headers(issuer, "carol", ["auditor"], cred="key-carol")
    assert (
        await client.post(f"/internal/ops/actions/{action_id}/approve", headers=viewer)
    ).status_code == 403
    assert (await client.get("/internal/models", headers=INTERNAL)).json() == []
    bob = ops_headers(issuer, "bob", ["platform_operator"], cred="key-bob")
    r = await client.post(f"/internal/ops/actions/{action_id}/approve", headers=bob)
    assert r.status_code == 200 and r.json()["status"] == "executed"
    models = (await client.get("/internal/models", headers=INTERNAL)).json()
    assert models[0]["model"] == "ranker-small" and models[0]["updated_by"] == "alice"
    assert (await client.post(f"/internal/ops/actions/{action_id}/approve", headers=bob)).status_code == 409
    conn = await asyncpg.connect(raw_dsn)
    try:
        rows = await conn.fetch(
            "SELECT action, details FROM audit_log WHERE stream='admin_audit.v1' ORDER BY id"
        )
    finally:
        await conn.close()
    actions = [r["action"] for r in rows]
    assert actions == ["action.requested", "action.approved", "action.executed"]
    import json

    approved = json.loads(rows[1]["details"])
    assert approved["requester"]["credential_id"] == "key-alice"
    assert approved["approver"]["credential_id"] == "key-bob"
    r = await client.put("/internal/ops/models/ranker", json={**MODEL, "timeout_ms": 900}, headers=alice)
    await client.post(f"/internal/ops/actions/{r.json()['action_id']}/approve", headers=bob)
    assert (await client.get("/internal/ops/models", headers=INTERNAL)).json()["data"][0]["timeout_ms"] == 900


async def test_four_eyes_requires_credential_and_expires(client, issuer, raw_dsn):
    nocred = ops_headers(issuer, "alice", ["platform_operator"], cred=None)
    r = await client.put("/internal/ops/models/planner", json=MODEL, headers=nocred)
    assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_unresolved"
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    action_id = (await client.put("/internal/ops/models/planner", json=MODEL, headers=alice)).json()[
        "action_id"
    ]
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute("UPDATE pending_actions SET expires_at = now() - interval '1 second'")
    finally:
        await conn.close()
    bob = ops_headers(issuer, "bob", ["platform_operator"], cred="key-bob")
    r = await client.post(f"/internal/ops/actions/{action_id}/approve", headers=bob)
    assert r.status_code == 410
    r = await client.post(f"/internal/ops/actions/{uuid.uuid4()}/approve", headers=bob)
    assert r.status_code == 404


async def test_four_eyes_needs_hardware_key_login(client, issuer):
    """acr=webauthn and "hwk" in amr are required of requester and approver."""
    for acr, amr in (("2", ["pwd", "hwk"]), ("webauthn", ["pwd", "otp"])):
        sid = issuer.login("alice", "key-alice")
        token = issuer.token("ops", "alice", ["platform_operator"], acr=acr, amr=amr, sid=sid)
        r = await client.put(
            "/internal/ops/models/planner",
            json=MODEL,
            headers={"Authorization": f"Bearer {token}", **INTERNAL},
        )
        assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_required"


async def test_credential_resolved_from_keycloak_admin_api(client, issuer):
    # Login event for this session wins, even with several registered keys.
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    issuer.webauthn["alice"].append("key-alice-backup")
    r = await client.put("/internal/ops/models/planner", json=MODEL, headers=alice)
    assert r.status_code == 202
    assert issuer.admin_token_requests == 1 and issuer.admin_calls == ["events"]
    # No login event for the token's session: the user's only WebAuthn credential is used.
    token = issuer.token("ops", "bob", ["platform_operator"], acr="webauthn", amr=["pwd", "hwk"], sid="other")
    issuer.webauthn["bob"] = ["key-bob"]
    r = await client.post(
        f"/internal/ops/actions/{r.json()['action_id']}/approve",
        headers={"Authorization": f"Bearer {token}", **INTERNAL},
    )
    assert r.status_code == 200 and r.json()["status"] == "executed"
    assert issuer.admin_calls[-2:] == ["events", "credentials"] and issuer.admin_token_requests == 1
    # Several keys and no matching login event: ambiguous, refused.
    issuer.webauthn["bob"].append("key-bob-2")
    r = await client.put(
        "/internal/ops/models/planner", json=MODEL, headers={"Authorization": f"Bearer {token}", **INTERNAL}
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_unresolved"
    # Admin API down: fail closed with a retryable 503.
    issuer.admin_available = False
    r = await client.put("/internal/ops/models/planner", json=MODEL, headers=alice)
    assert r.status_code == 503 and r.json()["error"]["code"] == "auth_unavailable"


async def test_pack_promotion_four_eyes(client, issuer):
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    bob = ops_headers(issuer, "bob", ["platform_operator"], cred="key-bob")
    r = await client.post(
        "/internal/ops/packs/kardiyoloji/promote", json={"pack_hash": "sha256:abc"}, headers=alice
    )
    await client.post(f"/internal/ops/actions/{r.json()['action_id']}/approve", headers=bob)
    packs = (await client.get("/internal/ops/packs", headers=INTERNAL)).json()["data"]
    assert packs[0]["department"] == "kardiyoloji" and packs[0]["pack_hash"] == "sha256:abc"


async def test_fhir_export_service_account(client, staff_headers, issuer):
    sid, signed = await to_signed(client, staff_headers)
    his = {"Authorization": f"Bearer {issuer.token('ops', 'svc-his', ['his_integration'])}"}
    r = await client.get(f"/api/v1/sessions/{sid}/export/fhir", headers=his)
    assert r.status_code == 200
    bundle = r.json()
    kinds = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert kinds == ["Patient", "QuestionnaireResponse", "DocumentReference"]
    patient, qr, doc = (e["resource"] for e in bundle["entry"])
    assert patient["identifier"][0]["value"] == "P-778899"
    notes = next(i for i in qr["item"] if i["linkId"] == "notes")
    assert notes["answer"][0]["valueString"] == "Geceleri daha kötü oluyor."
    onset = next(i for i in qr["item"] if i["linkId"] == "onset_days")
    assert {"valueInteger": 2} in onset["answer"]
    assert doc["id"] == signed["signed_document_id"]
    access = (await client.get("/internal/ops/access", headers=INTERNAL)).json()["data"]
    assert access[0]["action"] == "export.fhir" and access[0]["details"] == {"basis": "service_account"}


async def test_fhir_export_needs_four_eyes_or_break_glass(client, staff_headers, issuer):
    sid, _ = await to_signed(client, staff_headers)
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    r = await client.get(f"/api/v1/sessions/{sid}/export/fhir", headers=alice)
    assert r.status_code == 403 and r.json()["error"]["code"] == "four_eyes_required"
    action = (await client.post(f"/internal/ops/exports/{sid}/request", headers=alice)).json()
    bob = ops_headers(issuer, "bob", ["platform_operator"], cred="key-bob")
    await client.post(f"/internal/ops/actions/{action['action_id']}/approve", headers=bob)
    assert (await client.get(f"/api/v1/sessions/{sid}/export/fhir", headers=alice)).status_code == 200
    assert (await client.get(f"/api/v1/sessions/{sid}/export/fhir", headers=bob)).status_code == 403
    glass = ops_headers(issuer, "dan", ["ops_break_glass"], cred="key-dan")
    r = await client.get(
        f"/api/v1/sessions/{sid}/export/fhir", headers={**glass, "X-Break-Glass-Reason": "x"}
    )
    assert r.status_code == 422
    r = await client.get(
        f"/api/v1/sessions/{sid}/export/fhir", headers={**glass, "X-Break-Glass-Reason": "emergency_care"}
    )
    assert r.status_code == 200


async def test_fhir_export_unsigned_and_unknown(client, staff_headers, issuer):
    his = {"Authorization": f"Bearer {issuer.token('ops', 'svc-his', ['his_integration'])}"}
    sid = await start(client, staff_headers)
    from tests.flows import give_consent

    await give_consent(client, sid)
    r = await client.get(f"/api/v1/sessions/{sid}/export/fhir", headers=his)
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_signed"
    r = await client.get(f"/api/v1/sessions/{uuid.uuid4()}/export/fhir", headers=his)
    assert r.status_code == 404
    other = await start(client, staff_headers)
    r = await client.get(f"/api/v1/sessions/{other}/export/fhir", headers=his)
    assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
    r = await client.get(f"/api/v1/signed-documents/{uuid.uuid4()}/verify", headers=his)
    assert r.status_code == 404


async def test_ops_counts(client, staff_headers):
    await to_signed(client, staff_headers)
    await start(client, staff_headers)
    funnel = (await client.get("/internal/ops/funnel?range=day", headers=INTERNAL)).json()
    assert funnel["source"] == "event_store"
    reached = {r["screen"]: r["sessions"] for r in funnel["data"]["reached"]}
    assert reached["consent"] == 2 and reached["research"] == 1 and reached["red"] == 0
    assert funnel["data"]["status"] == {"active": 1, "completed": 1}
    durations = (await client.get("/internal/ops/durations?range=6m", headers=INTERNAL)).json()["data"]
    assert durations["completed"] == 1 and durations["p90_s"] >= 0
    medlog = (await client.get("/internal/ops/medlog?range=day", headers=INTERNAL)).json()
    assert medlog["source"] == "medlog"
    lanes = {x["lane"]: x for x in medlog["data"]}
    assert lanes["ranker"]["stages"]["outcome_linked"] >= 1
    r = await client.get("/internal/ops/medlog", headers=INTERNAL, params={"run_id": str(uuid.uuid4())})
    assert r.json()["data"] == []
    assert (await client.get("/internal/ops/fatigue", headers=INTERNAL)).json()["data"]["rate"] == 0.0
    assert (await client.get("/internal/ops/durations?range=day&x=1", headers=INTERNAL)).status_code == 200
    assert (await client.get("/internal/ops/funnel?range=year", headers=INTERNAL)).status_code == 422


async def test_empty_ops_data_is_null_not_invented(client):
    assert (await client.get("/internal/ops/durations", headers=INTERNAL)).json()["data"] is None
    assert (await client.get("/internal/ops/fatigue", headers=INTERNAL)).json()["data"]["rate"] is None
    assert (await client.get("/internal/ops/red", headers=INTERNAL)).json()["data"] == []


async def test_post_medlog_from_inference(client):
    run = str(uuid.uuid4())
    body = {
        "run_id": run,
        "lane": "stt",
        "stage": "requested",
        "model_id": "scribe",
        "model_version": "v2",
        "input_ref": "sha256:abc",
    }
    r = await client.post("/internal/medlog", json=body, headers=INTERNAL)
    assert r.status_code == 201 and r.json()["created"] is True
    r = await client.post("/internal/medlog", json=body, headers=INTERNAL)
    assert r.json()["created"] is False
    r = await client.post("/internal/medlog", json={**body, "model_id": "other"}, headers=INTERNAL)
    assert r.status_code == 409
    r = await client.post("/internal/medlog", json={**body, "run_id": "nope"}, headers=INTERNAL)
    assert r.status_code == 422
    detail = (await client.get(f"/internal/ops/medlog?run_id={run}", headers=INTERNAL)).json()["data"]
    assert detail[0]["lane"] == "stt" and len(detail[0]["hash"]) == 64


async def test_stage_less_medlog_record_from_inference_writer(client):
    """services/inference MedlogWriter posts one record per call with Bearer auth and an outcome."""
    run = str(uuid.uuid4())
    record = {
        "run_id": run,
        "lane": "planner",
        "model_id": "qwen",
        "model_version": "q1+prompt:p1",
        "input_ref": "sha256:in",
        "output_ref": "sha256:out",
        "schema_valid": True,
        "latency_ms": 40,
        "outcome": "ok",
        "session_id": None,
    }
    bearer = {"Authorization": f"Bearer {INTERNAL['X-Internal-Token']}"}
    assert (
        await client.post("/internal/medlog", json=record, headers={"Authorization": "Bearer x"})
    ).status_code == 401
    r = await client.post("/internal/medlog", json=record, headers=bearer)
    assert r.status_code == 201 and r.json()["stages"] == ["requested", "responded", "validated"]
    assert (await client.post("/internal/medlog", json=record, headers=bearer)).json()["created"] is False
    failed = {**record, "run_id": str(uuid.uuid4()), "outcome": "timeout", "schema_valid": True}
    assert (await client.post("/internal/medlog", json=failed, headers=bearer)).json()["stages"] == [
        "requested"
    ]
    no_outcome = {k: v for k, v in record.items() if k != "outcome"}
    assert (await client.post("/internal/medlog", json=no_outcome, headers=bearer)).status_code == 422
    detail = (await client.get(f"/internal/ops/medlog?run_id={run}", headers=INTERNAL)).json()["data"]
    assert [d["stage"] for d in detail] == ["requested", "responded", "validated"]


async def test_judgement_waits_for_remote_validated_stage(client, app):
    from onvizit_api import medlog

    sm = app.state.services.sessionmaker

    run = uuid.uuid4()
    async with sm() as db, db.begin():
        assert await medlog.judge(db, run, "planner", "partial", "accepted:1/2", None) == "pending"
        assert await medlog.judge(db, run, "planner", "partial", "accepted:1/2", None) == "pending"
        assert await medlog.apply_pending(db, uuid.uuid4()) is False
    record = {
        "run_id": str(run),
        "lane": "planner",
        "model_id": "qwen",
        "model_version": "q1",
        "input_ref": "sha256:in",
        "output_ref": "sha256:out",
        "schema_valid": True,
        "latency_ms": 40,
        "outcome": "ok",
    }
    assert (await client.post("/internal/medlog", json=record, headers=INTERNAL)).status_code == 201
    detail = (await client.get(f"/internal/ops/medlog?run_id={run}", headers=INTERNAL)).json()["data"]
    assert [d["stage"] for d in detail][-1] == "partial"
    async with sm() as db, db.begin():
        assert await medlog.judge(db, run, "planner", "contradicted", "x", None) == "skipped"
        failed = uuid.uuid4()
        await medlog.write(
            db,
            medlog.MedlogEntry(
                run_id=failed,
                lane="ranker",
                stage="requested",
                model_id="m",
                model_version="v",
                input_ref="sha256:i",
            ),
        )
        assert await medlog.judge(db, failed, "ranker", "contradicted", "x", None) == "skipped"
        with pytest.raises(ValueError):
            await medlog.judge(db, failed, "ranker", "validated", "x", None)


async def test_health_endpoints(client):
    assert (await client.get("/healthz")).json() == {"status": "ok"}
    assert (await client.get("/readyz")).status_code == 200
    assert (await client.get("/version")).json()["service"] == "onvizit-api"
    metrics = (await client.get("/metrics")).text
    assert "onvizit_http_requests_total" in metrics
