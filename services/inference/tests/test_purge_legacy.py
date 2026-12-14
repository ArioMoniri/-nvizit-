"""One-off clean-up of clips rendered before session marking (compliance A7).

`python -m onvizit_inference.voice.purge_legacy` deletes clip objects that are neither static clips
(listed in content/clips/manifest.json) nor session-marked (those go by the 30-day purge). Dry run by
default; `--apply` deletes. It prints counts only, never a clip's text or key.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from onvizit_inference.voice import purge_legacy
from onvizit_inference.voice.storage import FsClipStore, S3ClipStore

from tests.test_voice_tts import S3Client

STATIC, SESSION, LEGACY_1, LEGACY_2 = "a" * 64, "b" * 64, "c" * 64, "d" * 64
SECRET_TEXT = "Hasta göğüs ağrısı tarif etti"  # noqa: S105 - clip text that must never be printed


def _manifest(tmp_path: Path, shas: list[str]) -> Path:
    path = tmp_path / "manifest.json"
    path.write_text(
        json.dumps({sha: {"object_key": f"clips/{sha}.mp3", "text": SECRET_TEXT} for sha in shas})
    )
    return path


async def _fill(store) -> None:
    await store.put(STATIC, b"static", "fp")
    await store.put(SESSION, b"session", "fp", session=True)
    await store.put(LEGACY_1, b"legacy one", "fp")
    await store.put(LEGACY_2, b"legacy two")


async def test_dry_run_counts_and_deletes_nothing(tmp_path, capsys):
    store = FsClipStore(tmp_path / "clips-root")
    await _fill(store)
    (store.root / "clips/notes.txt").write_text("not a clip")
    code = await purge_legacy.run(store, _manifest(tmp_path, [STATIC]), apply=False)
    assert code == 0
    for sha in (STATIC, SESSION, LEGACY_1, LEGACY_2):
        assert await store.exists(sha)
    out = capsys.readouterr().out
    assert "clips: 4" in out and "static: 1" in out and "session: 1" in out and "legacy: 2" in out
    assert "deleted: 0" in out and "--apply" in out
    for leaked in (STATIC, SESSION, LEGACY_1, LEGACY_2, SECRET_TEXT):
        assert leaked not in out


async def test_apply_deletes_only_unmarked_clips_missing_from_the_manifest(tmp_path, capsys):
    store = FsClipStore(tmp_path / "clips-root")
    await _fill(store)
    assert await purge_legacy.run(store, _manifest(tmp_path, [STATIC]), apply=True) == 0
    assert await store.get(STATIC) == b"static"
    assert await store.get(SESSION) == b"session" and await store.is_session(SESSION)
    for sha in (LEGACY_1, LEGACY_2):
        assert await store.get(sha) is None and await store.fingerprint(sha) is None
    assert not (store.root / f"clips/{LEGACY_1}.voice").exists()
    out = capsys.readouterr().out
    assert "legacy: 2" in out and "deleted: 2" in out
    # idempotent: a second run finds nothing more
    assert await purge_legacy.run(store, _manifest(tmp_path, [STATIC]), apply=True) == 0
    assert "legacy: 0" in capsys.readouterr().out


async def test_s3_store_is_handled_the_same_way(tmp_path, capsys):
    s3 = S3Client()
    store = S3ClipStore(s3, "bucket", "clips/")
    await _fill(store)
    s3.objects["clips/notes.txt"] = b"x"
    s3.modified["clips/notes.txt"] = s3.modified[f"clips/{STATIC}.mp3"]
    assert await purge_legacy.run(store, _manifest(tmp_path, [STATIC]), apply=True) == 0
    assert set(s3.objects) == {f"clips/{STATIC}.mp3", f"clips/{SESSION}.mp3", "clips/notes.txt"}


@pytest.mark.parametrize("content", [None, "{}", "[]", "not json", json.dumps({"bad-key": {}})])
async def test_refuses_without_a_usable_manifest(tmp_path, capsys, content):
    store = FsClipStore(tmp_path / "clips-root")
    await _fill(store)
    path = tmp_path / "manifest.json"
    if content is not None:
        path.write_text(content)
    assert await purge_legacy.run(store, path, apply=True) == 2
    for sha in (STATIC, SESSION, LEGACY_1, LEGACY_2):
        assert await store.exists(sha)
    assert "manifest" in capsys.readouterr().err


def test_cli_parses_dry_run_by_default(tmp_path):
    args = purge_legacy.parse_args(["--manifest", str(tmp_path / "m.json")])
    assert args.apply is False and args.manifest == tmp_path / "m.json"
    assert purge_legacy.parse_args(["--manifest", "m.json", "--apply"]).apply is True


def test_main_uses_the_configured_store(tmp_path, monkeypatch, capsys):
    root = tmp_path / "clips-root"
    monkeypatch.setenv("ONVIZIT_CLIP_STORE", "fs")
    monkeypatch.setenv("ONVIZIT_CLIP_FS_ROOT", str(root))
    import asyncio

    asyncio.run(_fill(FsClipStore(root)))
    assert purge_legacy.main(["--manifest", str(_manifest(tmp_path, [STATIC]))]) == 0
    assert "legacy: 2" in capsys.readouterr().out
    assert FsClipStore(root)._path(LEGACY_1).is_file()  # dry run
