"""RB-45: rendering the clip and the video of one catalogue wording.

Voice goes through a ``TtsAdapter`` (the cloud provider when its key is present, or the on-prem endpoint),
video through a ``MascotVideoGenerator`` reached over a small HTTP interface. Everything here runs against
fakes: no provider is called. Every outcome is ``done`` or ``failed`` with one closed reason.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from onvizit_inference import media
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.mascot import keys, manifest
from onvizit_inference.mascot.generator import DryRunGenerator, MascotJob, await_result
from onvizit_inference.mascot.higgsfield import Ffmpeg
from onvizit_inference.mascot.http_generator import GeneratorError, HttpVideoGenerator
from onvizit_inference.media import MediaService, VideoProvider, VoiceProvider
from onvizit_inference.metrics import Metrics
from onvizit_inference.voice.adapters.base import ADAPTER_ERROR_CODES, AdapterError, AdapterHealth, TtsAudio
from onvizit_inference.voice.storage import FsClipStore
from onvizit_inference.voice.tts import ClipService
from onvizit_protocols.voices import VoiceSexError

from tests.conftest import AUTH, METRICS_AUTH, spoken_double

TEXT = "Ağrınız 3 gündür mü sürüyor?"
SPOKEN = "Ağrınız üç gündür mü sürüyor?"
SHA = clip_key(SPOKEN)
MP3 = b"ID3" + b"\x00" * 15997  # one second at 128 kbit/s
REV = "m1"
VIDEO_BASE = "http://127.0.0.1:8795"


class FakeTts:
    name = "fake-voice"

    def __init__(self, *, mime: str = "audio/mpeg", fail: str | None = None) -> None:
        self.mime, self.fail = mime, fail
        self.requests: list[dict[str, str]] = []

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        self.requests.append({"text": text, "language": language, "voice": voice, "fmt": fmt})
        if self.fail:
            raise AdapterError(self.fail)
        return TtsAudio(data=MP3, mime=self.mime, fingerprint="abcdef0123456789")

    async def health(self) -> AdapterHealth:
        return AdapterHealth(ok=True, latency_ms=0)


def service(tmp_path: Path, *, voice: dict[str, Any] | None = None, video: dict[str, Any] | None = None):
    store = FsClipStore(tmp_path / "clips")
    clips = ClipService(None, store, spoken_double, Metrics())  # type: ignore[arg-type]
    return MediaService(
        clips,
        store,
        voice={k: VoiceProvider(v) for k, v in (voice or {}).items()},
        video={k: VideoProvider(v) for k, v in (video or {}).items()},
        video_root=tmp_path / "mascot",
        character_rev=REV,
        poll_sleep_s=0.0,
        max_polls=5,
    )


def put_plate(tmp_path: Path, expression: str = "neutral") -> Path:
    plate = tmp_path / "mascot" / keys.plate_object_key(REV, expression)
    plate.parent.mkdir(parents=True, exist_ok=True)
    plate.write_bytes(b"silent-speaking-plate")
    return plate


# --- voice ------------------------------------------------------------------------------------------------


async def test_voice_is_rendered_from_the_spoken_form_and_stored_under_the_clip_key(tmp_path):
    cloud, on_prem = FakeTts(), FakeTts()
    svc = service(tmp_path, voice={"cloud": cloud, "on_prem": on_prem})
    assert svc.status() == {
        "voice": {"cloud": True, "on_prem": True},
        "video": {"cloud": False, "on_prem": False},
    }
    done = await svc.render_voice("on_prem", TEXT, "tr")
    assert done == {
        "status": "done",
        "clip_sha256": SHA,
        "fingerprint": "abcdef0123456789",
        "bytes": len(MP3),
        "duration_ms": 1000,
        "audio_sha256": sha256_bytes(MP3),
        # The endpoint answered MP3 to a request for its lossless output: that MP3 is its own master.
        "quality": "standard",
        "master": {
            "object_key": f"{SHA}.mp3",
            "sha256": sha256_bytes(MP3),
            "format": "mp3_44100_128",
            "sample_rate": 44100,
            "bitrate": 128000,
            "bytes": len(MP3),
        },
    }
    assert on_prem.requests == [{"text": SPOKEN, "language": "tr", "voice": "default", "fmt": "wav"}]
    assert cloud.requests == []  # the provider named is the one used: no silent switch
    assert await svc.store.get(SHA) == MP3 and await svc.store.fingerprint(SHA) == "abcdef0123456789"
    assert await svc.store.is_session(SHA) is False  # a kept clip, not a visit's
    assert await svc.file("voice", SHA) == (MP3, "audio/mpeg")
    assert await svc.file("voice", "0" * 64) is None
    # A clip made for one visit (text spoken once for one patient) is never handed to the panel.
    await svc.store.put("1" * 64, MP3, "abcdef0123456789", session=True)
    assert await svc.file("voice", "1" * 64) is None


@pytest.mark.parametrize("code", sorted(ADAPTER_ERROR_CODES))
async def test_every_adapter_error_becomes_a_closed_reason_and_stores_nothing(tmp_path, code):
    svc = service(tmp_path, voice={"cloud": FakeTts(fail=code)})
    result = await svc.render_voice("cloud", TEXT, "tr")
    assert result["status"] == "failed" and result["reason"] in media.REASONS
    assert set(result) == {"status", "reason"}
    assert await svc.store.exists(SHA) is False


async def test_voice_failures_that_never_reach_a_provider(tmp_path):
    wav = FakeTts(mime="audio/wav")
    svc = service(tmp_path, voice={"on_prem": wav})
    assert await svc.render_voice("cloud", TEXT, "tr") == {
        "status": "failed",
        "reason": "provider_unavailable",
    }
    assert await svc.render_voice("on_prem", TEXT, "ru") == {
        "status": "failed",
        "reason": "language_unavailable",
    }
    assert wav.requests == []
    # Clips are served as MP3: audio in another container is refused, not stored under a wrong type.
    assert await svc.render_voice("on_prem", TEXT, "tr") == {"status": "failed", "reason": "bad_response"}
    assert await svc.store.exists(SHA) is False
    assert media.failed("anything a provider said") == {"status": "failed", "reason": "bad_response"}


async def test_a_provider_is_connected_only_while_its_key_is_present(tmp_path):
    keys = {"voice": "", "video": ""}
    cloud = FakeTts()
    svc = service(tmp_path)
    svc.voice["cloud"] = VoiceProvider(cloud, connected=lambda: bool(keys["voice"]))
    svc.video["cloud"] = VideoProvider(DryRunGenerator(), connected=lambda: bool(keys["video"]))
    assert svc.status() == {
        "voice": {"cloud": False, "on_prem": False},
        "video": {"cloud": False, "on_prem": False},
    }
    assert await svc.render_voice("cloud", TEXT, "tr") == {
        "status": "failed",
        "reason": "provider_unavailable",
    }
    assert await svc.render_video("cloud", TEXT, "tr", "neutral") == {
        "status": "failed",
        "reason": "provider_unavailable",
    }
    assert cloud.requests == []
    keys.update(voice="k", video="k")  # the keys are set while the service runs
    assert svc.status()["voice"]["cloud"] is True and svc.status()["video"]["cloud"] is True
    assert (await svc.render_voice("cloud", TEXT, "tr"))["status"] == "done"


# --- video ------------------------------------------------------------------------------------------------


async def test_video_is_made_from_the_stored_clip_and_the_plate_and_recorded_in_the_index(tmp_path):
    generator = DryRunGenerator(polls_until_done=2)
    svc = service(tmp_path, voice={"on_prem": FakeTts()}, video={"on_prem": generator})
    assert svc.status()["video"] == {"cloud": False, "on_prem": True}
    assert await svc.render_video("on_prem", TEXT, "tr", "neutral") == {
        "status": "failed",
        "reason": "no_voice_clip",
    }
    await svc.render_voice("on_prem", TEXT, "tr")
    assert await svc.render_video("on_prem", TEXT, "tr", "neutral") == {
        "status": "failed",
        "reason": "no_plate",
    }
    assert await svc.render_video("cloud", TEXT, "tr", "neutral") == {
        "status": "failed",
        "reason": "provider_unavailable",
    }
    assert generator.submitted == 0
    put_plate(tmp_path)
    done = await svc.render_video("on_prem", TEXT, "tr", "neutral")
    assert done["status"] == "done" and done["clip_sha256"] == SHA and done["duration_ms"] == 1300
    index = manifest.load_index(tmp_path / "mascot" / media.INDEX_NAME, REV)
    assert manifest.validate_index(index) == []
    (entry,) = index["clips"].values()
    assert entry["text_sha256"] == SHA and entry["audio_sha256"] == sha256_bytes(MP3)
    assert entry["voice_fingerprint"] == "abcdef0123456789" and entry["generator_profile"] == "dry-run"
    stored = (tmp_path / "mascot" / entry["object_key"]).read_bytes()
    assert sha256_bytes(stored) == entry["video_sha256"] and done["bytes"] == len(stored)
    assert await svc.file("video", SHA) == (stored, "video/mp4")
    assert await svc.file("video", "0" * 64) is None
    assert TEXT not in json.dumps(index, ensure_ascii=False) and SPOKEN not in json.dumps(
        index, ensure_ascii=False
    )


@pytest.mark.parametrize(
    ("generator", "reason"),
    [
        (DryRunGenerator(audio_track=True), "qc_failed"),  # sound of the generator's own: never kept
        (DryRunGenerator(duration_offset_ms=900), "qc_failed"),  # not the length of the voice line
        (DryRunGenerator(polls_until_done=99), "timeout"),
    ],
)
async def test_a_video_that_fails_its_checks_never_enters_the_index(tmp_path, generator, reason):
    svc = service(tmp_path, voice={"on_prem": FakeTts()}, video={"on_prem": generator})
    await svc.render_voice("on_prem", TEXT, "tr")
    put_plate(tmp_path, "concerned")
    assert await svc.render_video("on_prem", TEXT, "tr", "concerned") == {
        "status": "failed",
        "reason": reason,
    }
    assert not (tmp_path / "mascot" / media.INDEX_NAME).exists()
    assert await svc.file("video", SHA) is None


async def test_a_video_of_another_voice_is_not_this_texts_video(tmp_path):
    svc = service(tmp_path, voice={"on_prem": FakeTts()}, video={"on_prem": DryRunGenerator()})
    await svc.render_voice("on_prem", TEXT, "tr")
    put_plate(tmp_path)
    assert (await svc.render_video("on_prem", TEXT, "tr", "neutral"))["status"] == "done"
    await svc.store.put(SHA, MP3, "ffff000011112222")  # the clip is re-rendered with another voice
    assert await svc.file("video", SHA) is None


# --- the HTTP video interface, against a fake endpoint ------------------------------------------------------


class FakeVideoEndpoint:
    """Speaks the interface of ``mascot/http_generator.py``: submit, poll, download."""

    def __init__(self, *, polls_until_done: int = 2, key: str = "") -> None:
        self.polls_until_done, self.key = polls_until_done, key
        self.submitted: list[httpx.Request] = []
        self.polls = 0
        self.fail_submit: int | None = None
        self.status_body: dict[str, Any] | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.key and request.headers.get("authorization") != f"Bearer {self.key}":
            return httpx.Response(401, json={"error": "a message that must never be passed on"})
        path = request.url.path
        if request.method == "POST" and path == "/v1/lipsync":
            self.submitted.append(request)
            if self.fail_submit:
                return httpx.Response(self.fail_submit, json={"error": "a message"})
            return httpx.Response(202, json={"job_id": "job-1"})
        if path == "/v1/lipsync/job-1":
            self.polls += 1
            if self.status_body is not None:
                return httpx.Response(200, json=self.status_body)
            if self.polls < self.polls_until_done:
                return httpx.Response(200, json={"status": "running"})
            return httpx.Response(200, json={"status": "done", "duration_ms": 1300})
        if path == "/v1/lipsync/job-1/video":
            return httpx.Response(200, content=b"mp4-bytes", headers={"Content-Type": "video/mp4"})
        return httpx.Response(404)


def job(tmp_path: Path) -> MascotJob:
    plate, audio = tmp_path / "plate.mp4", tmp_path / "audio.mp3"
    plate.write_bytes(b"silent-speaking-plate")
    audio.write_bytes(MP3)
    return MascotJob("k" * 64, "neutral", "speaking", plate, audio, sha256_bytes(MP3), 1000)


def generator(endpoint: Any, base: str = VIDEO_BASE, **kwargs: Any) -> HttpVideoGenerator:
    client = httpx.AsyncClient(transport=httpx.MockTransport(endpoint))
    return HttpVideoGenerator(client, base, **{"profile": "on-prem", "spends": False, **kwargs})


async def test_http_generator_submits_plate_and_clip_never_text_and_polls_to_the_video(tmp_path):
    endpoint = FakeVideoEndpoint(key="k-123")
    gen = generator(endpoint, api_key=lambda: "k-123", profile="cloud", spends=True)
    assert (gen.configured, gen.has_key, gen.spends, gen.profile, gen.quote(3.0)) == (
        True,
        True,
        True,
        "cloud",
        0,
    )
    job_id = await gen.submit(job(tmp_path))
    result = await await_result(gen, job_id, sleep_s=0.0)
    assert (result.status, result.video, result.duration_ms, result.audio_track) == (
        "done",
        b"mp4-bytes",
        1300,
        False,
    )
    sent = endpoint.submitted[0]
    assert sent.headers["content-type"].startswith("multipart/form-data")
    assert b"silent-speaking-plate" in sent.content and MP3 in sent.content
    assert b'name="width"' in sent.content and b'name="fps"' in sent.content
    assert b"text" not in sent.content.replace(b"Content-Type", b"").lower().replace(
        b"content-disposition", b""
    )


async def test_http_generator_failures_are_closed_codes(tmp_path):
    endpoint = FakeVideoEndpoint(key="right")
    with pytest.raises(GeneratorError) as refused:
        await generator(endpoint, api_key="wrong").submit(job(tmp_path))
    assert refused.value.code == "rejected"
    for status, code in ((429, "quota"), (500, "bad_response"), (400, "rejected")):
        endpoint = FakeVideoEndpoint()
        endpoint.fail_submit = status
        with pytest.raises(GeneratorError) as failed:
            await generator(endpoint).submit(job(tmp_path))
        assert failed.value.code == code

    def odd_id(request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, json={"job_id": "../../etc"})

    with pytest.raises(GeneratorError) as odd:
        await generator(odd_id).submit(job(tmp_path))
    assert odd.value.code == "bad_response"

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("down")

    with pytest.raises(GeneratorError) as lost:
        await generator(down).submit(job(tmp_path))
    assert lost.value.code == "timeout"
    assert (await generator(down).poll("job-1")).error_code == "timeout"
    with pytest.raises(GeneratorError) as unset:
        await generator(FakeVideoEndpoint(), base="").submit(job(tmp_path))
    assert unset.value.code == "unreachable" and generator(FakeVideoEndpoint(), base="").configured is False

    for body, code in (
        ({"status": "failed", "error_code": "quota"}, "quota"),
        ({"status": "failed", "error_code": "the vendor's own long message"}, "generator_failed"),
        ({"status": "sleeping"}, "bad_response"),
        ({"status": "done"}, "bad_response"),  # no length: the checks could not run
    ):
        endpoint = FakeVideoEndpoint()
        endpoint.status_body = body
        result = await generator(endpoint).poll("job-1")
        assert (result.status, result.error_code) == ("failed", code)
    assert GeneratorError("something else").code == "generator_failed"


async def test_media_service_with_the_http_generator_end_to_end(tmp_path):
    endpoint = FakeVideoEndpoint()
    svc = service(tmp_path, voice={"cloud": FakeTts()}, video={"cloud": generator(endpoint, profile="cloud")})
    await svc.render_voice("cloud", TEXT, "tr")
    put_plate(tmp_path, "warm")
    done = await svc.render_video("cloud", TEXT, "tr", "warm")
    assert done["status"] == "done" and done["bytes"] == len(b"mp4-bytes")
    assert await svc.file("video", SHA) == (b"mp4-bytes", "video/mp4")
    endpoint.fail_submit = 429
    assert await svc.render_video("cloud", TEXT, "tr", "warm") == {"status": "failed", "reason": "quota"}
    assert await svc.render_video("cloud", TEXT, "tr", "sleepy") == {"status": "failed", "reason": "rejected"}


# --- the routes ---------------------------------------------------------------------------------------------


def test_providers_route_reports_presence_only(make_client):
    client = make_client()
    assert client.get("/internal/media/providers").status_code == 401
    assert client.get("/internal/media/providers", headers=METRICS_AUTH).status_code == 403
    body = client.get("/internal/media/providers", headers=AUTH).json()
    # The cloud deployment of the tests: a cloud voice key, no on-prem endpoint, no video provider.
    assert body == {"voice": {"cloud": True, "on_prem": False}, "video": {"cloud": False, "on_prem": False}}
    pod = make_client(
        deployment="onprem",
        elevenlabs_api_key="",
        tts_adapter="http",
        tts_url="http://127.0.0.1:8792/tts",
        mascot_generator_url=VIDEO_BASE,
    )
    assert pod.get("/internal/media/providers", headers=AUTH).json() == {
        "voice": {"cloud": False, "on_prem": True},
        "video": {"cloud": False, "on_prem": True},
    }


def test_the_cloud_video_provider_stays_off_until_a_key_and_a_model_are_configured(make_client, monkeypatch):
    monkeypatch.setattr(Ffmpeg, "available", staticmethod(lambda: True))

    def video(**overrides: Any) -> dict[str, bool]:
        return make_client(**overrides).get("/internal/media/providers", headers=AUTH).json()["video"]

    assert video() == {"cloud": False, "on_prem": False}
    assert video(media_video_cloud_model="vendor/lipsync")["cloud"] is False
    assert video(higgsfield_api_key="kid-1:secret-1")["cloud"] is False
    assert (
        video(higgsfield_api_key="only-one-part", media_video_cloud_model="vendor/lipsync")["cloud"] is False
    )
    assert (
        video(higgsfield_api_key="kid-1:secret-1", media_video_cloud_model="vendor/lipsync")["cloud"] is True
    )


def test_render_route_renders_a_clip_through_the_on_prem_endpoint(make_client, router, tmp_path):
    tts_url = "http://127.0.0.1:8792/tts"
    route = router.post(tts_url).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    client = make_client(deployment="onprem", elevenlabs_api_key="", tts_adapter="http", tts_url=tts_url)
    body = {"kind": "voice", "provider": "on_prem", "text": TEXT, "language": "tr", "quality": "standard"}
    assert client.post("/internal/media/render", json=body).status_code == 401
    # A video quality is no voice quality (owner decision 110).
    wrong = client.post("/internal/media/render", json={**body, "quality": "1080"}, headers=AUTH)
    assert wrong.json() == {"status": "failed", "reason": "rejected"}
    done = client.post("/internal/media/render", json=body, headers=AUTH)
    assert done.status_code == 200 and done.json()["status"] == "done" and done.json()["clip_sha256"] == SHA
    assert json.loads(route.calls[0].request.content) == {
        "text": SPOKEN,
        "language": "tr",
        "voice": "default",
        "format": "mp3",
    }
    assert client.get(f"/internal/media/file/voice/{SHA}", headers=AUTH).content == MP3
    assert client.get(f"/clips/{SHA}.mp3").content == MP3  # the booth plays the same file
    assert client.get(f"/internal/media/file/voice/{'0' * 64}", headers=AUTH).status_code == 404
    assert client.get("/internal/media/file/picture/abc", headers=AUTH).status_code == 404
    cloud = client.post("/internal/media/render", json=body | {"provider": "cloud"}, headers=AUTH)
    assert cloud.json() == {"status": "failed", "reason": "provider_unavailable"}
    video = client.post(
        "/internal/media/render", json=body | {"kind": "video", "quality": "original"}, headers=AUTH
    )
    assert video.json() == {"status": "failed", "reason": "provider_unavailable"}
    other = client.post("/internal/media/render", json=body | {"language": "ru"}, headers=AUTH)
    assert other.json() == {"status": "failed", "reason": "language_unavailable"}
    assert (
        client.post("/internal/media/render", json=body | {"provider": "moon"}, headers=AUTH).status_code
        == 422
    )
    assert client.post("/internal/media/render", json=body | {"rate": 1.2}, headers=AUTH).status_code == 422


def test_render_route_reports_a_provider_failure_as_a_closed_reason(make_client, router):
    router.post("https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG").mock(
        return_value=httpx.Response(429, json={"detail": {"message": "a vendor message"}})
    )
    client = make_client()
    body = {"kind": "voice", "provider": "cloud", "text": TEXT, "language": "tr"}
    assert client.post("/internal/media/render", json=body, headers=AUTH).json() == {
        "status": "failed",
        "reason": "quota",
    }


# --- Vela: the off-screen character voiced on the pod (owner decision 103) ---------------------------------


async def test_vela_is_voiced_only_by_the_on_prem_provider_under_her_own_key(tmp_path):
    cloud, on_prem = FakeTts(), FakeTts()
    svc = service(tmp_path, voice={"cloud": cloud, "on_prem": on_prem})
    done = await svc.speak_offscreen(TEXT, "tr")
    assert done["status"] == "done" and done["fingerprint"] == "abcdef0123456789"
    # Her clip never takes the key of the host's clip of the same text.
    assert done["clip_sha256"] == media.offscreen_key(SHA) != SHA
    assert await svc.store.get(SHA) is None and await svc.store.is_session(done["clip_sha256"]) is True
    assert cloud.requests == [] and on_prem.requests[0]["text"] == SPOKEN
    # Without an on-prem voice she is not voiced at all: never the cloud voice in her place.
    only_cloud = service(tmp_path, voice={"cloud": FakeTts()})
    assert await only_cloud.speak_offscreen(TEXT, "tr") == {
        "status": "failed",
        "reason": "provider_unavailable",
    }


def test_tts_route_speaks_as_vela_only_on_prem(make_client, router):
    router.post("https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG").mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    client = make_client()  # the cloud deployment of the tests: no on-prem voice
    resp = client.post("/tts", json={"text_tr": "Özetiniz.", "speaker": "vela"}, headers=AUTH)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "vela_voice_unavailable"
    viva = client.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH)
    assert viva.status_code == 200 and viva.json()["speaker"] == "viva"


def test_on_the_pod_a_line_with_no_clip_and_no_speaker_named_is_velas(make_client, router):
    """Owner addendum 2026-12-22, item 7: the booth's own fixed texts reach /tts with no speaker (its BFF).
    On the pod with an on-prem voice such a line has no pre-rendered clip, so Vela says it in her voice."""
    tts_url = "http://127.0.0.1:8792/tts"
    route = router.post(tts_url).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    client = make_client(deployment="onprem", elevenlabs_api_key="", tts_adapter="http", tts_url=tts_url)
    said = client.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH)
    assert said.status_code == 200 and said.json()["speaker"] == "vela"
    assert route.called
    # The host's voice is still asked by name where it exists (here it does not: no cloud key).
    viva = client.post("/tts", json={"text_tr": "Özetiniz.", "speaker": "viva"}, headers=AUTH)
    assert viva.status_code != 200 or viva.json()["speaker"] == "viva"


# --- offline clip kits (the pod has no internet) ----------------------------------------------------------


async def test_an_offline_clip_is_stored_under_its_clip_key_and_only_as_an_mp3(tmp_path):
    svc = service(tmp_path)
    assert (await svc.import_voice(SHA, b"not audio", "008b12e1c85864c4"))["reason"] == "bad_response"
    assert (await svc.import_voice(SHA, MP3, ""))["reason"] == "bad_response"
    done = await svc.import_voice(SHA, MP3, "008b12e1c85864c4")
    assert done["status"] == "done" and done["clip_sha256"] == SHA and done["bytes"] == len(MP3)
    assert done["audio_sha256"] == sha256_bytes(MP3) and done["duration_ms"] == 1000
    assert await svc.store.get(SHA) == MP3 and await svc.store.fingerprint(SHA) == "008b12e1c85864c4"
    assert (await svc.file("voice", SHA)) == (MP3, "audio/mpeg")


async def test_an_offline_video_needs_the_clip_and_its_length_and_enters_the_index(tmp_path):
    svc = service(tmp_path)
    video = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
    assert (await svc.import_video(SHA, "tr", video, 1300, "neutral"))["reason"] == "no_voice_clip"
    await svc.import_voice(SHA, MP3, "008b12e1c85864c4")
    assert (await svc.import_video(SHA, "tr", b"not a video", 1300, "neutral"))["reason"] == "bad_response"
    assert (await svc.import_video(SHA, "tr", video, 5000, "neutral"))["reason"] == "qc_failed"
    done = await svc.import_video(SHA, "tr", video, 1300, "neutral")
    assert done["status"] == "done" and done["audio_sha256"] == sha256_bytes(MP3)
    index = manifest.load_index(tmp_path / "mascot" / media.INDEX_NAME, REV)
    (entry,) = index["clips"].values()
    assert entry["text_sha256"] == SHA and entry["generator_profile"] == "offline-kit"
    assert (await svc.file("video", SHA)) is not None


# --- the pod's shipped clips are Viva's (owner decision 103) ----------------------------------------------

HEARING = "Sizi biraz uzaktan duyuyorum, biraz daha yaklaşır mısınız?"


def _pod_with_pack(make_client, tmp_path, entries):
    """A pod whose clip folder is a media pack's ``clips`` (flat <sha>.mp3, no voice side files) and whose
    clip manifest says who speaks each."""
    folder = tmp_path / "media" / "clips"
    folder.mkdir(parents=True)
    for sha in entries:
        (folder / f"{sha}.mp3").write_bytes(MP3 + sha[:4].encode())
    manifest = tmp_path / "media" / "clips-manifest.json"
    manifest.write_text(json.dumps(entries), encoding="utf-8")
    return make_client(
        deployment="onprem",
        elevenlabs_api_key="",
        tts_adapter="http",
        tts_url="http://127.0.0.1:8792/tts",
        clip_fs_root=str(folder),
        clips_manifest=str(manifest),
    )


def test_on_the_pod_a_hearing_line_with_no_speaker_plays_vivas_pack_clip(make_client, router, tmp_path):
    vela = router.post("http://127.0.0.1:8792/tts").mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    sha = clip_key(spoken_double(HEARING))
    client = _pod_with_pack(make_client, tmp_path, {sha: {"object_key": f"{sha}.mp3", "speaker": "viva"}})
    said = client.post("/tts", json={"text_tr": HEARING}, headers=AUTH)
    assert said.status_code == 200
    assert said.json() == {"clip_url": f"/api/v1/clips/{sha}.mp3", "speaker": "viva"}
    assert not vela.called  # never Vela's voice for a line Viva has a clip of
    # Viva named: the same clip; and the clip is served from the pack's flat folder, as a static clip.
    assert (
        client.post("/tts", json={"text_tr": HEARING, "speaker": "viva"}, headers=AUTH).json()["speaker"]
        == "viva"
    )
    clip = client.get(f"/clips/{sha}.mp3")
    assert clip.status_code == 200 and clip.content == MP3 + sha[:4].encode()
    assert clip.headers["cache-control"] != "private, no-store"
    # A line with no clip of hers is still Vela's.
    other = client.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH)
    assert other.json()["speaker"] == "vela" and vela.called


def test_on_the_pod_a_shipped_clip_of_another_speaker_is_not_vivas(make_client, router, tmp_path):
    router.post("http://127.0.0.1:8792/tts").mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    sha = clip_key(spoken_double(HEARING))
    client = _pod_with_pack(make_client, tmp_path, {sha: {"object_key": f"{sha}.mp3", "speaker": "vida"}})
    assert client.post("/tts", json={"text_tr": HEARING}, headers=AUTH).json()["speaker"] == "vela"


async def test_a_flat_clip_folder_is_read_whatever_the_prefix(tmp_path):
    sha = "a" * 64
    (tmp_path / f"{sha}.mp3").write_bytes(MP3)
    store = FsClipStore(
        tmp_path
    )  # default prefix "clips/": the pod's ONVIZIT_CLIP_FS_ROOT is the flat folder
    assert await store.get(sha) == MP3 and await store.exists(sha) and await store.shipped(sha)
    # What this store writes still goes under its prefix, and a session clip is never "shipped".
    await store.put("b" * 64, MP3, "fp", session=True)
    assert (tmp_path / "clips" / f"{'b' * 64}.mp3").is_file()
    assert not await store.shipped("b" * 64) and await store.is_session("b" * 64)
    assert not await store.shipped("c" * 64)


def test_on_the_pod_vivas_live_line_is_said_in_her_own_on_prem_voice(make_client, router):
    """Owner decision 183: on the pod a host line with no clip (the read-back, a live line of hers) is said by
    her own female on-prem voice where one is set (speaker viva: her mouth moves with it); without one it is
    Vela's, as before. A line named Vela's stays in Vela's voice."""
    tts_url = "http://127.0.0.1:8792/tts"
    route = router.post(tts_url).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    client = make_client(
        deployment="onprem",
        elevenlabs_api_key="",
        tts_adapter="http",
        tts_url=tts_url,
        tts_voice_viva="viva-f",
    )
    said = client.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH)
    assert said.status_code == 200 and said.json()["speaker"] == "viva"
    assert json.loads(route.calls[-1].request.content)["voice"] == "viva-f"
    vela = client.post("/tts", json={"text_tr": "Özetiniz.", "speaker": "vela"}, headers=AUTH)
    assert vela.json()["speaker"] == "vela"
    assert json.loads(route.calls[-1].request.content)["voice"] != "viva-f"
    # Her live clip and Vela's of the same text are kept apart.
    assert said.json()["clip_url"].split("?")[0] != vela.json()["clip_url"].split("?")[0]
    # No voice of hers set: the line is Vela's.
    plain = make_client(deployment="onprem", elevenlabs_api_key="", tts_adapter="http", tts_url=tts_url)
    assert plain.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH).json()["speaker"] == "vela"


