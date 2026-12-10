from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_inference import clipbuild
from onvizit_inference.config import Settings
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.voice.storage import FsClipStore

from tests.conftest import FIXTURES, spoken_double

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_manifest  # noqa: E402

TTS = "https://api.elevenlabs.io/v1/text-to-speech/Hvrobr8BhLPfiaSv2cHi"
MP3 = b"ID3-test-audio"


def args_for(tmp_path, *extra):
    return clipbuild.parse_args(
        ["--packs", str(FIXTURES / "packs"), "--manifest", str(tmp_path / "manifest.json"), *extra]
    )


def settings_for(tmp_path) -> Settings:
    return Settings(elevenlabs_api_key="proxy-injected", clip_fs_root=str(tmp_path / "store"))


def test_collect_texts_walks_every_text_tr():
    texts = clipbuild.collect_texts(FIXTURES / "packs", [])
    assert "Göğsünüzde ağrı var mı?" in texts
    assert len(texts["Göğsünüzde ağrı var mı?"]) == 2
    assert "1 günden az" in texts and "Lütfen hemen görevliye haber verin." in texts
    assert "Baskı, sıkışma veya yanma olabilir." not in texts  # help_tr is shown, not spoken
    assert clipbuild.collect_texts(Path("/nonexistent"), []) == {}


async def test_dry_run_reports_characters_and_renders_nothing(tmp_path, capsys):
    with respx.mock(assert_all_called=False) as router:
        route = router.post(TTS)
        rc = await clipbuild.run(
            args_for(tmp_path, "--dry-run"),
            settings_for(tmp_path),
            spoken=spoken_double,
            store=FsClipStore(tmp_path / "store"),
        )
        assert rc == 0 and route.call_count == 0
    out = capsys.readouterr().out
    assert "characters to send to ElevenLabs:" in out
    assert not (tmp_path / "manifest.json").exists()


async def test_requires_yes_then_renders_and_skips_on_rerun(tmp_path, capsys):
    store = FsClipStore(tmp_path / "store")
    settings = settings_for(tmp_path)
    with respx.mock() as router:
        route = router.post(TTS).mock(
            return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        )
        assert await clipbuild.run(args_for(tmp_path), settings, spoken=spoken_double, store=store) == 2
        assert route.call_count == 0
        assert (
            await clipbuild.run(args_for(tmp_path, "--yes"), settings, spoken=spoken_double, store=store) == 0
        )
        rendered = route.call_count
        texts = clipbuild.collect_texts(FIXTURES / "packs", [clipbuild.UI_PHRASES])
        assert rendered == len({clip_key(spoken_double(t)) for t in texts})
        assert json.loads(route.calls[0].request.content)["model_id"] == "eleven_multilingual_v2"
        # every spoken text has no numerals
        assert all(not any(c.isdigit() for c in json.loads(c.request.content)["text"]) for c in route.calls)
        assert (
            await clipbuild.run(args_for(tmp_path, "--yes"), settings, spoken=spoken_double, store=store) == 0
        )
        assert route.call_count == rendered
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    sha = clip_key(spoken_double("1 günden az"))
    assert manifest[sha] == {
        "object_key": f"clips/{sha}.mp3",
        "voice_id": "Hvrobr8BhLPfiaSv2cHi",
        "model_id": "eleven_multilingual_v2",
        "bytes": len(MP3),
        "audio_sha256": sha256_bytes(MP3),
    }
    assert "present:" in capsys.readouterr().out

    problems = await verify_manifest.verify(
        FIXTURES / "packs",
        tmp_path / "manifest.json",
        [],
        spoken_double,
        voice_id="Hvrobr8BhLPfiaSv2cHi",
        model_id="eleven_multilingual_v2",
        prefix="clips/",
        store=store,
    )
    assert problems == []


async def test_voice_change_rerenders_and_cap_and_errors(tmp_path):
    store = FsClipStore(tmp_path / "store")
    settings = settings_for(tmp_path)
    with respx.mock() as router:
        router.post(TTS).mock(
            return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        )
        await clipbuild.run(args_for(tmp_path, "--yes"), settings, spoken=spoken_double, store=store)
    from dataclasses import replace

    other = replace(settings, tts_voice_id="v2")
    with respx.mock() as router:
        router.post("https://api.elevenlabs.io/v1/text-to-speech/v2").mock(return_value=httpx.Response(500))
        assert (
            await clipbuild.run(
                args_for(tmp_path, "--yes", "--max-chars", "10"), other, spoken=spoken_double, store=store
            )
            == 4
        )
        assert await clipbuild.run(args_for(tmp_path, "--yes"), other, spoken=spoken_double, store=store) == 5


async def test_invalid_normalisation_blocks_build(tmp_path):
    rc = await clipbuild.run(
        args_for(tmp_path, "--dry-run"),
        settings_for(tmp_path),
        spoken=lambda t: t,
        store=FsClipStore(tmp_path / "s"),
    )
    assert rc == 3

    def broken(text):
        raise ValueError("x")

    assert (
        await clipbuild.run(
            args_for(tmp_path, "--dry-run"),
            settings_for(tmp_path),
            spoken=broken,
            store=FsClipStore(tmp_path / "s"),
        )
        == 3
    )


