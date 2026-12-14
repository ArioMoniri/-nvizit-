"""Ops "Araştırma" screen: the research corpus monitor, its consent check and the admin-only reads
(owner decision 2026-12-14: research access is the admin role ``platform_operator``; every read audited)."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from pathlib import Path

import asyncpg

from onvizit_api.anonymise import RULES, anonymise, anonymise_report
from onvizit_api.canonical import utcnow
from onvizit_api.consent import RESEARCH, RESEARCH_PASSAGE
from tests.conftest import INTERNAL, client_for, ops_headers
from tests.flows import TEXT_HASH, sign_from_questions, to_questions

WEBM = b"\x1aE\xdf\xa3" + b"w" * 64
NARRATIVE = "Ben Ayşe Yılmaz, protokol P-778899. Göğsümde iki gündür ağrı var."
ON = {"research_enabled": True, "ethics_approval_ref": "ETK-1"}
IDENTIFYING = ("Ayşe", "Yılmaz", "P-778899", "778899")


def test_anonymise_report_counts_each_rule_without_changing_the_text():
    text = (
        "Ben Ayşe Yılmaz, doğum tarihi: 01.02.1980, 12.03.2024 tarihinde Atatürk Mahallesi no: 5 "
        "0532 111 22 33"
    )
    out, hits = anonymise_report(text, ["Ayşe Yılmaz"])
    assert out == anonymise(text, ["Ayşe Yılmaz"])
    assert hits["patient_identifier"] == 2 and hits["birth_date"] == 1 and hits["date"] == 1
    assert hits["address"] >= 1 and hits["phone"] == 1
    assert set(hits) <= set(RULES) and all(v > 0 for v in hits.values())
    assert anonymise_report("Göğsümde iki gündür ağrı var.")[1] == {}


async def _rows(dsn: str, sql: str, *args) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


async def _consented_record(client, staff_headers) -> tuple[str, str]:
    """A signed session that agreed to research with two intake clips; returns (session id, code)."""
    sid, state = await to_questions(client, staff_headers, narrative=NARRATIVE)
    for _ in range(2):
        r = await client.post(
            f"/api/v1/sessions/{sid}/recordings/intake", content=WEBM, headers={"Content-Type": "audio/webm"}
        )
        assert r.status_code == 201
    await sign_from_questions(client, sid, state)
    r = await client.post(
        f"/api/v1/sessions/{sid}/research",
        json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH},
    )
    assert r.status_code == 200
    return sid, r.json()["withdrawal_code"]


def _actions(access: list[dict]) -> list[str]:
    return [a["action"] for a in access]


async def test_corpus_lists_consented_records_without_identifiers(
    app_factory, staff_headers, issuer, raw_dsn
):
    app = app_factory(research_retention_days=365, **ON)
    async with client_for(app) as client:
        sid, _ = await _consented_record(client, staff_headers)
        viewer = ops_headers(issuer, "ops-auditor-1", ["auditor"])
        r = await client.get("/internal/ops/research", headers=viewer)
        assert r.status_code == 200, r.text
        body = r.json()
        raw = json.dumps(body, ensure_ascii=False)
        for secret in (sid, *IDENTIFYING):
            assert secret not in raw
        data = body["data"]
        today = utcnow().date()
        assert data["errors"] == []
        assert data["totals"] == {"records": 1, "with_audio": 1, "with_passage": 0}
        assert data["by_day"] == [{"day": today.isoformat(), "count": 1}]
        assert data["by_language"] == [{"language": "tr", "count": 1}]
        assert data["by_department"] == [{"department": "kardiyoloji", "count": 1}]
        assert data["research_available"] is True and data["retention_days"] == 365
        (item,) = data["items"]
        assert item["terms_version"] == "r1" and item["language"] == "tr"
        assert item["department"] == "kardiyoloji" and item["created_at"] == today.isoformat()
        assert item["retention_due"] == (today + timedelta(days=365)).isoformat()
        assert item["audio_clips"] == 2 and item["passage"] is False
        anon = item["anonymisation"]
        assert anon["voice"] == "converted" and anon["version"] == "text-anon.v1"
        assert anon["text_redactions"]["patient_identifier"] >= 2
        assert set(anon["text_redactions"]) <= set(RULES)
        (row,) = await _rows(raw_dsn, "SELECT research_id FROM research_records")
        assert item["research_id"] == str(row["research_id"])
        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        viewed = next(a for a in access if a["action"] == "research.corpus_viewed")
        assert viewed["actor_sub"] == "ops-auditor-1" and viewed["target_type"] == "research_corpus"

        # the internal token alone (no ops user) is not enough: every view is attributed
        assert (await client.get("/internal/ops/research", headers=INTERNAL)).status_code == 401


async def test_transcript_and_audio_are_for_the_admin_role_only(app_factory, staff_headers, issuer, tmp_path):
    app = app_factory(**ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        listing = (await client.get("/internal/ops/research", headers=admin)).json()["data"]
        rid = listing["items"][0]["research_id"]
        assert listing["retention_days"] is None and listing["items"][0]["retention_due"] is None
        # the former researcher role is gone: it opens nothing, not even the listing
        gone = ops_headers(issuer, "ops-gone-1", ["researcher"])
        assert (await client.get("/internal/ops/research", headers=gone)).status_code == 403
        for roles in (["auditor"], ["content_author"], ["content_reviewer"], ["researcher"]):
            other = ops_headers(issuer, "ops-other-1", roles)
            assert (
                await client.get(f"/internal/ops/research/{rid}/transcript", headers=other)
            ).status_code == 403
            assert (
                await client.get(f"/internal/ops/research/{rid}/audio/1", headers=other)
            ).status_code == 403

        r = await client.get(f"/internal/ops/research/{rid}/transcript", headers=admin)
        assert r.status_code == 200, r.text
        t = r.json()
        raw = json.dumps(t, ensure_ascii=False)
        for secret in IDENTIFYING:
            assert secret not in raw
        assert "[AD]" in t["narrative"][0] and t["language"] == "tr"
        assert set(t) == {"research_id", "language", "narrative", "free_text_answers", "summary_text"}

        r = await client.get(f"/internal/ops/research/{rid}/audio/2", headers=admin)
        assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
        stored = Path(tmp_path / "objects" / f"research/{rid}/audio/002.mp3").read_bytes()
        assert r.content == stored and r.headers["cache-control"] == "no-store"
        assert (await client.get(f"/internal/ops/research/{rid}/audio/3", headers=admin)).status_code == 404
        assert (
            await client.get(f"/internal/ops/research/{rid}/audio/passage", headers=admin)
        ).status_code == 404
        assert (
            await client.get(f"/internal/ops/research/{uuid.uuid4()}/transcript", headers=admin)
        ).status_code == 404

        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        mine = [a for a in access if a["actor_sub"] == "ops-research-1"]
        assert {"research.corpus_viewed", "research.transcript_viewed", "research.audio_played"} <= set(
            _actions(mine)
        )
        played = next(a for a in mine if a["action"] == "research.audio_played")
        assert played["target_id"] == rid and played["details"] == {"clip": "002"}


async def test_records_without_valid_consent_are_reported_and_hidden(
    app_factory, staff_headers, issuer, tmp_path, raw_dsn
):
    app = app_factory(**ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        good = (await client.get("/internal/ops/research", headers=admin)).json()["data"]["items"][0]

        # a record nobody consented to: no ledger grant behind it, no consent version in it
        stray = uuid.uuid4()
        key = f"research/{stray}/record.json"
        path = tmp_path / "objects" / key
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"research_id": str(stray), "language": "tr", "transcript": {}}))
        await _rows(
            raw_dsn,
            "INSERT INTO research_records"
            " (research_id, withdrawal_code_sha256, object_keys, created_at, language)"
            " VALUES ($1, $2, $3, $4, 'tr')",
            stray,
            "e" * 64,
            json.dumps([key, f"research/{stray}/intake/raw.webm"]),
            utcnow().date(),
        )
        data = (await client.get("/internal/ops/research", headers=admin)).json()["data"]
        codes = {(e["code"], e.get("research_id")) for e in data["errors"]}
        assert ("consent_count_mismatch", None) in codes
        assert ("consent_version_missing", str(stray)) in codes
        assert ("unexpected_object", str(stray)) in codes
        # fail closed: with more records than research consents no item is listed or readable
        assert data["items"] == [] and data["totals"]["records"] == 2
        r = await client.get(f"/internal/ops/research/{good['research_id']}/transcript", headers=admin)
        assert r.status_code == 409 and r.json()["error"]["code"] == "research_consent_unverified"

        # once the stray record is gone the consented one is listed again
        await _rows(raw_dsn, "DELETE FROM research_records WHERE research_id = $1", stray)
        data = (await client.get("/internal/ops/research", headers=admin)).json()["data"]
        assert data["errors"] == [] and [i["research_id"] for i in data["items"]] == [good["research_id"]]

        # an unfinished record (no record.json) older than a day is an error, not an item
        old = uuid.uuid4()
        await _rows(
            raw_dsn,
            "INSERT INTO research_records"
            " (research_id, withdrawal_code_sha256, object_keys, created_at, language)"
            " VALUES ($1, $2, '[]', $3, 'tr')",
            old,
            "f" * 64,
            utcnow().date() - timedelta(days=2),
        )
        data = (await client.get("/internal/ops/research", headers=admin)).json()["data"]
        assert ("record_incomplete", str(old)) in {(e["code"], e.get("research_id")) for e in data["errors"]}


async def test_research_consent_is_withdrawn_with_the_code_only(app_factory, staff_headers):
    """The session route cannot withdraw research: it cannot reach the unlinked record, which would stay."""
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, code = await _consented_record(client, staff_headers)
        r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [RESEARCH]})
        assert r.status_code == 422 and r.json()["error"]["code"] == "research_withdraw_needs_code"
        # the passage line is not a scope of this route at all
        r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [RESEARCH_PASSAGE]})
        assert r.status_code == 422
        client.cookies.clear()
        assert (
            await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
        ).status_code == 200


async def test_expired_research_records_are_purged(app_factory, staff_headers, issuer, tmp_path, raw_dsn):
    app = app_factory(research_retention_days=30, **ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        (row,) = await _rows(raw_dsn, "SELECT research_id FROM research_records")
        await _rows(
            raw_dsn, "UPDATE research_records SET created_at = $1", utcnow().date() - timedelta(days=31)
        )
        await to_questions(client, staff_headers)  # session creation runs the purges
        assert await _rows(raw_dsn, "SELECT * FROM research_records") == []
        assert not (tmp_path / "objects" / f"research/{row['research_id']}").exists() or not any(
            (tmp_path / "objects" / f"research/{row['research_id']}").rglob("*.*")
        )
        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        expired = next(a for a in access if a["action"] == "research.record_expired")
        assert expired["target_id"] == str(row["research_id"])
