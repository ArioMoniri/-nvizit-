"""Owner decision 110: masters at the best quality the provider allows, next to the booth's playback copy.

Everything runs against fakes: no provider is called and nothing is spent. A "transcoder" fake stands in
for ffmpeg where a master is not already the playback MP3.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_inference import clipbuild, media
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.mascot import manifest
from onvizit_inference.mascot.generator import DryRunGenerator, MascotJob, MascotResult
from onvizit_inference.media import MediaService, VideoProvider, VoiceProvider
from onvizit_inference.metrics import Metrics
from onvizit_inference.voice import quality
from onvizit_inference.voice.adapters.base import AdapterHealth, TtsAudio
from onvizit_inference.voice.storage import FsClipStore
from onvizit_inference.voice.tts import ClipService, ElevenLabsTts, TtsError, Voice

from tests.conftest import FIXTURES, spoken_double
from tests.test_clipbuild import TTS, args_for, settings_for
from tests.test_media import MP3, REV, SHA, SPOKEN, TEXT, put_plate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_manifest

PCM = b"\x01\x00" * 4410  # 0.1 s of 16-bit mono at 44.1 kHz, as the provider sends raw PCM
PLAYBACK = b"ID3" + b"\x11" * 997  # what the fake transcoder makes of a master


async def to_playback(master: bytes) -> bytes:
    assert master[:4] == b"RIFF"  # raw PCM was kept as a WAV file
    return PLAYBACK


# --- quality helpers --------------------------------------------------------------------------------------


def test_formats_qualities_and_the_ladder():
    formats = quality.parse_formats(quality.DEFAULT_FORMATS)
    assert formats == {"standard": "mp3_44100_128", "high": "mp3_44100_192", "studio": "pcm_44100"}
    assert quality.ladder("studio", formats) == ["pcm_44100", "mp3_44100_192", "mp3_44100_128"]
    assert quality.ladder("standard", formats) == ["mp3_44100_128"]
    assert quality.describe("mp3_44100_192") == quality.Format("mp3_44100_192", "mp3", 44100, 192000)
    assert quality.describe("pcm_44100").ext == "wav"
    for bad in ("opus_48000_64", "mp3_44100", "pcm_44100_128", ""):
        with pytest.raises(ValueError):
            quality.describe(bad)
    with pytest.raises(ValueError):
        quality.parse_formats("standard=mp3_44100_128")  # every quality needs a format
    with pytest.raises(ValueError):
        quality.ladder("ultra", formats)
    assert [quality.achieved(quality.describe(f)) for f in formats.values()] == ["standard", "high", "studio"]


def test_master_records_are_checked():
    good = quality.Master(MP3, quality.describe("mp3_44100_128")).entry(f"{SHA}.mp3")
    assert quality.master_problems(None) == [] and quality.master_problems(good) == []
    assert quality.master_problems({**good, "bitrate": 192000}) == [
        "master: sample rate or bitrate does not match its format"
    ]
    assert quality.master_problems({"object_key": "x"}) == ["master: not a master record"]
    assert "master: bad sha256" in quality.master_problems({**good, "sha256": "zz"})


async def test_the_provider_steps_down_to_the_best_format_the_account_allows():
    voice = Voice("NNn9dv8zq2kUo7d3JSGG", "eleven_v4")
    async with httpx.AsyncClient() as client:
        tts = ElevenLabsTts(client, "https://api.elevenlabs.io", "proxy-injected")
        with respx.mock() as router:

            def answer(request: httpx.Request) -> httpx.Response:
                fmt = request.url.params["output_format"]
                if fmt == "pcm_44100":
                    return httpx.Response(403)  # a tier below Pro: refused, no charge
                return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})

            route = router.post(TTS).mock(side_effect=answer)
            got = await tts.synthesize_best("metin", voice, "tr", ["pcm_44100", "mp3_44100_192"])
            assert got == (MP3, "mp3_44100_192")
            assert [c.request.url.params["output_format"] for c in route.calls] == [
                "pcm_44100",
                "mp3_44100_192",
            ]
            route.mock(return_value=httpx.Response(401))
            with pytest.raises(TtsError):  # a refused key is not stepped around
                await tts.synthesize_best("metin", voice, "tr", ["pcm_44100", "mp3_44100_192"])
            assert route.call_count == 3


# --- the clip build ---------------------------------------------------------------------------------------


async def test_clip_build_keeps_a_studio_master_next_to_the_playback_copy(tmp_path):
    store = FsClipStore(tmp_path / "store")
    settings = settings_for(tmp_path, "standard")
    manifest_path = tmp_path / "manifest.json"
    with respx.mock() as router:
        mp3 = httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        router.post(TTS).mock(return_value=mp3)
        assert (
            await clipbuild.run(args_for(tmp_path, "--yes"), settings, spoken=spoken_double, store=store) == 0
        )
        standard = json.loads(manifest_path.read_text())
        assert all(e["master"]["object_key"] == e["object_key"] for e in standard.values())
        # The same texts again at studio quality: --upgrade re-renders them, same text and voice.
        route = router.post(TTS).mock(
            return_value=httpx.Response(200, content=PCM, headers={"content-type": "audio/pcm"})
        )
        args = args_for(tmp_path, "--yes", "--quality", "studio", "--upgrade")
        assert (
            await clipbuild.run(args, settings, spoken=spoken_double, store=store, to_playback=to_playback)
            == 0
        )
        n = len(standard)  # one route: its calls count both passes
        assert route.call_count == 2 * n
        assert {c.request.url.params["output_format"] for c in route.calls[n:]} == {"pcm_44100"}
        # Up to date now: nothing more to render.
        assert (
            await clipbuild.run(args, settings, spoken=spoken_double, store=store, to_playback=to_playback)
            == 0
        )
        assert route.call_count == 2 * n
    studio = json.loads(manifest_path.read_text())
    sha = clip_key(spoken_double("1 günden az"))
    entry = studio[sha]
    assert entry["audio_sha256"] == sha256_bytes(PLAYBACK) and await store.get(sha) == PLAYBACK
    master = entry["master"]
    assert master["format"] == "pcm_44100" and master["sample_rate"] == 44100 and master["bitrate"] is None
    assert master["object_key"].startswith(f"masters/{sha}.") and master["object_key"].endswith(".wav")
    assert await store.get_master(master["object_key"]) == quality.pcm16_wav(PCM, 44100)
    assert entry["settings_sha"] == standard[sha]["settings_sha"]  # the playback voice is unchanged
    kwargs = {"voice_id": "NNn9dv8zq2kUo7d3JSGG", "model_id": "eleven_v4", "store": store}
    assert await verify_manifest.verify(FIXTURES / "packs", manifest_path, [], spoken_double, **kwargs) == []
    # A master that no longer matches its hash is caught; a missing master (null) is fine.
    (tmp_path / "store" / "clips" / master["object_key"]).write_bytes(b"other")
    studio[next(k for k in studio if k != sha)]["master"] = None
    manifest_path.write_text(json.dumps(studio))
    problems = await verify_manifest.verify(FIXTURES / "packs", manifest_path, [], spoken_double, **kwargs)
    assert problems == [f"{sha[:12]}: stored master does not match manifest"]


def test_the_shipped_clips_have_a_master_field():
    shipped = clipbuild.load_manifest(clipbuild.repo_root() / "content" / "clips" / "manifest.json")
    assert shipped and all("master" in e for e in shipped.values())
    assert all(quality.master_problems(e["master"]) == [] for e in shipped.values())


# --- the catalogue's regeneration -------------------------------------------------------------------------


class StudioTts:
    """A cloud adapter that offers its best quality (``master``), like the ElevenLabs adapter."""

    name = "fake-cloud"

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.pcm = PCM

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        return TtsAudio(data=MP3, mime="audio/mpeg", fingerprint="abcdef0123456789")

    async def master(self, text: str, *, language: str, voice: str, quality_name: str):
        self.calls.append(quality_name)
        if quality_name == "standard":
            return quality.Master(MP3, quality.describe("mp3_44100_128")), "abcdef0123456789"
        wav = quality.as_file(self.pcm, quality.describe("pcm_44100"))
        return quality.Master(wav, quality.describe("pcm_44100")), "abcdef0123456789"

    async def health(self) -> AdapterHealth:
        return AdapterHealth(ok=True, latency_ms=0)


def service(tmp_path: Path, tts, generator=None, **extra) -> MediaService:
    store = FsClipStore(tmp_path / "clips")
    return MediaService(
        ClipService(None, store, spoken_double, Metrics()),  # type: ignore[arg-type]
        store,
        voice={"cloud": VoiceProvider(tts)},
        video={"cloud": VideoProvider(generator)} if generator else {},
        video_root=tmp_path / "mascot",
        character_rev=REV,
        poll_sleep_s=0.0,
        max_polls=5,
        to_playback=to_playback,
        **extra,
    )


async def test_a_higher_quality_regeneration_replaces_both_copies_and_drops_the_old_master(tmp_path):
    tts = StudioTts()
    svc = service(tmp_path, tts)
    first = await svc.render_voice("cloud", TEXT, "tr", "standard")
    assert first["quality"] == "standard" and first["master"]["object_key"] == f"{SHA}.mp3"
    studio = await svc.render_voice("cloud", TEXT, "tr")  # the service's default: studio
    assert tts.calls == ["standard", "studio"]
    assert studio["quality"] == "studio" and studio["audio_sha256"] == sha256_bytes(PLAYBACK)
    assert await svc.store.get(SHA) == PLAYBACK
    assert await svc.store.list_masters(SHA) == [studio["master"]["object_key"]]
    tts.pcm = b"\x02\x00" * 4410  # another take: a new master name, the old one removed
    again = await svc.render_voice("cloud", TEXT, "tr", "studio")
    assert again["master"]["object_key"] != studio["master"]["object_key"]
    assert await svc.store.list_masters(SHA) == [again["master"]["object_key"]]


async def test_the_old_pair_stays_when_the_new_master_does_not_verify(tmp_path):
    svc = service(tmp_path, StudioTts())
    await svc.render_voice("cloud", TEXT, "tr", "standard")

    async def lost(name: str) -> bytes | None:
        return None  # the new master did not read back

    svc.store.get_master = lost  # type: ignore[method-assign]
    assert await svc.render_voice("cloud", TEXT, "tr", "studio") == {
        "status": "failed",
        "reason": "qc_failed",
    }
    assert await svc.store.get(SHA) == MP3 and await svc.store.list_masters(SHA) == []


async def test_a_regenerated_voice_retires_the_lip_sync_video_made_from_the_old_one(tmp_path):
    lines = tmp_path / "booth" / "lines"
    lines.mkdir(parents=True)
    other = "f" * 64
    (lines / "index.json").write_text(
        json.dumps(
            {
                "schema": 1,
                "lines": {
                    SHA: {"duration_ms": 1300, "audio_sha256": sha256_bytes(MP3)},
                    other: {"duration_ms": 900, "audio_sha256": "a" * 64},
                },
            }
        )
    )
    generator = DryRunGenerator()
    svc = service(tmp_path, StudioTts(), generator, booth_lines=lines)
    await svc.render_voice("cloud", TEXT, "tr", "standard")  # the same audio: the video still matches
    assert SHA in json.loads((lines / "index.json").read_text())["lines"]
    put_plate(tmp_path)
    assert (await svc.render_video("cloud", TEXT, "tr", "neutral"))["status"] == "done"
    assert (await svc.file("video", SHA)) is not None
    await svc.render_voice("cloud", TEXT, "tr", "studio")
    booth = json.loads((lines / "index.json").read_text())
    assert SHA not in booth["lines"] and booth["stale"][SHA]["audio_sha256"] == sha256_bytes(MP3)
    assert other in booth["lines"]  # other lines are left alone
    # The pod's own video was made from the old audio: not handed out any more.
    assert await svc.file("video", SHA) is None
    assert media.retire_line_video(tmp_path / "nowhere", SHA, "0" * 64) is False


@dataclasses.dataclass
class Download(DryRunGenerator):
    """A generator that hands back the provider's own download next to the finished file."""

    async def poll(self, job_id: str) -> MascotResult:
        result = await super().poll(job_id)
        if result.status != "done":
            return result
        return dataclasses.replace(result, original=b"provider-original-1080p" + job_id.encode())