async def test_prune_orphans(tmp_path):
    (tmp_path / "manifest.json").write_text(json.dumps({"f" * 64: {"voice_id": "x"}}))
    rc = await clipbuild.run(
        args_for(tmp_path, "--dry-run", "--prune"),
        settings_for(tmp_path),
        spoken=spoken_double,
        store=FsClipStore(tmp_path / "s"),
    )
    assert rc == 0
    rc = await clipbuild.run(
        args_for(tmp_path, "--prune"),
        settings_for(tmp_path),
        spoken=spoken_double,
        store=FsClipStore(tmp_path / "s"),
    )
    assert rc == 2
    assert json.loads((tmp_path / "manifest.json").read_text()) == {}


async def test_openbao_key_lookup():
    from onvizit_inference.egress import EgressPolicy, guarded_client

    async with guarded_client(EgressPolicy(["bao.internal"])) as client:
        with respx.mock() as router:
            router.get("https://bao.internal/v1/secret/data/onvizit/elevenlabs").mock(
                return_value=httpx.Response(200, json={"data": {"data": {"api_key": "k1"}}})
            )
            key = await clipbuild.read_openbao_key(
                client, "https://bao.internal", "t", "secret/onvizit/elevenlabs"
            )
    assert key == "k1"


async def test_verify_manifest_detects_problems(tmp_path):
    sha = clip_key(spoken_double("Göğsünüzde ağrı var mı?"))
    manifest = {
        sha: {
            "object_key": "wrong",
            "voice_id": "Hvrobr8BhLPfiaSv2cHi",
            "model_id": "eleven_multilingual_v2",
            "bytes": 0,
            "audio_sha256": "nothex",
        },
        "not-a-sha": {},
        "a" * 64: {"object_key": f"clips/{'a' * 64}.mp3", "bytes": 3, "audio_sha256": "b" * 64},
    }
    path = tmp_path / "m.json"
    path.write_text(json.dumps(manifest))
    store = FsClipStore(tmp_path / "store")
    await store.put("a" * 64, b"xyz")
    problems = await verify_manifest.verify(
        FIXTURES / "packs",
        path,
        [],
        spoken_double,
        voice_id="Hvrobr8BhLPfiaSv2cHi",
        model_id="eleven_multilingual_v2",
        prefix="clips/",
        store=store,
    )
    text = "\n".join(problems)
    for expected in (
        "no clip for",
        "object_key does not match",
        "bad byte count",
        "bad audio_sha256",
        "not a sha256",
        "stored audio does not match",
    ):
        assert expected in text
    lenient = await verify_manifest.verify(
        FIXTURES / "packs",
        tmp_path / "missing.json",
        [],
        spoken_double,
        voice_id="v",
        model_id="m",
        prefix="clips/",
        allow_missing=True,
    )
    assert lenient == []
    numerals = await verify_manifest.verify(
        FIXTURES / "packs",
        path,
        [],
        lambda t: t,
        voice_id="v",
        model_id="m",
        prefix="clips/",
        allow_missing=True,
    )
    assert any("numeral" in p for p in numerals)


def test_verify_manifest_cli(tmp_path, monkeypatch):
    monkeypatch.setenv("ONVIZIT_CLIP_FS_ROOT", str(tmp_path))
    rc = verify_manifest.main(
        [
            "--packs",
            str(FIXTURES / "packs"),
            "--manifest",
            str(tmp_path / "none.json"),
            "--allow-missing",
            "--check-objects",
        ],
        spoken=spoken_double,
    )
    assert rc == 0
    rc = verify_manifest.main(
        ["--packs", str(FIXTURES / "packs"), "--manifest", str(tmp_path / "none.json")], spoken=spoken_double
    )
    assert rc == 1


def test_clipbuild_main_dry_run(tmp_path, monkeypatch):
    import types

    module = types.ModuleType("onvizit_protocols")
    module.to_spoken_tr = spoken_double
    monkeypatch.setitem(sys.modules, "onvizit_protocols", module)
    monkeypatch.setenv("ONVIZIT_CLIP_FS_ROOT", str(tmp_path))
    assert (
        clipbuild.main(
            ["--packs", str(FIXTURES / "packs"), "--manifest", str(tmp_path / "m.json"), "--dry-run"]
        )
        == 0
    )


def test_make_store_s3(monkeypatch):
    store = clipbuild.make_store(
        Settings(clip_store="s3", clip_bucket="b", s3_endpoint_url="http://minio:9000")
    )
    assert store.bucket == "b"


@pytest.mark.parametrize("path", ["content/clips/manifest.json"])
def test_repo_manifest_is_valid_json(path):
    root = clipbuild.repo_root()
    assert isinstance(json.loads((root / path).read_text()), dict)
