"""RB-07: recordings and research files as plain folders, each object sealed with the envelope code."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest
from onvizit_obs import SafeError

from onvizit_api.crypto import LocalKeyProvider
from onvizit_api.storage import SIDECAR_SUFFIX, EncryptedFilesystemStorage

PLAIN = b"synthetic-audio-" * 64
KEY = "research/2026-12-19/r-0001/audio/001.mp3"


def store(tmp_path: Path, kek: bytes = b"k" * 32) -> EncryptedFilesystemStorage:
    return EncryptedFilesystemStorage(tmp_path / "objects", LocalKeyProvider(kek))


async def test_round_trip_and_overwrite(tmp_path):
    s = store(tmp_path)
    await s.put(KEY, PLAIN, "audio/mpeg")
    assert await s.get(KEY) == PLAIN
    await s.put(KEY, b"second", "audio/mpeg")
    assert await s.get(KEY) == b"second"
    await s.put("empty.bin", b"", "application/octet-stream")
    assert await s.get("empty.bin") == b""


async def test_no_plaintext_and_no_loose_permissions_on_disk(tmp_path):
    s = store(tmp_path)
    await s.put(KEY, PLAIN, "audio/mpeg")
    files = [p for p in (tmp_path / "objects").rglob("*") if p.is_file()]
    assert {p.name for p in files} == {"001.mp3", "001.mp3" + SIDECAR_SUFFIX}  # no temp file left
    for p in files:
        assert b"synthetic-audio" not in p.read_bytes()
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    side = json.loads((tmp_path / "objects" / (KEY + SIDECAR_SUFFIX)).read_text())
    assert side["key_id"] == "local:v1" and side["content_type"] == "audio/mpeg"
    assert stat.S_IMODE((tmp_path / "objects" / "research").stat().st_mode) == 0o700


async def test_unreadable_without_the_key(tmp_path):
    await store(tmp_path).put(KEY, PLAIN, "audio/mpeg")
    with pytest.raises(SafeError) as err:
        await store(tmp_path, b"x" * 32).get(KEY)
    assert err.value.code == "storage_integrity" and err.value.status_code == 500


@pytest.mark.parametrize("target", ["data", "sidecar", "sidecar_json", "moved"])
async def test_tampered_object_fails_with_a_safe_error(tmp_path, target):
    s = store(tmp_path)
    await s.put(KEY, PLAIN, "audio/mpeg")
    await s.put("other.bin", PLAIN, "audio/mpeg")
    data = tmp_path / "objects" / KEY
    side = tmp_path / "objects" / (KEY + SIDECAR_SUFFIX)
    if target == "data":
        raw = bytearray(data.read_bytes())
        raw[5] ^= 1
        data.write_bytes(bytes(raw))
    elif target == "sidecar":
        doc = json.loads(side.read_text())
        doc["nonce"] = doc["nonce"][::-1]
        side.write_text(json.dumps(doc))
    elif target == "sidecar_json":
        side.write_text("{not json")
    else:  # another object's files copied over this key: the key is bound into the seal
        other = tmp_path / "objects" / "other.bin"
        data.write_bytes(other.read_bytes())
        side.write_bytes((tmp_path / "objects" / ("other.bin" + SIDECAR_SUFFIX)).read_bytes())
    with pytest.raises(SafeError) as err:
        await s.get(KEY)
    assert err.value.code == "storage_integrity"
    assert "research" not in str(err.value) and str(tmp_path) not in str(err.value)
    assert "synthetic" not in err.value.message_tr


async def test_delete_removes_the_sidecar_and_missing_is_not_an_error(tmp_path):
    s = store(tmp_path)
    await s.put(KEY, PLAIN, "audio/mpeg")
    await s.delete(KEY)
    assert [p for p in (tmp_path / "objects").rglob("*") if p.is_file()] == []
    await s.delete(KEY)
    with pytest.raises(FileNotFoundError):
        await s.get(KEY)


@pytest.mark.parametrize("key", ["", "/abs", "a/../b", "a//b", "./a", "a/b" + SIDECAR_SUFFIX, "a\x00b"])
async def test_unsafe_keys_are_refused(tmp_path, key):
    s = store(tmp_path)
    with pytest.raises(ValueError):
        await s.put(key, b"x", "text/plain")
    with pytest.raises(ValueError):
        await s.get(key)
    with pytest.raises(ValueError):
        await s.delete(key)
    assert not (tmp_path / "b").exists()


async def test_failed_write_leaves_the_previous_object(tmp_path, monkeypatch):
    s = store(tmp_path)
    await s.put(KEY, PLAIN, "audio/mpeg")
    real = os.replace
    calls = {"n": 0}

    def failing(src, dst):
        calls["n"] += 1
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", failing)
    with pytest.raises(OSError):
        await s.put(KEY, b"new", "audio/mpeg")
    monkeypatch.setattr(os, "replace", real)
    assert calls["n"] == 1
    assert await s.get(KEY) == PLAIN
    assert len([p for p in (tmp_path / "objects").rglob("*") if p.is_file()]) == 2
