from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_inference import clipbuild
from onvizit_inference.config import Settings
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.voice.storage import FsClipStore
from onvizit_inference.voice.tts import Voice

from tests.conftest import FIXTURES, spoken_double

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_manifest

TTS = "https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG"
MP3 = b"ID3-test-audio"


def args_for(tmp_path, *extra):
    return clipbuild.parse_args(
        ["--packs", str(FIXTURES / "packs"), "--manifest", str(tmp_path / "manifest.json"), *extra]
    )


def settings_for(tmp_path, quality: str = "standard") -> Settings:
    # The plain route these mocks answer; test_voice_alignment_clips.py covers ``/with-timestamps``.
    return Settings(
        elevenlabs_api_key="proxy-injected",
        clip_fs_root=str(tmp_path / "store"),
        tts_quality=quality,
        tts_timestamps=False,
    )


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
        first = json.loads(route.calls[0].request.content)
        assert first["model_id"] == "eleven_v4" and first["language_code"] == "tr"
        # the same pinned voice settings and seed as on-demand TTS
        assert first["voice_settings"] == Voice.from_settings(settings).request_settings
        assert first["seed"] == settings.tts_seed
        # every spoken text has no numerals
        assert all(not any(c.isdigit() for c in json.loads(c.request.content)["text"]) for c in route.calls)
        assert (
            await clipbuild.run(args_for(tmp_path, "--yes"), settings, spoken=spoken_double, store=store) == 0
        )
        assert route.call_count == rendered
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    sha = clip_key(spoken_double("1 günden az"))
    voice = Voice.from_settings(settings)
    assert manifest[sha] == {
        "object_key": f"{sha}.mp3",
        "speaker": "viva",
        "provider": "cloud",
        "voice_id": "NNn9dv8zq2kUo7d3JSGG",
        "model_id": "eleven_v4",
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        "settings_sha": voice.fingerprint,
        "bytes": len(MP3),
        "audio_sha256": sha256_bytes(MP3),
        # Standard quality: the provider's MP3 is both the master and the booth's copy.
        "master": {
            "object_key": f"{sha}.mp3",
            "sha256": sha256_bytes(MP3),
            "format": "mp3_44100_128",
            "sample_rate": 44100,
            "bitrate": 128000,
            "bytes": len(MP3),
        },
    }
    assert await store.fingerprint(sha) == voice.fingerprint
    assert "present:" in capsys.readouterr().out

    problems = await verify_manifest.verify(
        FIXTURES / "packs",
        tmp_path / "manifest.json",
        [],
        spoken_double,
        voice_id="NNn9dv8zq2kUo7d3JSGG",
        model_id="eleven_v4",
        store=store,
        settings_sha=voice.fingerprint,
        strict_settings=True,
    )
    assert problems == []


async def test_voice_settings_change_makes_clips_stale(tmp_path, capsys):
    store = FsClipStore(tmp_path / "store")
    settings = settings_for(tmp_path)
    with respx.mock() as router:
        route = router.post(TTS).mock(
            return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        )
        await clipbuild.run(args_for(tmp_path, "--yes"), settings, spoken=spoken_double, store=store)
        rendered = route.call_count
    capsys.readouterr()
    from dataclasses import replace

    calmer = replace(settings, tts_stability=0.9)
    with respx.mock(assert_all_called=False) as router:
        route = router.post(TTS)
        rc = await clipbuild.run(args_for(tmp_path, "--dry-run"), calmer, spoken=spoken_double, store=store)
        assert rc == 0 and route.call_count == 0
    out = capsys.readouterr().out
    assert f"to render: {rendered}" in out
    assert f"stale (rendered with other voice settings, to re-render): {rendered}" in out
    assert "characters to send to ElevenLabs: 0" not in out
    assert Voice.from_settings(calmer).fingerprint in out