def test_a_male_voice_set_for_viva_on_the_pod_is_refused(make_client, router):
    """Owner decisions 164 and 183: Viva is female; a voice the pod lists as male (``voices.on_prem_sexes``)
    set as her on-prem voice is never used for her. Asked for Viva by name the line is refused; with no
    speaker named it is Vela's, in Vela's voice."""
    tts_url = "http://127.0.0.1:8792/tts"
    route = router.post(tts_url).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    client = make_client(deployment="onprem", elevenlabs_api_key="", tts_adapter="http", tts_url=tts_url)
    characters = client.app.state.services.characters
    characters.apply({"voices.on_prem_sexes": {"erkek-1": "male"}, "voices.viva.on_prem_voice": "erkek-1"})
    with pytest.raises(VoiceSexError):
        characters.viva_on_prem()
    refused = client.post("/tts", json={"text_tr": "Özetiniz.", "speaker": "viva"}, headers=AUTH)
    assert refused.status_code == 503 and refused.json()["error"]["code"] == "viva_voice_unavailable"
    unnamed = client.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH)
    assert unnamed.status_code == 200 and unnamed.json()["speaker"] == "vela"
    assert all(json.loads(c.request.content)["voice"] != "erkek-1" for c in route.calls)
    # A female voice listed for her is hers.
    characters.apply({"voices.on_prem_sexes": {"kadin-1": "female"}, "voices.viva.on_prem_voice": "kadin-1"})
    said = client.post("/tts", json={"text_tr": "Özetiniz."}, headers=AUTH)
    assert (
        said.json()["speaker"] == "viva" and json.loads(route.calls[-1].request.content)["voice"] == "kadin-1"
    )


