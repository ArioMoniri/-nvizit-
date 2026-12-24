"""Media packs: voices and line videos added to an installed pod, every hash checked, idempotent."""

from __future__ import annotations

import io
import json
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
    assert inference["ONVIZIT_CLIP_FS_ROOT"] == str(pod.clip_store)
    assert inference["ONVIZIT_CLIP_STATIC_DIRS"] == str(pod.media / "clips")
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


def make_delta(
    tmp_path: Path, *, new: dict[str, bytes] = NEW, tamper: str = "", old: bytes | None = None
) -> bytes:
    """The delta from the test pack's manifest to it plus ``new``, made by scripts/bundle/media_delta.py."""
    tool = _delta_tool()
    start = old if old is not None else manifest_bytes(CLIPS)
    goal = json.loads(start) | {
        k: {"object_key": f"{k}.mp3", "bytes": len(v), "audio_sha256": sha(v)} for k, v in new.items()
    }
    folder = tmp_path / "new-clips"
    folder.mkdir(exist_ok=True)
    for key, body in new.items():
        (folder / f"{key}.mp3").write_bytes(body)
    name, files = tool.build(start, tool.manifest_text(goal).encode(), folder, folder)
    if tamper:
        files[tamper] = b"changed"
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
    changed, now, added = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path)))
    assert changed and added == 1 and (now.clips, now.videos) == (3, 1)
    # Still the media of the installed release, now with the new clip and its manifest entry.
    assert media.active(pod) is not None and media.clip_paths(pod)[0] == pod.media / "clips"
    assert (pod.media / "clips" / f"{'c' * 64}.mp3").read_bytes() == NEW["c" * 64]
    assert "c" * 64 in json.loads((pod.media / "clips-manifest.json").read_text())
    assert media.check(pod.media) == now
    changed, again, added = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path)))
    assert not changed and added == 0 and again == now


def test_a_release_built_with_the_new_manifest_keeps_the_extended_media(
    pod: config.Bootstrap, tmp_path: Path
) -> None:
    media.import_pack(pod, io.BytesIO(make_pack()))
    _, now, _ = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path)))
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
    _, mid, _ = media.apply_delta(pod, io.BytesIO(make_delta(tmp_path)))
    middle = (pod.media / media.CLIP_MANIFEST).read_bytes()
    (tmp_path / "second").mkdir()
    _, end, _ = media.apply_delta(
        pod, io.BytesIO(make_delta(tmp_path / "second", new={"d" * 64: b"clip-four-audio"}, old=middle))
    )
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


def _served(pod: config.Bootstrap, key: str) -> bytes | None:
    """What the speech service's ``GET /clips/<key>.mp3`` reads, with the environment onvizitctl gives it."""
    import asyncio
    import os
    from unittest import mock

    from onvizit_inference.config import load_settings
    from onvizit_inference.voice.storage import FsClipStore

    env = config.render_env(pod, "inference", SECRETS)
    with mock.patch.dict(os.environ, env, clear=False):
        settings = load_settings()
    store = FsClipStore(settings.clip_fs_root, settings.clip_prefix, settings.clip_static_dirs)
    return asyncio.run(store.get(key))


def test_the_speech_service_serves_the_packs_clips_and_writes_outside_the_pack(pod: config.Bootstrap) -> None:
    """The pod's silent booth (kits 3b/3c): the pack's clips sit flat in var/media/clips/<sha>.mp3, and the
    speech service looked for <root>/clips/<sha>.mp3 under that folder. Every pre-rendered clip 404'd."""
    media.import_pack(pod, io.BytesIO(make_pack()))
    for key, body in CLIPS.items():
        assert _served(pod, key) == body
    # A clip the service renders (live text, a regenerated voice) goes to var/clip-store and wins over
    # the pack's copy; the pack folder stays exactly as imported.
    import asyncio

    from onvizit_inference.voice.storage import FsClipStore

    env = config.render_env(pod, "inference", SECRETS)
    asyncio.run(FsClipStore(env["ONVIZIT_CLIP_FS_ROOT"]).put("a" * 64, b"regenerated", "fp", session=True))
    assert _served(pod, "a" * 64) == b"regenerated"
    media.check(pod.media)
    assert media.import_pack(pod, io.BytesIO(make_pack()))[0] is False, "the pack in place is untouched"
    # An import that replaces the pack (here: a damaged folder in place) never touches the rendered clips.
    (pod.media / "clips" / f"{'b' * 64}.mp3").write_bytes(b"damaged")
    assert media.import_pack(pod, io.BytesIO(make_pack()))[0] is True
    assert (pod.clip_store / "clips" / f"{'a' * 64}.mp3").read_bytes() == b"regenerated"
    assert _served(pod, "b" * 64) == CLIPS["b" * 64]


def test_without_a_pack_the_release_clips_are_served(pod: config.Bootstrap) -> None:
    pod.clips.mkdir(parents=True, exist_ok=True)
    (pod.clips / f"{'a' * 64}.mp3").write_bytes(b"release-clip")
    assert _served(pod, "a" * 64) == b"release-clip"
    assert _served(pod, "b" * 64) is None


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
    # The speech service still reads the folder: what is there is served when asked for.
    assert config.render_env(pod, "inference", SECRETS)["ONVIZIT_CLIP_STATIC_DIRS"] == str(pod.clips)
    gone.write_bytes(b"back")
    assert config.render_env(pod, "api", SECRETS)["ONVIZIT_CLIPS_MANIFEST"] == str(manifest)


