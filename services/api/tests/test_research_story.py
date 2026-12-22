"""RB-37: the pod's research read-aloud of the patient's own story, one chunk per sentence.

The booth records each sentence as 16 kHz mono WAV, holds the takes until the patient joins the research,
then posts them with the withdrawal code. The api keeps each take in the patient's own voice (owner
decision 96: no voice disguise on the pod, no call to any voice lane) beside its sentence in a dated folder
named by the random research id alone. Identities are generated at run time; no identity number is written
here.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import uuid
import wave
from contextlib import aclosing
from pathlib import Path
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import research_story
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, VOICE
from onvizit_api.models import ResearchRecord
from onvizit_api.storage import SIDECAR_SUFFIX
from tests.pod import TEXT_HASH, Pod, case
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_local_auth import _onprem_app, _session

pytestmark = pytest.mark.integration
WAV = "audio/wav"
SCOPES = [HEALTH_DATA, AI_CROSS_BORDER, VOICE]


def wav(seconds: float = 0.3, rate: int = 16000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(range(256)) * int(rate * seconds * channels * 2 / 256))
    return buf.getvalue()


def files(root: Path) -> list[str]:
    """The stored objects under ``research/`` (the encrypted store's envelope files left out)."""
    base = root / "objects"
    found = (p for p in base.rglob("*") if p.is_file() and not p.name.endswith(SIDECAR_SUFFIX))
    return sorted(str(p.relative_to(base)) for p in found if "research" in p.parts)


async def research_on(pod: Pod) -> None:
    await pod.execute(
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('research.enabled', 'true'::jsonb, 1, now(), 'test')"
    )
    pod.services.live._values = None


async def to_research(pod: Pod, tc: str) -> tuple[str, dict[str, Any]]:
    """Lookup, consent with the research interest ticked, the questions, the approved story."""
    found = await pod.lookup(tc)
    sid = (await pod.session(found["lookup_id"])).json()["session_id"]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": "kvkk-2026-01",
            "scopes": SCOPES,
            "text_sha256": dict.fromkeys(SCOPES, TEXT_HASH),
            "research_interest": True,
        },
    )
    assert r.status_code == 200, r.text
    state = await pod.narrate(sid)
    state = await pod.drive(sid, state)
    assert state["screen"] == "story", state["screen"]
    story = (await pod.story(sid)).json()
    r = await pod.decide(sid, story["story_sha256"])
    assert r.status_code == 200 and r.json()["screen"] == "research", r.text
    return sid, story


async def join(pod: Pod, sid: str) -> str:
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/research",
        json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH},
    )
    assert r.status_code == 200, r.text
    return r.json()["withdrawal_code"]


def chunk(
    pod: Pod, sid: str, code: str | None, sha: str, n: int, data: bytes | None = None, ctype="audio/wav"
):
    fields = {"story_sha256": sha, "n": str(n)}
    if code is not None:
        fields["withdrawal_code"] = code
    return pod.client.post(
        f"/api/v1/sessions/{sid}/research/story-chunks",
        data=fields,
        files={"audio": (f"{n:03d}.wav", data if data is not None else wav(), ctype)},
    )


def _gen() -> IdentityGenerator:
    return IdentityGenerator(seed=3701)


