"""RB-43: batch download in the ops "Araştırma" screen. One archive with the voice-converted clips, the
anonymised transcript chunks and a manifest; the access rule of a single read; one audit entry per
download."""

from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
from datetime import timedelta

import asyncpg

from onvizit_api import research_batch
from onvizit_api.canonical import utcnow
from onvizit_api.crypto import LocalKeyProvider
from onvizit_api.models import ResearchRecord
from onvizit_api.storage import EncryptedFilesystemStorage
from tests.conftest import INTERNAL, client_for, ops_headers
from tests.test_research_corpus import IDENTIFYING, ON, _consented_record
from tests.test_research_passage import passage, research, signed

URL = "/internal/ops/research/batch"
UUID_PATH = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Everything a member name may be: the manifest, or a file under the record's random research id.
MEMBER = re.compile(
    rf"^(manifest\.json|records/{UUID_PATH}/(transcript\.(json|txt)|audio/\d{{3}}\.mp3|passage/audio\.mp3))$"
)


def _mp3(frames: int) -> bytes:
    """MPEG-1 layer III, 128 kbit/s, 44.1 kHz frames without padding: 417 bytes, 1152 samples each."""
    return (b"\xff\xfb\x90\x00" + b"\x00" * 413) * frames


def test_mp3_duration_is_read_from_the_frames():
    assert research_batch.mp3_duration_ms(_mp3(100)) == round(100 * 1152 / 44100 * 1000)
    # an ID3v2 tag before the audio is skipped
    tag = b"ID3\x04\x00\x00\x00\x00\x00\x0a" + b"\x00" * 10
    assert research_batch.mp3_duration_ms(tag + _mp3(10)) == round(10 * 1152 / 44100 * 1000)
    assert research_batch.mp3_duration_ms(b"") is None
    assert research_batch.mp3_duration_ms(b"not audio at all") is None


async def _rows(dsn: str, sql: str, *args) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


def _open(content: bytes) -> tuple[zipfile.ZipFile, dict]:
    zf = zipfile.ZipFile(io.BytesIO(content))
    assert zf.testzip() is None
    return zf, json.loads(zf.read("manifest.json"))


async def _batches(client) -> list[dict]:
    access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
    return [a for a in access if a["action"] == "research.batch_downloaded"]