async def test_verify_manifest_stale_settings_warn_unless_strict(tmp_path, capsys):
    sha = clip_key(spoken_double("Göğsünüzde ağrı var mı?"))
    entry = {
        "object_key": f"{sha}.mp3",
        "speaker": "viva",
        "provider": "cloud",
        "voice_id": "NNn9dv8zq2kUo7d3JSGG",
        "model_id": "eleven_multilingual_v2",
        "bytes": 3,
        "audio_sha256": "b" * 64,
    }
    path = tmp_path / "m.json"
    path.write_text(json.dumps({sha: entry}))

    async def check(**kwargs):
        return await verify_manifest.verify(
            FIXTURES / "packs",
            path,
            [],
            spoken_double,
            voice_id="NNn9dv8zq2kUo7d3JSGG",
            model_id="eleven_multilingual_v2",
            allow_missing=True,  # other fixture texts have no clip at all
            **kwargs,
        )

    expected = Voice.from_settings(Settings()).fingerprint
    assert await check(settings_sha=expected) == []
    assert "rendered with other voice settings (none != " in capsys.readouterr().err
    # strict: a stale clip of signed wording fails like a missing one (allow_missing still downgrades)
    path.write_text(json.dumps({sha: entry | {"settings_sha": "0" * 16}}))
    assert await check(settings_sha=expected, strict_settings=True) == []
    strict = await verify_manifest.verify(
        FIXTURES / "packs",
        path,
        [],
        spoken_double,
        voice_id="NNn9dv8zq2kUo7d3JSGG",
        model_id="eleven_multilingual_v2",
        settings_sha=expected,
        strict_settings=True,
    )
    assert any(f"clip {sha[:12]} rendered with other voice settings" in p for p in strict)
    path.write_text(json.dumps({sha: entry | {"settings_sha": expected}}))
    assert await check(settings_sha=expected, strict_settings=True) == []


def test_verify_manifest_cli_strict_settings(tmp_path):
    settings = Settings()
    voice = Voice.from_settings(settings)
    texts = clipbuild.collect_texts(FIXTURES / "packs", [clipbuild.UI_PHRASES])
    manifest = {}
    for text in texts:
        sha = clip_key(spoken_double(text))
        manifest[sha] = {
            "object_key": f"{sha}.mp3",
            "speaker": "viva",
            "provider": "cloud",
            "voice_id": voice.voice_id,
            "model_id": voice.model_id,
            "settings_sha": "0" * 16,
            "bytes": 3,
            "audio_sha256": "b" * 64,
        }
    path = tmp_path / "m.json"
    path.write_text(json.dumps(manifest))
    base = ["--packs", str(FIXTURES / "packs"), "--manifest", str(path)]
    assert verify_manifest.main(base, spoken=spoken_double) == 0  # stale is a warning by default
    assert verify_manifest.main([*base, "--strict-settings"], spoken=spoken_double) == 1
    for entry in manifest.values():
        entry["settings_sha"] = voice.fingerprint
    path.write_text(json.dumps(manifest))
    assert verify_manifest.main([*base, "--strict-settings"], spoken=spoken_double) == 0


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
            "voice_id": "NNn9dv8zq2kUo7d3JSGG",
            "model_id": "eleven_multilingual_v2",
            "bytes": 0,
            "audio_sha256": "nothex",
        },
        "not-a-sha": {},
        "a" * 64: {"object_key": f"{'a' * 64}.mp3", "bytes": 3, "audio_sha256": "b" * 64},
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
        voice_id="NNn9dv8zq2kUo7d3JSGG",
        model_id="eleven_multilingual_v2",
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


def test_template_phrases_are_never_clips():
    """Pack revision 10 (F7): ``told_confirm`` has ``{label}``/``{value}`` slots filled per session; it is
    spoken on demand and never collected for pre-rendering, in Turkish or in a translation."""
    root = clipbuild.repo_root()
    texts = clipbuild.collect_texts(root / "content" / "packs", [clipbuild.UI_PHRASES])
    assert not any("{label}" in t for t in texts)
    localized = clipbuild.collect_localized(root / "content" / "packs", ["en", "ar", "ru"])
    assert not any("{label}" in text for _, text in localized)