async def test_each_sentence_is_kept_in_the_own_voice_beside_its_text_in_a_dated_folder(
    pod_factory, tmp_path
):
    one = case(_gen(), "dahiliye", age=44, sex="F")
    pod = pod_factory(one)
    await research_on(pod)
    sid, story = await to_research(pod, one.person.tc)
    code = await join(pod, sid)
    (row,) = await pod.fetch("SELECT * FROM research_records")
    rid, day = row["research_id"], row["created_at"]
    sentences = story["sentences"]
    assert len(sentences) >= 2
    pod.inference.voice_audio.clear()
    for s in sentences[:2]:
        r = await chunk(pod, sid, code, story["story_sha256"], s["n"])
        assert r.status_code == 202 and r.json() == {"accepted": True}, r.text
    # No voice lane was called: the pod keeps the take as the booth recorded it.
    assert pod.inference.voice_audio == []
    folder = f"research/{day:%Y/%m/%d}/{rid}/chunks"
    chunks = [f"{folder}/{n:03d}.{ext}" for n in (1, 2) for ext in ("txt", "wav")]
    assert files(tmp_path) == sorted([*chunks, f"research/{rid}/record.json"])
    storage = pod.services.storage
    assert (await storage.get(f"{folder}/001.txt")).decode() == sentences[0]["text"]
    stored = await storage.get(f"{folder}/001.wav")
    assert stored == wav()  # the booth's own take
    # Nothing names the visit: no session id, no TC, no appointment, no code, in a path or a file.
    appointment = one.appointments[0].appointment_id
    for path in chunks:
        body = (await storage.get(path)).decode("utf-8", "replace")
        for secret in (sid, one.person.tc, appointment, code):
            assert secret not in path and secret not in body
    (row,) = await pod.fetch("SELECT * FROM research_records")
    assert sorted(k for k in json.loads(row["object_keys"]) if "/chunks/" in k) == chunks
    assert (await pod.row(one.person.tc))["research_refs"] is None
    # One take per sentence.
    r = await chunk(pod, sid, code, story["story_sha256"], 1)
    assert r.status_code == 409 and r.json()["error"]["code"] == "chunk_already_recorded"

    # Withdrawing with the code removes every chunk with the rest of the record.
    pod.client.cookies.clear()
    r = await pod.client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
    assert r.status_code == 200
    assert files(tmp_path) == []


async def test_chunks_are_refused_without_research_or_its_consent(pod_factory, tmp_path):
    one = case(_gen(), "dahiliye", age=51, sex="M")
    pod = pod_factory(one)
    await research_on(pod)
    sid, story = await to_research(pod, one.person.tc)
    sha, n = story["story_sha256"], story["sentences"][0]["n"]
    # Before the patient joined there is no code that proves the record.
    r = await chunk(pod, sid, "ABCD-EFGH-JKLM", sha, n)
    assert r.status_code == 404 and r.json()["error"]["code"] == "withdrawal_code_unknown"
    code = await join(pod, sid)
    cases = [
        ({"sha": "0" * 64}, 409, "story_changed"),
        ({"n": 99}, 422, "chunk_unknown"),
        ({"data": wav(rate=44100)}, 422, "invalid_audio"),
        ({"data": wav(channels=2)}, 422, "invalid_audio"),
        ({"data": b"not audio"}, 422, "invalid_audio"),
        ({"ctype": "audio/webm"}, 415, "unsupported_media_type"),
    ]
    for change, status, error in cases:
        args = {"sha": sha, "n": n, "data": None, "ctype": "audio/wav"} | change
        r = await chunk(pod, sid, code, args["sha"], args["n"], args["data"], args["ctype"])
        assert (r.status_code, r.json()["error"]["code"]) == (status, error), change
    # Withdrawn: the consent no longer holds.
    await pod.client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
    r = await chunk(pod, sid, code, sha, n)
    assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
    # Research switched off in the panel: the route answers as if it were not there.
    await pod.execute("UPDATE runtime_settings SET value = 'false'::jsonb WHERE key = 'research.enabled'")
    pod.services.live._values = None
    r = await chunk(pod, sid, code, sha, n)
    assert r.status_code == 404 and r.json()["error"]["code"] == "research_disabled"
    assert files(tmp_path) == []


async def test_a_failed_store_keeps_nothing_and_frees_the_sentence(pod_factory, tmp_path):
    one = case(_gen(), "dahiliye", age=39, sex="F")
    pod = pod_factory(one)
    await research_on(pod)
    sid, story = await to_research(pod, one.person.tc)
    code = await join(pod, sid)
    sha, n = story["story_sha256"], story["sentences"][0]["n"]
    storage = pod.services.storage
    real_put = storage.put

    async def broken(key: str, data: bytes, content_type: str) -> None:
        if "/chunks/" in key:
            raise OSError("disk")
        await real_put(key, data, content_type)

    storage.put = broken
    assert (await chunk(pod, sid, code, sha, n)).status_code == 202
    assert not [f for f in files(tmp_path) if "/chunks/" in f]
    storage.put = real_put
    assert (await chunk(pod, sid, code, sha, n)).status_code == 202
    assert len([f for f in files(tmp_path) if "/chunks/" in f]) == 2


# --- retention ---------------------------------------------------------------------------------------


