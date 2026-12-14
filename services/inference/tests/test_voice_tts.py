from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest
from onvizit_inference.config import Settings
from onvizit_inference.hashing import clip_key
from onvizit_inference.voice.spoken import SpokenNormaliserUnavailableError, resolve_spoken
from onvizit_inference.voice.storage import FsClipStore, S3ClipStore, object_key
from onvizit_inference.voice.tts import Voice, VoiceSettings

from tests.conftest import AUTH, spoken_double

TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG"
MP3 = b"ID3\x04\x00fake-mpeg-frames"


def test_tts_normalises_synthesises_once_and_serves_clip(client, router):
    route = router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    resp = client.post("/tts", json={"text_tr": "Ağrınız 3 gündür mü sürüyor?"}, headers=AUTH)
    assert resp.status_code == 200
    sha = clip_key(spoken_double("Ağrınız 3 gündür mü sürüyor?"))
    fingerprint = Voice.from_settings(Settings()).fingerprint
    assert resp.json() == {"clip_url": f"/api/v1/clips/{sha}.mp3?v={fingerprint}"}
    req = route.calls[0].request
    body = json.loads(req.content)
    assert body == {
        "text": "Ağrınız üç gündür mü sürüyor?",
        "model_id": "eleven_v4",
        # pinned on every request: one calm, even delivery across separately synthesised lines.
        # eleven_v4 takes only stability and similarity (no style/speed/speaker boost).
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
        "language_code": "tr",
        "seed": 20260101,
    }
    assert req.url.params["output_format"] == "mp3_44100_128"
    assert req.headers["xi-api-key"] == "el-key"
    # second request is a cache hit
    client.post("/tts", json={"text_tr": "Ağrınız 3 gündür mü sürüyor?"}, headers=AUTH)
    assert route.call_count == 1
    clip = client.get(f"/clips/{sha}.mp3")
    assert clip.status_code == 200 and clip.content == MP3
    # On-demand clips are session clips: never kept by the browser (deleted on the server after 30 days).
    assert clip.headers["cache-control"] == "private, no-store"
    assert client.get(f"/clips/{sha}.mp3", headers={"if-none-match": f'"{sha}"'}).status_code == 304
    metrics = client.get("/metrics").text
    assert 'onvizit_inference_clip_cache_total{result="hit"} 1.0' in metrics
    assert 'onvizit_inference_clip_cache_total{result="miss"} 1.0' in metrics


def test_tts_uses_registry_voice(client, router):
    router.get("http://api.internal:8000/internal/models").mock(
        return_value=httpx.Response(200, json={"tts": {"voice_id": "other-voice", "model": "eleven_v4"}})
    )
    route = router.post("https://api.elevenlabs.io/v1/text-to-speech/other-voice").mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    assert client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).status_code == 200
    body = json.loads(route.calls[0].request.content)
    assert body["model_id"] == "eleven_v4"
    assert body["voice_settings"] == {"stability": 0.5, "similarity_boost": 0.75}
    assert body["language_code"] == "tr" and body["seed"] == 20260101


def test_tts_v2_model_sends_every_setting_and_no_language_code(make_client, router):
    client = make_client(tts_model_id="eleven_multilingual_v2")
    route = router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    assert client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).status_code == 200
    body = json.loads(route.calls[0].request.content)
    assert "language_code" not in body
    assert body["voice_settings"] == {
        "stability": 0.5,
        "similarity_boost": 0.75,
        "style": 0.0,
        "use_speaker_boost": True,
        "speed": 1.0,
    }


def test_v4_fingerprint_ignores_settings_v4_does_not_take():
    v4 = Voice("v", "eleven_v4", seed=1)
    assert replace(v4, settings=VoiceSettings(style=0.3, speed=1.1)).fingerprint == v4.fingerprint
    assert replace(v4, settings=VoiceSettings(stability=0.9)).fingerprint != v4.fingerprint


