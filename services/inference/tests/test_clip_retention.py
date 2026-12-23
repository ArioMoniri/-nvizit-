"""Clips rendered on demand by ``POST /tts`` (session text such as the "Dinle" read-back) are marked as
session clips and deleted after ``ONVIZIT_SESSION_CLIP_RETENTION_DAYS`` (default 30). Pre-rendered
static clips (clipbuild, no patient data) are never touched (owner decision on gap G3, 2026-12-14)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import httpx
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.hashing import clip_key
from onvizit_inference.voice.storage import FsClipStore, S3ClipStore, purge_session_clips

from tests.conftest import AUTH, spoken_double
from tests.test_voice_tts import MP3, TTS_URL, S3Client

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)
OLD = NOW - timedelta(days=31)
RECENT = NOW - timedelta(days=29)


def _age(store: FsClipStore, sha: str, when: datetime) -> None:
    path = store.root / f"clips/{sha}.mp3"
    os.utime(path, (when.timestamp(), when.timestamp()))


def test_retention_defaults_to_thirty_days(monkeypatch):
    assert Settings().session_clip_retention_days == 30
    monkeypatch.setenv("ONVIZIT_SESSION_CLIP_RETENTION_DAYS", "7")
    assert load_settings().session_clip_retention_days == 7


async def test_fs_purge_deletes_only_old_session_clips(tmp_path):
    store = FsClipStore(tmp_path)
    static_old, session_old, session_new = "a" * 64, "b" * 64, "c" * 64
    await store.put(static_old, b"static", "fp")
    await store.put(session_old, b"old", "fp", session=True)
    await store.put(session_new, b"new", "fp", session=True)
    for sha, when in ((static_old, OLD), (session_old, OLD), (session_new, RECENT)):
        _age(store, sha, when)
    assert await store.is_session(session_old) and not await store.is_session(static_old)
    assert await purge_session_clips(store, 30, now=NOW) == 1
    assert await store.get(session_old) is None and await store.fingerprint(session_old) is None
    assert not await store.is_session(session_old)
    assert await store.get(static_old) == b"static" and await store.get(session_new) == b"new"
    # A static re-write of a session clip makes it static again (clipbuild owns that key now).
    await store.put(session_new, b"static now", "fp")
    assert not await store.is_session(session_new)


async def test_s3_purge_deletes_only_old_session_clips():
    s3 = S3Client()
    store = S3ClipStore(s3, "bucket", "clips/")
    static_old, session_old, session_new = "a" * 64, "b" * 64, "c" * 64
    await store.put(static_old, b"static", "fp")
    await store.put(session_old, b"old", "fp", session=True)
    await store.put(session_new, b"new", "fp", session=True)
    s3.modified.update(
        {f"clips/{static_old}.mp3": OLD, f"clips/{session_old}.mp3": OLD, f"clips/{session_new}.mp3": RECENT}
    )
    s3.objects["clips/notes.txt"] = b"not a clip"
    s3.modified["clips/notes.txt"] = OLD
    assert s3.cache_control[f"clips/{session_old}.mp3"] == "private, no-store"
    assert "immutable" in s3.cache_control[f"clips/{static_old}.mp3"]
    assert await purge_session_clips(store, 30, now=NOW) == 1
    assert f"clips/{session_old}.mp3" not in s3.objects
    assert {f"clips/{static_old}.mp3", f"clips/{session_new}.mp3", "clips/notes.txt"} <= set(s3.objects)


def test_tts_marks_its_clips_as_session_clips_served_uncached(client, router, settings):
    router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    assert client.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH).status_code == 200
    sha = clip_key(spoken_double("Özetiniz."))
    store = FsClipStore(settings.clip_fs_root, settings.clip_prefix)
    assert (store.root / f"clips/{sha}.session").is_file()
    clip = client.get(f"/clips/{sha}.mp3")
    assert clip.status_code == 200 and clip.headers["cache-control"] == "private, no-store"


async def test_static_clip_keeps_long_cache(client, settings):
    store = FsClipStore(settings.clip_fs_root, settings.clip_prefix)
    sha = "d" * 64
    await store.put(sha, MP3, "fp")
    clip = client.get(f"/clips/{sha}.mp3")
    assert clip.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_purge_runs_at_startup(make_client, settings, tmp_path):
    import asyncio

    store = FsClipStore(settings.clip_fs_root, settings.clip_prefix)
    sha = "e" * 64
    asyncio.run(store.put(sha, MP3, "fp", session=True))
    old = datetime.now(UTC) - timedelta(days=40)
    _age(store, sha, old)
    make_client()
    assert not (store.root / f"clips/{sha}.mp3").exists()


def test_each_purge_leaves_its_last_run_for_the_pod_s_health(make_client, tmp_path, monkeypatch):
    """On the pod (ONVIZIT_JOB_STATE_DIR) the purge records its end for `onvizitctl health`'s
    retention.session_clips check; without the folder nothing is written."""
    import json

    jobs = tmp_path / "jobs"
    make_client(job_state_dir=str(jobs), clip_purge_interval_s=900.0)
    doc = json.loads((jobs / "session_clips.json").read_text())
    assert (doc["last_outcome"], doc["interval_s"], doc["last_counts"]) == ("ok", 900, {"deleted": 0})
    monkeypatch.setenv("ONVIZIT_JOB_STATE_DIR", str(jobs))
    assert load_settings().job_state_dir == str(jobs)


async def test_static_folders_are_read_after_the_store_and_never_written_or_purged(tmp_path, monkeypatch):
    """A pod's media pack keeps its clips flat (``<folder>/<sha>.mp3``) in a folder of its own: they are
    served, a clip rendered here wins over them, and a purge or a delete never touches them."""
    pack = tmp_path / "media" / "clips"
    pack.mkdir(parents=True)
    static, other = "d" * 64, "e" * 64
    (pack / f"{static}.mp3").write_bytes(b"pack-audio")
    monkeypatch.setenv("ONVIZIT_CLIP_STATIC_DIRS", str(pack))
    store = FsClipStore(tmp_path / "store", "clips/", load_settings().clip_static_dirs)
    assert await store.get(static) == b"pack-audio" and await store.exists(static)
    assert await store.get(other) is None and not await store.exists(other)
    assert not await store.is_session(static) and await store.fingerprint(static) is None
    assert await store.list_clips() == []
    await store.put(static, b"regenerated", "fp", session=True)
    assert await store.get(static) == b"regenerated"
    await store.delete(static)
    assert await store.get(static) == b"pack-audio"
    await purge_session_clips(store, 0, NOW + timedelta(days=400))
    assert (pack / f"{static}.mp3").read_bytes() == b"pack-audio"
    assert sorted(p.name for p in pack.iterdir()) == [f"{static}.mp3"]