def test_the_relatives_wordings_are_collected_as_clips(tmp_path):
    """Pack revision 20 (sign-off item 7): ``text_proxy_tr`` is shown and spoken in a relative's session,
    so the clip build and the manifest gate read it like ``text_tr`` (it was signed, not yet shown, and
    invisible to both in revision 19)."""
    packs = tmp_path / "packs"
    packs.mkdir()
    (packs / "p.yaml").write_text(
        'items:\n  - id: age_years\n    text_tr: "Kaç yaşındasınız?"\n'
        '    text_proxy_tr: "Hastanın yaşı kaç?"\n'
        '    help_tr: "Yardım metni."\n',
        encoding="utf-8",
    )
    texts = clipbuild.collect_texts(packs, [])
    assert set(texts) == {"Kaç yaşındasınız?", "Hastanın yaşı kaç?"}
    assert texts["Hastanın yaşı kaç?"] == ["p.yaml.items[0].text_proxy_tr"]
    root = clipbuild.repo_root()
    real = clipbuild.collect_texts(root / "content" / "packs", [clipbuild.UI_PHRASES])
    proxies = {t for t, sources in real.items() if any(s.endswith(".text_proxy_tr") for s in sources)}
    # The 17 wordings signed in revision 19 (1011 characters), the closing question's (56) and
    # revision 22's low-urine wording for a relative (65), revision 23's nine of the family block (451) and
    # revision 31's fever wording for a relative (55, owner decisions 134/143) and revision 33's 22 relative's
    # wordings (1,924 characters, owner decision 160), merged in the draft revision 38, and revision 43's
    # urine-screen wording for a relative (147, dahiliye 0.1.14, signed by the owner 2026-12-24).
    assert len(proxies) == 52 and sum(len(t) for t in proxies) == 1011 + 56 + 65 + 451 + 55 + 1924 + 147
    assert "Hasta hakkında eklemek istediğiniz başka bir şey var mı?" in proxies
    localized = clipbuild.collect_localized(root / "content" / "packs", ["en"])
    assert ("en", "How old is the patient?") in localized


def test_the_told_confirmations_are_collected_as_clips(tmp_path):
    """Decision 152: when the story already answered a yes/no question the booth says its told
    confirmation (``text_told_tr``, a relative's ``text_told_proxy_tr``; ``told``/``told_proxy`` in a
    translation), so the clip build and the manifest gate read them like the question."""
    packs = tmp_path / "packs"
    (packs / "i18n" / "en").mkdir(parents=True)
    (packs / "p.yaml").write_text(
        'items:\n  - id: chest_pain\n    text_tr: "Göğsünüzde ağrı var mı?"\n'
        '    text_told_tr: "Göğsünüzde ağrı olduğunu söylediniz. Doğru anladım mı?"\n'
        '    text_told_proxy_tr: "Hastanın göğsünde ağrı olduğunu söylediniz. Doğru anladım mı?"\n',
        encoding="utf-8",
    )
    (packs / "i18n" / "en" / "p.yaml").write_text(
        'items:\n  chest_pain:\n    text: "Do you have chest pain?"\n'
        '    told: "You said you have chest pain. Is that right?"\n'
        '    told_proxy: "You said the patient has chest pain. Is that right?"\n',
        encoding="utf-8",
    )
    shutil.copytree(clipbuild.repo_root() / "content" / "phrases", tmp_path / "phrases")
    texts = clipbuild.collect_texts(packs, [])
    assert texts["Göğsünüzde ağrı olduğunu söylediniz. Doğru anladım mı?"] == ["p.yaml.items[0].text_told_tr"]
    assert texts["Hastanın göğsünde ağrı olduğunu söylediniz. Doğru anladım mı?"] == [
        "p.yaml.items[0].text_told_proxy_tr"
    ]
    localized = clipbuild.collect_localized(packs, ["en"])
    assert localized[("en", "You said you have chest pain. Is that right?")] == [
        "en/p.yaml.items.chest_pain.told"
    ]
    assert localized[("en", "You said the patient has chest pain. Is that right?")] == [
        "en/p.yaml.items.chest_pain.told_proxy"
    ]


