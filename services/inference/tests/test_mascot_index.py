"""Mascot video cache: key, file layout, index and its checks (RB-34). No generator is called."""

from __future__ import annotations

import json

import pytest
from onvizit_inference.hashing import sha256_bytes
from onvizit_inference.mascot import keys, manifest
from onvizit_protocols.expression import EXPRESSIONS
from onvizit_protocols.mascot_states import LOOP_STATES

TEXT = "a" * 64
FIELDS = dict(
    text_sha256=TEXT,
    language="tr",
    voice_fingerprint="008b12e1c85864c4",
    rate=1.0,
    state="speaking",
    expression="warm",
    character_rev="m1",
)


def test_key_is_stable_and_hex():
    key = keys.video_key(**FIELDS)
    assert keys.video_key(**FIELDS) == key
    assert len(key) == 64 and int(key, 16) >= 0


@pytest.mark.parametrize(
    ("field", "other"),
    [
        ("text_sha256", "b" * 64),
        ("language", "en"),
        ("voice_fingerprint", "ffffffffffffffff"),
        ("rate", 1.2),
        ("state", "checking_notes"),
        ("expression", "concerned"),
        ("character_rev", "m2"),
    ],
)
def test_key_changes_with_each_field(field, other):
    assert keys.video_key(**{**FIELDS, field: other}) != keys.video_key(**FIELDS)


def test_key_changes_with_nothing_else():
    # the same rate written another way is the same key
    assert keys.video_key(**{**FIELDS, "rate": "1.00"}) == keys.video_key(**FIELDS)
    assert keys.video_key(**{**FIELDS, "rate": 1}) == keys.video_key(**FIELDS)
    assert keys.format_rate(1.2) == "1.20"


@pytest.mark.parametrize(
    "bad",
    [
        {"text_sha256": "not-a-hash"},
        {"expression": "happy"},
        {"state": "thinking"},
        {"rate": 0},
        {"rate": 3.5},
        {"character_rev": "../m1"},
        {"language": "TR"},
        {"voice_fingerprint": ""},
    ],
)
def test_key_refuses_bad_fields(bad):
    with pytest.raises(ValueError):
        keys.video_key(**{**FIELDS, **bad})


def test_file_layout():
    key = keys.video_key(**FIELDS)
    assert keys.line_object_key("m1", key) == f"mascot/m1/lines/{key[:2]}/{key}.mp4"
    assert keys.loop_object_key("m1", "listening_notes") == "mascot/m1/loop.listening_notes.mp4"
    assert keys.loop_object_key("m1", "idle", "warm") == "mascot/m1/loop.idle.warm.mp4"
    assert keys.plate_object_key("m1", "concerned") == "mascot/m1/plate.speaking.concerned.mp4"
    assert keys.poster_object_key("m1", "neutral") == "mascot/m1/poster.neutral.webp"
    with pytest.raises(ValueError):
        keys.loop_object_key("m1", "speaking")  # speaking is a line, not a loop
    with pytest.raises(ValueError):
        keys.line_object_key("m1", "zz")


def entry_for(video: bytes, **over):
    profile = over.pop("generator_profile", "onprem")
    return manifest.make_entry(
        **{**FIELDS, **over},
        audio_sha256="c" * 64,
        video=video,
        duration_ms=3300,
        generator_profile=profile,
    )


def test_index_round_trip(tmp_path):
    index = manifest.empty_index("m1")
    key, entry = entry_for(b"video-bytes")
    index["clips"][key] = entry
    path = tmp_path / "assets" / "mascot" / "video_manifest.json"
    manifest.save_index(path, index)
    assert manifest.load_index(path, "m1") == index
    assert manifest.validate_index(index) == []
    assert manifest.load_index(tmp_path / "none.json", "m1") == manifest.empty_index("m1")
    assert entry["object_key"] == keys.line_object_key("m1", key)
    assert entry["bytes"] == 11 and entry["video_sha256"] == sha256_bytes(b"video-bytes")
    assert entry["rate"] == "1.00"
    assert "text" not in json.dumps(index).replace("text_sha256", "")  # hashes only


def test_lookup_returns_only_a_current_entry():
    index = manifest.empty_index("m1")
    key, entry = entry_for(b"v")
    index["clips"][key] = entry
    want = {k: v for k, v in FIELDS.items()}
    assert manifest.lookup([index], **want) == entry
    # stale: another voice, rate, expression or character never matches
    for field, other in [
        ("voice_fingerprint", "ffffffffffffffff"),
        ("rate", 1.2),
        ("expression", "neutral"),
        ("character_rev", "m2"),
        ("language", "en"),
    ]:
        assert manifest.lookup([index], **{**want, field: other}) is None
    # an entry filed under a key that does not match its own fields is never returned
    index["clips"][key] = {**entry, "voice_fingerprint": "ffffffffffffffff"}
    assert manifest.lookup([index], **want) is None


