"""Research "read this short passage aloud" recording: its own consent, the same anonymised pipeline."""

from __future__ import annotations

import json
import logging

import pytest

from onvizit_api.consent import RESEARCH, RESEARCH_PASSAGE
from tests.conftest import INTERNAL, client_for
from tests.flows import TEXT_HASH, sign_from_questions, to_questions
from tests.test_research import NARRATIVE, OGG, ON, WEBM, files, metric, rows

pytestmark = pytest.mark.integration
PASSAGE_HASH = "b" * 64


def research(client, sid: str, passage: bool | None = True, **extra):
    body: dict = {"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH, **extra}
    if passage is not None:
        body["passage_consent"] = passage
        if passage:
            body["passage_text_sha256"] = PASSAGE_HASH
    return client.post(f"/api/v1/sessions/{sid}/research", json=body)


def passage(client, sid: str, code: str | None, data: bytes = WEBM, ctype: str = "audio/webm", **form):
    fields = {"passage_id": "gunluk-1", "passage_version": "1-draft", "duration_ms": "31000", **form}
    if code is not None:
        fields["withdrawal_code"] = code
    url = f"/api/v1/sessions/{sid}/research/passage"
    return client.post(url, data=fields, files={"audio": ("passage.webm", data, ctype)})


async def signed(client, staff_headers, **kw) -> str:
    sid, state = await to_questions(client, staff_headers, **kw)
    await sign_from_questions(client, sid, state)
    return sid


async def ledger(raw_dsn: str, sid: str) -> list[tuple[str, str, str | None]]:
    found = await rows(
        raw_dsn, "SELECT session_id, scope, action, text_sha256 FROM consent_ledger ORDER BY id"
    )
    return [(r["scope"], r["action"], r["text_sha256"]) for r in found if str(r["session_id"]) == sid]


async def test_passage_refused_while_research_is_disabled(client, staff_headers, tmp_path):
    sid = await signed(client, staff_headers)
    r = await passage(client, sid, "ABCD-EFGH-JKLM")
    assert r.status_code == 404 and r.json()["error"]["code"] == "research_disabled"
    # the consent line is not taken either: the research step is closed as a whole
    r = await research(client, sid)
    assert r.status_code == 404 and r.json()["error"]["code"] == "research_disabled"
    assert files(tmp_path, "research") == []


async def test_passage_stored_anonymised_under_the_research_id(
    app_factory, staff_headers, inference, tmp_path, raw_dsn, caplog
):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid = await signed(client, staff_headers, narrative=NARRATIVE)
        r = await research(client, sid)
        assert r.status_code == 200
        code = r.json()["withdrawal_code"]
        assert (await ledger(raw_dsn, sid))[-2:] == [
            (RESEARCH, "granted", TEXT_HASH),
            (RESEARCH_PASSAGE, "granted", PASSAGE_HASH),
        ]
        (row,) = await rows(raw_dsn, "SELECT * FROM research_records")
        rid = row["research_id"]
        before = metric("onvizit_api_research_passages_total", "stored")
        inference.voice_audio.clear()
        with caplog.at_level(logging.DEBUG):
            r = await passage(client, sid, code.lower(), OGG, "audio/ogg;codecs=opus")
        assert r.status_code == 202 and r.json() == {"accepted": True}
        assert metric("onvizit_api_research_passages_total", "stored") == before + 1
        assert inference.voice_audio == [("audio/ogg", OGG)]
        assert files(tmp_path, "research") == [
            f"research/{rid}/passage/audio.mp3",
            f"research/{rid}/passage/passage.json",
            f"research/{rid}/record.json",
        ]
        assert files(tmp_path, "intake") == [] and files(tmp_path, "passage") == []
        (row,) = await rows(raw_dsn, "SELECT * FROM research_records")
        assert sorted(json.loads(row["object_keys"])) == files(tmp_path, "research")
        raw = (tmp_path / "objects" / f"research/{rid}/passage/passage.json").read_text(encoding="utf-8")
        assert sid not in raw and code not in raw
        meta = json.loads(raw)
        assert meta == {
            "schema": "onvizit.research_passage.v1",
            "kind": "passage",
            "research_id": str(rid),
            "created_at": meta["created_at"],
            "passage_id": "gunluk-1",
            "passage_version": "1-draft",
            "language": "tr",
            "terms_version": "r1",
            "duration_ms": 31000,
            "audio": f"research/{rid}/passage/audio.mp3",
        }
        assert len(meta["created_at"]) == 10  # date only
        # the main record is unchanged and never names the session
        record_path = tmp_path / "objects" / f"research/{rid}/record.json"
        record = json.loads(record_path.read_text(encoding="utf-8"))
        assert record["research_id"] == str(rid) and "passage" not in record
        access = (await client.get("/internal/ops/data-access", headers=INTERNAL)).json()["data"]
        stored = next(a for a in access if a["action"] == "research.passage_stored")
        assert stored["target_id"] == str(rid) and sid not in json.dumps(stored)
        assert code not in caplog.text and code.lower() not in caplog.text

        # one passage per record
        r = await passage(client, sid, code)
        assert r.status_code == 409 and r.json()["error"]["code"] == "passage_already_recorded"

        # withdrawal deletes the passage with the rest of the record
        client.cookies.clear()
        r = await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
        assert r.json() == {"withdrawn": True}
        assert files(tmp_path, "research") == []
        assert await rows(raw_dsn, "SELECT * FROM research_records") == []
        assert (await ledger(raw_dsn, sid))[-2:] == [
            (RESEARCH, "withdrawn", None),
            (RESEARCH_PASSAGE, "withdrawn", None),
        ]


async def test_passage_refused_without_its_consent(app_factory, staff_headers, tmp_path, raw_dsn):
    app = app_factory(**ON)
    async with client_for(app) as client:
        # research yes, passage line left unticked
        sid = await signed(client, staff_headers)
        r = await research(client, sid, passage=False)
        assert r.status_code == 200
        code = r.json()["withdrawal_code"]
        assert RESEARCH_PASSAGE not in {s for s, _, _ in await ledger(raw_dsn, sid)}
        r = await passage(client, sid, code)
        assert r.status_code == 403
        error = r.json()["error"]
        assert error["code"] == "consent_required" and error["scope"] == RESEARCH_PASSAGE

        # an older booth that sends no passage field: no passage consent either
        sid = await signed(client, staff_headers)
        code = (await research(client, sid, passage=None)).json()["withdrawal_code"]
        assert (await passage(client, sid, code)).status_code == 403

        # the passage line needs its own text hash and the research consent itself
        sid = await signed(client, staff_headers)
        r = await client.post(
            f"/api/v1/sessions/{sid}/research",
            json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH, "passage_consent": True},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "consent_text_hash_required"
        r = await client.post(
            f"/api/v1/sessions/{sid}/research",
            json={"consent": False, "passage_consent": True, "passage_text_sha256": PASSAGE_HASH},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "passage_needs_research_consent"

        # declined research: no code, no passage
        r = await client.post(f"/api/v1/sessions/{sid}/research", json={"consent": False})
        assert r.status_code == 200
        r = await passage(client, sid, "ABCD-EFGH-JKLM")
        assert r.status_code == 404 and r.json()["error"]["code"] == "withdrawal_code_unknown"
    assert [f for f in files(tmp_path, "research") if "/passage/" in f] == []


async def test_passage_upload_checks(app_factory, staff_headers, tmp_path):
    app = app_factory(max_audio_bytes=256, **ON)
    async with client_for(app) as client:
        other = await signed(client, staff_headers)
        other_code = (await research(client, other)).json()["withdrawal_code"]
        sid = await signed(client, staff_headers)
        code = (await research(client, sid)).json()["withdrawal_code"]
        # another session's code is unknown here
        r = await passage(client, sid, other_code)
        assert r.status_code == 404 and r.json()["error"]["code"] == "withdrawal_code_unknown"
        assert (await passage(client, sid, None)).status_code == 422
        assert (await passage(client, sid, code, b"x", "text/plain")).status_code == 415
        r = await passage(client, sid, code, b"")
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_audio"
        assert (await passage(client, sid, code, b"x" * 300)).status_code == 422
        assert (await passage(client, sid, code, passage_id="../x")).status_code == 422
        assert (await passage(client, sid, code, passage_version="")).status_code == 422
        assert [f for f in files(tmp_path, "research") if "/passage/" in f] == []
        # research withdrawn at the booth: only with the code (the session route cannot reach the
        # unlinked record, so it refuses), then the passage is refused
        r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [RESEARCH]})
        assert r.status_code == 422 and r.json()["error"]["code"] == "research_withdraw_needs_code"
        assert (
            await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
        ).status_code == 200
        r = await passage(client, sid, code)
        assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
        client.cookies.clear()
        assert (await passage(client, sid, code)).status_code == 401


