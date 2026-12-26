"""scripts/bundle/collect_clips.py: verify the clip store by hash, write an index, export/import folders."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "bundle" / "collect_clips.py"
_spec = importlib.util.spec_from_file_location("collect_clips", SCRIPT)
assert _spec and _spec.loader
cc = importlib.util.module_from_spec(_spec)
sys.modules["collect_clips"] = cc
_spec.loader.exec_module(cc)

FINGERPRINT = "0123456789abcdef"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _clip(n: int) -> tuple[str, bytes]:
    """A synthetic clip: key (sha256 of a made-up text) and made-up bytes. Not audio, not patient data."""
    return _sha(f"synthetic text {n}".encode()), f"synthetic-audio-{n}".encode() * (n + 3)


@pytest.fixture
def store(tmp_path: Path) -> tuple[Path, Path, dict[str, bytes]]:
    """A tiny filesystem clip store (<root>/clips/<sha>.mp3 + .voice sidecars) and its manifest."""
    root = tmp_path / "store"
    (root / "clips").mkdir(parents=True)
    manifest: dict[str, dict[str, object]] = {}
    clips: dict[str, bytes] = {}
    for n in range(3):
        key, data = _clip(n)
        clips[key] = data
        (root / "clips" / f"{key}.mp3").write_bytes(data)
        (root / "clips" / f"{key}.voice").write_text(FINGERPRINT, encoding="utf-8")
        manifest[key] = {
            "object_key": f"{key}.mp3",
            "voice_id": "synthetic-voice",
            "model_id": "synthetic-model",
            "settings_sha": FINGERPRINT,
            "bytes": len(data),
            "audio_sha256": _sha(data),
        }
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return root, manifest_path, clips


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_a: object, **_k: object) -> None:
        raise AssertionError("collect_clips must not open a network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def _tree(path: Path) -> dict[str, bytes]:
    return {str(p.relative_to(path)): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}


# --- verify ---------------------------------------------------------------------------------------


def test_complete_store_exits_zero_and_prints_the_count(store, capsys) -> None:
    root, manifest, _ = store
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(manifest)]) == 0
    assert "3/3" in capsys.readouterr().out


def test_clip_directory_itself_is_accepted(store) -> None:
    root, manifest, _ = store
    assert cc.main(["verify", "--clips", str(root / "clips"), "--manifest", str(manifest)]) == 0


def test_missing_clip_exits_non_zero(store, capsys) -> None:
    root, manifest, clips = store
    gone = sorted(clips)[1]
    (root / "clips" / f"{gone}.mp3").unlink()
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(manifest)]) == 1
    captured = capsys.readouterr()
    assert "missing" in captured.err and gone[:12] in captured.err
    assert "2/3" in captured.out


def test_wrong_hash_exits_non_zero(store, capsys) -> None:
    root, manifest, clips = store
    bad = sorted(clips)[0]
    path = root / "clips" / f"{bad}.mp3"
    flipped = bytearray(clips[bad])
    flipped[0] ^= 1  # same length, one bit changed
    path.write_bytes(bytes(flipped))
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(manifest)]) == 1
    assert "hash" in capsys.readouterr().err


def test_wrong_size_exits_non_zero(store) -> None:
    root, manifest, clips = store
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    entries[sorted(clips)[0]]["bytes"] += 1
    manifest.write_text(json.dumps(entries), encoding="utf-8")
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(manifest)]) == 1


def test_empty_or_unreadable_manifest_is_refused(store, tmp_path) -> None:
    root, _, _ = store
    empty = tmp_path / "empty.json"
    empty.write_text("{}", encoding="utf-8")
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(empty)]) == 1
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(tmp_path / "absent.json")]) == 1


@pytest.mark.parametrize("object_key", ["../../etc/passwd", "/abs/x.mp3", "other.mp3", "sub/{sha}.mp3"])
def test_manifest_object_key_must_be_derived_from_its_hash(store, object_key) -> None:
    root, manifest, clips = store
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    sha = sorted(clips)[0]
    entries[sha]["object_key"] = object_key.format(sha=sha)
    manifest.write_text(json.dumps(entries), encoding="utf-8")
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(manifest)]) == 1


def test_verify_is_read_only_on_the_store(store) -> None:
    root, manifest, _ = store
    before = _tree(root)
    cc.main(["verify", "--clips", str(root), "--manifest", str(manifest)])
    assert _tree(root) == before


def test_verify_writes_a_sha256sum_compatible_index(store, tmp_path) -> None:
    root, manifest, clips = store
    index = tmp_path / "out" / "SHA256SUMS"
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(manifest), "--index", str(index)]) == 0
    lines = index.read_text(encoding="utf-8").splitlines()
    assert lines == [f"{_sha(clips[k])}  clips/{k}.mp3" for k in sorted(clips)]


def test_no_index_is_written_when_verification_fails(store, tmp_path) -> None:
    root, manifest, clips = store
    (root / "clips" / f"{sorted(clips)[0]}.mp3").unlink()
    index = tmp_path / "SHA256SUMS"
    assert cc.main(["verify", "--clips", str(root), "--manifest", str(manifest), "--index", str(index)]) == 1
    assert not index.exists()


# --- export ---------------------------------------------------------------------------------------


def test_export_writes_plain_folders_with_manifest_and_index(store, tmp_path) -> None:
    root, manifest, clips = store
    out = tmp_path / "export"
    assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 0
    assert (out / "manifest.json").read_bytes() == manifest.read_bytes()
    for key, data in clips.items():
        assert (out / "clips" / f"{key}.mp3").read_bytes() == data
        assert (out / "clips" / f"{key}.voice").read_text(encoding="utf-8") == FINGERPRINT
    index = (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert f"{_sha(manifest.read_bytes())}  manifest.json" in index
    assert len(index) == 2 * len(clips) + 1  # clip + sidecar per entry, plus the manifest
    assert not list(out.rglob("*.tmp"))


@pytest.mark.skipif(shutil.which("sha256sum") is None, reason="coreutils sha256sum not installed")
def test_exported_index_checks_with_coreutils(store, tmp_path) -> None:
    root, manifest, _ = store
    out = tmp_path / "export"
    assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 0
    done = subprocess.run(  # noqa: S603
        ["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"],  # noqa: S607
        cwd=out,
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stdout


def test_export_is_deterministic_and_repeatable(store, tmp_path) -> None:
    root, manifest, _ = store
    one, two = tmp_path / "one", tmp_path / "two"
    for out in (one, two, one):  # the second run into "one" must be a clean no-op
        assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 0
    assert _tree(one) == _tree(two)


def test_export_copies_only_manifest_clips(store, tmp_path) -> None:
    """On-demand session clips and strays in the store never leave it."""
    root, manifest, _ = store
    stray = _sha(b"not in the manifest")
    (root / "clips" / f"{stray}.mp3").write_bytes(b"stray")
    (root / "clips" / f"{stray}.session").write_text("", encoding="utf-8")
    out = tmp_path / "export"
    assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 0
    assert not any(stray in name for name in _tree(out))


def test_export_of_an_incomplete_store_fails_and_writes_nothing(store, tmp_path) -> None:
    root, manifest, clips = store
    (root / "clips" / f"{sorted(clips)[2]}.mp3").unlink()
    out = tmp_path / "export"
    assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 1
    assert not out.exists() or not _tree(out)


def test_export_is_read_only_on_the_store(store, tmp_path) -> None:
    root, manifest, _ = store
    before = _tree(root)
    cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(tmp_path / "e")])
    assert _tree(root) == before


def test_export_refuses_to_write_inside_the_store(store) -> None:
    root, manifest, _ = store
    before = _tree(root)
    assert (
        cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(root / "x")]) == 1
    )
    assert _tree(root) == before


# --- import ---------------------------------------------------------------------------------------


@pytest.fixture
def exported(store, tmp_path) -> Path:
    root, manifest, _ = store
    out = tmp_path / "export"
    assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 0
    return out


def test_import_rebuilds_the_store_layout(store, exported, tmp_path, capsys) -> None:
    root, manifest, clips = store
    target = tmp_path / "pod-store"
    capsys.readouterr()
    assert cc.main(["import", "--from", str(exported), "--clips", str(target)]) == 0
    assert "3/3" in capsys.readouterr().out
    assert _tree(target) == _tree(root)
    # The imported store verifies against the repository manifest.
    assert cc.main(["verify", "--clips", str(target), "--manifest", str(manifest)]) == 0
    assert set(clips) == {p.stem for p in (target / "clips").glob("*.mp3")}


def test_import_twice_is_a_no_op(exported, tmp_path) -> None:
    target = tmp_path / "pod-store"
    assert cc.main(["import", "--from", str(exported), "--clips", str(target)]) == 0
    before = _tree(target)
    assert cc.main(["import", "--from", str(exported), "--clips", str(target)]) == 0
    assert _tree(target) == before


def test_import_writes_the_voice_sidecar_from_the_manifest_when_the_export_has_none(store, tmp_path) -> None:
    root, manifest, clips = store
    for sidecar in (root / "clips").glob("*.voice"):
        sidecar.unlink()
    out, target = tmp_path / "export", tmp_path / "pod-store"
    assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 0
    assert cc.main(["import", "--from", str(out), "--clips", str(target)]) == 0
    for key in clips:
        assert (target / "clips" / f"{key}.voice").read_text(encoding="utf-8") == FINGERPRINT


def test_import_refuses_a_corrupted_export(store, exported, tmp_path, capsys) -> None:
    _, _, clips = store
    bad = sorted(clips)[1]
    (exported / "clips" / f"{bad}.mp3").write_bytes(b"corrupted in transit")
    target = tmp_path / "pod-store"
    assert cc.main(["import", "--from", str(exported), "--clips", str(target)]) == 1
    assert bad[:12] in capsys.readouterr().err
    assert not target.exists() or not _tree(target)


def test_import_refuses_an_export_with_a_missing_clip(store, exported, tmp_path) -> None:
    _, _, clips = store
    (exported / "clips" / f"{sorted(clips)[0]}.mp3").unlink()
    target = tmp_path / "pod-store"
    assert cc.main(["import", "--from", str(exported), "--clips", str(target)]) == 1
    assert not target.exists() or not _tree(target)


def test_import_refuses_a_tampered_manifest(exported, tmp_path) -> None:
    """The bundled manifest is covered by the index, so a swapped manifest is caught."""
    manifest = exported / "manifest.json"
    manifest.write_bytes(manifest.read_bytes() + b"\n")
    assert cc.main(["import", "--from", str(exported), "--clips", str(tmp_path / "pod-store")]) == 1


def test_import_refuses_an_export_without_an_index(exported, tmp_path) -> None:
    (exported / "SHA256SUMS").unlink()
    assert cc.main(["import", "--from", str(exported), "--clips", str(tmp_path / "pod-store")]) == 1


def test_import_checks_against_the_given_repository_manifest(store, exported, tmp_path) -> None:
    """--manifest pins the import to the checked-out manifest: an export of other content is refused."""
    _, manifest, _ = store
    target = tmp_path / "pod-store"
    assert (
        cc.main(["import", "--from", str(exported), "--clips", str(target), "--manifest", str(manifest)]) == 0
    )
    other = tmp_path / "other.json"
    entries = json.loads(manifest.read_text(encoding="utf-8"))
    key, data = _clip(99)
    entries[key] = {"object_key": f"{key}.mp3", "bytes": len(data), "audio_sha256": _sha(data)}
    other.write_text(json.dumps(entries), encoding="utf-8")
    assert cc.main(["import", "--from", str(exported), "--clips", str(target), "--manifest", str(other)]) == 1


def test_import_replaces_a_damaged_clip_and_keeps_other_files(exported, store, tmp_path) -> None:
    _, _, clips = store
    target = tmp_path / "pod-store"
    assert cc.main(["import", "--from", str(exported), "--clips", str(target)]) == 0
    damaged = sorted(clips)[0]
    (target / "clips" / f"{damaged}.mp3").write_bytes(b"truncated")
    keep = target / "clips" / f"{_sha(b'on-demand')}.mp3"
    keep.write_bytes(b"kept")
    assert cc.main(["import", "--from", str(exported), "--clips", str(target)]) == 0
    assert (target / "clips" / f"{damaged}.mp3").read_bytes() == clips[damaged]
    assert keep.read_bytes() == b"kept"


def test_output_names_no_paths_beyond_short_hashes(store, capsys) -> None:
    """Counts and 12-character hash prefixes only: nothing else from the store reaches the output."""
    root, manifest, clips = store
    (root / "clips" / f"{sorted(clips)[0]}.mp3").unlink()
    cc.main(["verify", "--clips", str(root), "--manifest", str(manifest)])
    captured = capsys.readouterr()
    for key in clips:
        assert key not in captured.out + captured.err


def test_runs_as_a_plain_script_with_the_standard_library_only(store) -> None:
    root, manifest, _ = store
    done = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-I",
            "-S",
            str(SCRIPT),
            "verify",
            "--clips",
            str(root),
            "--manifest",
            str(manifest),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert "3/3" in done.stdout


def test_a_clips_letter_timing_travels_with_it_and_is_checked(store, tmp_path) -> None:
    root, manifest, clips = store
    key = sorted(clips)[0]
    timing = b'{"format":"onvizit.char-alignment","version":1}'
    (root / "clips" / f"{key}.align.json").write_bytes(timing)
    out = tmp_path / "export"
    assert cc.main(["export", "--clips", str(root), "--manifest", str(manifest), "--out", str(out)]) == 0
    assert (out / "clips" / f"{key}.align.json").read_bytes() == timing
    assert f"{_sha(timing)}  clips/{key}.align.json" in (out / "SHA256SUMS").read_text(encoding="utf-8")
    target = tmp_path / "pod-store"
    assert cc.main(["import", "--from", str(out), "--clips", str(target)]) == 0
    assert (target / "clips" / f"{key}.align.json").read_bytes() == timing
    # a changed timing file is refused, like a changed clip
    (out / "clips" / f"{key}.align.json").write_bytes(b"{}")
    assert cc.main(["import", "--from", str(out), "--clips", str(tmp_path / "other")]) == 1