async def test_verify_manifest_checks_each_clips_speaker_and_provider(tmp_path):
    """Owner decision 103: a cloud-voiced character never has an on-prem clip, Vela never a cloud one,
    each character has one voice and no two share one."""
    sha = clip_key(spoken_double("Göğsünüzde ağrı var mı?"))
    viva = {
        "object_key": f"{sha}.mp3",
        "speaker": "viva",
        "provider": "cloud",
        "voice_id": "NNn9dv8zq2kUo7d3JSGG",
        "model_id": "eleven_v4",
        "settings_sha": "f" * 16,
        "bytes": 3,
        "audio_sha256": "b" * 64,
    }
    other = "c" * 64
    path = tmp_path / "m.json"

    async def check(entries):
        path.write_text(json.dumps(entries))
        return await verify_manifest.verify(
            FIXTURES / "packs",
            path,
            [],
            spoken_double,
            voice_id="NNn9dv8zq2kUo7d3JSGG",
            model_id="eleven_v4",
            allow_missing=True,
        )

    assert await check({sha: viva}) == []
    vela = {"object_key": f"{other}.mp3", "speaker": "vela", "provider": "on_prem", "fingerprint": "n" * 16}
    assert await check({sha: viva, other: vela | {"bytes": 3, "audio_sha256": "b" * 64}}) == []
    as_on_prem = await check({sha: viva | {"provider": "on_prem"}})
    assert any("viva_clip_not_cloud" in p for p in as_on_prem)
    # Owner decision 181: Vela's cloud clips (her own voice) are hers too.
    vela_cloud = vela | {"provider": "cloud", "voice_id": "v3", "bytes": 3, "audio_sha256": "b" * 64}
    assert not any("vela_clip_not_on_prem" in p for p in await check({other: vela_cloud}))
    unknown = await check({sha: {k: v for k, v in viva.items() if k != "speaker"}})
    assert any("unknown_speaker" in p for p in unknown)
    vida = viva | {"object_key": f"{other}.mp3", "speaker": "vida"}
    shared = await check({sha: viva, other: vida})
    assert any("viva and vida share voice" in p for p in shared)


async def test_velas_lines_are_never_the_hosts_cloud_clips(tmp_path):
    """Owner decisions 103-105: the side replies, the off-topic redirect and the check of an earlier yes are
    written for Vela; the cloud build leaves them out, and a shipped clip of one as Viva's fails."""
    from onvizit_protocols import dialogue

    texts = clipbuild.collect_texts(FIXTURES / "packs", [clipbuild.UI_PHRASES])
    vela = {dialogue.LINES_TR[p] for p in dialogue.VELA_PHRASES}
    assert vela and not vela & set(texts)
    assert dialogue.LINES_TR["side_return"] in texts, "the host's return line is still rendered"
    localized = clipbuild.collect_localized(clipbuild.repo_root() / "content" / "packs", ["en"])
    assert not any(":side_reply" in src or ":premise_confirm" in src for s in localized.values() for src in s)
    line = dialogue.LINES_TR["side_reply_2"]
    sha = clip_key(spoken_double(line))
    entry = {"object_key": f"{sha}.mp3", "speaker": "viva", "provider": "cloud", "voice_id": "v",
             "model_id": "m", "bytes": 3, "audio_sha256": "b" * 64}  # fmt: skip
    path = tmp_path / "m.json"
    path.write_text(json.dumps({sha: entry}))
    found = await verify_manifest.verify(
        FIXTURES / "packs", path, [], spoken_double, voice_id="v", model_id="m", allow_missing=True
    )
    assert f"{sha[:12]}: a line of Vela's has another speaker's clip" in found
    # Owner decision 181: her own cloud clip under the host's key of the text is refused (her key is
    # clip_key(..., "vela")); under her own key it is hers.
    vela = entry | {"speaker": "vela", "voice_id": "v3"}
    path.write_text(json.dumps({sha: vela}))
    found = await verify_manifest.verify(
        FIXTURES / "packs", path, [], spoken_double, voice_id="v", model_id="m", allow_missing=True
    )
    assert f"{sha[:12]}: Vela's cloud clip is under the host's key, not her own" in found
    own = clip_key(spoken_double(line), "tr", "vela")
    path.write_text(json.dumps({own: vela | {"object_key": f"{own}.mp3"}}))
    found = await verify_manifest.verify(
        FIXTURES / "packs", path, [], spoken_double, voice_id="v", model_id="m", allow_missing=True
    )
    assert not [p for p in found if own[:12] in p]


