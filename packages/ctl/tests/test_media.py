"""Media packs: voices and line videos added to an installed pod, every hash checked, idempotent."""

from __future__ import annotations

import io
import json
import os
import tarfile
from collections.abc import Callable
from pathlib import Path

import pytest
from conftest import SECRETS, sha

from onvizit_ctl import cli, config, media

CLIPS = {"a" * 64: b"clip-one-audio", "b" * 64: b"clip-two-audio"}


def manifest_bytes(clips: dict[str, bytes], master: bytes | None = None) -> bytes:
    doc = {k: {"object_key": f"{k}.mp3", "bytes": len(v), "audio_sha256": sha(v)} for k, v in clips.items()}
    if master is not None:  # owner decision 110: the original master travels with the playback copy
        key = next(iter(clips))
        doc[key]["master"] = {"object_key": f"{key}.wav", "sha256": sha(master)}
    return json.dumps(doc, sort_keys=True).encode()


def make_pack(
    clips: dict[str, bytes] = CLIPS,
    *,
    video: bytes | None = None,
    video_audio: str = "",
    tamper: str = "",
    master: bytes | None = None,
) -> bytes:
    manifest = manifest_bytes(clips, master)
    files = {"clips-manifest.json": manifest, **{f"clips/{k}.mp3": v for k, v in clips.items()}}
    if master is not None:
        files[f"masters/clips/{next(iter(clips))}.wav"] = master
    videos = 0
    index_sha = ""
    if video is not None:
        key = next(iter(clips))
        index = {
            "schema": 1,
            "lines": {key: {"video_sha256": sha(video), "audio_sha256": video_audio or sha(clips[key])}},
        }
        files["line_videos.json"] = json.dumps(index).encode()
        files[f"mascot/lines/{key}.mp4"] = video
        files["mascot/lines/index.json"] = b'{"schema": 1}'
        index_sha, videos = sha(files["line_videos.json"]), 1
    info = {"schema": 1, "clip_manifest_sha256": sha(manifest), "line_videos_sha256": index_sha}
    counts = {"clips": len(clips), "videos": videos, "masters": int(master is not None)}
    files["MEDIA.json"] = json.dumps({**info, **counts}).encode()
    files["SHA256SUMS"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    if tamper:
        files[tamper] = b"changed"
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as archive:
        for name, body in files.items():
            member = tarfile.TarInfo(f"onvizit-media-{sha(manifest)[:12]}/{name}")
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    return out.getvalue()


@pytest.fixture
def pod(tree: Callable[..., Path]) -> config.Bootstrap:
    cfg = config.load(tree())
    release = cfg.prefix / "current"
    release.mkdir(parents=True)
    (release / "BUNDLE.json").write_text(json.dumps({"clip_manifest_sha256": sha(manifest_bytes(CLIPS))}))
    return cfg


def test_import_switches_the_clips_and_the_same_pack_again_changes_nothing(pod: config.Bootstrap) -> None:
    assert media.active(pod) is None and media.clip_paths(pod)[0] == pod.clips
    changed, now = media.import_pack(pod, io.BytesIO(make_pack(video=b"mp4-bytes")))
    assert changed and (now.clips, now.videos) == (2, 1)
    assert media.clip_paths(pod) == (pod.media / "clips", pod.media / "clips-manifest.json")
    api = config.render_env(pod, "api", SECRETS)
    inference = config.render_env(pod, "inference", SECRETS)
    booth = config.render_env(pod, "gateway-booth", SECRETS)
    assert api["ONVIZIT_CLIPS_MANIFEST"] == str(pod.media / "clips-manifest.json")
    assert inference["ONVIZIT_CLIP_FS_ROOT"] == str(pod.media / "clips")
    assert inference["ONVIZIT_CLIPS_MANIFEST"] == str(pod.media / "clips-manifest.json")
    assert booth["ONVIZIT_GATEWAY_MASCOT_DIR"] == str(pod.media / "mascot")
    assert inference["ONVIZIT_MEDIA_BOOTH_LINES_DIR"] == str(pod.media / "mascot" / "lines")
    assert cli._verify(pod).counts["clips"] == 2
    assert media.import_pack(pod, io.BytesIO(make_pack(video=b"mp4-bytes")))[0] is False


def test_a_damaged_folder_in_place_is_replaced_by_the_same_pack(pod: config.Bootstrap) -> None:
    media.import_pack(pod, io.BytesIO(make_pack()))
    (pod.media / "clips" / f"{'a' * 64}.mp3").write_bytes(b"x")
    assert media.import_pack(pod, io.BytesIO(make_pack()))[0] is True
    media.check(pod.media)


@pytest.mark.parametrize(
    ("pack", "message"),
    [
        (lambda: make_pack(tamper=f"clips/{'a' * 64}.mp3"), "differ from SHA256SUMS"),
        (lambda: make_pack({"c" * 64: b"other"}), "the installed release needs"),
        (lambda: b"not a tar archive", "tar archive"),
    ],
)
def test_a_refused_pack_changes_nothing(
    pod: config.Bootstrap, pack: Callable[[], bytes], message: str
) -> None:
    media.import_pack(pod, io.BytesIO(make_pack()))
    before = (pod.media / "SHA256SUMS").read_bytes()
    with pytest.raises(media.MediaError, match=message):
        media.import_pack(pod, io.BytesIO(pack()))
    assert (pod.media / "SHA256SUMS").read_bytes() == before
    assert not (pod.media.parent / ".media-import").exists()


def test_a_pack_for_another_manifest_names_the_pack_to_fetch(pod: config.Bootstrap) -> None:
    want = media.release_manifest_sha(pod)[:12]
    with pytest.raises(media.MediaError) as refused:
        media.import_pack(pod, io.BytesIO(make_pack({"c" * 64: b"other"})))
    assert f"this kit expects media pack onvizit-media-{want}.tar" in str(refused.value).lower()
    assert f"move-kit.sh --media {want}" in str(refused.value)


def test_a_video_for_another_voice_is_refused(pod: config.Bootstrap) -> None:
    # The video was lip-synced to an earlier rendering of its line: never played with this voice.
    with pytest.raises(media.MediaError, match="another voice"):
        media.import_pack(pod, io.BytesIO(make_pack(video=b"mp4", video_audio="e" * 64)))
    assert media.active(pod) is None


def test_after_an_upgrade_to_another_manifest_the_release_clips_are_used(pod: config.Bootstrap) -> None:
    media.import_pack(pod, io.BytesIO(make_pack()))
    (pod.prefix / "current" / "BUNDLE.json").write_text(json.dumps({"clip_manifest_sha256": "d" * 64}))
    assert media.active(pod) is None
    assert media.clip_paths(pod)[0] == pod.clips
    assert "ONVIZIT_GATEWAY_MASCOT_DIR" not in config.render_env(pod, "gateway-booth", SECRETS)
    inference = config.render_env(pod, "inference", SECRETS)
    assert inference["ONVIZIT_MEDIA_BOOTH_LINES_DIR"] == str(pod.prefix / "var/media/mascot/lines")


MOUNT = '"/media/mascot" = "var/media/mascot"'


@pytest.mark.parametrize(
    ("mount", "lines"),
    [
        ('"/media/mascot" = "current/media/mascot"', "current/media/mascot/lines"),  # what install.sh writes
        ('"/media/other" = "var/media/other"', None),
    ],
)
def test_the_speech_service_is_told_the_booth_lines_folder(
    tree: Callable[..., Path], mount: str, lines: str | None
) -> None:
    """Owner decision 110: a regenerated voice marks its old video stale in the folder the booth serves."""
    cfg = config.load(tree(ports={MOUNT: mount}))
    env = config.render_env(cfg, "inference", SECRETS)
    assert env.get("ONVIZIT_MEDIA_BOOTH_LINES_DIR") == (str(cfg.prefix / lines) if lines else None)


def test_a_release_that_names_no_manifest_refuses(pod: config.Bootstrap) -> None:
    (pod.prefix / "current" / "BUNDLE.json").write_text("{}")
    with pytest.raises(media.MediaError, match="upgrade"):
        media.import_pack(pod, io.BytesIO(make_pack()))


def test_cli_import_and_status(
    pod: config.Bootstrap, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = tmp_path / "onvizit-media.tar"
    pack.write_bytes(make_pack())
    args = ["--config", str(pod.path), "media"]
    assert cli.main([*args, "status"]) == 0 and "none" in capsys.readouterr().out
    assert cli.main([*args, "import", str(pack)]) == 0 and "imported" in capsys.readouterr().out
    assert cli.main([*args, "import", str(pack)]) == 0 and "unchanged" in capsys.readouterr().out
    assert cli.main([*args, "status"]) == 0 and "2 clips" in capsys.readouterr().out
    assert cli.main([*args, "import", str(tmp_path / "missing.tar")]) == 1


def test_the_original_master_is_restored_and_checked(pod: config.Bootstrap) -> None:
    key = "a" * 64
    manifest = manifest_bytes(CLIPS, b"lossless")
    (pod.prefix / "current" / "BUNDLE.json").write_text(json.dumps({"clip_manifest_sha256": sha(manifest)}))
    changed, now = media.import_pack(pod, io.BytesIO(make_pack(master=b"lossless")))
    assert changed and now.masters == 1
    assert (pod.media / "masters" / "clips" / f"{key}.wav").read_bytes() == b"lossless"
    # A pack whose master is not the one its entry names: refused.
    with pytest.raises(media.MediaError, match="differ"):
        media.import_pack(pod, io.BytesIO(make_pack(master=b"lossless", tamper=f"masters/clips/{key}.wav")))


# --- media deltas (onvizitctl media apply-delta) ------------------------------------------------------

NEW = {"c" * 64: b"clip-three-audio"}


def _delta_tool():
    import importlib.util

    from conftest import REPO_ROOT

    spec = importlib.util.spec_from_file_location("media_delta", REPO_ROOT / "scripts/bundle/media_delta.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def envelope(audio: bytes, levels: str = "0123456789") -> bytes:
    """A mouth envelope (services/inference voice/mouth.py) of a clip with this audio."""
    doc = {"schema": 1, "fps": 50, "duration": 0.2, "audio_sha256": sha(audio), "levels": levels}
    return json.dumps(doc, separators=(",", ":")).encode()


def make_delta(
    tmp_path: Path,
    *,
    new: dict[str, bytes] = NEW,
    tamper: str = "",
    old: bytes | None = None,
    mouth: dict[str, bytes] | None = None,
    same: bool = False,
    edit: dict[str, bytes] | None = None,
) -> bytes:
    """The delta from the test pack's manifest to it plus ``new``, made by scripts/bundle/media_delta.py;
    with ``mouth`` (clip sha -> envelope) it carries those envelopes; ``same``: envelopes only, within the
    test pack's manifest. ``edit``: files of the delta replaced or added afterwards (sums made again)."""
    tool = _delta_tool()
    start = old if old is not None else manifest_bytes(CLIPS)
    goal = json.loads(start) | {
        k: {"object_key": f"{k}.mp3", "bytes": len(v), "audio_sha256": sha(v)} for k, v in new.items()
    }
    folder = tmp_path / "new-clips"
    folder.mkdir(exist_ok=True)
    for key, body in new.items():
        (folder / f"{key}.mp3").write_bytes(body)
    envelopes = None
    if mouth is not None:
        envelopes = tmp_path / f"mouth-{len(list(tmp_path.glob('mouth-*')))}"
        envelopes.mkdir()
        for key, body in mouth.items():
            (envelopes / f"{key}.json").write_bytes(body)
    target = start if same else tool.manifest_text(goal).encode()
    name, files = tool.build(start, target, folder, folder, envelopes)
    if tamper:
        files[tamper] = b"changed"
    if edit:  # a delta made otherwise, its sums made again (the content is what is refused)
        files |= edit
        files.pop("SHA256SUMS")
        files["SHA256SUMS"] = "".join(f"{sha(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as archive:
        for rel, body in files.items():
            member = tarfile.TarInfo(f"{name}/{rel}")
            member.size = len(body)
            archive.addfile(member, io.BytesIO(body))
    return out.getvalue()


def test_a_delta_adds_its_clips_in_place_and_the_same_delta_again_changes_nothing(
    pod: config.Bootstrap, tmp_path: Path
) -> None:
    media.import_pack(pod, io.BytesIO(make_pack(video=b"mp4-bytes")))
    applied = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path)))
    changed, now, added = applied.changed, applied.media, applied.clips
    assert changed and added == 1 and (now.clips, now.videos) == (3, 1)
    # Still the media of the installed release, now with the new clip and its manifest entry.
    assert media.active(pod) is not None and media.clip_paths(pod)[0] == pod.media / "clips"
    assert (pod.media / "clips" / f"{'c' * 64}.mp3").read_bytes() == NEW["c" * 64]
    assert "c" * 64 in json.loads((pod.media / "clips-manifest.json").read_text())
    assert media.check(pod.media) == now
    again = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path)))
    assert not again.changed and again.clips == 0 and again.media == now


