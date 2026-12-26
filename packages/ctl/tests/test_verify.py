from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
from conftest import make_knowledge

from onvizit_ctl import verify


@pytest.fixture
def knowledge(tmp_path: Path) -> tuple[Path, Path]:
    root, clips = tmp_path / "knowledge", tmp_path / "clips"
    make_knowledge(root, clips)
    return root, clips


def codes(result: verify.Result) -> list[tuple[str, str]]:
    return [(f.code, f.path) for f in result.findings]


def test_untouched_directory_passes(knowledge) -> None:
    root, clips = knowledge
    result = verify.knowledge(root, clips, phase="production")
    assert result.ok, codes(result)
    assert result.findings == []
    assert result.knowledge_hash == json.loads((root / "KNOWLEDGE.json").read_text())["knowledge_hash"]
    assert result.counts == {
        "packs": 2, "lexicons": 6, "prompts": 1, "clip_manifest": 1,
        "field_map": 1, "code_tables": 1, "evals": 1, "clips": 2,
    }  # fmt: skip


def test_one_changed_byte_in_a_pack_fails(knowledge) -> None:
    root, clips = knowledge
    pack = root / "content/packs/genel.yaml"
    data = bytearray(pack.read_bytes())
    data[-2] ^= 0x01
    pack.write_bytes(bytes(data))
    result = verify.knowledge(root, clips, phase="commissioning")
    assert not result.ok
    assert ("file_changed", "content/packs/genel.yaml") in codes(result)


def test_same_size_same_bytes_elsewhere_is_still_caught(knowledge) -> None:
    root, clips = knowledge
    target = root / "content/lexicon/medicines_tr.yaml"
    body = target.read_bytes()
    target.write_bytes(body[:-2] + bytes(reversed(body[-2:])))  # same size, other bytes
    assert ("file_changed", "content/lexicon/medicines_tr.yaml") in codes(verify.knowledge(root, clips))


def test_missing_clip_fails(knowledge) -> None:
    root, clips = knowledge
    (clips / "bb22.mp3").unlink()
    result = verify.knowledge(root, clips, phase="commissioning")
    assert not result.ok
    assert codes(result) == [("clip_missing", "bb22.mp3")]


def test_clip_with_other_audio_fails(knowledge) -> None:
    root, clips = knowledge
    (clips / "aa11.mp3").write_bytes(b"clip-one-AUDIO")
    assert codes(verify.knowledge(root, clips)) == [("clip_changed", "aa11.mp3")]


def test_clip_without_a_recorded_hash_is_a_finding(knowledge) -> None:
    root, clips = knowledge
    manifest = root / "content/clips/manifest.json"
    doc = json.loads(manifest.read_text())
    del doc["aa11"]["audio_sha256"]
    manifest.write_text(json.dumps(doc, sort_keys=True))
    verify.write_manifest(root, pack_revision="1")
    assert ("clip_unhashed", "aa11.mp3") in codes(verify.knowledge(root, clips))


def test_missing_and_unlisted_files(knowledge) -> None:
    root, clips = knowledge
    (root / "content/phrases/tr.yaml").unlink()
    (root / "content/packs/extra.yaml").write_text("id: extra\n")
    found = codes(verify.knowledge(root, clips))
    assert ("file_missing", "content/phrases/tr.yaml") in found
    assert ("file_unlisted", "content/packs/extra.yaml") in found


def test_edited_manifest_hash_is_caught(knowledge) -> None:
    root, clips = knowledge
    path = root / "KNOWLEDGE.json"
    doc = json.loads(path.read_text())
    doc["knowledge_hash"] = "0" * 64
    path.write_text(json.dumps(doc))
    assert ("hash_mismatch", "KNOWLEDGE.json") in codes(verify.knowledge(root, clips))


def test_manifest_entry_rewritten_to_match_a_changed_file_is_caught(knowledge) -> None:
    """Changing a file and its line in the manifest still breaks the directory's hash."""
    root, clips = knowledge
    pack = root / "content/packs/genel.yaml"
    pack.write_bytes(b"id: genel\nrevision: 2\n")
    path = root / "KNOWLEDGE.json"
    doc = json.loads(path.read_text())
    for entry in doc["files"]:
        if entry["path"] == "content/packs/genel.yaml":
            entry["sha256"] = hashlib.sha256(pack.read_bytes()).hexdigest()
            entry["bytes"] = pack.stat().st_size
    path.write_text(json.dumps(doc))
    assert codes(verify.knowledge(root, clips)) == [("hash_mismatch", "KNOWLEDGE.json")]