async def _record(app, day: dt.date, n: int = 1) -> uuid.UUID:
    """A stored record with ``n`` chunks, made ``day``."""
    rid = uuid.uuid4()
    keys = [k for i in range(1, n + 1) for k in research_story.chunk_keys(rid, day, i)]
    storage = app.state.services.storage
    for key in keys:
        await storage.put(key, b"RIFF" if key.endswith(".wav") else "Bir cümle.".encode(), "text/plain")
    async with app.state.services.sessionmaker() as db, db.begin():
        db.add(
            ResearchRecord(
                research_id=rid,
                withdrawal_code_sha256=uuid.uuid4().hex * 2,
                code_hash_scheme="hmac",
                object_keys=keys,
                created_at=day,
                language="tr",
            )
        )
    return rid


async def test_the_retention_round_deletes_what_is_older_than_the_period(app_factory, tmp_path, raw_dsn):
    from tests.test_local_auth import _rows

    app, _ = _onprem_app(app_factory)
    today = dt.date(2036, 12, 20)
    old = await _record(app, today - dt.timedelta(days=3651), 2)
    kept = await _record(app, today - dt.timedelta(days=3649))
    stray = tmp_path / "objects" / "research/2020/01/02/orphan/chunks/001.wav"  # a folder no row names
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"RIFF")
    removed = await research_story.retention_round(app.state.services, today=today)
    assert removed == 1
    ids = {r["research_id"] for r in await _rows(raw_dsn, "SELECT research_id FROM research_records")}
    assert ids == {kept}
    assert not (tmp_path / "objects" / "research/2020").exists()
    assert all(str(old) not in f for f in files(tmp_path)) and any(str(kept) in f for f in files(tmp_path))
    actions = [r["action"] for r in await _rows(raw_dsn, "SELECT action FROM audit_log ORDER BY id")]
    assert "research.record_expired" in actions


# --- the admin panel's list and playback --------------------------------------------------------------


async def test_the_operator_lists_reads_and_plays_research_chunks(app_factory, tmp_path, raw_dsn):
    from tests.test_local_auth import _rows

    app, clock = _onprem_app(app_factory)
    day = dt.date.today() - dt.timedelta(days=2)
    rid = await _record(app, day, 2)
    await _record(app, day - dt.timedelta(days=1))
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/research")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == 2 and body["retention_days"] == 3650
        first = body["items"][0]
        assert first == {
            "research_id": str(rid),
            "created_at": day.isoformat(),
            "language": "tr",
            "chunks": 2,
            "delete_after": (day + dt.timedelta(days=3650)).isoformat(),
            # RB-63: how far the story was read; none counted for a record made without a reading.
            "completion": None,
            "stopped_at_word": None,
            "words_total": None,
            "words_read": None,
        }
        r = await c.get(f"/admin/v1/research/{rid}")
        assert r.status_code == 200 and [x["n"] for x in r.json()["chunks"]] == [1, 2]
        assert r.json()["chunks"][0]["text"] == "Bir cümle."
        assert r.json()["chunks"][0]["timing"] is None and r.json()["completion"] is None
        r = await c.get(f"/admin/v1/research/{rid}/chunks/1")
        assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content == b"RIFF"
        assert r.headers["cache-control"] == "no-store"
        assert (await c.get(f"/admin/v1/research/{rid}/chunks/7")).status_code == 404
        assert (await c.get(f"/admin/v1/research/{uuid.uuid4()}")).status_code == 404
        one_time = (await _add(c, h, "kayit-r", "records_viewer")).json()["one_time_password"]
    actions = [r["action"] for r in await _rows(raw_dsn, "SELECT action FROM audit_log ORDER BY id")]
    assert {"research.chunks_viewed", "research.chunk_played"} <= set(actions)
    # A records viewer is not a research reader.
    secret = await _first_login(app, clock, "kayit-r", one_time)
    viewer, _ = await _session(app, clock, secret, "kayit-r")
    async with aclosing(viewer):
        assert (await viewer.get("/admin/v1/research")).status_code == 403


