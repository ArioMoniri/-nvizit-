"""Real patient records: the acceptance (consent version, time, language) and the signature of every
session are stored with the session, tamper-evident, retrievable by staff and covered by retention."""

from __future__ import annotations

from datetime import date

import asyncpg

from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, VOICE
from tests.conftest import INTERNAL, client_for
from tests.flows import TEXT_HASH, sign_from_questions, to_questions


async def _sql(dsn: str, *statements: str) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        for s in statements:
            await conn.execute(s)
    finally:
        await conn.close()


async def _signed_session(client, staff_headers) -> str:
    sid, state = await to_questions(client, staff_headers)
    await sign_from_questions(client, sid, state)
    return sid


async def test_every_consent_change_is_written_to_the_audit_chain(app_factory, staff_headers):
    app = app_factory()
    async with client_for(app) as client:
        sid = await _signed_session(client, staff_headers)
        r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [VOICE]})
        assert r.status_code == 200
        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        mine = [a for a in access if a["target_id"] == sid and a["action"].startswith("consent.")]
        granted = {a["details"]["scope"]: a for a in mine if a["action"] == "consent.granted"}
        assert set(granted) == {HEALTH_DATA, AI_CROSS_BORDER, VOICE}
        g = granted[HEALTH_DATA]["details"]
        assert g["terms_version"] and g["text_sha256"] == TEXT_HASH and g["language"] == "tr"
        assert isinstance(g["ledger_id"], int)
        (w,) = [a for a in mine if a["action"] == "consent.withdrawn"]
        assert w["details"]["scope"] == VOICE and w["actor_sub"] == "patient"
        chains = (await client.get("/internal/ops/chains", headers=INTERNAL)).json()["data"]
        assert chains["data_access.v1"]["ok"] is True


async def test_staff_retrieve_the_patients_acceptance_and_signature(app_factory, staff_headers, raw_dsn):
    app = app_factory(record_retention_years=20)
    async with client_for(app) as client:
        sid = await _signed_session(client, staff_headers)
        client.cookies.clear()
        assert (await client.get(f"/api/v1/sessions/{sid}/records")).status_code == 401
        r = await client.get(f"/api/v1/sessions/{sid}/records", headers=staff_headers)
        assert r.status_code == 200, r.text
        rec = r.json()
        assert rec["session_id"] == sid and rec["language"] == "tr"
        scopes = {c["scope"]: c for c in rec["consents"]}
        assert set(scopes) == {HEALTH_DATA, AI_CROSS_BORDER, VOICE}
        hd = scopes[HEALTH_DATA]
        assert hd["action"] == "granted" and hd["terms_version"] and hd["language"] == "tr"
        assert hd["text_sha256"] == TEXT_HASH and hd["at"] and hd["verified"] is True
        sig = rec["signature"]
        assert sig["valid"] is True and sig["signed_document_id"] and sig["key_id"]
        assert len(sig["payload_sha256"]) == 64 and len(sig["signature_image_sha256"]) == 64
        assert sig["consents_signed"] == sorted(s for s in scopes)
        assert rec["integrity"] == {"events_chain": True, "consents_audited": True, "signature": True}
        signed_on = date.fromisoformat(sig["signed_at"][:10])
        assert rec["retention"] == {
            "record_retention_years": 20,
            "due": signed_on.replace(year=signed_on.year + 20).isoformat(),
            "destruction": "manual",
        }
        assert "Ayşe" not in r.text and "P-778899" not in r.text
        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        viewed = next(a for a in access if a["action"] == "session.records_viewed")
        assert viewed["target_id"] == sid and viewed["actor_realm"] == "staff"


async def test_tampering_with_the_ledger_or_the_signature_is_detected(app_factory, staff_headers, raw_dsn):
    app = app_factory()
    async with client_for(app) as client:
        sid = await _signed_session(client, staff_headers)
        await _sql(
            raw_dsn,
            "ALTER TABLE consent_ledger DISABLE TRIGGER USER",
            f"UPDATE consent_ledger SET terms_version = 'forged'"  # noqa: S608 - test-only literal values
            f" WHERE session_id = '{sid}' AND scope = '{VOICE}'",
            "ALTER TABLE consent_ledger ENABLE TRIGGER USER",
            "ALTER TABLE signed_documents DISABLE TRIGGER USER",
            f"UPDATE signed_documents SET signature = '\\x00'::bytea WHERE session_id = '{sid}'",  # noqa: S608
            "ALTER TABLE signed_documents ENABLE TRIGGER USER",
        )
        rec = (await client.get(f"/api/v1/sessions/{sid}/records", headers=staff_headers)).json()
        voice = next(c for c in rec["consents"] if c["scope"] == VOICE)
        assert voice["verified"] is False
        assert rec["signature"]["valid"] is False
        assert rec["integrity"] == {"events_chain": True, "consents_audited": False, "signature": False}


async def test_unsigned_session_has_no_signature_and_no_retention_setting(app_factory, staff_headers):
    app = app_factory()
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        rec = (await client.get(f"/api/v1/sessions/{sid}/records", headers=staff_headers)).json()
        assert rec["signature"] is None
        assert rec["retention"] == {"record_retention_years": None, "due": None, "destruction": "manual"}
        assert rec["integrity"]["signature"] is None