def _content_copy(tmp_path: Path) -> Path:
    """content/packs, content/overlays and content/phrases copied, so a test can unsign an overlay."""
    import shutil

    root = clipbuild.repo_root() / "content"
    for name in ("packs", "overlays", "phrases"):
        shutil.copytree(root / name, tmp_path / "content" / name)
    return tmp_path / "content" / "packs"


def test_the_signed_overlays_are_collected_as_vivas_clips():
    """Owner decision 103: the RB-22 opening and follow prompts and the RB-47 parent and child wordings are
    the host's signed lines, so the clip build renders them with the pack texts (else the booth says them
    as Vela). They are read through the engine's own loaders and gates, keyed exactly as the engine keys
    the opening question."""
    from onvizit_protocols import PackRegistry, dialogue
    from onvizit_protocols.open_prompts import FOLLOW_PROMPTS_FILE, OPEN_PROMPTS_FILE

    root = clipbuild.repo_root()
    packs = root / "content" / "packs"
    texts = clipbuild.collect_texts(packs, [clipbuild.UI_PHRASES])
    registry = PackRegistry.load(packs)
    opening = registry.open_prompts.prompts
    assert len(opening) == 25
    spoken = clipbuild.resolve_spoken()
    for code, text in opening.items():
        assert f"overlay:open_prompts.{code}" in texts[text]
        engine_key = registry.localized(code, "tr").clips["item:chief_complaint:text"].sha256
        assert clip_key(" ".join(spoken(text).split())) == engine_key
    assert OPEN_PROMPTS_FILE and FOLLOW_PROMPTS_FILE
    follows = {f.prompt_tr for fs in registry.open_prompts.follow.values() for f in fs}
    assert len(follows) == 2 and follows <= set(texts)
    assert "overlay:open_prompts_follow.dahiliye.2" in texts[sorted(follows)[0]] + texts[sorted(follows)[1]]
    assert "overlay:answerer.age_years.child" in texts["Kaç yaşındasın?"]
    assert registry.answerer_wordings.parent and set(registry.answerer_wordings.parent.values()) <= set(texts)
    vela = {dialogue.LINES_TR[p] for p in dialogue.VELA_PHRASES}
    assert not vela & set(texts)


def test_unsigned_overlays_are_never_collected(tmp_path):
    """A draft, an edited signed file or a switched-off follow list gives no clip: the engine would not
    say those words either."""
    packs = _content_copy(tmp_path)
    overlays = packs.parent / "overlays"
    signed = clipbuild.collect_texts(packs, [])
    assert any(s.startswith("overlay:") for sources in signed.values() for s in sources)
    path = overlays / "open_prompts_tr.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("Sizi bugün", "Sizi bugun", 1), encoding="utf-8")
    path = overlays / "open_prompts_follow_tr.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("enabled: true", "enabled: false"), encoding="utf-8"
    )
    path = overlays / "answerer_wording_tr.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace('"Kaç yaşındasın?"', '"Sen kaç yaşındasın?"'),
        encoding="utf-8",
    )
    texts = clipbuild.collect_texts(packs, [])
    sources = [s for ss in texts.values() for s in ss if s.startswith("overlay:")]
    assert not [s for s in sources if s.startswith(("overlay:open_prompts", "overlay:answerer.age_years"))]
    assert "Sen kaç yaşındasın?" not in texts and "Kaç yaşındasın?" not in texts
    # The other signed child wordings keep their sign-off (each entry is hashed on its own).
    assert any(s.startswith("overlay:answerer.") for s in sources)