def test_tts_rerenders_a_clip_with_another_voice_fingerprint(make_client, router):
    """Changed voice settings never reuse old audio: the stored clip is stale and re-synthesised."""
    route = router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    first = make_client()
    url1 = first.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).json()["clip_url"]
    first.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH)
    assert route.call_count == 1
    calmer = make_client(tts_stability=0.9)
    url2 = calmer.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).json()["clip_url"]
    assert route.call_count == 2
    assert json.loads(route.calls[1].request.content)["voice_settings"]["stability"] == 0.9
    # same clip key, new cache-busting URL (clips are served as immutable)
    assert url1.split("?")[0] == url2.split("?")[0] and url1 != url2
    calmer.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH)
    assert route.call_count == 2
    assert 'onvizit_inference_clip_cache_total{result="stale"} 1.0' in calmer.get("/metrics").text


async def test_clip_without_fingerprint_is_rerendered(make_client, router, settings):
    """A clip stored before fingerprints existed has unknown settings: re-synthesised once."""
    route = router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    sha = clip_key(spoken_double("Merhaba"))
    await FsClipStore(settings.clip_fs_root).put(sha, b"old-audio")
    client = make_client()
    client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH)
    client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH)
    assert route.call_count == 1
    assert client.get(f"/clips/{sha}.mp3").content == MP3


def test_voice_fingerprint_covers_every_audio_setting():
    base = Voice("v", "m", "mp3_44100_128", 1)
    assert len(base.fingerprint) == 16 and base.fingerprint == Voice("v", "m", "mp3_44100_128", 1).fingerprint
    variants = [
        replace(base, voice_id="w"),
        replace(base, model_id="n"),
        replace(base, output_format="mp3_22050_32"),
        replace(base, seed=2),
        replace(base, settings=VoiceSettings(stability=0.6)),
        replace(base, settings=VoiceSettings(similarity_boost=0.7)),
        replace(base, settings=VoiceSettings(style=0.1)),
        replace(base, settings=VoiceSettings(use_speaker_boost=False)),
        replace(base, settings=VoiceSettings(speed=1.1)),
    ]
    assert len({base.fingerprint, *(v.fingerprint for v in variants)}) == len(variants) + 1


@pytest.mark.parametrize(
    "kwargs",
    [{"stability": 1.1}, {"similarity_boost": -0.1}, {"style": 2.0}, {"speed": 0.5}, {"speed": 1.3}],
)
def test_voice_settings_ranges(kwargs):
    with pytest.raises(ValueError):
        VoiceSettings(**kwargs)
    with pytest.raises(ValueError):
        Voice("v", "m", seed=-1)
    with pytest.raises(ValueError):
        Voice("v", "m", seed=4294967296)


def test_voice_from_settings():
    voice = Voice.from_settings(
        Settings(tts_stability=0.6, tts_style=0.1, tts_speaker_boost=False, tts_speed=0.9, tts_seed=7),
        model_id="eleven_v4",
    )
    assert voice.voice_id == "NNn9dv8zq2kUo7d3JSGG" and voice.model_id == "eleven_v4" and voice.seed == 7
    assert voice.settings == VoiceSettings(
        stability=0.6, similarity_boost=0.75, style=0.1, use_speaker_boost=False, speed=0.9
    )


def test_tts_errors(client, router, make_client):
    router.post(TTS_URL).mock(return_value=httpx.Response(401))
    assert client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).status_code == 502
    router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=b"{}", headers={"content-type": "application/json"})
    )
    assert (
        client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).json()["error"]["code"] == "not_audio"
    )
    router.post(TTS_URL).mock(side_effect=httpx.ConnectError("x"))
    assert (
        client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).json()["error"]["code"]
        == "unreachable"
    )
    leaky = make_client(spoken=lambda t: t)
    assert leaky.post("/tts", json={"text_tr": "Saat 3"}, headers=AUTH).status_code == 422
    nokey = make_client(elevenlabs_api_key="")
    assert (
        nokey.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).json()["error"]["code"] == "no_api_key"
    )
    assert client.post("/tts", json={"text_tr": "x"}).status_code == 401


def test_clip_route_validates_names(client):
    assert client.get("/clips/abc.mp3").status_code == 404
    assert client.get("/clips/" + "a" * 64 + ".wav").status_code == 404
    assert client.get("/clips/" + "a" * 64 + ".mp3").status_code == 404