def test_a_release_built_with_the_new_manifest_keeps_the_extended_media(
    pod: config.Bootstrap, tmp_path: Path
) -> None:
    media.import_pack(pod, io.BytesIO(make_pack()))
    now = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path))).media
    (pod.prefix / "current" / "BUNDLE.json").write_text(
        json.dumps({"clip_manifest_sha256": now.clip_manifest_sha256})
    )
    assert media.active(pod) is not None


def test_two_deltas_keep_the_media_bound_to_the_manifest_between_them(
    pod: config.Bootstrap, tmp_path: Path
) -> None:
    """12-24: a pack imported for A and extended A -> B -> C was bound to {A, C}; the release built for B
    found "no media for this release" and every line was spoken live."""
    media.import_pack(pod, io.BytesIO(make_pack()))
    mid = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path))).media
    middle = (pod.media / media.CLIP_MANIFEST).read_bytes()
    (tmp_path / "second").mkdir()
    end = media.apply_delta(
        pod, io.BytesIO(make_delta(tmp_path / "second", new={"d" * 64: b"clip-four-audio"}, old=middle))
    ).media
    assert end.clip_manifest_sha256 != mid.clip_manifest_sha256
    (pod.prefix / "current" / "BUNDLE.json").write_text(
        json.dumps({"clip_manifest_sha256": mid.clip_manifest_sha256})
    )
    assert media.active(pod) is not None, "the release of the manifest between the two deltas keeps the media"
    assert media.check(pod.media).clips == 4