@pytest.mark.parametrize("chosen", ["720", "1080", "original"])
async def test_a_video_keeps_the_chosen_master_next_to_the_booths_copy(tmp_path, chosen):
    scaled: list[int] = []

    async def scale(data: bytes, width: int) -> bytes:
        scaled.append(width)
        return b"scaled-" + data

    svc = service(tmp_path, StudioTts(), Download(), scale_video=scale)
    await svc.render_voice("cloud", TEXT, "tr", "standard")
    put_plate(tmp_path)
    done = await svc.render_video("cloud", TEXT, "tr", "neutral", chosen)
    assert done["status"] == "done" and done["quality"] == chosen
    index = manifest.load_index(tmp_path / "mascot" / media.INDEX_NAME, REV)
    assert manifest.validate_index(index) == []
    (entry,) = index["clips"].values()
    master = entry["master"]
    assert master == done["master"] and master["format"] == chosen
    stored = (tmp_path / "mascot" / master["object_key"]).read_bytes()
    assert sha256_bytes(stored) == master["sha256"]
    if chosen == "720":
        assert master["object_key"] == entry["object_key"]  # the booth's copy is the master
    else:
        assert "/masters/" in master["object_key"] and stored.startswith(
            b"scaled-provider" if chosen == "1080" else b"provider"
        )
    assert scaled == ([1080] if chosen == "1080" else [])
    assert SPOKEN not in json.dumps(index, ensure_ascii=False)


def test_a_master_in_the_index_is_checked():
    job = MascotJob("k", "neutral", "speaking", Path("p"), Path("a"), "a" * 64, 1000)
    assert job.width == 720  # the booth's copy
    key, entry = manifest.make_entry(
        audio_sha256="a" * 64,
        video=b"v",
        duration_ms=1300,
        generator_profile="cloud",
        text_sha256=SHA,
        language="tr",
        voice_fingerprint="abcdef0123456789",
        rate=1.0,
        state="speaking",
        expression="neutral",
        character_rev=REV,
    )
    index = manifest.empty_index(REV)
    index["clips"][key] = {**entry, "master": {"object_key": "x", "sha256": "1", "format": "4k", "bytes": 0}}
    assert len(manifest.validate_index(index)) == 4
    index["clips"][key]["master"] = None
    assert manifest.validate_index(index) == []
