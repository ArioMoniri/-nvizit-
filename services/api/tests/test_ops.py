"""Ops internal endpoints, four-eyes actions, model registry and FHIR export."""

from __future__ import annotations

import uuid

import asyncpg
import pytest

from tests.conftest import INFERENCE, INTERNAL, WEB_TOKEN, make_settings, ops_headers
from tests.flows import start, to_signed

pytestmark = pytest.mark.integration
MODEL = {
    "provider": "anthropic",
    "endpoint": "https://llm.internal/v1",
    "model": "ranker-small",
    "timeout_ms": 800,
    "enabled": True,
}


def model_action(lane: str, model: dict) -> dict:
    return {"kind": "model.update", "target": lane, "payload": model}


async def test_internal_token_required(client):
    assert (await client.get("/internal/models")).status_code == 401
    assert (await client.get("/internal/models", headers={"X-Internal-Token": "wrong"})).status_code == 401
    r = await client.get("/internal/models", headers=INFERENCE)
    assert r.status_code == 200 and r.json() == []


async def test_four_eyes_model_registry(client, issuer, raw_dsn):
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    r = await client.post("/internal/ops/actions", json=model_action("ranker", MODEL), headers=alice)
    assert r.status_code == 202
    action_id = r.json()["action_id"]
    pending = (await client.get("/internal/ops/actions/pending", headers=INTERNAL)).json()
    assert [p["action_id"] for p in pending] == [action_id]
    assert pending[0]["requested_authenticator"] == "key-alice" and pending[0]["requested_by"] == "alice"
    assert pending[0]["summary_tr"] == "ranker modeli: ranker-small (800 ms)"
    r = await client.post(f"/internal/ops/actions/{action_id}/approve", headers=alice)
    assert r.status_code == 403 and r.json()["error"]["code"] == "four_eyes_same_user"
    bob_same_key = ops_headers(issuer, "bob", ["platform_operator"], cred="key-alice")
    r = await client.post(f"/internal/ops/actions/{action_id}/approve", headers=bob_same_key)
    assert r.json()["error"]["code"] == "four_eyes_same_authenticator"
    viewer = ops_headers(issuer, "carol", ["auditor"], cred="key-carol")
    assert (
        await client.post(f"/internal/ops/actions/{action_id}/approve", headers=viewer)
    ).status_code == 403
    assert (await client.get("/internal/models", headers=INFERENCE)).json() == []
    bob = ops_headers(issuer, "bob", ["platform_operator"], cred="key-bob")
    r = await client.post(f"/internal/ops/actions/{action_id}/approve", headers=bob)
    assert r.status_code == 200 and r.json()["status"] == "executed"
    models = (await client.get("/internal/models", headers=INFERENCE)).json()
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
    r = await client.post(
        "/internal/ops/actions", json=model_action("ranker", {**MODEL, "timeout_ms": 900}), headers=alice
    )
    await client.post(f"/internal/ops/actions/{r.json()['action_id']}/approve", headers=bob)
    assert (await client.get("/internal/ops/models", headers=INTERNAL)).json()[0]["timeout_ms"] == 900


async def test_four_eyes_requires_credential_and_expires(client, issuer, raw_dsn):
    nocred = ops_headers(issuer, "alice", ["platform_operator"], cred=None)
    r = await client.post("/internal/ops/actions", json=model_action("planner", MODEL), headers=nocred)
    assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_unresolved"
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    action_id = (
        await client.post("/internal/ops/actions", json=model_action("planner", MODEL), headers=alice)
    ).json()["action_id"]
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
        r = await client.post(
            "/internal/ops/actions",
            json=model_action("planner", MODEL),
            headers={"Authorization": f"Bearer {token}", **INTERNAL},
        )
        assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_required"