def test_signed_context_question_frames_without_slots_are_collected(tmp_path):
    """RB-46: only a signed frames file, and only its lines with no slot filled per session."""
    packs = _content_copy(tmp_path)
    draft = (
        Path(__file__).resolve().parents[3]
        / "packages/protocols/tests/fixtures/context_questions_tr.draft.yaml"
    )
    target = packs.parent / "phrases" / "context_questions_tr.yaml"
    target.write_text(draft.read_text(encoding="utf-8"), encoding="utf-8")
    assert not any(
        s.startswith("overlay:context_questions")
        for ss in clipbuild.collect_texts(packs, []).values()
        for s in ss
    )
    target.write_text(
        draft.read_text(encoding="utf-8").replace("status: draft", "status: signed"), encoding="utf-8"
    )
    texts = clipbuild.collect_texts(packs, [])
    framed = {s: t for t, ss in texts.items() for s in ss if s.startswith("overlay:context_questions")}
    assert set(framed) == {
        "overlay:context_questions.relation",
        "overlay:context_questions.open_medicines",
        "overlay:context_questions.open_conditions",
        "overlay:context_questions.why",
    }
    assert not any("{" in t for t in framed.values())


async def test_verify_manifest_fails_on_a_signed_overlay_line_without_a_clip(tmp_path):
    """A signed overlay line with no clip fails the gate like a pack line."""
    packs = _content_copy(tmp_path)
    texts = clipbuild.collect_texts(packs, [clipbuild.UI_PHRASES])
    entry = {
        "voice_id": "v",
        "model_id": "m",
        "speaker": "viva",
        "provider": "cloud",
        "bytes": 1,
        "audio_sha256": "0" * 64,
        "master": None,
    }
    manifest: dict[str, dict] = {}
    for text, sources in texts.items():
        if not all(s.startswith("overlay:") for s in sources):
            sha = clip_key(" ".join(spoken_double(text).split()))
            manifest[sha] = {**entry, "object_key": f"{sha}.mp3"}
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    problems = await verify_manifest.verify(
        packs, tmp_path / "manifest.json", [], spoken_double, voice_id="v", model_id="m"
    )
    missing = [p for p in problems if "no clip" in p]
    assert missing and all(p.startswith("overlay:") for p in missing)
    assert any(p.startswith("overlay:open_prompts.dahiliye") for p in missing)


def test_the_signed_localisation_and_readback_lines_are_collected_as_vivas_clips():
    """Owner decisions 120 and 123: the RB-58/59 place questions and body-map lines, the RB-60 new questions
    with their told checks and the N12 read-back filled with each of its own words are Viva's signed
    lines; the told-place check (``{place}``) stays live."""
    from onvizit_protocols import PackRegistry
    from onvizit_protocols import severity_readback as readback
    from onvizit_protocols.localisation import active_localisation
    from onvizit_protocols.localisation_ddx import active

    packs = clipbuild.repo_root() / "content" / "packs"
    texts = clipbuild.collect_texts(packs, [])
    registry = PackRegistry.load(packs)
    doc = active_localisation(registry.localisation)
    ddx = active(registry.localisation_ddx)
    assert doc is not None and ddx is not None
    for area in doc.areas:
        assert f"overlay:localisation.{area.id}" in texts[area.question["tr"]]
    assert "overlay:localisation.ui.thanks" in texts["Teşekkürler, yerini not aldım."]
    for q in ddx.questions:
        assert f"overlay:localisation_ddx.{q.id}" in texts[q.text["tr"]]
        assert f"overlay:localisation_ddx.{q.id}.check" in texts[q.check["tr"]]
    signed = readback.signed(readback.load(packs.parent / "overlays" / readback.FILE))
    assert signed is not None
    lines = readback.filled_lines(signed, "tr")
    assert set(lines) == {"az", "orta", "cok"}
    for code, line in lines.items():
        assert texts[line] == [f"overlay:severity_readback.{code}"]
    new = {
        t
        for t, ss in texts.items()
        if any(s.startswith(("overlay:localisation", "overlay:severity")) for s in ss)
    }
    assert len(new) == 38 and not any("{" in t for t in new)
    # Every new line normalises without a numeral (the 0-10 scale is spoken in words).
    plan_spoken = clipbuild.resolve_spoken()
    assert not any(ch.isdigit() for t in new for ch in plan_spoken(t))


