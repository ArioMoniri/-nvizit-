"""A clip's letter timing end to end: asked for with the clip, kept next to it, served beside it, carried
by clipbuild's manifest and backfilled offline by ``align_clips`` (voice/alignment.py)."""

from __future__ import annotations

import base64
import json
import math
from dataclasses import replace

import httpx
import respx
from onvizit_inference import clipbuild
from onvizit_inference.config import Settings
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.voice import align_clips, alignment
from onvizit_inference.voice.storage import FsClipStore

from tests.conftest import AUTH, FIXTURES, spoken_double

TIMED_URL = "https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG/with-timestamps"
MP3 = b"ID3\x04\x00fake-mpeg-frames"


def timed_reply(text: str, audio: bytes = MP3) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "audio_base64": base64.b64encode(audio).decode(),
            "alignment": {
                "characters": list(text),
                "character_start_times_seconds": [0.1 + 0.06 * i for i in range(len(text))],
                "character_end_times_seconds": [0.16 + 0.06 * i for i in range(len(text))],
            },
        },
    )


def test_a_clip_rendered_on_demand_keeps_the_providers_letter_timing(make_client, router):
    client = make_client(tts_timestamps=True)
    spoken = spoken_double("Ağrınız 3 gündür mü sürüyor?")
    route = router.post(TIMED_URL).mock(return_value=timed_reply(spoken))
    resp = client.post("/tts", json={"text_tr": "Ağrınız 3 gündür mü sürüyor?"}, headers=AUTH)
    assert resp.status_code == 200 and route.call_count == 1
    sha = clip_key(spoken)
    assert client.get(f"/clips/{sha}.mp3").content == MP3
    timing = client.get(f"/clips/{sha}.align.json")
    assert timing.status_code == 200 and timing.headers["content-type"] == "application/json"
    # an on-demand clip may be a patient's read-back: its timing is never kept by the browser either
    assert timing.headers["cache-control"] == "private, no-store"
    body = alignment.CharAlignment.from_json(timing.json())
    assert body.source == "provider" and body.text == spoken and body.starts_ms[0] == 100
    assert (
        client.get(f"/clips/{sha}.align.json", headers={"if-none-match": f'"{sha}.align"'}).status_code == 304
    )


def test_timing_for_another_text_is_not_kept_and_the_clip_still_plays(make_client, router):
    client = make_client(tts_timestamps=True)
    router.post(TIMED_URL).mock(return_value=timed_reply("something else"))
    assert client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).status_code == 200
    sha = clip_key(spoken_double("Merhaba"))
    assert client.get(f"/clips/{sha}.mp3").status_code == 200
    assert client.get(f"/clips/{sha}.align.json").status_code == 404


def test_no_timing_is_a_404_and_bad_names_too(client):
    assert client.get(f"/clips/{'a' * 64}.align.json").status_code == 404
    assert client.get("/clips/nothex.align.json").status_code == 404


async def test_deleting_a_clip_deletes_its_timing(tmp_path):
    store = FsClipStore(tmp_path)
    await store.put("b" * 64, MP3, "fp", session=True)
    await store.put_alignment("b" * 64, b"{}")
    assert await store.get_alignment("b" * 64) == b"{}"
    await store.delete("b" * 64)
    assert await store.get_alignment("b" * 64) is None
    assert not list((tmp_path / "clips").glob("*.align.json"))


async def test_clipbuild_records_the_timing_in_the_manifest(tmp_path):
    settings = Settings(elevenlabs_api_key="k", clip_fs_root=str(tmp_path / "store"), tts_quality="standard")
    store = FsClipStore(tmp_path / "store")
    args = clipbuild.parse_args(
        ["--packs", str(FIXTURES / "packs"), "--manifest", str(tmp_path / "m.json"), "--yes"]
    )

    def reply(request: httpx.Request) -> httpx.Response:
        return timed_reply(json.loads(request.content)["text"])

    with respx.mock(assert_all_called=False) as router:
        router.post(TIMED_URL).mock(side_effect=reply)
        rc = await clipbuild.run(args, settings, spoken=spoken_double, store=store, to_playback=_same)
    assert rc == 0
    manifest = json.loads((tmp_path / "m.json").read_text())
    assert manifest and all(e["alignment"]["source"] == "provider" for e in manifest.values())
    sha, entry = next(iter(manifest.items()))
    assert entry["alignment"]["sha256"] == sha256_bytes(await store.get_alignment(sha) or b"")