async def test_the_intake_audio_is_kept_in_the_record_as_the_booth_sent_it(pod_factory, tmp_path):
    """The raw intake speech is in the research record again on the pod: the booth's own WebM, no call."""
    one = case(_gen(), "dahiliye", age=47, sex="M")
    pod = pod_factory(one)
    await research_on(pod)
    found = await pod.lookup(one.person.tc)
    sid = (await pod.session(found["lookup_id"])).json()["session_id"]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": "kvkk-2026-01",
            "scopes": SCOPES,
            "text_sha256": dict.fromkeys(SCOPES, TEXT_HASH),
            "research_interest": True,
        },
    )
    assert r.status_code == 200, r.text
    speech = b"\x1a\x45\xdf\xa3 booth webm opus"
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/recordings/intake",
        content=speech,
        headers={"Content-Type": "audio/webm;codecs=opus"},
    )
    assert r.status_code == 201, r.text
    state = await pod.drive(sid, await pod.narrate(sid))
    story = (await pod.story(sid)).json()
    assert (await pod.decide(sid, story["story_sha256"])).json()["screen"] == "research"
    await join(pod, sid)
    (row,) = await pod.fetch("SELECT * FROM research_records")
    rid = row["research_id"]
    storage = pod.services.storage
    record = json.loads(await storage.get(f"research/{rid}/record.json"))
    assert record["audio"] == [f"research/{rid}/audio/001.webm"]
    assert record["anonymisation"]["voice"] == "original"
    assert await storage.get(f"research/{rid}/audio/001.webm") == speech
    assert pod.inference.voice_audio == []
    assert not [f for f in files(tmp_path) if f.startswith("intake/")]
    assert state is not None


async def test_the_operator_downloads_selected_records_as_one_zip(app_factory, tmp_path, raw_dsn):
    import zipfile

    from tests.test_local_auth import ORIGIN, _rows

    app, clock = _onprem_app(app_factory)
    day = dt.date.today() - dt.timedelta(days=3)
    first = await _record(app, day, 2)
    second = await _record(app, day - dt.timedelta(days=1))
    await _record(app, day - dt.timedelta(days=30))
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.post("/admin/v1/research/download", json={"research_ids": [str(first)]}, headers=h)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"] == "application/zip" and r.headers["cache-control"] == "no-store"
        zf = zipfile.ZipFile(io.BytesIO(r.content))
        folder = f"{day:%Y/%m/%d}/{first}/chunks"
        assert sorted(zf.namelist()) == sorted(
            ["manifest.json", *(f"{folder}/{n:03d}.{e}" for n in (1, 2) for e in ("txt", "wav"))]
        )
        assert zf.read(f"{folder}/001.txt").decode() == "Bir cümle."
        manifest = json.loads(zf.read("manifest.json"))
        assert manifest["schema"] == "onvizit.research_batch.v1"
        assert [m["research_id"] for m in manifest["records"]] == [str(first)]
        # A date range takes every record of those days.
        r = await c.post(
            "/admin/v1/research/download",
            json={"from": (day - dt.timedelta(days=1)).isoformat(), "to": day.isoformat()},
            headers=h,
        )
        ids = [
            m["research_id"]
            for m in json.loads(zipfile.ZipFile(io.BytesIO(r.content)).read("manifest.json"))["records"]
        ]
        assert ids == [str(second), str(first)]
        for bad in (
            {},
            {"research_ids": []},
            {"research_ids": ["x"]},
            {"from": "2026-02-01", "to": "2026-01-01"},
            {"research_ids": [str(first)], "from": "2026-01-01"},
        ):
            assert (await c.post("/admin/v1/research/download", json=bad, headers=h)).status_code == 422, bad
        r = await c.post("/admin/v1/research/download", json={"research_ids": [str(uuid.uuid4())]}, headers=h)
        assert r.status_code == 404
        one_time = (await _add(c, h, "kayit-z", "records_viewer")).json()["one_time_password"]
    rows = await _rows(
        raw_dsn, "SELECT action, details FROM audit_log WHERE action = 'research.batch_downloaded'"
    )
    assert len(rows) == 2
    details = rows[0]["details"] if isinstance(rows[0]["details"], dict) else json.loads(rows[0]["details"])
    assert details["research_ids"] == [str(first)] and details["records"] == 1
    secret = await _first_login(app, clock, "kayit-z", one_time)
    viewer, csrf = await _session(app, clock, secret, "kayit-z")
    async with aclosing(viewer):
        r = await viewer.post(
            "/admin/v1/research/download",
            json={"research_ids": [str(first)]},
            headers={"Origin": ORIGIN, "X-CSRF": csrf},
        )
        assert r.status_code == 403
