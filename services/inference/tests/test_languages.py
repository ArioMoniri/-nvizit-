"""Patient languages (tr, en, ar, ru): TTS, phrases, STT language, clip keys. No real audio, no
ElevenLabs calls: every upstream is mocked."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import yaml
from onvizit_inference import clipbuild
from onvizit_inference.config import Settings, booth_languages, load_settings
from onvizit_inference.hashing import clip_key
from onvizit_inference.phrases import LANGUAGES, PHRASES_DIR, PhraseFileError, load_phrases

from tests.conftest import AUTH, FIXTURES, spoken_double
from tests.test_voice_stt import PCM, Upstream

TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/Hvrobr8BhLPfiaSv2cHi"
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
    assert resp.json() == {"clip_url": f"/api/v1/clips/{sha}.mp3"}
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


# Booth phrases


@pytest.mark.parametrize("lang", LANGUAGES)
def test_phrase_files_are_complete_current_and_speakable(lang):
    found = load_phrases(lang)
    turkish = load_phrases("tr")
    assert [p.id for p in found.phrases] == [p.id for p in turkish.phrases]
    assert found.draft is (lang != "tr")  # translations are unsigned AI drafts
    kinds = {p.kind for p in found.phrases}
    assert {"greeting", "onboarding", "acknowledgement", "transition", "closing"} <= kinds
    for p in found.phrases:
        assert p.text.strip() and not re.search(r"[0-9٠-٩]", p.text), p.id
        assert p.text.count("?") + p.text.count("؟") <= 1, p.id
    if lang == "ru":
        assert not any(
            re.search(r"(?<![А-Яа-яЁё])(ты|тебя|тебе|твой)(?![А-Яа-яЁё])", p.text, re.I)
            for p in found.phrases
        )


def test_turkish_phrases_include_the_assistant_lines():
    texts = {p.id: p.text for p in load_phrases("tr").phrases}
    assert texts["ack_understood"] == "Anladım, teşekkürler."
    assert "konuşabilir" in texts["onboarding"] or "söyleyebilir" in texts["onboarding"]
    assert all(p.pending_review for p in load_phrases("tr").phrases if p.id in {"greeting", "closing"})


def test_stale_or_mismatched_translation_is_refused(tmp_path):
    for name in ("ui_phrases_tr.yaml", "ui_phrases_en.yaml"):
        shutil.copy(PHRASES_DIR / name, tmp_path / name)
    load_phrases("en", tmp_path)
    tr = (tmp_path / "ui_phrases_tr.yaml").read_text(encoding="utf-8")
    (tmp_path / "ui_phrases_tr.yaml").write_text(tr.replace("Merhaba,", "Selam,"), encoding="utf-8")
    with pytest.raises(PhraseFileError, match="stale"):
        load_phrases("en", tmp_path)
    with pytest.raises(PhraseFileError, match="missing"):
        load_phrases("ru", tmp_path)
    with pytest.raises(PhraseFileError):
        load_phrases("de", tmp_path)


def test_phrases_endpoint_returns_text_and_clip_url_or_null(make_client, router):
    router.post(TTS_URL).mock(return_value=audio())
    client = make_client(booth_languages=("tr", "ru"))
    body = client.get("/phrases/ru").json()
    assert body["language"] == "ru" and body["reviewed"] is False
    greeting = next(p for p in body["phrases"] if p["id"] == "greeting")
    assert greeting["text"] == "Здравствуйте, добро пожаловать." and greeting["clip_url"] is None
    assert greeting["kind"] == "greeting"
    # once the clip exists (on-demand TTS), the phrase points at it
    url = client.post("/tts", json={"text_tr": greeting["text"], "language": "ru"}, headers=AUTH).json()
    again = client.get("/phrases/ru").json()
    assert next(p for p in again["phrases"] if p["id"] == "greeting")["clip_url"] == url["clip_url"]
    assert client.get("/phrases/tr").json()["reviewed"] is True
    assert client.get("/phrases/en").status_code == 404
    assert client.get("/phrases/xx").status_code == 404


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
    assert ("en", "Hello, welcome.") in texts
    doc = yaml.safe_load((packs / "i18n" / "en" / "kardiyoloji.yaml").read_text(encoding="utf-8"))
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
    assert module.awaiting_review(FIXTURES / "packs")["files"] == set()


def test_voice_changer_model_is_multilingual(monkeypatch):
    """Research audio in ar/en/ru goes through the same Speech-to-Speech model: it must be multilingual."""
    monkeypatch.delenv("ONVIZIT_VOICE_ANONYMISE_MODEL_ID", raising=False)
    assert "multilingual" in load_settings().voice_anonymise_model_id
    assert "multilingual" in Settings().voice_anonymise_model_id
    assert "multilingual" in Settings().tts_model_id