def test_media_status_prints_where_the_voice_is_read_and_written(pod: config.Bootstrap, capsys) -> None:
    """#430: the speech service's environment is not readable on a pod; ``media status`` says the paths."""
    assert cli.main(["--config", str(pod.path), "media", "status"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("media: none for this release")
    assert f"pre-rendered clips : {pod.clips}/<sha>.mp3 (the release; read only)" in out
    media.import_pack(pod, io.BytesIO(make_pack()))
    assert cli.main(["--config", str(pod.path), "media", "status"]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith(f"media: {sha(manifest_bytes(CLIPS))[:12]} (2 clips")
    assert f"pre-rendered clips : {pod.media / 'clips'}/<sha>.mp3 (the media pack; read only)" in out
    assert f"rendered clips     : {pod.clip_store}/clips/<sha>.mp3" in out
    env = config.render_env(pod, "inference", SECRETS)
    assert (env["ONVIZIT_CLIP_FS_ROOT"], env["ONVIZIT_CLIP_PREFIX"]) == (str(pod.clip_store), "clips/")


def _release(
    pod: config.Bootstrap, name: str, manifest_sha: str, clips: dict[str, bytes] | None = None
) -> Path:
    """A release folder as install.sh stages it: BUNDLE.json, its clip manifest and its own clips."""
    release = pod.prefix / name
    (release / "media" / "clips").mkdir(parents=True, exist_ok=True)
    (release / "knowledge" / "content" / "clips").mkdir(parents=True, exist_ok=True)
    (release / "BUNDLE.json").write_text(json.dumps({"clip_manifest_sha256": manifest_sha}))
    own = manifest_bytes(clips) if clips else b"{}"
    (release / "knowledge" / "content" / "clips" / "manifest.json").write_bytes(own)
    for key, body in (clips or {}).items():
        (release / "media" / "clips" / f"{key}.mp3").write_bytes(body)
    return release


def test_an_upgrade_keeps_the_pack_that_fits_and_refuses_one_that_does_not(pod: config.Bootstrap) -> None:
    """#430: an upgrade without --media serves the voice served now, or nothing is switched."""
    fits = sha(manifest_bytes(CLIPS))
    media.import_pack(pod, io.BytesIO(make_pack()))
    _release(pod, "t1", fits)
    _release(pod, "t2", fits)  # a bundle built without clips, for the same manifest
    assert media.carry_plan(pod, "t1", "t2") == {
        "plan": "pack", "pack": fits[:12], "needs": fits[:12], "clips": 2, "videos": 0,
    }  # fmt: skip
    _release(pod, "t3", "f" * 64)  # another clip manifest, no clips of its own
    assert media.carry_plan(pod, "t1", "t3") == {
        "plan": "lost",
        "before": "pack",
        "pack": fits[:12],
        "needs": "f" * 12,
    }
    _release(pod, "t4", "f" * 64, {"c" * 64: b"own"})  # one that carries its own clips
    assert media.carry_plan(pod, "t1", "t4")["plan"] == "release"
    # The pack that fits is checked whole: a changed clip refuses the switch too.
    (pod.media / "clips" / f"{'a' * 64}.mp3").write_bytes(b"changed")
    assert media.carry_plan(pod, "t1", "t2")["plan"] == "damaged"


def test_an_upgrade_carries_the_previous_releases_own_clips(pod: config.Bootstrap) -> None:
    fits = sha(manifest_bytes(CLIPS))
    _release(pod, "t1", fits, CLIPS)
    _release(pod, "t2", fits)
    assert media.carry_plan(pod, "t1", "t2")["plan"] == "copy"
    _release(pod, "t3", "f" * 64)
    assert media.carry_plan(pod, "t1", "t3") == {
        "plan": "lost",
        "before": "release",
        "pack": "",
        "needs": "f" * 12,
    }
    _release(pod, "t0", "e" * 64)  # no voice before: nothing to lose
    assert media.carry_plan(pod, "t0", "t3")["plan"] == "none"


def test_rendered_clips_move_out_of_the_pack_and_the_pack_checks_again(pod: config.Bootstrap) -> None:
    """Before #430 the speech service wrote its clips into <pack>/clips/clips/: the pack no longer matched
    its SHA256SUMS (a delta refused) and the next import deleted them."""
    media.import_pack(pod, io.BytesIO(make_pack()))
    legacy = pod.media / "clips" / "clips"
    legacy.mkdir()
    (legacy / f"{'d' * 64}.mp3").write_bytes(b"live")
    (legacy / f"{'d' * 64}.session").write_bytes(b"")
    with pytest.raises(media.MediaError):
        media.check(pod.media)
    assert media.migrate_rendered(pod) == 2
    assert (pod.clip_store / "clips" / f"{'d' * 64}.mp3").read_bytes() == b"live"
    assert not legacy.exists()
    media.check(pod.media)
    assert _served(pod, "d" * 64) == b"live"
    assert media.migrate_rendered(pod) == 0, "the same again changes nothing"
