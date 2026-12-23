"""Owner decision 164: both voice generators give each character a voice of the character's sex (Viva female,
Vida male; decision 172: Vela female), and refuse a voice of the other sex."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import respx
from onvizit_inference import clipbuild
from onvizit_inference.config import Settings
from onvizit_inference.media import MediaService, VoiceProvider
from onvizit_inference.metrics import Metrics
from onvizit_inference.runtime_settings import KEYS, apply_settings
from onvizit_inference.voice.adapters.base import AdapterHealth, TtsAudio
from onvizit_inference.voice.characters import CharacterVoices
from onvizit_inference.voice.live import LiveSpeech, LiveSpeechError
from onvizit_inference.voice.storage import FsClipStore
from onvizit_inference.voice.tts import ClipService
from onvizit_protocols import voices

from tests.conftest import FIXTURES, spoken_double

DERYA = "NNn9dv8zq2kUo7d3JSGG"
MALE_CLOUD, MALE_ON_PREM, FEMALE_ON_PREM = "maleCloud1", "tr-erkek", "tr-kadin"
VISIT = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d"
MP3 = b"ID3" + b"\x00" * 15997


@pytest.fixture(autouse=True)
def catalogue(monkeypatch):
    """The shipped catalogue plus one male cloud voice and two on-prem voices of known sex."""
    shipped = voices.catalogue()
    cat = voices.Catalogue(
        {**shipped.cloud, MALE_CLOUD: "male"}, {MALE_ON_PREM: "male", FEMALE_ON_PREM: "female"}
    )
    monkeypatch.setattr(voices, "catalogue", lambda: cat)
    return cat


class Tts:
    def __init__(self, name: str = "http") -> None:
        self.name = name
        self.voices: list[str] = []

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        self.voices.append(voice)
        return TtsAudio(data=MP3, mime="audio/mpeg", fingerprint="abcdef0123456789")

    async def health(self) -> AdapterHealth:
        return AdapterHealth(ok=True, latency_ms=0)


def characters(**values) -> CharacterVoices:
    chosen = CharacterVoices.from_settings(Settings())
    chosen.apply(values)
    return chosen


def test_each_generator_gets_the_voice_of_the_character_it_renders():
    chosen = characters(**{"voices.vida.cloud_voice_id": MALE_CLOUD})
    assert chosen.cloud_voice("viva") == DERYA  # the build's voice until the panel sets another
    assert chosen.cloud_voice("vida") == MALE_CLOUD
    # Vela on the pod: tts.voice until she has her own voice.
    assert chosen.on_prem_voice("vela") == "default"
    chosen.apply({"voices.vela.on_prem_voice": FEMALE_ON_PREM})
    assert chosen.on_prem_voice("vela") == FEMALE_ON_PREM
    assert chosen.live_voice(Tts("elevenlabs"), "default") == DERYA
    assert chosen.live_voice(Tts("http"), "default") == FEMALE_ON_PREM


def test_a_voice_of_the_other_sex_is_refused_by_the_generator():
    with pytest.raises(voices.VoiceSexError, match="Choose a male voice for Vida"):
        characters(**{"voices.vida.cloud_voice_id": DERYA}).cloud_voice("vida")
    with pytest.raises(voices.VoiceSexError, match="Choose a female voice for Viva"):
        characters(**{"voices.viva.cloud_voice_id": MALE_CLOUD}).cloud_voice("viva")
    # A voice of unknown sex is used (verify and acceptance report it).
    assert characters(**{"voices.vida.cloud_voice_id": "unlisted"}).cloud_voice("vida") == "unlisted"


def test_the_pod_names_its_on_prem_voices_through_the_panel():
    chosen = characters(**{"voices.on_prem_sexes": {"site-voice": "male"}})
    assert chosen.catalogue().sex_of("on_prem", "site-voice") == "male"
    assert chosen.catalogue().sex_of("cloud", DERYA) == "female"
    for key in ("voices.viva.cloud_voice_id", "voices.vida.cloud_voice_id", "voices.vela.on_prem_voice"):
        assert KEYS[key].fits("") and KEYS[key].fits("abc")
    assert KEYS["voices.on_prem_sexes"].fits({"a": "male"}) and not KEYS["voices.on_prem_sexes"].fits(
        ["male"]
    )


async def test_live_speech_asks_for_the_character_s_voice_and_refuses_the_other_sex():
    tts = Tts("elevenlabs")
    chosen = characters()
    live = LiveSpeech(
        tts, lambda t, lang="tr": t, voice="default", fmt="mp3", deadline_ms=2500, choose=chosen.live_voice
    )
    await live.prepare(VISIT, "l-1", "Merhaba")
    assert tts.voices == [DERYA]

    class Gateway:
        def set_queue_timeouts(self, **_: object) -> None: ...

    apply_settings(
        {"voices.viva.cloud_voice_id": MALE_CLOUD},
        gateway=Gateway(),
        relay=None,
        live=live,
        characters=chosen,
    )
    with pytest.raises(LiveSpeechError) as refused:
        await live.prepare(VISIT, "l-2", "Merhaba")
    assert refused.value.code == "not_configured" and tts.voices == [DERYA]


async def test_the_catalogue_renders_refuse_a_voice_of_the_other_sex(tmp_path: Path):
    store = FsClipStore(tmp_path / "clips")
    cloud, on_prem = Tts("elevenlabs"), Tts("http")
    chosen = characters(**{"voices.vela.on_prem_voice": FEMALE_ON_PREM})
    svc = MediaService(
        ClipService(None, store, spoken_double, Metrics()),  # type: ignore[arg-type]
        store,
        voice={
            "cloud": VoiceProvider(cloud, choose=lambda: chosen.cloud_voice("viva")),
            "on_prem": VoiceProvider(on_prem, choose=lambda: chosen.on_prem_voice("vela")),
        },
        video={},
        video_root=tmp_path / "mascot",
        character_rev="m1",
        voice_quality="standard",
    )
    assert (await svc.render_voice("cloud", "Merhaba", "tr"))["status"] == "done"
    assert (await svc.speak_offscreen("Merhaba", "tr"))["status"] == "done"
    assert cloud.voices == [DERYA] and on_prem.voices == [FEMALE_ON_PREM]
    chosen.apply({"voices.viva.cloud_voice_id": MALE_CLOUD})
    assert await svc.render_voice("cloud", "Merhaba", "tr") == {
        "status": "failed",
        "reason": "provider_unavailable",
    }
    assert cloud.voices == [DERYA]  # nothing was sent


async def test_the_clip_build_refuses_a_male_voice_for_viva_before_any_spend(tmp_path: Path, capsys):
    args = clipbuild.parse_args(
        ["--packs", str(FIXTURES / "packs"), "--manifest", str(tmp_path / "m.json"), "--yes"]
    )
    settings = replace(
        Settings(elevenlabs_api_key="proxy-injected", clip_fs_root=str(tmp_path / "s")),
        tts_voice_id=MALE_CLOUD,
    )
    with respx.mock(assert_all_called=False) as router:
        route = router.post(url__startswith="https://api.elevenlabs.io/")
        assert (
            await clipbuild.run(args, settings, spoken=spoken_double, store=FsClipStore(tmp_path / "s")) == 2
        )
        assert route.call_count == 0
    assert "Choose a female voice for Viva" in capsys.readouterr().err
    assert not (tmp_path / "m.json").exists()