async def test_batch_holds_audio_transcripts_and_a_manifest_without_identifiers(
    app_factory, staff_headers, issuer, tmp_path
):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, code = await _consented_record(client, staff_headers)
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        listing = (await client.get("/internal/ops/research", headers=admin)).json()["data"]
        assert listing["batch_max_records"] == 200
        rid = listing["items"][0]["research_id"]

        r = await client.post(URL, json={"research_ids": [rid]}, headers=admin)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/zip" and r.headers["cache-control"] == "no-store"
        assert re.fullmatch(
            r'attachment; filename="onvizit-arastirma-\d{8}-\d{6}\.zip"', r.headers["content-disposition"]
        )
        zf, manifest = _open(r.content)
        names = zf.namelist()
        assert all(MEMBER.match(n) for n in names), names
        assert names[-1] == "manifest.json"  # written last: it carries the hash of every file before it
        assert set(names) == {
            "manifest.json",
            f"records/{rid}/transcript.json",
            f"records/{rid}/transcript.txt",
            f"records/{rid}/audio/001.mp3",
            f"records/{rid}/audio/002.mp3",
        }
        # no identifier anywhere: not in a name, the manifest or a transcript
        everything = " ".join(names) + "".join(
            zf.read(n).decode("utf-8", "replace") for n in names if not n.endswith(".mp3")
        )
        for secret in (sid, code, "ops-research-1", *IDENTIFYING):
            assert secret not in everything

        assert manifest["schema"] == "onvizit.research_batch.v1"
        assert manifest["selection"] == {"mode": "ids", "requested": 1}
        assert manifest["totals"]["records"] == 1 and manifest["totals"]["audio_files"] == 2
        assert manifest["omitted"] == []
        (rec,) = manifest["records"]
        today = utcnow().date().isoformat()
        assert rec["research_id"] == rid and rec["created_at"] == today and rec["language"] == "tr"
        assert rec["terms_version"] == "r1" and rec["department"] == "kardiyoloji"
        assert rec["anonymisation"]["voice"] == "converted"
        assert set(rec) == {
            "research_id",
            "created_at",
            "language",
            "department",
            "terms_version",
            "anonymisation",
            "files",
        }
        assert [f["path"] for f in rec["files"]] == [n for n in names if n != "manifest.json"]
        for f in rec["files"]:
            data = zf.read(f["path"])
            assert f["bytes"] == len(data) and f["sha256"] == hashlib.sha256(data).hexdigest()
            assert set(f) == {"path", "kind", "bytes", "sha256", "duration_ms"}
        assert manifest["totals"]["bytes"] == sum(f["bytes"] for f in rec["files"])
        clip = next(f for f in rec["files"] if f["path"].endswith("audio/002.mp3"))
        stored = (tmp_path / "objects" / f"research/{rid}/audio/002.mp3").read_bytes()
        assert zf.read(clip["path"]) == stored and clip["kind"] == "audio"

        # the transcript chunks, as JSON and as text, anonymised like the single read
        single = (await client.get(f"/internal/ops/research/{rid}/transcript", headers=admin)).json()
        doc = json.loads(zf.read(f"records/{rid}/transcript.json"))
        assert doc["schema"] == "onvizit.research_transcript.v1" and doc["research_id"] == rid
        chunks = doc["chunks"]
        assert [c["index"] for c in chunks] == list(range(1, len(chunks) + 1))
        assert [c["text"] for c in chunks if c["kind"] == "narrative"] == single["narrative"]
        assert "[AD]" in chunks[0]["text"]
        text = zf.read(f"records/{rid}/transcript.txt").decode()
        for c in chunks:
            assert c["text"] in text

        # one audit entry for the whole download, listing what went out
        (entry,) = await _batches(client)
        assert entry["actor_sub"] == "ops-research-1" and entry["target_type"] == "research_corpus"
        assert entry["details"] == {
            "mode": "ids",
            "records": 1,
            "audio_clips": 2,
            "included": [{"research_id": rid, "clips": ["001", "002"], "transcript": True}],
        }


