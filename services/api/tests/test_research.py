"""Intake audio upload, anonymised research records, raw-audio deletion and withdrawal."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import timedelta
from pathlib import Path

import asyncpg
import pytest
from prometheus_client import REGISTRY

from onvizit_api import research
from onvizit_api.booth_service import BoothService
from onvizit_api.canonical import utcnow
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, VOICE
from tests.conftest import INFERENCE, INTERNAL, client_for
from tests.flows import TEXT_HASH, give_consent, sign_from_questions, start, to_questions

pytestmark = pytest.mark.integration
WEBM = b"\x1aE\xdf\xa3" + b"w" * 64
OGG = b"OggS" + b"o" * 64
NARRATIVE = "Ben Ayşe Yılmaz, protokol P-778899. Göğsümde iki gündür ağrı var."
ON = {"research_enabled": True, "ethics_approval_ref": "ETK-1"}


def upload(client, sid: str, data: bytes = WEBM, ctype: str = "audio/webm;codecs=opus"):
    return client.post(
        f"/api/v1/sessions/{sid}/recordings/intake", content=data, headers={"Content-Type": ctype}
    )


def files(tmp_path: Path, prefix: str) -> list[str]:
    root = tmp_path / "objects"
    found = (root / prefix).rglob("*") if (root / prefix).exists() else []
    return sorted(str(p.relative_to(root)) for p in found if p.is_file())


async def rows(dsn: str, sql: str) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch(sql)
    finally:
        await conn.close()


def metric(name: str, outcome: str) -> float:
    return REGISTRY.get_sample_value(name, {"outcome": outcome}) or 0.0


async def to_narrative(client, staff_headers, scopes=None) -> str:
    sid = await start(client, staff_headers)
    await give_consent(client, sid, scopes)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    assert r.json()["screen"] == "narrative"
    return sid


async def test_intake_upload_rules(app_factory, staff_headers, tmp_path, raw_dsn):
    app = app_factory(max_audio_bytes=256, **ON)
    async with client_for(app) as client:
        sid = await to_narrative(client, staff_headers, [HEALTH_DATA, AI_CROSS_BORDER])
        r = await upload(client, sid)
        assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"

        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        r = await upload(client, sid)
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_screen"
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        before = metric("onvizit_api_intake_recordings_total", "stored")
        r = await upload(client, sid)
        assert r.status_code == 201
        rid = uuid.UUID(r.json()["recording_id"])
        assert (await upload(client, sid, OGG, "audio/ogg")).status_code == 201
        assert metric("onvizit_api_intake_recordings_total", "stored") == before + 2
        assert (await upload(client, sid, b"x", "text/plain")).status_code == 415
        r = await upload(client, sid, b"")
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_audio"
        assert (await upload(client, sid, b"x" * 300)).status_code == 422
        assert f"intake/{sid}/{rid}.webm" in files(tmp_path, "intake")
        stored = await rows(raw_dsn, "SELECT content_type, bytes FROM intake_recordings ORDER BY created_at")
        assert [(r["content_type"], r["bytes"]) for r in stored] == [
            ("audio/webm", len(WEBM)),
            ("audio/ogg", len(OGG)),
        ]
        client.cookies.clear()
        assert (await upload(client, sid)).status_code == 401


async def test_intake_needs_research_available(client, staff_headers):
    sid = await to_narrative(client, staff_headers)
    r = await upload(client, sid)
    assert r.status_code == 404 and r.json()["error"]["code"] == "research_disabled"


async def test_research_record_is_anonymised_and_raw_audio_deleted(
    app_factory, staff_headers, inference, tmp_path, raw_dsn
):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers, narrative=NARRATIVE)
        assert (await upload(client, sid)).status_code == 201
        assert (await upload(client, sid, OGG, "audio/ogg")).status_code == 201
        await sign_from_questions(client, sid, state)
        before = metric("onvizit_api_research_records_total", "stored")
        r = await client.post(
            f"/api/v1/sessions/{sid}/research",
            json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH},
        )
        assert r.status_code == 200
        code = r.json()["withdrawal_code"]
        assert metric("onvizit_api_research_records_total", "stored") == before + 1

        assert [ct for ct, _ in inference.voice_audio] == ["audio/webm", "audio/ogg"]
        assert inference.voice_audio[0][1] == WEBM
        assert inference.headers[-1]["authorization"] == "Bearer inf"
        assert files(tmp_path, "intake") == []
        assert await rows(raw_dsn, "SELECT id FROM intake_recordings") == []
        (record_row,) = await rows(raw_dsn, "SELECT * FROM research_records")
        assert "session_id" not in dict(record_row)
        rid = record_row["research_id"]
        assert rid.version == 4
        assert files(tmp_path, "research") == [
            f"research/{rid}/audio/001.mp3",
            f"research/{rid}/audio/002.mp3",
            f"research/{rid}/record.json",
        ]
        assert sorted(json.loads(record_row["object_keys"])) == files(tmp_path, "research")
        raw = (tmp_path / "objects" / f"research/{rid}/record.json").read_text(encoding="utf-8")
        for secret in (sid, "Ayşe", "Yılmaz", "P-778899", "778899"):
            assert secret not in raw
        record = json.loads(raw)
        assert record["research_id"] == str(rid)
        assert record["created_at"] == utcnow().date().isoformat()
        assert record["department"] == "kardiyoloji" and record["triage_level"] == "GREEN"
        assert record["pack_hash"] == "sha256:double-kardiyoloji" and record["dsl_version"] == 2
        assert record["terms_version"] == "r1"
        assert "[AD]" in record["transcript"]["narrative"][0]
        assert "ağrı" in record["transcript"]["narrative"][0]
        assert record["transcript"]["free_text_answers"] == {"notes": "Geceleri daha kötü oluyor."}
        assert record["coded_answers"]["onset_days"] == 2 and "notes" not in record["coded_answers"]
        assert record["summary_text_tr"] and record["language"] == "tr" and "summary_text" not in record
        assert record["audio"] == [f"research/{rid}/audio/001.mp3", f"research/{rid}/audio/002.mp3"]
        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        stored = next(a for a in access if a["action"] == "research.record_stored")
        assert stored["target_id"] == str(rid) and sid not in json.dumps(stored)

        # idempotent: running the job again for an existing record does nothing
        job = research.ResearchJob(uuid.UUID(sid), True, rid, record_row["withdrawal_code_sha256"], "r1")
        await research.process(BoothService(app.state.services), job)
        assert len(files(tmp_path, "research")) == 3

        client.cookies.clear()
        r = await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
        assert r.json() == {"withdrawn": True}
        assert files(tmp_path, "research") == []
        assert await rows(raw_dsn, "SELECT * FROM research_records") == []
        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        assert access[0]["action"] == "research.record_withdrawn" and access[0]["target_id"] == str(rid)

        # a job finishing after withdrawal keeps nothing
        late = research.ResearchJob(uuid.UUID(sid), True, uuid.uuid4(), "c" * 64, "r1")
        await research.process(BoothService(app.state.services), late)
        assert files(tmp_path, "research") == []
        assert await rows(raw_dsn, "SELECT * FROM research_records") == []


@pytest.mark.parametrize(
    ("status", "code", "reason"),
    [
        (503, "voice_anonymiser_unavailable", "voice_anonymiser_unavailable"),
        (502, "voice_anonymiser_failed", "voice_anonymiser_failed"),
        (503, "other", "voice_anonymiser_failed"),
    ],
)
async def test_research_audio_omitted_when_voice_cannot_be_anonymised(
    app_factory, staff_headers, inference, tmp_path, status, code, reason
):
    inference.voice_status, inference.voice_code = status, code
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers)
        await upload(client, sid)
        await sign_from_questions(client, sid, state)
        before = metric("onvizit_api_research_records_total", "omitted_audio")
        r = await client.post(
            f"/api/v1/sessions/{sid}/research",
            json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH},
        )
        assert r.status_code == 200
    assert metric("onvizit_api_research_records_total", "omitted_audio") == before + 1
    names = files(tmp_path, "research")
    assert len(names) == 1 and names[0].endswith("/record.json")
    record = json.loads((tmp_path / "objects" / names[0]).read_text(encoding="utf-8"))
    assert record["audio"] == {"omitted": reason}
    assert files(tmp_path, "intake") == []


async def test_research_without_recordings_and_decline(app_factory, staff_headers, tmp_path):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers)
        await sign_from_questions(client, sid, state)
        await client.post(
            f"/api/v1/sessions/{sid}/research",
            json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH},
        )
        (name,) = files(tmp_path, "research")
        assert json.loads((tmp_path / "objects" / name).read_text())["audio"] == {"omitted": "no_recordings"}

        sid, state = await to_questions(client, staff_headers)
        await upload(client, sid)
        await sign_from_questions(client, sid, state)
        r = await client.post(f"/api/v1/sessions/{sid}/research", json={"consent": False})
        assert r.status_code == 200 and r.json() == {"withdrawal_code": None}
    assert files(tmp_path, "intake") == []
    assert len(files(tmp_path, "research")) == 1


async def test_research_store_failure_is_logged_without_phi(
    app_factory, staff_headers, tmp_path, caplog, raw_dsn
):
    app = app_factory(**ON)
    storage = app.state.services.storage
    real_put = storage.put

    async def failing_put(key, data, content_type):
        if key.startswith("research/"):
            raise OSError("disk full")
        await real_put(key, data, content_type)

    storage.put = failing_put
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers, narrative=NARRATIVE)
        await upload(client, sid)
        await sign_from_questions(client, sid, state)
        before = metric("onvizit_api_research_records_total", "failed")
        with caplog.at_level(logging.WARNING, logger="onvizit.research"):
            r = await client.post(
                f"/api/v1/sessions/{sid}/research",
                json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH},
            )
        assert r.status_code == 200
    assert metric("onvizit_api_research_records_total", "failed") == before + 1
    assert "research_record_failed error=OSError" in caplog.text and "Ayşe" not in caplog.text
    assert files(tmp_path, "intake") == []
    assert await rows(raw_dsn, "SELECT * FROM research_records") == []


async def test_raw_intake_is_deleted_on_withdrawal_done_and_after_24h(
    app_factory, staff_headers, tmp_path, raw_dsn
):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid = await to_narrative(client, staff_headers)
        await upload(client, sid)
        r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [VOICE]})
        assert r.status_code == 200
        assert files(tmp_path, "intake") == []

        sid = await to_narrative(client, staff_headers)
        await upload(client, sid)
        assert (await client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
        assert files(tmp_path, "intake") == []

        sid = await to_narrative(client, staff_headers)
        await upload(client, sid)
        old = utcnow() - timedelta(hours=25)
        conn = await asyncpg.connect(raw_dsn)
        try:
            await conn.execute("UPDATE intake_recordings SET created_at = $1", old)
        finally:
            await conn.close()
        before = metric("onvizit_api_intake_recordings_total", "purged")
        fresh = await to_narrative(client, staff_headers)
        await upload(client, fresh)
    assert metric("onvizit_api_intake_recordings_total", "purged") == before + 1
    assert [p.split("/")[1] for p in files(tmp_path, "intake")] == [fresh]
    assert len(await rows(raw_dsn, "SELECT id FROM intake_recordings")) == 1


async def test_medlog_accepts_voice_anonymise_lane(client):
    record = {
        "run_id": str(uuid.uuid4()),
        "lane": "voice_anonymise",
        "model_id": "elevenlabs-sts",
        "model_version": "v2",
        "input_ref": "sha256:in",
        "output_ref": "sha256:out",
        "schema_valid": True,
        "latency_ms": 900,
        "outcome": "ok",
        "session_id": None,
    }
    r = await client.post("/internal/medlog", json=record, headers=INFERENCE)
    assert r.status_code == 201 and r.json()["stages"] == ["requested", "responded", "validated"]
    medlog = (await client.get("/internal/ops/medlog?lane=voice_anonymise", headers=INTERNAL)).json()
    assert medlog["data"][0]["lane"] == "voice_anonymise"
