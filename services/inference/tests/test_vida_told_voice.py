"""Owner decision 202: Vida says the told confirmations live on the pod, in his own male on-prem voice.

``voices.vida.on_prem_voice`` names the voice; empty (or a voice the service does not list, or lists as
female), the speech service's default male voice; none known, he has no voice (his lines stay Vela's). A
line made once for the same text, language and voice is kept on the pod under his own key and plays again
at once. Everything runs against fakes: no speech service is called.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from onvizit_inference import media
from onvizit_inference.hashing import clip_key
from onvizit_inference.media import MediaService, VoiceProvider
from onvizit_inference.metrics import Metrics
from onvizit_inference.voice.adapters.base import AdapterError, AdapterHealth, TtsAudio
from onvizit_inference.voice.adapters.http_tts import HttpTts
from onvizit_inference.voice.storage import FsClipStore
from onvizit_inference.voice.tts import ClipService
from onvizit_inference.voice.vida import VidaVoice, parse_voice_list
from onvizit_protocols.compiler import normalise_clip_text, speaker_clip_sha256

from tests.conftest import spoken_double

TOLD = "Anlattığınıza göre: Ateş: Evet. Doğru mu?"
MP3 = b"ID3" + b"\x00" * 15997


class ListingTts:
    """An on-prem speech service that lists its voices and keys each render's fingerprint by its voice."""

    name = "http"

    def __init__(self, listed: list[tuple[str, str | None]], *, fail_voices: set[str] | None = None) -> None:
        self.listed = listed
        self.fail_voices = fail_voices or set()
        self.requests: list[dict[str, str]] = []
        self.configured = True

    async def voices(self) -> list[tuple[str, str | None]]:
        return list(self.listed)

    def fingerprint_for(self, voice: str, fmt: str) -> str:
        return f"fp-{voice}-{fmt}".ljust(16, "0")[:16]

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        self.requests.append({"text": text, "language": language, "voice": voice})
        if voice in self.fail_voices:
            raise AdapterError("http_4xx")
        return TtsAudio(data=MP3, mime="audio/mpeg", fingerprint=self.fingerprint_for(voice, fmt))

    async def health(self) -> AdapterHealth:
        return AdapterHealth(ok=True, latency_ms=0)


def service(tmp_path: Path, tts: ListingTts | None) -> MediaService:
    store = FsClipStore(tmp_path / "clips")
    clips = ClipService(None, store, spoken_double, Metrics())  # type: ignore[arg-type]
    return MediaService(
        clips,
        store,
        voice={"on_prem": VoiceProvider(tts)} if tts is not None else {},
        video={},
        video_root=tmp_path / "mascot",
        character_rev="m1",
    )


VOICES = [("tr-female-1", "female"), ("tr-male-1", "male"), ("tr-male-2", "male")]


async def test_vida_says_a_told_confirmation_in_his_set_voice_under_his_own_key(tmp_path):
    tts = ListingTts(VOICES)
    svc = service(tmp_path, tts)
    done = await svc.speak_vida(TOLD, "tr", VidaVoice("tr-male-2"))
    spoken = spoken_double(TOLD)
    # His own key: the protocols' speaker_clip_sha256 with speaker vida, never Viva's or Vela's.
    assert done["clip_sha256"] == clip_key(spoken, "tr", "vida")
    assert done["clip_sha256"] == speaker_clip_sha256(spoken, "tr", "vida")
    assert done["clip_sha256"] not in (clip_key(spoken, "tr"), media.offscreen_key(clip_key(spoken, "tr")))
    assert done["status"] == "done" and done["cached"] is False
    assert tts.requests == [{"text": spoken, "language": "tr", "voice": "tr-male-2"}]
    assert await svc.store.get(done["clip_sha256"]) == MP3  # on the pod's disk, under the media store
    assert await svc.store.is_session(done["clip_sha256"]) is True  # a visit clip: purged by retention


async def test_the_second_same_line_is_served_from_the_pod_cache(tmp_path):
    tts = ListingTts(VOICES)
    svc = service(tmp_path, tts)
    vida = VidaVoice("tr-male-1")
    first = await svc.speak_vida(TOLD, "tr", vida)
    again = await svc.speak_vida(TOLD, "tr", vida)
    assert again == {**first, "cached": True}
    assert len(tts.requests) == 1  # the speech service was asked once
    # Another voice is another line: made anew (its fingerprint names the voice).
    vida.set("tr-male-2")
    other = await svc.speak_vida(TOLD, "tr", vida)
    assert other["cached"] is False and other["fingerprint"] != first["fingerprint"]
    assert [r["voice"] for r in tts.requests] == ["tr-male-1", "tr-male-2"]


@pytest.mark.parametrize(
    ("configured", "listed", "want", "state"),
    [
        ("", VOICES, "tr-male-1", "default"),  # empty: the service's default male voice
        ("not-installed", VOICES, "tr-male-1", "default"),  # a voice the service does not list
        ("tr-female-1", VOICES, "tr-male-1", "default"),  # never a female voice for Vida
        ("tr-male-2", VOICES, "tr-male-2", "set"),
        ("any-name", [], "any-name", "set"),  # a service that lists nothing: the set voice is trusted
    ],
)
async def test_a_missing_voice_falls_back_to_the_default_male_voice(
    tmp_path, configured, listed, want, state
):
    tts = ListingTts(listed)
    vida = VidaVoice(configured)
    assert await vida.state(tts) == state
    done = await service(tmp_path, tts).speak_vida(TOLD, "tr", vida)
    assert done["status"] == "done" and tts.requests[-1]["voice"] == want