async def test_passage_voice_not_converted_keeps_no_audio(app_factory, staff_headers, inference, tmp_path):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid = await signed(client, staff_headers)
        code = (await research(client, sid)).json()["withdrawal_code"]
        inference.voice_status, inference.voice_code = 503, "voice_anonymiser_unavailable"
        before = metric("onvizit_api_research_passages_total", "omitted_audio")
        assert (await passage(client, sid, code)).status_code == 202
    assert metric("onvizit_api_research_passages_total", "omitted_audio") == before + 1
    names = [f for f in files(tmp_path, "research") if "/passage/" in f]
    assert len(names) == 1 and names[0].endswith("/passage/passage.json")
    meta = json.loads((tmp_path / "objects" / names[0]).read_text(encoding="utf-8"))
    assert meta["audio"] == {"omitted": "voice_anonymiser_unavailable"} and meta["kind"] == "passage"


async def test_passage_finishing_after_withdrawal_keeps_nothing(
    app_factory, staff_headers, tmp_path, raw_dsn
):
    """The record is withdrawn while the passage is being converted: nothing of it stays."""
    app = app_factory(**ON)
    inference = app.state.services.inference
    real = inference.anonymise_voice
    async with client_for(app) as client:
        sid = await signed(client, staff_headers)
        code = (await research(client, sid)).json()["withdrawal_code"]

        async def withdraw_meanwhile(audio, content_type, **kwargs):
            async with client_for(app) as other:
                r = await other.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
                assert r.json() == {"withdrawn": True}
            return await real(audio, content_type, **kwargs)

        inference.anonymise_voice = withdraw_meanwhile
        assert (await passage(client, sid, code)).status_code == 202
    assert files(tmp_path, "research") == []
    assert await rows(raw_dsn, "SELECT * FROM research_records") == []
