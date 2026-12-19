"""Mascot build CLI (RB-34): tagging over the content tree, the plan, the spend guards and a run against
the dry-run generator. No paid call is possible from these tests: no network client is created."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from onvizit_inference import clipbuild, mascotbuild
from onvizit_inference.config import Settings
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.mascot import manifest
from onvizit_inference.mascot.generator import DryRunGenerator, MascotJob, MascotResult
from onvizit_inference.mascot.lines import collect_lines, expression_of, line_class
from onvizit_inference.voice.tts import Voice
from onvizit_protocols.expression import EXPRESSIONS, expression_for

from tests.conftest import FIXTURES, spoken_double

MASCOT = FIXTURES / "mascot"
PHRASES = MASCOT / "phrases.yaml"
ROOT = clipbuild.repo_root()
BASE_FRAME = b"synthetic-base-frame-bytes"
NO_AUDIO = "Bu sorunun henüz ses kaydı yok mu?"
CLIP_BYTES = 48_000  # 3.0 s at 128 kbps


def fixture_lines():
    return collect_lines(MASCOT / "packs", [PHRASES])


def test_collects_the_same_texts_as_the_audio_build():
    assert set(fixture_lines()) == set(clipbuild.collect_texts(MASCOT / "packs", [PHRASES]))
    real = collect_lines(ROOT / "content" / "packs", [clipbuild.UI_PHRASES])
    assert set(real) == set(clipbuild.collect_texts(ROOT / "content" / "packs", [clipbuild.UI_PHRASES]))


@pytest.mark.parametrize(
    ("text", "klass", "expression"),
    [
        ("Bugün sizi buraya ne getirdi?", "question", "warm"),
        ("Ateşiniz oldu mu?", "question", "neutral"),
        ("Bugün", "option", "neutral"),
        ("Göğsünüzde ağrı var mı?", "question", "concerned"),
        ("Ateşinizle birlikte göğsünüzde ağrı var mı?", "question", "concerned"),  # variant of a red flag
        ("Şikâyetiniz sizi ne kadar rahatsız ediyor?", "question", "concerned"),
        ("Son günlerde ateşinizi ölçtünüz mü?", "clarify_template", "encouraging"),
        ("Göğsünüzde baskı ya da sıkışma oluyor mu?", "clarify_template", "concerned"),  # of a red flag
        ("Lütfen yerinizde bekleyin.", "red_script", "concerned"),
        ("Merhaba, hoş geldiniz.", "phrase", "warm"),
        ("Biraz daha anlatır mısınız?", "phrase", "encouraging"),
        ("İşleminiz tamamlandı.", "phrase", "celebrating"),
    ],
)
def test_tagging_over_the_fixture_tree(text, klass, expression):
    line = fixture_lines()[text]
    assert (line_class(line), expression_of(line)) == (klass, expression)


def test_templates_are_never_collected():
    assert not any("{" in text for text in fixture_lines())


def test_lint_over_all_signed_content():
    lines = collect_lines(ROOT / "content" / "packs", [clipbuild.UI_PHRASES])
    assert len(lines) > 300
    counts = dict.fromkeys(EXPRESSIONS, 0)
    for line in lines.values():
        value = expression_of(line)
        counts[value] += 1  # exactly one known value per text
        for source in line.sources:
            if source.origin != "phrase":
                assert expression_for(source) != "celebrating"  # no pack text is ever celebrating
            if source.red_flag or source.origin == "red_script":
                assert expression_for(source) == "concerned"
                assert value == "concerned"
    assert counts["concerned"] > 0 and counts["neutral"] > 0 and counts["warm"] > 0
    assert 0 < counts["celebrating"] <= 4


def settings_for(tmp_path) -> Settings:
    return Settings(elevenlabs_api_key="", clip_fs_root=str(tmp_path / "clips"))


def audio_manifest(tmp_path, *, fingerprint: str | None = None, skip: tuple[str, ...] = (NO_AUDIO,)) -> Path:
    voice = Voice.from_settings(settings_for(tmp_path))
    entries = {}
    for text in fixture_lines():
        if text in skip:
            continue
        sha = clip_key(spoken_double(text))
        entries[sha] = {
            "object_key": f"{sha}.mp3",
            "settings_sha": fingerprint or voice.fingerprint,
            "voice_id": voice.voice_id,
            "model_id": voice.model_id,
            "bytes": CLIP_BYTES,
            "audio_sha256": sha256_bytes(sha.encode()),
        }
    path = tmp_path / "clips-manifest.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def approval(tmp_path, rev: str = "m1", frame: bytes = BASE_FRAME) -> tuple[Path, Path]:
    frame_path = tmp_path / "frames" / "base.png"
    frame_path.parent.mkdir(exist_ok=True)
    frame_path.write_bytes(BASE_FRAME)
    record = tmp_path / "approval.json"
    record.write_text(
        json.dumps(
            {
                "schema": 1,
                "revisions": {
                    rev: {
                        "base_frame_sha256": sha256_bytes(frame),
                        "approved_on": "2026-12-19",
                        "approved_by_role": "owner",
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    return record, frame_path


def args_for(tmp_path, *extra, manifest_path: Path | None = None):
    record, frame = (
        approval(tmp_path)
        if not (tmp_path / "approval.json").exists()
        else (
            tmp_path / "approval.json",
            tmp_path / "frames" / "base.png",
        )
    )
    return mascotbuild.parse_args(
        [
            "--packs", str(MASCOT / "packs"),
            "--booth-phrases", str(PHRASES),
            "--audio-manifest", str(manifest_path or audio_manifest(tmp_path)),
            "--index", str(tmp_path / "assets" / "video_manifest.json"),
            "--approval", str(record),
            "--base-frame", str(frame),
            "--out", str(tmp_path / "out"),
            *extra,
        ]
    )  # fmt: skip


async def run(tmp_path, *extra, generator=None, manifest_path=None) -> int:
    return await mascotbuild.run(
        args_for(tmp_path, *extra, manifest_path=manifest_path),
        settings_for(tmp_path),
        spoken=spoken_double,
        generator=generator or DryRunGenerator(),
    )


def files_under(path: Path) -> list[Path]:
    return [p for p in path.rglob("*") if p.is_file()] if path.exists() else []


# Fixed lines with approved audio: 6 question texts, 2 clarify templates, 1 RED script, 3 phrases.
RENDERABLE = 12


async def test_dry_run_prints_count_seconds_and_credits_and_spends_nothing(tmp_path, capsys):
    generator = DryRunGenerator()
    assert await run(tmp_path, "--dry-run", generator=generator) == 0
    out = capsys.readouterr().out
    assert f"to render: {RENDERABLE}" in out
    assert f"seconds to render: {RENDERABLE * 3.0:.1f}" in out
    # 36 s at the planning rate of 3.6 per second, 10% retakes
    assert "estimated credits: 143" in out
    assert "without approved audio: 1" in out and "not rendered as video: 2" in out
    assert "dry run: nothing rendered, nothing spent" in out
    assert generator.submitted == 0
    assert not (tmp_path / "assets").exists() and files_under(tmp_path / "out") == []
    # the plan names hashes and classes, never the wording
    assert not any(text in out for text in fixture_lines())


async def test_dry_run_needs_no_approval_and_no_base_frame(tmp_path, capsys):
    args = args_for(tmp_path, "--dry-run", "--character-rev", "m9")
    args.base_frame = None
    assert await mascotbuild.run(args, settings_for(tmp_path), spoken=spoken_double) == 0
    assert "estimated credits" in capsys.readouterr().out


async def test_a_real_run_needs_yes_and_a_credit_ceiling(tmp_path, capsys):
    generator = DryRunGenerator()
    assert await run(tmp_path, generator=generator) == 2
    assert "--yes" in capsys.readouterr().err
    assert await run(tmp_path, "--yes", generator=generator) == 2
    assert "--max-credits" in capsys.readouterr().err
    assert await run(tmp_path, "--max-credits", "500", generator=generator) == 2
    assert await run(tmp_path, "--yes", "--max-credits", "142", generator=generator) == 4
    assert "exceeds --max-credits" in capsys.readouterr().err
    assert generator.submitted == 0 and files_under(tmp_path / "out") == []


async def test_refuses_a_character_revision_with_no_approval_record(tmp_path, capsys):
    generator = DryRunGenerator()
    rc = await run(tmp_path, "--yes", "--max-credits", "500", "--character-rev", "m2", generator=generator)
    assert rc == 6 and "no approval record" in capsys.readouterr().err
    # the configured base frame is not the approved one
    (tmp_path / "frames" / "base.png").write_bytes(b"another-frame")
    assert await run(tmp_path, "--yes", "--max-credits", "500", generator=generator) == 6
    assert "not the approved one" in capsys.readouterr().err
    (tmp_path / "frames" / "base.png").unlink()
    assert await run(tmp_path, "--yes", "--max-credits", "500", generator=generator) == 6
    args = args_for(tmp_path, "--yes", "--max-credits", "500")
    args.base_frame = None
    assert await mascotbuild.run(args, settings_for(tmp_path), spoken=spoken_double, generator=generator) == 6
    assert generator.submitted == 0


async def test_renders_end_to_end_against_the_dry_run_generator(tmp_path, capsys):
    generator = DryRunGenerator()
    manifest_path = audio_manifest(tmp_path)
    assert await run(tmp_path, "--yes", "--max-credits", "500", generator=generator) == 0
    out = capsys.readouterr().out
    assert generator.submitted == RENDERABLE and generator.spent_credits == 0
    index = manifest.load_index(tmp_path / "assets" / "video_manifest.json", "m1")
    assert len(index["clips"]) == RENDERABLE
    audio = json.loads(manifest_path.read_text())
    assert manifest.check_index(index, audio, tmp_path / "out") == []
    assert {e["generator_profile"] for e in index["clips"].values()} == {manifest.STUB_PROFILE}
    assert {e["state"] for e in index["clips"].values()} == {"speaking"}
    assert {e["rate"] for e in index["clips"].values()} == {"1.00"}
    sheet = tmp_path / "out" / "mascot" / "m1" / "contact-sheet.html"
    assert sheet.is_file() and sheet.read_text(encoding="utf-8").count("<video") == RENDERABLE
    assert f"rendered {RENDERABLE}" in out
    # a second run finds everything present and renders nothing
    again = DryRunGenerator()
    assert await run(tmp_path, "--yes", "--max-credits", "500", generator=again) == 0
    assert again.submitted == 0 and f"present: {RENDERABLE}" in capsys.readouterr().out
    # --check verifies the index against the files and the signed clip manifest
    assert await run(tmp_path, "--check") == 0
    orphan = tmp_path / "out" / "mascot" / "m1" / "lines" / "zz" / "planted.mp4"
    orphan.parent.mkdir(parents=True)
    orphan.write_bytes(b"planted")
    assert await run(tmp_path, "--check") == 1
    assert "orphan" in capsys.readouterr().err


async def test_a_rehearsal_against_the_dry_run_generator_does_not_change_the_quote(tmp_path, capsys):
    assert await run(tmp_path, "--yes", "--max-credits", "500") == 0
    capsys.readouterr()
    # the estimate the spend is approved on still counts every line: a stub clip is not a rendered clip
    assert await run(tmp_path, "--dry-run") == 0
    out = capsys.readouterr().out
    assert "present: 0" in out and f"to render: {RENDERABLE}" in out
    assert f"seconds to render: {RENDERABLE * 3.0:.1f}" in out and "estimated credits: 143" in out
    # a generator that is not the stub renders every line again, over the stub entries
    paid = CountingGenerator()
    assert await run(tmp_path, "--yes", "--max-credits", "500", generator=paid) == 0
    assert len(paid.jobs) == RENDERABLE and "present: 0" in capsys.readouterr().out
    index = manifest.load_index(tmp_path / "assets" / "video_manifest.json", "m1")
    assert {e["generator_profile"] for e in index["clips"].values()} == {paid.profile}
    audio = json.loads((tmp_path / "clips-manifest.json").read_text())
    assert manifest.check_index(index, audio, tmp_path / "out") == []
    # and its clips are present for every later run, dry or not
    assert await run(tmp_path, "--dry-run") == 0
    out = capsys.readouterr().out
    assert f"present: {RENDERABLE}" in out and "to render: 0" in out and "estimated credits: 0" in out


async def test_the_dry_run_generator_never_writes_to_the_repository_index(tmp_path, capsys):
    args = args_for(tmp_path, "--yes", "--max-credits", "500")
    args.index = mascotbuild.DEFAULT_INDEX
    before = files_under(mascotbuild.DEFAULT_INDEX.parent)
    stamps = [p.stat().st_mtime_ns for p in before]
    generator = DryRunGenerator()
    assert await mascotbuild.run(args, settings_for(tmp_path), spoken=spoken_double, generator=generator) == 2
    assert "--index" in capsys.readouterr().err
    assert generator.submitted == 0 and files_under(tmp_path / "out") == []
    assert files_under(mascotbuild.DEFAULT_INDEX.parent) == before
    assert [p.stat().st_mtime_ns for p in before] == stamps


async def test_lines_whose_audio_is_missing_or_stale_are_not_rendered(tmp_path, capsys):
    stale = audio_manifest(tmp_path, fingerprint="ffffffffffffffff")
    generator = DryRunGenerator()
    assert await run(tmp_path, "--yes", "--max-credits", "500", generator=generator, manifest_path=stale) == 0
    assert generator.submitted == 0
    assert "to render: 0" in capsys.readouterr().out


async def test_a_clip_that_fails_qc_never_enters_the_index(tmp_path, capsys):
    generator = DryRunGenerator(duration_offset_ms=2000)
    assert await run(tmp_path, "--yes", "--max-credits", "500", generator=generator) == 5
    captured = capsys.readouterr()
    assert "wrong_duration" in captured.err
    assert generator.submitted == RENDERABLE * 2  # one retake each, then listed for a human
    index = manifest.load_index(tmp_path / "assets" / "video_manifest.json", "m1")
    assert index["clips"] == {} and files_under(tmp_path / "out" / "mascot" / "m1" / "lines") == []


@dataclass
class CountingGenerator:
    """Test double of a generator that charges: 10 credits a second, more than the plan assumed."""

    profile: str = "test-paid"
    spends: bool = True
    needs_inputs: bool = False
    spent_credits: float = 0
    jobs: dict = field(default_factory=dict)

    def quote(self, seconds: float) -> float:
        return seconds * 10

    async def submit(self, job: MascotJob) -> str:
        self.spent_credits += self.quote(job.audio_ms / 1000)
        self.jobs[job.video_key] = job
        return job.video_key

    async def poll(self, job_id: str) -> MascotResult:
        job = self.jobs[job_id]
        return MascotResult("done", video=b"paid-" + job_id.encode(), duration_ms=job.audio_ms + 300)


async def test_the_ceiling_stops_a_run_that_costs_more_than_planned(tmp_path, capsys):
    generator = CountingGenerator()
    assert await run(tmp_path, "--yes", "--max-credits", "150", generator=generator) == 4
    assert "stopping" in capsys.readouterr().err
    # 30 credits a line: five fit under 150, a sixth would pass it
    assert generator.spent_credits == 150 and len(generator.jobs) == 5
    index = manifest.load_index(tmp_path / "assets" / "video_manifest.json", "m1")
    assert len(index["clips"]) == 5  # progress is kept


async def test_a_generator_that_needs_inputs_is_not_called_without_them(tmp_path, capsys):
    generator = CountingGenerator(needs_inputs=True)
    assert await run(tmp_path, "--yes", "--max-credits", "5000", generator=generator) == 5
    assert generator.spent_credits == 0 and "missing_input" in capsys.readouterr().err


async def test_stage_and_class_selection(tmp_path, capsys):
    assert await run(tmp_path, "--dry-run", "--stage", "1") == 0
    assert "to render: 4" in capsys.readouterr().out  # 3 phrases + 1 RED script
    assert await run(tmp_path, "--dry-run", "--classes", "clarify_template") == 0
    assert "to render: 2" in capsys.readouterr().out
    # stage 2: clarify templates and the most frequent questions, by hash
    top = clip_key(spoken_double("Ateşiniz oldu mu?"))
    frequency = tmp_path / "frequency.json"
    frequency.write_text(json.dumps({top: 40, clip_key(spoken_double("Bugün")): 99}), encoding="utf-8")
    assert await run(tmp_path, "--dry-run", "--stage", "2", "--top", "1", "--frequency", str(frequency)) == 0
    assert "to render: 3" in capsys.readouterr().out
    assert await run(tmp_path, "--dry-run", "--stage", "3", "--top", "1", "--frequency", str(frequency)) == 0
    assert "to render: 5" in capsys.readouterr().out  # the other 5 question texts with audio


def test_only_the_dry_run_generator_ships_here():
    assert mascotbuild.parse_args([]).generator == "dry-run"
    with pytest.raises(SystemExit):
        mascotbuild.parse_args(["--generator", "cloud"])


def test_committed_approval_record_and_index_are_well_formed():
    record = json.loads((ROOT / "assets" / "mascot" / "approval.json").read_text(encoding="utf-8"))
    m1 = record["revisions"]["m1"]
    assert len(m1["base_frame_sha256"]) == 64 and m1["approved_by_role"] == "owner"
    assert not list((ROOT / "assets" / "mascot").glob("*.png"))  # the image itself is not committed


def test_bitrate_from_the_voice_output_format():
    assert mascotbuild.clip_seconds(48_000, "mp3_44100_128") == 3.0
    assert mascotbuild.clip_seconds(24_000, "mp3_22050_32") == 6.0
    with pytest.raises(ValueError):
        mascotbuild.clip_seconds(1, "pcm_16000")