@pytest.mark.parametrize("problem", ["other_from", "tampered", "no_media"])
def test_a_refused_delta_leaves_the_media_untouched(
    pod: config.Bootstrap, tmp_path: Path, problem: str
) -> None:
    if problem != "no_media":
        media.import_pack(pod, io.BytesIO(make_pack()))
    before = (pod.media / "SHA256SUMS").read_bytes() if problem != "no_media" else b""
    delta = {
        "other_from": lambda: make_delta(tmp_path, old=manifest_bytes({"d" * 64: b"other"})),
        "tampered": lambda: make_delta(tmp_path, tamper=f"clips/{'c' * 64}.mp3"),
        "no_media": lambda: make_delta(tmp_path),
    }[problem]()
    with pytest.raises(media.MediaError):
        media.apply_delta(pod, io.BytesIO(delta))
    if problem != "no_media":
        assert (pod.media / "SHA256SUMS").read_bytes() == before and media.check(pod.media).clips == 2
    assert not (pod.media.parent / ".media-delta").exists()


def test_cli_apply_delta(pod: config.Bootstrap, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--config", str(pod.path), "media"]
    pack, delta = tmp_path / "pack.tar", tmp_path / "delta.tar"
    pack.write_bytes(make_pack())
    delta.write_bytes(make_delta(tmp_path))
    assert (
        cli.main([*args, "apply-delta", str(delta)]) == 1
        and "import the full pack" in capsys.readouterr().err
    )
    assert cli.main([*args, "import", str(pack)]) == 0
    capsys.readouterr()
    assert cli.main([*args, "apply-delta", str(delta)]) == 0 and "1 clips added" in capsys.readouterr().out
    assert cli.main([*args, "apply-delta", str(delta)]) == 0 and "already applied" in capsys.readouterr().out
    assert cli.main([*args, "status"]) == 0 and "3 clips" in capsys.readouterr().out


# --- mouth envelopes travel in deltas (with a delta's clips, or alone) ------------------------------------


def _mouth_file(pod: config.Bootstrap, key: str) -> Path:
    return pod.media / "mascot" / "mouth" / f"{key}.json"


def test_a_delta_carries_its_clips_mouth_envelopes(pod: config.Bootstrap, tmp_path: Path) -> None:
    media.import_pack(pod, io.BytesIO(make_pack(video=b"mp4-bytes")))
    key = "c" * 64
    delta = make_delta(tmp_path, mouth={key: envelope(NEW[key])})
    applied = media.apply_delta(pod, io.BytesIO(delta))
    assert (applied.changed, applied.clips, applied.mouths) == (True, 1, 1)
    assert _mouth_file(pod, key).read_bytes() == envelope(NEW[key])
    assert media.check(pod.media) == applied.media
    assert json.loads((pod.media / "MEDIA.json").read_text())["mouth"] == 1
    again = media.apply_delta(pod, io.BytesIO(delta))
    assert (again.changed, again.clips, again.mouths) == (False, 0, 0)


def test_a_delta_of_mouth_envelopes_only_adds_then_replaces_them_and_twice_is_unchanged(
    pod: config.Bootstrap, tmp_path: Path
) -> None:
    media.import_pack(pod, io.BytesIO(make_pack(video=b"mp4-bytes")))
    before = media.check(pod.media)
    first = make_delta(tmp_path, same=True, mouth={k: envelope(v) for k, v in CLIPS.items()})
    applied = media.apply_delta(pod, io.BytesIO(first))
    assert (applied.changed, applied.clips, applied.mouths) == (True, 0, 2)
    assert applied.media == before  # the same clips and manifest, the pack still the release's
    assert media.active(pod) is not None
    assert all(_mouth_file(pod, k).read_bytes() == envelope(v) for k, v in CLIPS.items())
    assert not media.apply_delta(pod, io.BytesIO(first)).changed
    # A newer envelope of one clip replaces the one in place (never written through a shared hard link).
    key = "a" * 64
    kept = pod.media.parent / "kept.json"
    os.link(_mouth_file(pod, key), kept)
    newer = make_delta(tmp_path, same=True, mouth={key: envelope(CLIPS[key], "9876543210")})
    assert media.apply_delta(pod, io.BytesIO(newer)).mouths == 1
    assert json.loads(_mouth_file(pod, key).read_text())["levels"] == "9876543210"
    assert kept.read_bytes() == envelope(CLIPS[key])
    assert media.check(pod.media).clips == 2


@pytest.mark.parametrize("problem", ["unknown_clip", "other_audio", "tampered", "other_manifest", "count"])
def test_a_refused_mouth_delta_leaves_the_media_untouched(
    pod: config.Bootstrap, tmp_path: Path, problem: str
) -> None:
    media.import_pack(pod, io.BytesIO(make_pack()))
    before = (pod.media / "SHA256SUMS").read_bytes()
    key = "a" * 64
    good = {key: envelope(CLIPS[key])}
    rel = f"mascot/mouth/{key}.json"
    counted = {"schema": 1, "clips": 0, "from_clip_manifest_sha256": sha(manifest_bytes(CLIPS))}
    counted["to_clip_manifest_sha256"] = counted["from_clip_manifest_sha256"]
    if problem == "unknown_clip":  # an envelope whose clip is not in the manifest (and counted)
        sneaked = {f"mascot/mouth/{'e' * 64}.json": envelope(b"x")}
        info = json.dumps(counted | {"mouth": 2}).encode()
        body = make_delta(tmp_path, same=True, mouth=good, edit={**sneaked, "DELTA.json": info})
    elif problem == "other_audio":  # the envelope of other audio under this clip's name
        body = make_delta(tmp_path, same=True, mouth=good, edit={rel: envelope(b"other audio")})
    elif problem == "tampered":
        body = make_delta(tmp_path, same=True, mouth=good, tamper=rel)
    elif problem == "other_manifest":
        body = make_delta(
            tmp_path,
            same=True,
            old=manifest_bytes({"d" * 64: b"other"}),
            mouth={"d" * 64: envelope(b"other")},
        )
    else:  # DELTA.json counts another number of envelopes than it carries
        info = json.dumps(counted | {"mouth": 3}).encode()
        body = make_delta(tmp_path, same=True, mouth=good, edit={"DELTA.json": info})
    reason = {
        "unknown_clip": "has no clip",
        "other_audio": "not the one of its clip",
        "tampered": "differ",
        "other_manifest": "this delta is for clip manifest",
        "count": "do not match its count",
    }[problem]
    with pytest.raises(media.MediaError, match=reason):
        media.apply_delta(pod, io.BytesIO(body))
    assert (pod.media / "SHA256SUMS").read_bytes() == before
    assert not (pod.media / "mascot" / "mouth").exists()
    assert not (pod.media.parent / ".media-delta").exists()


def test_a_pack_whose_mouth_envelope_is_not_its_clips_is_refused(tmp_path: Path) -> None:
    folder = tmp_path / "pack"
    with tarfile.open(fileobj=io.BytesIO(make_pack()), mode="r") as archive:
        archive.extractall(folder, filter="data")
    pack = next(folder.iterdir())
    (pack / "mascot" / "mouth").mkdir(parents=True)
    (pack / "mascot" / "mouth" / f"{'a' * 64}.json").write_bytes(envelope(b"not the clip"))
    lines = (
        pack / "SHA256SUMS"
    ).read_text() + f"{sha(envelope(b'not the clip'))}  mascot/mouth/{'a' * 64}.json\n"
    (pack / "SHA256SUMS").write_text(
        "".join(sorted(lines.splitlines(keepends=True), key=lambda x: x.split()[1]))
    )
    with pytest.raises(media.MediaError, match="mouth envelope"):
        media.check(pack)


def test_cli_apply_delta_of_mouth_envelopes(
    pod: config.Bootstrap, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["--config", str(pod.path), "media"]
    pack, delta = tmp_path / "pack.tar", tmp_path / "mouth.tar"
    pack.write_bytes(make_pack())
    delta.write_bytes(make_delta(tmp_path, same=True, mouth={k: envelope(v) for k, v in CLIPS.items()}))
    assert cli.main([*args, "import", str(pack)]) == 0
    capsys.readouterr()
    assert cli.main([*args, "apply-delta", str(delta)]) == 0
    assert "2 mouth envelopes added" in capsys.readouterr().out
    assert cli.main([*args, "apply-delta", str(delta)]) == 0 and "already applied" in capsys.readouterr().out


def test_the_api_offers_no_clip_the_folder_does_not_hold(pod: config.Bootstrap) -> None:
    """12-23: a release whose manifest named its clips and no folder holding them had every clip of whole
    visits answered 404. The api now gets an empty manifest (the booth speaks live at once)."""
    _, manifest = media.clip_paths(pod)
    assert media.unserved(pod) == (2, 0)
    assert config.render_env(pod, "api", SECRETS)["ONVIZIT_CLIPS_MANIFEST"] == str(manifest)
    gone = sorted(pod.clips.glob("*.mp3"))[0]
    gone.unlink()
    assert media.unserved(pod) == (2, 1)
    offered = Path(config.render_env(pod, "api", SECRETS)["ONVIZIT_CLIPS_MANIFEST"])
    assert offered == pod.run_dir / media.NO_CLIPS and json.loads(offered.read_text()) == {}
    gone.write_bytes(b"back")
    assert config.render_env(pod, "api", SECRETS)["ONVIZIT_CLIPS_MANIFEST"] == str(manifest)


def test_the_delta_tool_needs_an_envelope_for_every_new_clip_and_checks_each(tmp_path: Path) -> None:
    tool = _delta_tool()
    with pytest.raises(SystemExit, match="no mouth envelope"):
        make_delta(tmp_path, mouth={})
    with pytest.raises(SystemExit, match="not the one of its clip"):
        make_delta(tmp_path, mouth={"c" * 64: envelope(b"other audio")})
    with pytest.raises(SystemExit, match="no mouth envelope in --mouth"):
        make_delta(tmp_path, same=True, mouth={"e" * 64: envelope(b"x")})
    name, files = tool.build_mouth(manifest_bytes(CLIPS), _envelope_dir(tmp_path))
    assert name.endswith("-mouth") and json.loads(files["DELTA.json"])["mouth"] == 2


def _envelope_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "all-mouths"
    folder.mkdir()
    for key, audio in CLIPS.items():
        (folder / f"{key}.json").write_bytes(envelope(audio))
    return folder
