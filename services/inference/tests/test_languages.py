"""Patient languages (tr, en, ar, ru): TTS, STT language, clip keys, clip build. No real audio, no
ElevenLabs calls: every upstream is mocked."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import yaml
from onvizit_inference import clipbuild
from onvizit_inference.config import Settings, booth_languages, load_settings
from onvizit_inference.hashing import clip_key

from tests.conftest import AUTH, FIXTURES, spoken_double
from tests.test_voice_stt import PCM, Upstream

TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG"
MP3 = b"ID3\x04\x00fake-mpeg-frames"
REPO = Path(__file__).resolve().parents[3]


def audio() -> httpx.Response:
    return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})


def test_booth_languages_parsing():
    assert booth_languages("") == ("tr",)
    assert booth_languages("ru, EN") == ("tr", "en", "ru")
    with pytest.raises(ValueError, match="de"):
        booth_languages("tr,de")
    assert Settings().booth_languages == ("tr",)


def test_clip_key_matches_protocols_and_separates_languages():
    protocols = pytest.importorskip("onvizit_protocols.compiler")
    for lang, text in [("tr", "Ağrınız üç gündür mü?"), ("en", "Do you have pain?"), ("ru", "Боль есть?")]:
        assert clip_key(text, lang) == protocols.clip_sha256(text, lang)
    assert clip_key("Hello", "en") != clip_key("Hello", "tr") != clip_key("Hello", "ru")


def test_tts_speaks_an_enabled_language_with_its_own_key(make_client, router):
    route = router.post(TTS_URL).mock(return_value=audio())
    client = make_client(booth_languages=("tr", "en"))
    resp = client.post("/tts", json={"text_tr": "Pain for 3 days?", "language": "en"}, headers=AUTH)
    assert resp.status_code == 200
    sha = clip_key(spoken_double("Pain for 3 days?"), "en")
    assert resp.json()["clip_url"].startswith(f"/api/v1/clips/{sha}.mp3?v=")
    assert json.loads(route.calls[0].request.content)["text"] == spoken_double("Pain for 3 days?")
    # same text in Turkish is another clip
    client.post("/tts", json={"text_tr": "Pain for 3 days?"}, headers=AUTH)
    assert route.call_count == 2


def test_tts_refuses_a_language_that_is_not_enabled(client, router):
    route = router.post(TTS_URL).mock(return_value=audio())
    resp = client.post("/tts", json={"text_tr": "Hello", "language": "ar"}, headers=AUTH)
    assert resp.status_code == 422 and resp.json()["error"]["code"] == "language_unavailable"
    assert client.post("/tts", json={"text_tr": "Hallo", "language": "de"}, headers=AUTH).status_code == 422
    assert route.call_count == 0


def test_resolve_spoken_per_language_uses_protocols():
    pytest.importorskip("onvizit_protocols")
    from onvizit_inference.voice.spoken import resolve_spoken

    assert resolve_spoken("en")("3 days") == "three days"
    assert not re.search(r"\d", resolve_spoken("ar")("منذ 3 أيام"))
    assert not re.search(r"\d", resolve_spoken("ru")("3 дня"))


# STT language follows the session


def test_stt_language_follows_the_session(make_client):
    up = Upstream()
    with up.running() as url:
        client = make_client(elevenlabs_ws_url=url, booth_languages=("tr", "ar"))
        with client.websocket_connect("/internal/stt/s-ar?language=ar", headers=AUTH) as ws:
            ws.send_bytes(PCM)
            ws.receive_text()
            ws.send_text(json.dumps({"type": "end"}))
            ws.receive_text()
    assert parse_qs(urlsplit(up.path).query)["language_code"] == ["ar"]


def test_stt_refuses_a_language_that_is_not_enabled(make_client):
    from starlette.websockets import WebSocketDisconnect

    client = make_client()
    with (
        pytest.raises(WebSocketDisconnect),
        client.websocket_connect("/internal/stt/s-x?language=ru", headers=AUTH) as ws,
    ):
        ws.receive_text()


# Clip build and manifest gate


def test_clipbuild_collects_translations_with_language_keys():
    packs = REPO / "content" / "packs"
    texts = clipbuild.collect_localized(packs, ["en", "ar"])
    langs = {lang for lang, _ in texts}
    assert langs == {"en", "ar"}
    assert ("en", "Hello, welcome.") in texts and ("ar", "يعني") in texts
    doc = yaml.safe_load((packs / "i18n" / "en" / "ddx_chest_pain.yaml").read_text(encoding="utf-8"))
    assert ("en", doc["items"]["chest_pain_present"]["text"]) in texts
    assert clipbuild.collect_localized(packs, ["tr"]) == {}


async def test_build_plan_keys_translations_by_language(tmp_path):
    from onvizit_inference.voice.storage import FsClipStore
    from onvizit_inference.voice.tts import Voice

    texts = {"Merhaba": ["a"], ("en", "Hello 2"): ["b"]}
    plan = await clipbuild.build_plan(
        texts,
        spoken_double,
        {},
        Voice("v", "m", "mp3", 1),
        FsClipStore(str(tmp_path), "clips/"),
        spoken_for=lambda lang: spoken_double,
    )
    assert {i.sha for i in plan.render} == {
        clip_key(spoken_double("Merhaba")),
        clip_key(spoken_double("Hello 2"), "en"),
    }


def test_verify_manifest_only_warns_for_wording_awaiting_review():
    pytest.importorskip("onvizit_protocols")
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "verify_manifest", REPO / "services/inference/scripts/verify_manifest.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    awaiting = module.awaiting_review(REPO / "content" / "packs")
    assert "Anladım, teşekkürler." in awaiting["phrases"]
    assert "Hoş geldiniz. Muayene öncesi birkaç soru soracağız." not in awaiting["phrases"]
    assert module.awaiting_review(FIXTURES / "packs")["files"] == set()


def test_voice_changer_model_is_multilingual(monkeypatch):
    """Research audio in ar/en/ru goes through the same Speech-to-Speech model: it must be multilingual."""
    monkeypatch.delenv("ONVIZIT_VOICE_ANONYMISE_MODEL_ID", raising=False)
    assert "multilingual" in load_settings().voice_anonymise_model_id
    assert "multilingual" in Settings().voice_anonymise_model_id
    # eleven_v4 is multilingual and takes a language_code per request
    assert Settings().tts_model_id == "eleven_v4" or "multilingual" in Settings().tts_model_id
