"""#425, kit 3f: the T.C. screen's signed lines are played from their stored clips before any session, by
phrase key only; no free text, no speech synthesis, limited per kiosk."""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text

from onvizit_api import booth_phrase_clips, routes_pod
from tests.pod import PodInference, case

ROOT = Path(__file__).resolve().parents[3]
VIVA = {"speaker": "viva", "provider": "cloud", "voice_id": "v", "settings_sha": "s"}
MP3 = b"ID3\x04\x00" + b"\x00" * 32


class ClipStore(PodInference):
    """The pod's inference double with a speech service that has every clip asked for."""

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/clips/"):
            return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        return await super().handle(request)


def test_the_phrase_texts_are_the_booths_own():
    """The keys say exactly what the T.C. screen shows (apps/patient-web/src/i18n/<lang>.ts,
    stage.onboarding), in every language the booth speaks (kit 3f.2), each with the same keys."""
    assert set(booth_phrase_clips.PHRASES) == {"tr", "en", "ar", "ru"}
    for language, phrases in booth_phrase_clips.PHRASES.items():
        source = (ROOT / "apps" / "patient-web" / "src" / "i18n" / f"{language}.ts").read_text(
            encoding="utf-8"
        )
        block = source[source.index("    onboarding: {") :]
        shown = dict(re.findall(r'^      (\w+): "([^"]*)"', block[: block.index("\n    },")], re.M))
        assert set(phrases) == set(booth_phrase_clips.ONBOARDING_TR), language
        for key, text in phrases.items():
            assert shown.get(key) == text, (language, key)


async def test_a_phrase_clip_in_another_language_is_served_by_its_own_key(pod_factory, tmp_path):
    """Kit 3f.2: the English, Arabic and Russian lines are said from their own clips (their own keys)."""
    entries = {}
    for language in ("en", "ar", "ru"):
        text = booth_phrase_clips.PHRASES[language]["invalid"]
        entries[clip_sha256(normalise_clip_text(text, language), language)] = VIVA
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(entries))
    pod = pod_factory(
        case(IdentityGenerator(seed=7), "dahiliye"), inference=ClipStore(), clips_manifest=str(manifest)
    )
    routes_pod._phrase_calls = routes_pod.RateLimiter()
    for language in ("en", "ar", "ru"):
        r = await pod.client.get(f"/api/v1/booth/phrase-clips/invalid?language={language}")
        assert r.status_code == 200, (language, r.text)
    # Turkish has no clip in this manifest; another key in English neither.
    assert (await pod.client.get("/api/v1/booth/phrase-clips/invalid")).status_code == 404
    assert (await pod.client.get("/api/v1/booth/phrase-clips/found?language=en")).status_code == 404


async def test_a_phrase_clip_is_served_by_key_before_any_session_and_nothing_else(pod_factory, tmp_path):
    found = booth_phrase_clips.ONBOARDING_TR["found"]
    sha = clip_sha256(normalise_clip_text(found))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({sha: VIVA}))
    pod = pod_factory(
        case(IdentityGenerator(seed=5), "dahiliye"), inference=ClipStore(), clips_manifest=str(manifest)
    )
    routes_pod._phrase_calls = routes_pod.RateLimiter()
    r = await pod.client.get("/api/v1/booth/phrase-clips/found")
    assert r.status_code == 200, r.text
    assert r.content == MP3 and r.headers["content-type"] == "audio/mpeg"
    # A line without its clip on this pod, an unknown key, free text, another language: 404, nothing made.
    before = len(pod.app.state.test_inference.tts_requests)
    for path in ("ask", "nope", "Merhaba%20d%C3%BCnya", "found?language=en", "..%2Fclips%2Fx"):
        assert (await pod.client.get(f"/api/v1/booth/phrase-clips/{path}")).status_code == 404, path
    assert len(pod.app.state.test_inference.tts_requests) == before
    # The session speech stays closed without a session.
    assert (await pod.client.post("/api/v1/tts", json={"text_tr": found})).status_code == 401
    assert (await pod.client.get(f"/api/v1/clips/{sha}.mp3")).status_code == 401


async def test_phrase_clips_are_limited_per_kiosk(pod_factory, tmp_path):
    pod = pod_factory(case(IdentityGenerator(seed=6), "dahiliye"))
    routes_pod._phrase_calls = routes_pod.RateLimiter()
    codes = [(await pod.client.get("/api/v1/booth/phrase-clips/ask")).status_code for _ in range(31)]
    assert codes[:30] == [404] * 30 and codes[30] == 429
