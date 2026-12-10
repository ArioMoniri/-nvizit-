from __future__ import annotations

import json

import httpx
import pytest

from onvizit_inference.hashing import clip_key
from onvizit_inference.voice.spoken import SpokenNormaliserUnavailableError, resolve_spoken
from onvizit_inference.voice.storage import FsClipStore, S3ClipStore, object_key
from tests.conftest import AUTH, spoken_double

TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/Hvrobr8BhLPfiaSv2cHi"
MP3 = b"ID3\x04\x00fake-mpeg-frames"


def test_tts_normalises_synthesises_once_and_serves_clip(client, router):
    route = router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    resp = client.post("/tts", json={"text_tr": "Ağrınız 3 gündür mü sürüyor?"}, headers=AUTH)
    assert resp.status_code == 200
    sha = clip_key(spoken_double("Ağrınız 3 gündür mü sürüyor?"))
    assert resp.json() == {"clip_url": f"/api/v1/clips/{sha}.mp3"}
    req = route.calls[0].request
    body = json.loads(req.content)
    assert body == {
        "text": "Ağrınız üç gündür mü sürüyor?",
        "model_id": "eleven_multilingual_v2",
        "seed": 20260101,
    }
    assert req.url.params["output_format"] == "mp3_44100_128"
    assert req.headers["xi-api-key"] == "el-key"
    # second request is a cache hit
    client.post("/tts", json={"text_tr": "Ağrınız 3 gündür mü sürüyor?"}, headers=AUTH)
    assert route.call_count == 1
    clip = client.get(f"/clips/{sha}.mp3")
    assert clip.status_code == 200 and clip.content == MP3
    assert clip.headers["cache-control"] == "public, max-age=31536000, immutable"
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
    assert json.loads(route.calls[0].request.content)["model_id"] == "eleven_v4"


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
    assert await store.put(sha, b"x") == f"clips/{sha}.mp3"
    assert await store.get(sha) == b"x" and await store.exists(sha)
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
        return {}

    def put_object(self, Bucket, Key, Body, ContentType, CacheControl):  # noqa: N803
        assert ContentType == "audio/mpeg" and "immutable" in CacheControl
        self.objects[Key] = Body


async def test_s3_store_roundtrip():
    s3 = S3Client()
    store = S3ClipStore(s3, "bucket", "clips/")
    sha = "c" * 64
    assert await store.get(sha) is None and not await store.exists(sha)
    await store.put(sha, b"audio")
    assert await store.get(sha) == b"audio" and await store.exists(sha)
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