async def test_fs_store_roundtrip(tmp_path):
    store = FsClipStore(tmp_path)
    sha = "b" * 64
    assert await store.get(sha) is None and not await store.exists(sha)
    assert await store.fingerprint(sha) is None
    assert await store.put(sha, b"x") == f"clips/{sha}.mp3"
    assert await store.get(sha) == b"x" and await store.exists(sha)
    assert await store.fingerprint(sha) is None
    await store.put(sha, b"y", "fp1")
    assert await store.fingerprint(sha) == "fp1" and await store.get(sha) == b"y"
    await store.put(sha, b"z")  # an unfingerprinted re-write drops the old fingerprint
    assert await store.fingerprint(sha) is None
    with pytest.raises(ValueError):
        object_key("clips/", "../etc/passwd")


class S3Client:
    """Minimal in-memory stand-in for a boto3 S3 client."""

    class exceptions:  # noqa: N801
        class NoSuchKey(Exception):
            pass

        class ClientError(Exception):
            def __init__(self, code: str) -> None:
                self.response = {"Error": {"Code": code}}

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.metadata: dict[str, dict[str, str]] = {}
        self.cache_control: dict[str, str] = {}
        self.modified: dict[str, datetime] = {}
        self.fail_head = False

    def get_object(self, Bucket, Key):  # noqa: N803
        if Key not in self.objects:
            raise self.exceptions.NoSuchKey()

        class Body:
            def __init__(self, data: bytes) -> None:
                self.data = data

            def read(self) -> bytes:
                return self.data

        return {"Body": Body(self.objects[Key])}

    def head_object(self, Bucket, Key):  # noqa: N803
        if self.fail_head:
            raise self.exceptions.ClientError("403")
        if Key not in self.objects:
            raise self.exceptions.ClientError("404")
        return {"Metadata": self.metadata.get(Key, {})}

    def put_object(self, Bucket, Key, Body, ContentType, CacheControl, Metadata):  # noqa: N803
        assert ContentType == "audio/mpeg"
        self.objects[Key] = Body
        self.metadata[Key] = Metadata
        self.cache_control[Key] = CacheControl
        self.modified[Key] = datetime.now(UTC)

    def list_objects_v2(self, Bucket, Prefix, **kwargs):  # noqa: N803
        # One key per page, so the store must follow continuation tokens.
        keys = sorted(k for k in self.objects if k.startswith(Prefix))
        start = int(kwargs.get("ContinuationToken", "0"))
        page = keys[start : start + 1]
        out = {"Contents": [{"Key": k, "LastModified": self.modified[k]} for k in page]}
        if start + 1 < len(keys):
            out |= {"IsTruncated": True, "NextContinuationToken": str(start + 1)}
        return out

    def delete_object(self, Bucket, Key):  # noqa: N803
        for d in (self.objects, self.metadata, self.cache_control, self.modified):
            d.pop(Key, None)


async def test_s3_store_roundtrip():
    s3 = S3Client()
    store = S3ClipStore(s3, "bucket", "clips/")
    sha = "c" * 64
    assert await store.get(sha) is None and not await store.exists(sha)
    assert await store.fingerprint(sha) is None
    await store.put(sha, b"audio")
    assert await store.get(sha) == b"audio" and await store.exists(sha)
    assert await store.fingerprint(sha) is None
    await store.put(sha, b"audio2", "fp2")
    assert await store.fingerprint(sha) == "fp2"
    assert s3.metadata[f"clips/{sha}.mp3"] == {"voice-fingerprint": "fp2"}
    s3.fail_head = True
    with pytest.raises(S3Client.exceptions.ClientError):
        await store.exists(sha)


def test_resolve_spoken_reports_missing_package(monkeypatch):
    import sys

    monkeypatch.setitem(sys.modules, "onvizit_protocols", None)
    with pytest.raises(SpokenNormaliserUnavailableError):
        resolve_spoken()


def test_resolve_spoken_uses_protocols_package(monkeypatch):
    import sys
    import types

    module = types.ModuleType("onvizit_protocols")
    module.to_spoken_tr = spoken_double
    monkeypatch.setitem(sys.modules, "onvizit_protocols", module)
    assert resolve_spoken() is spoken_double