def test_unsigned_localisation_and_readback_lines_are_never_collected(tmp_path):
    """An edited localisation file drops its lines and the RB-60 questions with it; an edited read-back
    drops its three lines."""
    packs = _content_copy(tmp_path)
    overlays = packs.parent / "overlays"
    path = overlays / "localisation_tr.yaml"
    path.write_text(
        path.read_text(encoding="utf-8").replace("Teşekkürler, yerini not aldım.", "Teşekkürler.", 1),
        encoding="utf-8",
    )
    path = overlays / "severity_readback_tr.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("orta derecede", "orta", 1), encoding="utf-8")
    sources = [s for ss in clipbuild.collect_texts(packs, []).values() for s in ss]
    assert not [s for s in sources if s.startswith(("overlay:localisation", "overlay:severity_readback"))]
    assert any(s.startswith("overlay:open_prompts") for s in sources)


def test_the_committed_manifest_is_in_the_clip_builds_own_form(tmp_path) -> None:
    """Media deltas name the clip manifest by its sha256: the committed file must be exactly what
    ``save_manifest`` writes (sorted keys), or the same content after a merge would take no delta."""
    import importlib.util
    import json
    from pathlib import Path

    from onvizit_inference.clipbuild import save_manifest

    repo = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location(
        "verify_manifest", repo / "services/inference/scripts/verify_manifest.py"
    )
    vm = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(vm)
    committed = repo / "content" / "clips" / "manifest.json"
    assert vm.canonical_problems(committed) == []
    # The same content in another key order is refused; re-saved, it is the committed bytes again.
    manifest = json.loads(committed.read_text(encoding="utf-8"))
    shuffled = tmp_path / "manifest.json"
    shuffled.write_text(
        json.dumps(dict(reversed(list(manifest.items()))), ensure_ascii=False, indent=2) + "\n"
    )
    assert vm.canonical_problems(shuffled)
    save_manifest(shuffled, json.loads(shuffled.read_text(encoding="utf-8")))
    assert shuffled.read_bytes() == committed.read_bytes()


TOLD_LINE = "Göğsünüzde ağrı olduğunu söylediniz. Doğru anladım mı?"


@pytest.mark.parametrize(
    ("deployment", "told_speaker", "exempt"),
    [("onprem", "vida", True), ("cloud", "vida", False), ("onprem", "viva", False)],
)
async def test_told_confirmations_need_no_clip_only_when_vida_says_them_live_on_the_pod(
    tmp_path, capsys, deployment, told_speaker, exempt
):
    """Owner decision 202 (P11): a told confirmation (``text_told_tr``) without a clip passes only in the
    on-prem profile with the live route naming Vida; a normal question without its clip still fails."""
    packs = tmp_path / "packs"
    packs.mkdir()
    pack = (FIXTURES / "packs" / "kardiyoloji.yaml").read_text(encoding="utf-8")
    pack = pack.replace(
        '    help_tr: "Baskı, sıkışma veya yanma olabilir."\n',
        f'    help_tr: "Baskı, sıkışma veya yanma olabilir."\n    text_told_tr: "{TOLD_LINE}"\n',
    )
    (packs / "kardiyoloji.yaml").write_text(pack, encoding="utf-8")
    texts = clipbuild.collect_texts(packs, [])
    assert texts[TOLD_LINE] == ["kardiyoloji.yaml.items[0].text_told_tr"]
    manifest = tmp_path / "m.json"
    manifest.write_text("{}")  # no clip at all: the normal questions must still fail
    problems = await verify_manifest.verify(
        packs,
        manifest,
        [],
        spoken_double,
        voice_id="NNn9dv8zq2kUo7d3JSGG",
        model_id="eleven_v4",
        deployment=deployment,
        told_speaker=told_speaker,
    )
    told = clip_key(spoken_double(TOLD_LINE))[:12]
    question = clip_key(spoken_double("Göğsünüzde ağrı var mı?"))[:12]
    assert any(question in p and "no clip" in p for p in problems)
    assert any(told in p for p in problems) is (not exempt)
    out = capsys.readouterr().out
    assert ("1 told lines live via Vida" in out) is exempt