async def test_no_timestamps_keeps_the_plain_route(tmp_path):
    settings = Settings(elevenlabs_api_key="k", clip_fs_root=str(tmp_path / "store"), tts_quality="standard")
    args = clipbuild.parse_args(
        [
            "--packs",
            str(FIXTURES / "packs"),
            "--manifest",
            str(tmp_path / "m.json"),
            "--yes",
            "--no-timestamps",
        ]
    )
    with respx.mock(assert_all_called=False) as router:
        router.post(TIMED_URL.removesuffix("/with-timestamps")).mock(
            return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        )
        rc = await clipbuild.run(
            args, settings, spoken=spoken_double, store=FsClipStore(tmp_path / "store"), to_playback=_same
        )
    assert rc == 0
    assert all("alignment" not in e for e in json.loads((tmp_path / "m.json").read_text()).values())


async def _same(data: bytes) -> bytes:
    return data


def fake_emissions(text: str):
    """An acoustic model that hears ``text`` at 60 ms a letter (one frame each, 20 ms frames)."""
    labels = {
        label: i for i, label in enumerate("- a b c d e f g h i j k l m n o p q r s t u v w x y z '".split())
    }

    def run(samples: list[float]):
        frames = []
        for ch in text:
            r = alignment.romanise(ch)
            for k in range(3):
                row = [math.log(0.01)] * len(labels)
                row[labels[r] if r and k == 1 else 0] = math.log(0.9)
                frames.append(row)
        return frames, 20.0, labels, 0

    return run


async def test_align_clips_backfills_old_clips_and_keeps_the_providers(tmp_path, monkeypatch):
    store = FsClipStore(tmp_path)
    old, new = "c" * 64, "d" * 64
    for sha in (old, new):
        await store.put(sha, MP3)
    provider = alignment.estimate("Evet.", 900)
    provider = replace(provider, source="provider")
    await store.put_alignment(new, json.dumps(provider.as_json()).encode())
    manifest = {old: {"object_key": f"{old}.mp3"}, new: {"object_key": f"{new}.mp3"}, "e" * 64: {}}
    monkeypatch.setattr(align_clips, "decode", lambda mp3: [0.0] * 16000)
    text = "Göğüs ağrınız var mı?"
    counts = align_clips.run(
        store, manifest, {old: text, new: "Evet."}, fake_emissions(text), log=lambda _: None
    )
    assert counts["forced"] == 1 and counts["provider"] == 1 and counts["no_text"] == 1
    forced = alignment.CharAlignment.from_json(json.loads((await store.get_alignment(old)) or b""))
    assert forced.source == "forced" and forced.text == text and forced.model == align_clips.MODEL_NAME
    # each letter is lit from the frame the model hears it in
    assert forced.starts_ms[0] == 20 and forced.starts_ms[1] == 80
    assert manifest[old]["alignment"]["source"] == "forced"
    assert manifest[new]["alignment"] == {
        "source": "provider",
        "sha256": sha256_bytes((await store.get_alignment(new)) or b""),
    }
    # a re-run changes nothing; --dry-run never writes
    assert align_clips.run(store, manifest, {old: text}, None, dry_run=True)["forced"] == 1


def test_align_clips_without_the_model_writes_nothing(tmp_path, monkeypatch, capsys):
    def missing():
        raise align_clips.ModelMissing("torch and torchaudio are not installed")

    monkeypatch.setattr(align_clips, "mms_emissions", missing)
    manifest = tmp_path / "m.json"
    manifest.write_text("{}")
    assert align_clips.main(["--store", str(tmp_path), "--manifest", str(manifest)]) == 2
    assert manifest.read_text() == "{}"
    assert "nothing written" in capsys.readouterr().err