def test_overlay_wins_and_stub_output_is_never_served():
    base, overlay = manifest.empty_index("m1"), manifest.empty_index("m1")
    key, signed = entry_for(b"base")
    _, local = entry_for(b"made-on-the-pod")
    base["clips"][key], overlay["clips"][key] = signed, local
    assert manifest.lookup([overlay, base], **FIELDS) == local
    assert manifest.lookup([manifest.empty_index("m1"), base], **FIELDS) == signed
    stub = manifest.empty_index("m1")
    stub["clips"][key] = entry_for(b"stub", generator_profile=manifest.STUB_PROFILE)[1]
    assert manifest.lookup([stub], **FIELDS) is None
    assert manifest.lookup([stub, base], **FIELDS) == signed
    assert manifest.lookup([stub], **FIELDS, allow_stub=True) is not None


def test_validate_reports_malformed_entries():
    index = manifest.empty_index("m1")
    key, entry = entry_for(b"v")
    index["clips"]["0" * 64] = entry  # wrong key for these fields
    index["clips"][key] = {**entry, "object_key": "elsewhere.mp4", "bytes": 0}
    index["loops"]["thinking"] = {"object_key": "x", "bytes": 1, "sha256": "d" * 64}
    problems = manifest.validate_index(index)
    assert any("key does not match" in p for p in problems)
    assert any("object_key" in p for p in problems)
    assert any("bytes" in p for p in problems)
    assert any("unknown loop" in p for p in problems)
    assert manifest.validate_index({"schema": 2}) == ["unsupported schema"]


def test_every_state_needs_a_loop_and_every_expression_a_plate():
    index = manifest.empty_index("m1")
    gaps = manifest.character_gaps(index)
    assert {f"no loop for state {s.value}" for s in LOOP_STATES} <= set(gaps)
    assert {f"no speaking plate for expression {e}" for e in EXPRESSIONS} <= set(gaps)
    assert {f"no poster for expression {e}" for e in EXPRESSIONS} <= set(gaps)
    for state in LOOP_STATES:
        index["loops"][state.value] = {
            "object_key": keys.loop_object_key("m1", state.value),
            "bytes": 1,
            "sha256": "d" * 64,
        }
    for e in EXPRESSIONS:
        index["plates"][e] = {"object_key": keys.plate_object_key("m1", e), "bytes": 1, "sha256": "d" * 64}
        index["posters"][e] = {"object_key": keys.poster_object_key("m1", e), "bytes": 1, "sha256": "d" * 64}
    assert manifest.character_gaps(index) == []
    assert manifest.validate_index(index) == []


def stored(tmp_path, index):
    for key, entry in index["clips"].items():
        path = tmp_path / entry["object_key"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"video-" + key[:4].encode())


def test_check_index_against_files_and_the_signed_clip_manifest(tmp_path):
    index = manifest.empty_index("m1")
    video_key = keys.video_key(**FIELDS)
    key, entry = entry_for(b"video-" + video_key[:4].encode())
    index["clips"][key] = entry
    stored(tmp_path, index)
    audio = {TEXT: {"audio_sha256": "c" * 64, "settings_sha": FIELDS["voice_fingerprint"]}}
    assert manifest.check_index(index, audio, tmp_path) == []

    # a planted orphan video fails the check
    orphan = tmp_path / "mascot" / "m1" / "lines" / "ab" / ("ab" + "0" * 62 + ".mp4")
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"planted")
    assert any("orphan" in p for p in manifest.check_index(index, audio, tmp_path))
    orphan.unlink()

    # changed bytes
    (tmp_path / entry["object_key"]).write_bytes(b"tampered")
    assert any("sha256" in p for p in manifest.check_index(index, audio, tmp_path))
    (tmp_path / entry["object_key"]).unlink()
    assert any("missing file" in p for p in manifest.check_index(index, audio, tmp_path))
    stored(tmp_path, index)

    # the approved audio changed, or was rendered with another voice, or is gone
    for changed in (
        {TEXT: {"audio_sha256": "e" * 64, "settings_sha": FIELDS["voice_fingerprint"]}},
        {TEXT: {"audio_sha256": "c" * 64, "settings_sha": "ffffffffffffffff"}},
        {},
    ):
        assert any("audio" in p for p in manifest.check_index(index, changed, tmp_path))
    # problems name hashes only
    assert all(TEXT[:12] in p or "orphan" in p for p in manifest.check_index(index, {}, tmp_path))