def test_hash_named_directory_must_match_its_name(tmp_path: Path) -> None:
    staging, clips = tmp_path / "staging", tmp_path / "clips"
    make_knowledge(staging, clips)
    digest = json.loads((staging / "KNOWLEDGE.json").read_text())["knowledge_hash"]
    good = tmp_path / digest
    staging.rename(good)
    assert verify.knowledge(good, clips).ok
    (tmp_path / "current").symlink_to(good)
    assert verify.knowledge(tmp_path / "current", clips).ok  # the link is followed to the named folder
    wrong = tmp_path / ("f" * 64)
    good.rename(wrong)
    assert ("dir_name_mismatch", "") in codes(verify.knowledge(wrong, clips))


def test_no_manifest_or_broken_manifest(tmp_path: Path) -> None:
    result = verify.knowledge(tmp_path / "nothing", tmp_path / "clips")
    assert not result.ok and codes(result) == [("manifest_missing", "KNOWLEDGE.json")]
    (tmp_path / "nothing").mkdir()
    (tmp_path / "nothing" / "KNOWLEDGE.json").write_text("{not json")
    assert codes(verify.knowledge(tmp_path / "nothing", tmp_path / "clips")) == [
        ("manifest_invalid", "KNOWLEDGE.json")
    ]
    (tmp_path / "nothing" / "KNOWLEDGE.json").write_text('{"files": [{"path": "../../etc/passwd"}]}')
    assert codes(verify.knowledge(tmp_path / "nothing", tmp_path / "clips")) == [
        ("manifest_invalid", "KNOWLEDGE.json")
    ]


@pytest.mark.parametrize(
    ("remove", "category"),
    [
        ("fieldmap/form.json", "field_map"),
        ("codes/icd10.csv", "code_tables"),
        ("evals/datasets/extract.jsonl", "evals"),
    ],
)
def test_missing_category_warns_in_commissioning_and_fails_in_production(knowledge, remove, category) -> None:
    root, clips = knowledge
    (root / remove).unlink()
    verify.write_manifest(root, pack_revision="1")
    early = verify.knowledge(root, clips, phase="commissioning")
    assert early.ok
    assert [(f.code, f.path, f.severity) for f in early.findings] == [
        ("category_missing", category, "warning")
    ]
    late = verify.knowledge(root, clips, phase="production")
    assert not late.ok
    assert [(f.code, f.path, f.severity) for f in late.findings] == [("category_missing", category, "error")]


def test_packs_are_required_in_every_phase(knowledge) -> None:
    root, clips = knowledge
    for path in (root / "content/packs").iterdir():
        path.unlink()
    verify.write_manifest(root, pack_revision="1")
    result = verify.knowledge(root, clips, phase="commissioning")
    assert not result.ok
    assert ("category_missing", "packs") in codes(result)


def test_missing_consent_texts_are_a_warning_in_every_phase(knowledge) -> None:
    """Owner decision 2026-12-26 (option B): the api starts without its consent texts (the pod runs
    degraded, `onvizitctl health` check consent_texts), so verify warns and never refuses the release."""
    root, clips = knowledge
    (root / verify.CONSENT_TEXTS).unlink()
    verify.write_manifest(root, pack_revision="1")
    assert verify.consent_texts_problem(root) == "missing"
    for phase in ("commissioning", "production"):
        result = verify.knowledge(root, clips, phase=phase)
        assert result.ok
        assert [(f.code, f.path, f.severity) for f in result.findings] == [
            ("consent_texts_missing", verify.CONSENT_TEXTS, "warning")
        ]


@pytest.mark.parametrize(
    "body",
    ["", "{", '{"terms_version": "v2", "texts": {}}', '{"texts": {"onprem": {"tr": {"a": "x"}}}}'],
)
def test_unreadable_consent_texts_warn(knowledge, body: str) -> None:
    root, clips = knowledge
    (root / verify.CONSENT_TEXTS).write_text(body, encoding="utf-8")
    verify.write_manifest(root, pack_revision="1")
    assert verify.consent_texts_problem(root) == "unreadable"
    result = verify.knowledge(root, clips, phase="production")
    assert result.ok
    assert [(f.code, f.severity) for f in result.findings] == [("consent_texts_unreadable", "warning")]


