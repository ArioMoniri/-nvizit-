"""End-to-end booth flow against a real PostgreSQL 16."""

from __future__ import annotations

import uuid

import pytest

from onvizit_api.deps import COOKIE_NAME
from tests.conftest import INTERNAL, ops_headers
from tests.flows import ATTESTATIONS, PNG, answer_all, start, to_questions, to_signed

pytestmark = pytest.mark.integration


async def test_start_sets_hardened_cookie(client, staff_headers):
    r = await client.post(
        "/api/v1/booth/sessions",
        json={"first_name": "Ayşe", "last_name": "Yılmaz", "protocol_no": "P-1", "language": "tr"},
        headers=staff_headers,
    )
    assert r.status_code == 201
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    lowered = cookie.lower()
    assert (
        "secure" in lowered and "httponly" in lowered and "samesite=strict" in lowered and "path=/" in lowered
    )
    assert "domain=" not in lowered
    body = r.json()
    assert body["state"]["screen"] == "consent"
    assert uuid.UUID(body["session_id"]).version == 7
    assert "Ayşe" not in r.text


async def test_start_requires_staff_role(client, issuer):
    r = await client.post(
        "/api/v1/booth/sessions",
        json={"first_name": "A", "last_name": "B", "protocol_no": "P", "language": "tr"},
    )
    assert r.status_code == 401
    bad = {"Authorization": f"Bearer {issuer.token('staff', 'x', ['other'])}"}
    r = await client.post(
        "/api/v1/booth/sessions",
        json={"first_name": "A", "last_name": "B", "protocol_no": "P", "language": "tr"},
        headers=bad,
    )
    assert r.status_code == 403


async def test_happy_path_to_signature_and_verification(client, staff_headers, issuer, inference):
    sid, signed = await to_signed(client, staff_headers)
    assert signed["key_id"] == "local-ed25519:v1"
    state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
    assert state["screen"] == "research"
    assert state["progress"]["fraction"] == 1.0
    r = await client.get(
        f"/api/v1/signed-documents/{signed['signed_document_id']}/verify",
        headers=ops_headers(issuer, "ops-1", ["auditor"]),
    )
    assert r.status_code == 200 and r.json()["valid"] is True
    assert "/internal/rank" in inference.paths()
    # The signed read-back is never model-written (owner rule): the summary lane is never called.
    assert "/internal/summarise" not in inference.paths()
    r = await client.get(f"/api/v1/sessions/{sid}/done")
    assert r.status_code == 200 and r.json() == {"visit_time": None, "location_tr": None}
    assert "max-age=0" in r.headers["set-cookie"].lower()
    client.cookies.set(COOKIE_NAME, "nope", domain="testserver")
    r = await client.get(f"/api/v1/sessions/{sid}/state")
    assert r.status_code == 401


async def test_ranker_choice_is_used_and_recorded(client, staff_headers, issuer):
    sid, state = await to_questions(client, staff_headers)
    assert state["question"]["item_id"] == "notes"
    r = await client.get("/internal/ops/medlog?lane=ranker", headers=INTERNAL)
    lanes = r.json()["data"]
    assert lanes[0]["stages"]["validated"] >= 1
    del sid, issuer


async def test_free_text_answer_is_encrypted_in_events(client, staff_headers, raw_dsn):
    import asyncpg

    sid, state = await to_questions(client, staff_headers)
    await answer_all(client, sid, state)
    conn = await asyncpg.connect(raw_dsn)
    try:
        rows = await conn.fetch("SELECT payload::text AS p FROM events WHERE session_id=$1", uuid.UUID(sid))
        vault = await conn.fetch("SELECT ciphertext FROM pii_vault WHERE session_id=$1", uuid.UUID(sid))
    finally:
        await conn.close()
    dump = " ".join(r["p"] for r in rows)
    plaintext = ("Geceleri", "Göğsümde", "Ayşe", "P-778899")
    assert not any(text in dump for text in plaintext)
    assert "txt_" in dump and vault
    # The whole UTF-8 fragments, never a 2-byte prefix: "Ay" turns up by chance in random ciphertext.
    assert not any(text.encode() in bytes(v["ciphertext"]) for v in vault for text in plaintext)


async def test_signature_requires_all_attestations_and_png(client, staff_headers):
    sid, state = await to_questions(client, staff_headers)
    await answer_all(client, sid, state)
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    await client.post(
        f"/api/v1/sessions/{sid}/summary/approve",
        json={"section_ids": "all", "document_hash": summary["document_hash"]},
    )
    r = await client.post(
        f"/api/v1/sessions/{sid}/signature",
        json={
            "document_hash": summary["document_hash"],
            "attestations": ATTESTATIONS[:2],
            "signature_png_b64": PNG,
            "signed_at_client": "x",
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "attestations_required"
    r = await client.post(
        f"/api/v1/sessions/{sid}/signature",
        json={
            "document_hash": summary["document_hash"],
            "attestations": ATTESTATIONS,
            "signature_png_b64": "aGVsbG8=",
            "signed_at_client": "x",
        },
    )
    assert r.json()["error"]["code"] == "invalid_signature_image"
    r = await client.post(
        f"/api/v1/sessions/{sid}/signature",
        json={
            "document_hash": "b" * 64,
            "attestations": ATTESTATIONS,
            "signature_png_b64": PNG,
            "signed_at_client": "x",
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "document_changed"
    r = await client.post(
        f"/api/v1/sessions/{sid}/signature",
        json={
            "document_hash": summary["document_hash"],
            "attestations": ATTESTATIONS,
            "signature_png_b64": PNG,
            "signed_at_client": "x",
        },
    )
    assert r.status_code == 200
    r = await client.post(
        f"/api/v1/sessions/{sid}/signature",
        json={
            "document_hash": summary["document_hash"],
            "attestations": ATTESTATIONS,
            "signature_png_b64": PNG,
            "signed_at_client": "x",
        },
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_signed"


async def test_unknown_session_is_404_for_staff_resume(client, staff_headers):
    r = await client.post(f"/api/v1/booth/sessions/{uuid.uuid4()}/resume", headers=staff_headers)
    assert r.status_code == 404
    sid = await start(client, staff_headers)
    r = await client.post(f"/api/v1/booth/sessions/{sid}/resume", headers=staff_headers)
    assert r.status_code == 200 and r.json()["screen"] == "consent"


async def test_no_model_text_reaches_the_readback(client, staff_headers, inference):
    """Owner rule: the LLM never writes patient-facing text. Even with the summary lane answering (and an
    engine whose own read-back is empty), the read-back is the deterministic text of the answered rows."""
    from onvizit_api.booth_service import deterministic_readback
    from onvizit_api.inference import InferenceClient

    assert not hasattr(InferenceClient, "summarise")
    inference.summary_text = "MODEL-WRITTEN TEXT"
    sid, _ = await to_signed(client, staff_headers)
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    assert summary["readback_text_tr"] and "MODEL-WRITTEN" not in summary["readback_text_tr"]
    assert summary["readback_text_tr"] == deterministic_readback(summary)
    assert "/internal/summarise" not in inference.paths()
    r = await client.get("/internal/ops/medlog?lane=summary", headers=INTERNAL)
    assert r.json()["data"] == []