async def test_batch_has_the_access_rule_of_a_single_read(app_factory, staff_headers, issuer):
    app = app_factory(**ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        rid = (await client.get("/internal/ops/research", headers=admin)).json()["data"]["items"][0][
            "research_id"
        ]
        body = {"research_ids": [rid]}
        for roles in (["auditor"], ["content_author"], ["content_reviewer"], ["researcher"]):
            other = ops_headers(issuer, "ops-other-1", roles)
            assert (await client.post(URL, json=body, headers=other)).status_code == 403
        # the service token alone is not a user: nothing to attribute the download to
        assert (await client.post(URL, json=body, headers=INTERNAL)).status_code == 401
        assert (await client.post(URL, json=body)).status_code in (401, 403)
        assert await _batches(client) == []

        # an id that is not a record refuses the whole download
        r = await client.post(URL, json={"research_ids": [rid, str(uuid.uuid4())]}, headers=admin)
        assert r.status_code == 404
        assert await _batches(client) == []


async def test_batch_is_refused_while_consent_is_unverified(app_factory, staff_headers, issuer, raw_dsn):
    app = app_factory(**ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        rid = (await client.get("/internal/ops/research", headers=admin)).json()["data"]["items"][0][
            "research_id"
        ]
        # a record without a research consent behind it: the screen serves nothing, the batch neither
        await _rows(
            raw_dsn,
            "INSERT INTO research_records"
            " (research_id, withdrawal_code_sha256, object_keys, created_at, language)"
            " VALUES ($1, $2, '[]', $3, 'tr')",
            uuid.uuid4(),
            "e" * 64,
            utcnow().date(),
        )
        today = utcnow().date().isoformat()
        for body in ({"research_ids": [rid]}, {"date_from": today, "date_to": today}):
            r = await client.post(URL, json=body, headers=admin)
            assert r.status_code == 409 and r.json()["error"]["code"] == "research_consent_unverified"
        assert await _batches(client) == []


async def test_empty_selection_and_cap_are_refused_with_a_clear_message(app_factory, staff_headers, issuer):
    app = app_factory(research_batch_max_records=1, **ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        await _consented_record(client, staff_headers)
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        listing = (await client.get("/internal/ops/research", headers=admin)).json()["data"]
        assert listing["batch_max_records"] == 1
        ids = [i["research_id"] for i in listing["items"]]
        assert len(ids) == 2
        today = utcnow().date()

        for body in ({}, {"research_ids": []}):
            r = await client.post(URL, json=body, headers=admin)
            assert r.status_code == 422 and r.json()["error"]["code"] == "research_batch_empty", r.text
        # a range with no record in it
        past = (today - timedelta(days=30)).isoformat()
        r = await client.post(URL, json={"date_from": past, "date_to": past}, headers=admin)
        assert r.status_code == 422 and r.json()["error"]["code"] == "research_batch_empty"
        assert "kayıt yok" in r.json()["error"]["message_tr"]
        # ids and a range together, half a range, or a range the wrong way round: not a selection
        for body in (
            {"research_ids": ids[:1], "date_from": past, "date_to": past},
            {"date_from": past},
            {"date_from": today.isoformat(), "date_to": past},
            {"research_ids": ["not-a-uuid"]},
        ):
            assert (await client.post(URL, json=body, headers=admin)).status_code == 422, body

        for body in ({"research_ids": ids}, {"date_from": today.isoformat(), "date_to": today.isoformat()}):
            r = await client.post(URL, json=body, headers=admin)
            assert r.status_code == 413 and r.json()["error"]["code"] == "research_batch_too_large"
            # says the limit and how many were chosen
            assert "en çok 1 kayıt" in r.json()["error"]["message_tr"]
            assert "2 kayıt" in r.json()["error"]["message_tr"]
        assert await _batches(client) == []

        # the same id twice is one record
        r = await client.post(URL, json={"research_ids": [ids[0], ids[0]]}, headers=admin)
        assert r.status_code == 200
        assert _open(r.content)[1]["totals"]["records"] == 1


async def test_date_range_picks_the_records_of_those_days_with_the_passage(
    app_factory, staff_headers, issuer, raw_dsn
):
    app = app_factory(**ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        sid = await signed(client, staff_headers)
        code = (await research(client, sid)).json()["withdrawal_code"]
        assert (await passage(client, sid, code)).status_code == 202
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        items = (await client.get("/internal/ops/research", headers=admin)).json()["data"]["items"]
        with_passage = next(i["research_id"] for i in items if i["passage"])
        older = next(i["research_id"] for i in items if not i["passage"])
        today = utcnow().date()
        await _rows(
            raw_dsn,
            "UPDATE research_records SET created_at = $1 WHERE research_id = $2",
            today - timedelta(days=3),
            uuid.UUID(older),
        )

        day = today.isoformat()
        r = await client.post(URL, json={"date_from": day, "date_to": day}, headers=admin)
        assert r.status_code == 200, r.text
        zf, manifest = _open(r.content)
        assert manifest["selection"] == {"mode": "date_range", "date_from": day, "date_to": day}
        assert [x["research_id"] for x in manifest["records"]] == [with_passage]
        assert f"records/{with_passage}/passage/audio.mp3" in zf.namelist()
        assert all(MEMBER.match(n) for n in zf.namelist())
        clip = next(f for f in manifest["records"][0]["files"] if f["kind"] == "passage_audio")
        assert clip["duration_ms"] == 31000  # the stub's clip has no frames: the recorded length is used
        (entry,) = await _batches(client)
        assert entry["details"]["mode"] == "date_range"
        assert entry["details"]["date_from"] == day and entry["details"]["date_to"] == day
        assert entry["details"]["included"] == [
            {"research_id": with_passage, "clips": ["passage"], "transcript": True}
        ]

        # both days: oldest first
        r = await client.post(
            URL, json={"date_from": (today - timedelta(days=3)).isoformat(), "date_to": day}, headers=admin
        )
        assert [x["research_id"] for x in _open(r.content)[1]["records"]] == [older, with_passage]


async def test_a_record_withdrawn_before_it_is_streamed_is_left_out(app_factory, staff_headers, issuer):
    app = app_factory(**ON)
    async with client_for(app) as client:
        await _consented_record(client, staff_headers)
        _, code = await _consented_record(client, staff_headers)
        admin = ops_headers(issuer, "ops-research-1", ["platform_operator"])
        ids = [
            i["research_id"]
            for i in (await client.get("/internal/ops/research", headers=admin)).json()["data"]["items"]
        ]
        storage = app.state.services.storage
        real_get = storage.get
        seen: list[str] = []

        async def withdraw_after_first(key: str) -> bytes:
            # the withdrawal arrives while the archive is being written, after the selection was checked
            seen.append(key)
            if len(seen) == 3:  # two reads check the selection; the third opens the first record
                async with client_for(app) as other:
                    r = await other.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
                    assert r.json() == {"withdrawn": True}
            return await real_get(key)

        assert len(ids) == 2
        storage.get = withdraw_after_first
        try:
            r = await client.post(URL, json={"research_ids": ids}, headers=admin)
        finally:
            storage.get = real_get
        assert r.status_code == 200
        zf, manifest = _open(r.content)
        kept = {x["research_id"] for x in manifest["records"]}
        gone = {o["research_id"] for o in manifest["omitted"]}
        assert kept | gone == set(ids) and len(gone) == 1 and len(kept) == 1
        (missing,) = gone
        assert not any(missing in n for n in zf.namelist())
        assert manifest["omitted"] == [{"research_id": missing, "reason": "record_gone"}]


async def test_archive_is_written_in_pieces_from_a_plain_sealed_folder(tmp_path):
    """The on-prem profile keeps research files as sealed files in a folder; the archive is produced
    one object at a time (never the whole archive in memory)."""
    storage = EncryptedFilesystemStorage(tmp_path / "objects", LocalKeyProvider(b"k" * 32))
    today = utcnow().date()
    rows = []
    for _ in range(3):
        rid = uuid.uuid4()
        keys = [f"research/{rid}/audio/001.mp3", f"research/{rid}/record.json"]
        await storage.put(keys[0], _mp3(40), "audio/mpeg")
        record = {
            "research_id": str(rid),
            "language": "tr",
            "department": "kardiyoloji",
            "terms_version": "r1",
            "transcript": {"narrative": ["Göğsümde ağrı var."], "free_text_answers": {"notes": "geceleri"}},
            "summary_text_tr": "Göğüs ağrısı.",
            "anonymisation": {"version": "text-anon.v1", "text_redactions": {}, "voice": "converted"},
        }
        await storage.put(keys[1], json.dumps(record).encode(), "application/json")
        rows.append(
            ResearchRecord(
                research_id=rid,
                withdrawal_code_sha256="a" * 64,
                object_keys=keys,
                created_at=today,
                language="tr",
            )
        )
    selection = research_batch.Selection("ids", requested=3)
    pieces = [p async for p in research_batch.stream(storage, rows, selection, utcnow())]
    # per record its transcripts and then each clip, and the manifest: nothing waits for the end
    assert len(pieces) == 3 * 2 + 1
    assert max(len(p) for p in pieces) < 2 * len(_mp3(40))
    zf, manifest = _open(b"".join(pieces))
    assert manifest["totals"] == {
        "records": 3,
        "audio_files": 3,
        "bytes": sum(f["bytes"] for r in manifest["records"] for f in r["files"]),
    }
    first = manifest["records"][0]
    clip = next(f for f in first["files"] if f["kind"] == "audio")
    assert clip["duration_ms"] == round(40 * 1152 / 44100 * 1000)
    assert zf.read(clip["path"]) == _mp3(40)
    doc = json.loads(zf.read(f"records/{first['research_id']}/transcript.json"))
    assert [(c["kind"], c.get("item_id")) for c in doc["chunks"]] == [
        ("narrative", None),
        ("free_text_answer", "notes"),
        ("summary", None),
    ]