def test_vivas_on_prem_voice_is_a_runtime_setting():
    from types import SimpleNamespace

    from onvizit_inference.runtime_settings import KEYS, apply_settings

    assert "voices.viva.on_prem_voice" in KEYS
    live = SimpleNamespace(voice="default", viva_voice="", fmt="mp3", deadline_ms=1000)
    gateway = SimpleNamespace(
        set_max_parallel=lambda *_: None,
        set_background_reserve=lambda *_: None,
        set_queue_timeouts=lambda **_: None,
    )
    apply_settings(
        {"voices.viva.on_prem_voice": "viva-f"}, gateway=gateway, relay=SimpleNamespace(), live=live
    )
    assert live.viva_voice == "viva-f"


def test_velas_cloud_clip_plays_on_the_cloud_and_the_pod_keeps_her_live_voice(make_client, router, tmp_path):
    """Owner decision 181: a shipped cloud clip of Vela's line, under her own key, is played on the cloud
    profile; on the pod she stays the on-prem live voice (decision 103), whatever clips are there."""
    from onvizit_inference.hashing import clip_key

    text = "Şimdi sorumuza dönelim."
    hers, vivas = clip_key(spoken_double(text), "tr", "vela"), clip_key(spoken_double(text))
    folder = tmp_path / "shipped"
    folder.mkdir()
    (folder / f"{hers}.mp3").write_bytes(MP3 + b"vela")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({hers: {"object_key": f"{hers}.mp3", "speaker": "vela", "provider": "cloud"}})
    )
    cloud = make_client(clip_fs_root=str(folder), clips_manifest=str(manifest))
    said = cloud.post("/tts", json={"text_tr": text, "speaker": "vela"}, headers=AUTH)
    assert said.status_code == 200 and said.json() == {
        "clip_url": f"/api/v1/clips/{hers}.mp3",
        "speaker": "vela",
    }
    assert cloud.get(f"/clips/{hers}.mp3").content == MP3 + b"vela"
    assert hers != vivas  # never the host's key
    tts_url = "http://127.0.0.1:8792/tts"
    live = router.post(tts_url).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    pod = make_client(
        deployment="onprem", elevenlabs_api_key="", tts_adapter="http", tts_url=tts_url,
        clip_fs_root=str(folder), clips_manifest=str(manifest),
    )  # fmt: skip
    on_pod = pod.post("/tts", json={"text_tr": text, "speaker": "vela"}, headers=AUTH)
    assert on_pod.json()["speaker"] == "vela" and live.called
    assert not on_pod.json()["clip_url"].startswith(f"/api/v1/clips/{hers}.mp3")
