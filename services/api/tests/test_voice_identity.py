"""Owner decisions 103, 104: a character only ever speaks in her own voice. Viva (the host) and Vida (her
colleague) speak only clips of their cloud voices; every other line is said by Vela, off screen, in the
on-prem voice; each character's voice is pinned when the session starts."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.voices import Pin, Voice
from sqlalchemy import select

from onvizit_api import voice_identity
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from onvizit_api.models import Event
from tests.conftest import client_for
from tests.flows import to_questions

VIVA = {"speaker": "viva", "provider": "cloud", "voice_id": "v1", "settings_sha": "f1"}


def _svc(tmp_path, entries, assets=None, deployment="onprem"):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(entries))
    catalogue = SimpleNamespace(voice_assets=assets or {})
    settings = SimpleNamespace(clips_manifest=str(manifest), deployment=deployment)
    svc = SimpleNamespace(s=SimpleNamespace(settings=settings, catalogue=catalogue))
    svc.clip_url_for = lambda sha, language: f"/api/v1/clips/{sha}.mp3" if isinstance(sha, str) else None
    return svc


def test_the_pin_takes_vivas_cloud_voice_and_velas_on_prem_voice(tmp_path):
    early, late = datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 20, tzinfo=UTC)
    svc = _svc(
        tmp_path, {"a" * 64: VIVA}, {"b" * 64: ("on_prem", "n0", early), "c" * 64: ("on_prem", "n1", late)}
    )
    pin = voice_identity.build_pin(svc)
    assert pin == Pin(viva=Voice("cloud", "f1", "v1"), vida=None, vela=Voice("on_prem", "n1"), live="vela")
    # The cloud profile: live speech is Viva's own cloud voice.
    assert voice_identity.build_pin(_svc(tmp_path, {"a" * 64: VIVA}, deployment="cloud")).live == "viva"


def test_a_line_is_vivas_only_with_her_own_clip(tmp_path):
    early = datetime(2026, 12, 1, tzinfo=UTC)
    svc = _svc(tmp_path, {"a" * 64: VIVA}, {"c" * 64: ("on_prem", "n1", early)})
    pin = voice_identity.build_pin(svc)
    assert voice_identity.line(svc, pin, "a" * 64, "tr") == (
        voice_identity.Line("viva", True),
        f"/api/v1/clips/{'a' * 64}.mp3",
    )
    # A wording rendered on the pod (on-prem): Vela's clip, never played as Viva's.
    assert voice_identity.line(svc, pin, "c" * 64, "tr") == (
        voice_identity.Line("vela", True),
        f"/api/v1/clips/{'c' * 64}.mp3",
    )
    # A clip of another voice than the one pinned at the start: spoken live by Vela.
    other = Pin(viva=Voice("cloud", "f0"), vida=None, vela=Voice("on_prem", "n0"), live="vela")
    assert voice_identity.line(svc, other, "a" * 64, "tr") == (voice_identity.Line("vela", False), None)
    assert voice_identity.line(svc, other, "c" * 64, "tr") == (voice_identity.Line("vela", False), None)


async def test_questions_say_who_asks_them_and_the_session_pins_its_voices(app_factory, staff_headers):
    app = app_factory()
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA, AI_CROSS_BORDER])
        question = state["question"]
        # The cloud profile: Viva asks, with her clip where there is one, else in her own live cloud voice.
        assert question["speaker"] == "viva"
        async with app.state.services.sessionmaker() as db:
            rows = await db.execute(
                select(Event.payload).where(
                    Event.session_id == uuid.UUID(sid), Event.type == "session_started"
                )
            )
            start = rows.scalar_one()
        # The test stack has no clip manifest: every Turkish clip counts as shipped in Viva's voice.
        assert start["voices"]["live"] == "viva" and start["voices"]["viva"]["provider"] == "cloud"


async def test_session_speech_says_who_speaks_and_a_lost_cloud_voice_goes_to_vela(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers, scopes=[HEALTH_DATA, AI_CROSS_BORDER])
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": "Anladım, teşekkürler."})
        assert r.status_code == 200 and r.json()["speaker"] == "viva"
        assert inference.tts_requests[-1] == {"text_tr": "Anladım, teşekkürler.", "language": "tr"}
        inference.tts_down.add("viva")  # the cloud voice is lost mid-session
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": "Peki, teşekkür ederim."})
        assert r.status_code == 200 and r.json()["speaker"] == "vela"
        assert inference.tts_requests[-1]["speaker"] == "vela"
        inference.tts_down.add("vela")  # no voice at all: the text stays on screen, nobody imitates
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": "Tamam, not aldım."})
        assert r.status_code == 503


def test_clip_keys_are_the_ones_the_booth_uses():
    text = "Ağrınız 3 gündür mü?"
    assert clip_sha256(normalise_clip_text(text, "tr"), "tr") == clip_sha256(normalise_clip_text(text))


def test_dialogue_lines_take_their_speaker_from_the_single_rule(tmp_path):
    """Side replies, the check of an earlier yes and the closing question (owner decisions 103-106) go
    through voice_identity.session_line: a line written for Vela is hers whatever clip exists; the closing
    question is Viva's with her own cloud clip, else Vela's."""
    closing = clip_sha256(normalise_clip_text("Doktorunuza sormak istediğiniz bir soru var mı?", "tr"), "tr")
    loaded = SimpleNamespace(events=[])
    svc = _svc(tmp_path, {closing: VIVA})
    for model_phrased in (False, True):
        for clip in (None, closing):
            said, _ = voice_identity.session_line(
                svc, loaded, clip, "tr", intended="vela", model_phrased=model_phrased
            )
            assert said.speaker == "vela"
    said, url = voice_identity.session_line(svc, loaded, closing, "tr")
    assert said.speaker == "viva" and url == f"/api/v1/clips/{closing}.mp3"
    said, url = voice_identity.session_line(svc, loaded, "d" * 64, "tr")
    assert said.speaker == "vela" and url is None, "no clip of hers: Vela, live"
    assert voice_identity.utterance_audio("s", None) == {"kind": "live", "url": "/api/v1/sessions/s/tts"}
    assert voice_identity.utterance_audio("s", url or "/c.mp3") == {"kind": "clip", "url": "/c.mp3"}