async def test_a_set_voice_the_service_refuses_falls_back_to_the_default_male_voice(tmp_path):
    tts = ListingTts([("tr-male-1", "male"), ("custom", None)], fail_voices={"custom"})
    done = await service(tmp_path, tts).speak_vida(TOLD, "tr", VidaVoice("custom"))
    assert done["status"] == "done"
    assert [r["voice"] for r in tts.requests] == ["custom", "tr-male-1"]


async def test_without_a_male_voice_vida_has_none_and_nothing_is_rendered(tmp_path):
    tts = ListingTts([("tr-female-1", "female"), ("unnamed", None)])
    vida = VidaVoice("")
    assert await vida.state(tts) == "missing"
    assert await service(tmp_path, tts).speak_vida(TOLD, "tr", vida) == {
        "status": "failed",
        "reason": "provider_unavailable",
    }
    assert tts.requests == []
    # No on-prem speech service at all: never the cloud voice in his place.
    assert (await service(tmp_path, None).speak_vida(TOLD, "tr", VidaVoice("x")))[
        "reason"
    ] == "provider_unavailable"


def test_voice_lists_in_the_common_shapes_are_read():
    assert parse_voice_list({"voices": ["a", "b"]}) == [("a", None), ("b", None)]
    assert parse_voice_list(
        [{"name": "Ahmet", "gender": "Male"}, {"id": "Ayse", "sex": "kadın"}, {"voice_id": "x"}, {"n": 1}]
    ) == [("Ahmet", "male"), ("Ayse", "female"), ("x", None)]
    assert parse_voice_list({"data": [{"voice": "m1", "gender": "m"}]}) == [("m1", "male")]
    assert parse_voice_list("nope") == [] and parse_voice_list({"other": []}) == []


async def test_the_http_adapter_asks_next_to_the_endpoint_then_its_origin():
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/v1/audio/voices":
            return httpx.Response(200, json={"voices": [{"name": "erkek-1", "gender": "male"}]})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        tts = HttpTts(client, "http://127.0.0.1:9/api/tts")
        assert await tts.voices() == [("erkek-1", "male")]
        assert seen == ["/api/voices", "/v1/audio/voices"]
        assert await HttpTts(client, "").voices() == []


def test_the_key_is_the_protocols_key_in_every_language():
    for language in ("tr", "en", "ar", "ru"):
        spoken = normalise_clip_text(TOLD, language)
        assert clip_key(spoken, language, "vida") == speaker_clip_sha256(spoken, language, "vida")
        assert clip_key(spoken, language) == speaker_clip_sha256(spoken, language, "viva")


def test_the_tts_route_speaks_as_vida_only_with_an_on_prem_voice(make_client):
    from tests.conftest import AUTH

    client = make_client()  # the cloud deployment of the tests: no on-prem voice
    resp = client.post("/tts", json={"text_tr": TOLD, "speaker": "vida"}, headers=AUTH)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "vida_voice_unavailable"
    assert client.get("/voice/vida").json() == {"state": "missing", "reason": "no_on_prem_tts"}


def test_the_panel_setting_reaches_the_live_speech(make_client):
    from onvizit_inference.runtime_settings import KEYS, apply_settings

    assert KEYS["voices.vida.on_prem_voice"].fits("") and not KEYS["voices.vida.on_prem_voice"].fits("a b")
    svc = make_client().app.state.services
    assert svc.live.vida.configured == ""
    apply_settings(
        {"voices.vida.on_prem_voice": "tr-male-1"}, gateway=svc.deps.llm, relay=svc.relay, live=svc.live
    )
    assert svc.live.vida.configured == "tr-male-1"


async def test_the_voice_catalogue_decides_where_the_service_names_no_sex(tmp_path):
    """Owner decision 164 on the pod: the voice catalogue (``voices.on_prem_sexes``) names the sex of the
    service's voices; a female one is never Vida's, a male one is his default."""
    tts = ListingTts([("ayse", None), ("mehmet", None)])
    vida = VidaVoice("ayse", sexes=lambda: {"ayse": "female", "mehmet": "male"})
    assert (await vida.choose(tts)).voice == "mehmet"
    assert await VidaVoice("", sexes=lambda: {"mehmet": "male"}).state(tts) == "default"
    # A service that lists nothing: the catalogue's male voice, never its female one.
    silent = ListingTts([])
    assert (
        await VidaVoice("ayse", sexes=lambda: {"ayse": "female", "mehmet": "male"}).choose(silent)
    ).voice == "mehmet"
    assert await VidaVoice("", sexes=lambda: {"ayse": "female"}).state(silent) == "missing"


async def test_a_repeat_is_served_from_the_pod_cache_with_the_http_adapter(tmp_path):
    """The real on-prem adapter (not the fake): the second same line is not rendered again (T3-VERIFY-2)."""
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}")
        if req.method == "GET":
            return httpx.Response(200, json={"voices": [{"name": "tr-male-1", "gender": "male"}]})
        return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        tts = HttpTts(client, "http://127.0.0.1:9/v1/speak")
        svc = service(tmp_path, tts)  # type: ignore[arg-type]
        vida = VidaVoice("tr-male-1")
        first = await svc.speak_vida(TOLD, "tr", vida)
        again = await svc.speak_vida(TOLD, "tr", vida)
        vida.set("")  # the default male voice is the same voice: still the same clip
        default = await svc.speak_vida(TOLD, "tr", vida)
    assert first["status"] == "done" and first["cached"] is False
    assert again == {**first, "cached": True} and default["cached"] is True
    assert calls.count("POST /v1/speak") == 1