def test_symlinks_inside_the_directory_are_refused(knowledge, tmp_path: Path) -> None:
    root, clips = knowledge
    outside = tmp_path / "outside.yaml"
    outside.write_text("id: other\n")
    (root / "content/packs/link.yaml").symlink_to(outside)
    assert ("file_unlisted", "content/packs/link.yaml") in codes(verify.knowledge(root, clips))


def test_prompt_index_is_checked_against_the_installed_prompts(knowledge, tmp_path: Path) -> None:
    root, clips = knowledge
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    (prompts / "extraction.v1.md").write_text("extract")
    (prompts / "note.v1.md").write_text("note")
    index = verify.prompt_index(prompts)
    assert [p["name"] for p in index["prompts"]] == ["extraction.v1.md", "note.v1.md"]
    (root / "prompts.json").write_text(json.dumps(index))
    verify.write_manifest(root, pack_revision="1")
    assert verify.knowledge(root, clips, prompts_dir=prompts).ok
    (prompts / "note.v1.md").write_text("note, edited")
    (prompts / "extraction.v1.md").unlink()
    assert codes(verify.knowledge(root, clips, prompts_dir=prompts)) == [
        ("prompt_missing", "extraction.v1.md"),
        ("prompt_changed", "note.v1.md"),
    ]


def test_report_holds_paths_and_codes_only(knowledge) -> None:
    root, clips = knowledge
    (root / "content/packs/genel.yaml").write_text("id: genel\nnote: canary-content\n")
    doc = verify.knowledge(root, clips).as_dict()
    assert "canary-content" not in json.dumps(doc)
    assert doc["ok"] is False and doc["findings"][0].keys() == {"code", "path", "severity"}


def test_the_repository_content_makes_a_valid_directory(tmp_path: Path) -> None:
    """The real content tree, copied as the bundle build will copy it, verifies; its clips are not in git."""
    import shutil

    from conftest import REPO

    root = tmp_path / "knowledge"
    shutil.copytree(REPO / "content", root / "content")
    verify.write_manifest(root)
    result = verify.knowledge(root, None, phase="commissioning")
    assert result.ok, codes(result)[:5]
    assert result.counts["packs"] > 5 and result.counts["clips"] == 0
    missing = verify.knowledge(root, tmp_path / "no-clips", phase="commissioning")
    assert not missing.ok and {f.code for f in missing.findings if f.severity == "error"} == {"clip_missing"}


def test_a_character_s_clips_in_a_voice_of_the_other_sex_fail(tmp_path: Path) -> None:
    """Owner decision 164: Vida is male, so a Vida clip in Viva's (female) voice fails verify; a voice of
    unknown sex warns."""
    root, clips = tmp_path / "knowledge", tmp_path / "clips"
    make_knowledge(root, clips)
    path = root / "content/clips/manifest.json"
    manifest = json.loads(path.read_text())
    (first, second) = sorted(manifest)
    manifest[first] |= {"speaker": "viva", "provider": "cloud", "voice_id": "NNn9dv8zq2kUo7d3JSGG"}
    manifest[second] |= {"speaker": "vida", "provider": "cloud", "voice_id": "NNn9dv8zq2kUo7d3JSGG"}
    path.write_text(json.dumps(manifest, sort_keys=True))
    verify.write_manifest(root, pack_revision="1")
    result = verify.knowledge(root, clips)
    assert not result.ok
    assert [(f.code, f.path, f.severity) for f in result.findings] == [
        ("vida_voice_is_female_not_male", "content/clips/manifest.json", "error")
    ]
    manifest[second]["voice_id"] = "unlistedVoice"
    path.write_text(json.dumps(manifest, sort_keys=True))
    verify.write_manifest(root, pack_revision="1")
    result = verify.knowledge(root, clips)
    assert result.ok
    assert [(f.code, f.severity) for f in result.findings] == [("vida_voice_sex_unknown", "warning")]