async def test_credential_resolved_from_keycloak_admin_api(client, issuer):
    # Login event for this session wins, even with several registered keys.
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    issuer.webauthn["alice"].append("key-alice-backup")
    r = await client.post("/internal/ops/actions", json=model_action("planner", MODEL), headers=alice)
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
    r = await client.post(
        "/internal/ops/actions",
        json=model_action("planner", MODEL),
        headers={"Authorization": f"Bearer {token}", **INTERNAL},
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_unresolved"
    # Admin API down: fail closed with a retryable 503.
    issuer.admin_available = False
    r = await client.post("/internal/ops/actions", json=model_action("planner", MODEL), headers=alice)
    assert r.status_code == 503 and r.json()["error"]["code"] == "auth_unavailable"


async def test_pack_promotion_four_eyes(client, issuer):
    alice = ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    bob = ops_headers(issuer, "bob", ["platform_operator"], cred="key-bob")
    promote = {"kind": "pack.promote", "target": "kardiyoloji@2.5.0", "payload": {"canary_percent": 10}}
    bad = {**promote, "target": "kardiyoloji"}
    assert (await client.post("/internal/ops/actions", json=bad, headers=alice)).status_code == 422
    bad = {**promote, "payload": {"canary_percent": 101}}
    assert (await client.post("/internal/ops/actions", json=bad, headers=alice)).status_code == 422
    r = await client.post("/internal/ops/actions", json=promote, headers=alice)
    assert r.status_code == 202
    # content_reviewer may approve pack.* actions; auditors may not.
    auditor = ops_headers(issuer, "eve", ["auditor"], cred="key-eve")
    assert (
        await client.post(f"/internal/ops/actions/{r.json()['action_id']}/approve", headers=auditor)
    ).status_code == 403
    reviewer = ops_headers(issuer, "rita", ["content_reviewer"], cred="key-rita")
    approved = await client.post(f"/internal/ops/actions/{r.json()['action_id']}/approve", headers=reviewer)
    assert approved.json()["status"] == "executed"
    packs = (await client.get("/internal/ops/packs", headers=INTERNAL)).json()
    canary = next(p for p in packs if p["pack_id"] == "kardiyoloji@2.5.0")
    assert canary["canary_percent"] == 10 and canary["state"] == "canary"
    assert any(p["state"] == "active" for p in packs)
    # a reviewer cannot approve a model change
    r = await client.post("/internal/ops/actions", json=model_action("ranker", MODEL), headers=bob)
    assert (
        await client.post(f"/internal/ops/actions/{r.json()['action_id']}/approve", headers=reviewer)
    ).status_code == 403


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
    access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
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
    fatigue = (await client.get("/internal/ops/fatigue", headers=INTERNAL)).json()
    assert fatigue["finish_early"] == {"rate": 0.0, "count": 0, "sessions": 2}
    assert fatigue["per_turn"][0]["turn"] == 1 and fatigue["where"] == []
    assert fatigue["value_per_minute"][0]["dimension"] == "department"
    assert (await client.get("/internal/ops/durations?range=day&x=1", headers=INTERNAL)).status_code == 200
    assert (await client.get("/internal/ops/funnel?range=year", headers=INTERNAL)).status_code == 422


async def test_empty_ops_data_is_null_not_invented(client):
    assert (await client.get("/internal/ops/durations", headers=INTERNAL)).json()["data"] is None
    fatigue = (await client.get("/internal/ops/fatigue", headers=INTERNAL)).json()
    assert fatigue == {
        "per_turn": [],
        "finish_early": {"rate": None, "count": 0, "sessions": 0},
        "where": [],
        "value_per_minute": [],
    }
    safety = (await client.get("/internal/ops/safety", headers=INTERNAL)).json()
    assert safety == {"red_events_today": [], "under_triage": [], "agreement": []}
    assert (await client.get(f"/internal/medlog/{uuid.uuid4()}", headers=INTERNAL)).status_code == 404
    assert (await client.get("/internal/ops/voice/evals/hb-c10", headers=INTERNAL)).json() == {}
    assert (await client.get("/internal/ops/voice/build-jobs", headers=INTERNAL)).json() == []
    window = {"start": "2026-12-10T00:00:00Z", "end": "2026-12-09T00:00:00Z"}
    assert (await client.get("/internal/ops/fatigue", params=window, headers=INTERNAL)).status_code == 422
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
    r = await client.post("/internal/medlog", json=body, headers=INFERENCE)
    assert r.status_code == 201 and r.json()["created"] is True
    r = await client.post("/internal/medlog", json=body, headers=INFERENCE)
    assert r.json()["created"] is False
    r = await client.post("/internal/medlog", json={**body, "model_id": "other"}, headers=INFERENCE)
    assert r.status_code == 409
    r = await client.post("/internal/medlog", json={**body, "run_id": "nope"}, headers=INFERENCE)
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
    bearer = {"Authorization": f"Bearer {INFERENCE['X-Internal-Token']}"}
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
    assert (await client.post("/internal/medlog", json=record, headers=INFERENCE)).status_code == 201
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


async def test_metrics_service_contract(client, staff_headers, issuer):
    """services/metrics sends X-Onvizit-Internal-Token and forwards the operator's JWT."""
    from prometheus_client import REGISTRY

    def completed() -> float:
        labels = {"department": "kardiyoloji", "outcome": "completed", "mode": "typed"}
        return REGISTRY.get_sample_value("onvizit_session_duration_seconds_count", labels) or 0.0

    def started() -> float:
        labels = {"department": "none", "mode": "typed"}
        return REGISTRY.get_sample_value("onvizit_sessions_started_total", labels) or 0.0

    before, started_before = completed(), started()
    metrics_headers = {"X-Onvizit-Internal-Token": INTERNAL["X-Internal-Token"]}
    await to_signed(client, staff_headers)
    assert completed() == before + 1 and started() >= started_before + 1
    runs = (await client.get("/internal/ops/medlog?lane=ranker", headers=metrics_headers)).json()
    assert runs["data"][0]["lane"] == "ranker"
    detail = await client.get("/internal/ops/medlog?range=day", headers=metrics_headers)
    assert detail.status_code == 200
    run = await _any_run(client, "ranker")
    record = (await client.get(f"/internal/medlog/{run}", headers=metrics_headers)).json()
    assert record["lane"] == "ranker" and record["outcome"] == "ok" and record["schema_valid"] is True
    assert record["stages"][:3] == ["requested", "responded", "validated"] and len(record["hash"]) == 64
    assert "prompt" not in record
    # audit of operator actions performed through services/metrics
    op = ops_headers(issuer, "olga", ["platform_operator"], cred="key-olga")
    body = {"action": "gpu.warm", "target": "llm_gpu"}
    r = await client.post("/internal/ops/audit", json=body, headers=op)
    assert r.status_code == 201 and len(r.json()["hash"]) == 64
    staff = {**metrics_headers, **staff_headers}
    assert (await client.post("/internal/ops/audit", json=body, headers=staff)).status_code == 401
    bad = {"action": "gpu warm", "target": "llm_gpu"}
    assert (await client.post("/internal/ops/audit", json=bad, headers=op)).status_code == 422
    # wrong audience is refused
    wrong = issuer.token(
        "ops", "olga", ["platform_operator"], acr="webauthn", amr=["pwd", "hwk"], aud="other"
    )
    r = await client.post(
        "/internal/ops/audit", json=body, headers={"Authorization": f"Bearer {wrong}", **INTERNAL}
    )
    assert r.status_code == 401


async def _any_run(client, lane: str) -> str:
    from sqlalchemy import select

    from onvizit_api.models import MedlogRecord

    async with client._transport.app.state.services.sessionmaker() as db:
        return str(
            (await db.execute(select(MedlogRecord.run_id).where(MedlogRecord.lane == lane))).scalars().first()
        )


async def test_access_review_from_keycloak(client, issuer):
    ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")
    issuer.users = [
        {"id": "alice", "username": "a.yilmaz", "enabled": True, "createdTimestamp": 1764000000000},
        {"id": "ghost", "username": "eski", "enabled": False, "createdTimestamp": 1764000000000},
    ]
    issuer.realm_roles = {"alice": ["platform_operator", "default-roles-ops"], "ghost": ["auditor"]}
    body = (await client.get("/internal/ops/access", headers=INTERNAL)).json()
    assert body["inactivity_days"] == 60 and body["realms"][0]["realm"] == "ops"
    alice, ghost = body["realms"][0]["accounts"]
    assert alice["roles"] == ["platform_operator"] and alice["last_login_at"].endswith("Z")
    assert alice["inactivity_disable_at"] > alice["last_login_at"] and alice["disabled"] is False
    assert ghost["last_login_at"] is None and ghost["disabled"] is True
    assert ghost["inactivity_disable_at"].startswith("2026-01-23")
    issuer.admin_available = False
    r = await client.get("/internal/ops/access", headers=INTERNAL)
    assert r.status_code == 503


async def test_break_glass_export_requires_webauthn(client, staff_headers, issuer):
    """Review finding 10: break-glass PHI export needs a hardware-key login and a resolvable key."""
    sid, _ = await to_signed(client, staff_headers)
    glass = {"X-Break-Glass-Reason": "emergency_care"}
    pwd_only = issuer.token("ops", "dan", ["ops_break_glass"], acr="1", amr=["pwd"])
    r = await client.get(
        f"/api/v1/sessions/{sid}/export/fhir", headers={**glass, "Authorization": f"Bearer {pwd_only}"}
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_required"
    no_key = issuer.token("ops", "dan", ["ops_break_glass"], acr="webauthn", amr=["pwd", "hwk"], sid="x")
    r = await client.get(
        f"/api/v1/sessions/{sid}/export/fhir", headers={**glass, "Authorization": f"Bearer {no_key}"}
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "authenticator_unresolved"
    ok = ops_headers(issuer, "dan", ["ops_break_glass"], cred="key-dan")
    assert (
        await client.get(f"/api/v1/sessions/{sid}/export/fhir", headers={**ok, **glass})
    ).status_code == 200


async def test_internal_role_is_bound_to_the_token(app, client, tmp_path):
    """Each internal caller has its own token; the role comes from the token, never from a header."""
    record = {
        "run_id": str(uuid.uuid4()),
        "lane": "ranker",
        "model_id": "qwen",
        "model_version": "q1+prompt:p1",
        "input_ref": "sha256:in",
        "output_ref": "sha256:out",
        "schema_valid": True,
        "latency_ms": 40,
        "outcome": "ok",
        "session_id": None,
    }
    forged = {**INTERNAL, "X-Onvizit-Actor-Role": "inference"}
    assert (await client.post("/internal/medlog", json=record, headers=forged)).status_code == 403
    assert (await client.get("/internal/models", headers=forged)).status_code == 403
    forged_ops = {**INFERENCE, "X-Onvizit-Actor-Role": "metrics"}
    assert (await client.get("/internal/ops/fatigue", headers=forged_ops)).status_code == 403
    web = {"X-Internal-Token": WEB_TOKEN}
    assert (await client.get("/internal/ops/fatigue", headers=web)).status_code == 403
    assert (await client.get("/internal/ops/fatigue", headers=INTERNAL)).status_code == 200
    declared = {**INTERNAL, "X-Onvizit-Actor-Role": "metrics"}
    assert (await client.get("/internal/ops/fatigue", headers=declared)).status_code == 200
    assert (await client.post("/internal/medlog", json=record, headers=INFERENCE)).status_code == 201

    services = app.state.services
    per_caller = services.settings
    services.settings = per_caller.model_copy(update={"internal_tokens": "", "internal_token": "shared"})
    try:  # test/dev only: one shared token, no role binding
        shared = {"X-Internal-Token": "shared"}
        assert (await client.get("/internal/ops/fatigue", headers=shared)).status_code == 200
        assert (await client.get("/internal/ops/fatigue", headers=INTERNAL)).status_code == 401
    finally:
        services.settings = per_caller

    db = "postgresql+asyncpg://u:p@db/x"
    with pytest.raises(ValueError, match="ONVIZIT_INTERNAL_TOKENS"):
        make_settings(db, tmp_path, env="production", internal_tokens="", internal_token="shared")
    with pytest.raises(ValueError, match="ONVIZIT_INTERNAL_TOKENS"):
        make_settings(db, tmp_path, internal_tokens="metrics")
    with pytest.raises(ValueError, match="ONVIZIT_INTERNAL_TOKENS"):
        make_settings(db, tmp_path, internal_tokens="someone=tok")
    with pytest.raises(ValueError, match="own token"):
        make_settings(db, tmp_path, internal_tokens="metrics=same,inference=same")
