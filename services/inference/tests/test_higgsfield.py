"""The cloud video provider adapter (mascot/higgsfield.py) against a fake of the provider's public API:
upload, submit, poll, download; closed error codes; no text and no key in anything kept."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_inference.egress import EgressPolicy, guarded_client
from onvizit_inference.mascot.generator import MascotJob
from onvizit_inference.mascot.higgsfield import CLOUD_DEFAULTS, CREDITS_PER_LINE, Ffmpeg, HiggsfieldLipSync
from onvizit_inference.mascot.http_generator import GeneratorError

BASE = "https://api.higgsfield.ai"
STORE = "https://uploads.example-store.test"
CDN = "https://cdn.example-cdn.test"
KEY = "kid-1:secret-1"
MODEL = "vendor/lipsync/v1"


class Tool:
    def __init__(self) -> None:
        self.wav: list[bytes] = []

    async def to_wav(self, mp3: bytes) -> bytes:
        self.wav.append(mp3)
        return b"RIFF" + mp3

    async def finish(self, mp4: bytes) -> tuple[bytes, int]:
        return b"silent:" + mp4, 1800


def job(tmp_path: Path) -> MascotJob:
    plate, audio = tmp_path / "plate.mp4", tmp_path / "audio.mp3"
    plate.write_bytes(b"PLATE")
    audio.write_bytes(b"ID3AUDIO")
    return MascotJob("vk-" + "a" * 70, "neutral", "speaking", plate, audio, "f" * 64, 1500)


@pytest.fixture
def policy() -> EgressPolicy:
    return EgressPolicy({"api.higgsfield.ai"})


def adapter(policy: EgressPolicy, client: httpx.AsyncClient, **kw) -> HiggsfieldLipSync:
    settings = {**CLOUD_DEFAULTS, "media.video.cloud_model": kw.get("model", MODEL), **kw.get("settings", {})}
    return HiggsfieldLipSync(
        client,
        policy,
        api_key=kw.get("key", KEY),
        settings=settings,
        tool=kw.get("tool", Tool()),
        tool_available=lambda: True,
    )


def upload_routes(router: respx.MockRouter) -> respx.Route:
    counter = iter(range(10))

    def made(request: httpx.Request) -> httpx.Response:
        n = next(counter)
        return httpx.Response(
            200,
            json={
                "public_url": f"{STORE}/public/{n}",
                "upload_url": f"{STORE}/put/{n}",
                "content_type": "x",
                "upload_headers": {"Content-Type": "x", "x-amz-tagging": "t"},
            },
        )

    router.put(url__startswith=f"{STORE}/put/").mock(return_value=httpx.Response(200))
    return router.post(f"{BASE}/files/generate-upload-url").mock(side_effect=made)


async def test_a_line_is_uploaded_submitted_polled_and_downloaded(router, policy, tmp_path):
    made = upload_routes(router)
    submit = router.post(f"{BASE}/{MODEL}").mock(
        return_value=httpx.Response(200, json={"status": "queued", "request_id": "req-1", "status_url": "x"})
    )
    status = router.get(f"{BASE}/requests/req-1/status").mock(
        side_effect=[
            httpx.Response(200, json={"status": "in_progress"}),
            httpx.Response(200, json={"status": "completed", "video": {"url": f"{CDN}/v.mp4"}}),
        ]
    )
    router.get(f"{CDN}/v.mp4").mock(return_value=httpx.Response(200, content=b"MP4"))
    tool = Tool()
    async with guarded_client(policy) as client:
        gen = adapter(policy, client, tool=tool)
        assert gen.ready and gen.quote(3.0) == CREDITS_PER_LINE == 18.48
        request_id = await gen.submit(job(tmp_path))
        assert request_id == "req-1"
        assert (await gen.poll(request_id)).status == "running"
        done = await gen.poll(request_id)
    assert (done.status, done.video, done.duration_ms, done.audio_track) == (
        "done",
        b"silent:MP4",
        1800,
        False,
    )
    assert [r.request.headers["authorization"] for r in made.calls] == [f"Key {KEY}"] * 2
    assert [r.request.read() for r in made.calls] == [
        b'{"content_type":"video/mp4"}',
        b'{"content_type":"audio/wav"}',
    ]
    put = [c.request for c in router.calls if c.request.method == "PUT"]
    assert all("authorization" not in r.headers and r.headers["x-amz-tagging"] == "t" for r in put)
    assert put[1].read() == b"RIFFID3AUDIO" and tool.wav == [b"ID3AUDIO"]
    sent = submit.calls[0].request
    assert json.loads(sent.read()) == {
        "video_url": f"{STORE}/public/0",
        "audio_url": f"{STORE}/public/1",
        "sync_mode": "bounce",
    }
    assert len(sent.headers["idempotency-key"]) == 64
    assert status.call_count == 2
    assert {"uploads.example-store.test", "cdn.example-cdn.test"} <= policy.hosts


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ({"status": "failed"}, "generator_failed"),
        ({"status": "nsfw"}, "rejected"),
        ({"status": "canceled"}, "generator_failed"),
        ({"status": "strange"}, "bad_response"),
        ({"status": "completed", "video": {"url": "http://plain.test/v.mp4"}}, "bad_response"),
        ({"status": "completed"}, "bad_response"),
    ],
)
async def test_poll_answers_are_closed(router, policy, answer, code):
    router.get(f"{BASE}/requests/req-2/status").mock(return_value=httpx.Response(200, json=answer))
    async with guarded_client(policy) as client:
        result = await adapter(policy, client).poll("req-2")
    assert (result.status, result.error_code) == ("failed", code)


@pytest.mark.parametrize(("status", "code"), [(401, "rejected"), (429, "quota"), (500, "bad_response")])
async def test_refusals_on_submit_are_closed(router, policy, tmp_path, status, code):
    router.post(f"{BASE}/files/generate-upload-url").mock(
        return_value=httpx.Response(status, text="secret body")
    )
    async with guarded_client(policy) as client:
        with pytest.raises(GeneratorError) as raised:
            await adapter(policy, client).submit(job(tmp_path))
    assert raised.value.code == code and "secret body" not in str(raised.value)


async def test_off_without_a_paired_key_or_a_model(policy, tmp_path):
    async with guarded_client(policy) as client:
        assert not adapter(policy, client, key="one-part").ready
        assert not adapter(policy, client, model="").ready
        assert not adapter(policy, client, model="../escape").ready
        with pytest.raises(GeneratorError):
            await adapter(policy, client, model="").submit(job(tmp_path))


async def test_health_reads_a_request_that_does_not_exist(router, policy):
    route = router.get(url__regex=rf"{BASE}/requests/0+-0+-0+-0+-0+/status")
    async with guarded_client(policy) as client:
        gen = adapter(policy, client)
        route.mock(return_value=httpx.Response(404))
        assert await gen.health() == (True, None)
        route.mock(return_value=httpx.Response(401))
        assert await gen.health() == (False, "unauthorized")
        assert await adapter(policy, client, key="").health() == (False, "not_configured")
        # Owner decision 112: with no model path the probe checks the key and says the path is unknown.
        route.mock(return_value=httpx.Response(404))
        assert await adapter(policy, client, model="").health() == (False, "model_unknown")
        route.mock(return_value=httpx.Response(403))
        assert await adapter(policy, client, model="").health() == (False, "unauthorized")
    assert all(c.request.method == "GET" for c in router.calls)  # nothing submitted, nothing spent


async def test_the_model_its_input_names_and_sync_mode_follow_the_live_settings(router, policy, tmp_path):
    """Owner decision 112: sync_so takes input_video / input_audio and a sync_mode; set in the panel."""
    upload_routes(router)
    submit = router.post(f"{BASE}/sync_so").mock(
        return_value=httpx.Response(200, json={"status": "queued", "request_id": "req-9"})
    )
    live = {
        **CLOUD_DEFAULTS,
        "media.video.cloud_model": "vendor/other",
        "media.video.cloud_sync_mode": "loop",
    }
    async with guarded_client(policy) as client:
        gen = HiggsfieldLipSync(
            client, policy, api_key=KEY, settings=live, tool=Tool(), tool_available=lambda: True
        )
        live |= {
            "media.video.cloud_model": "sync_so",
            "media.video.cloud_video_input": "input_video",
            "media.video.cloud_audio_input": "input_audio",
            "media.video.cloud_sync_mode": "remap",
        }
        assert await gen.submit(job(tmp_path)) == "req-9"
        assert json.loads(submit.calls[0].request.read()) == {
            "input_video": f"{STORE}/public/0",
            "input_audio": f"{STORE}/public/1",
            "sync_mode": "remap",
        }


async def test_bad_input_settings_fall_back_or_refuse(router, policy, tmp_path):
    upload_routes(router)
    submit = router.post(f"{BASE}/{MODEL}").mock(
        return_value=httpx.Response(200, json={"status": "queued", "request_id": "req-3"})
    )
    odd = {"media.video.cloud_video_input": "Bad Name!", "media.video.cloud_sync_mode": "sideways"}
    async with guarded_client(policy) as client:
        await adapter(policy, client, settings=odd).submit(job(tmp_path))
        same = {"media.video.cloud_video_input": "media", "media.video.cloud_audio_input": "media"}
        with pytest.raises(GeneratorError):
            await adapter(policy, client, settings=same).submit(job(tmp_path))
    body = json.loads(submit.calls[0].request.read())
    assert set(body) == {"video_url", "audio_url", "sync_mode"} and body["sync_mode"] == "bounce"


@pytest.mark.skipif(not Ffmpeg.available(), reason="ffmpeg not installed")
async def test_ffmpeg_drops_the_sound_and_holds_the_last_frame(tmp_path):
    import asyncio

    src = tmp_path / "in.mp4"
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=white:s=64x64:d=1", "-f", "lavfi",
        "-i", "sine=d=1", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src),
    )  # fmt: skip
    assert await proc.wait() == 0
    data, ms = await Ffmpeg().finish(src.read_bytes())
    assert 1200 <= ms <= 1400
    out = tmp_path / "out.mp4"
    out.write_bytes(data)
    probe = await asyncio.create_subprocess_exec(
        "ffprobe", "-v", "error", "-select_streams", "a",
        "-show_entries", "stream=index", "-of", "csv", str(out),
        stdout=asyncio.subprocess.PIPE,
    )  # fmt: skip
    assert (await probe.communicate())[0].strip() == b""
