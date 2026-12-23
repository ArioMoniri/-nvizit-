"""Owner decisions 103, 104: a character only ever speaks in her own voice. Viva (the host) and Vida (her
colleague) speak only clips of their cloud voices; every other line is said by Vela, off screen, in the
on-prem voice; each character's voice is pinned when the session starts."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.voices import Pin, Voice
from sqlalchemy import select

from onvizit_api import voice_identity
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from onvizit_api.models import Event
from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start, to_questions
from tests.stubs import network
from tests.test_narrative_first import safe_value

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


def test_a_cloud_render_of_her_line_with_other_settings_stays_hers_an_on_prem_one_never(tmp_path):
    """Voice P0 (kit 3f): a key the shipped manifest has as Viva's, rendered again on the pod by the cloud
    voice with other settings, is still Viva's (her clip, her lip sync), not Vela's live voice. Rendered on
    the pod by the on-prem voice, it is never taken for hers."""
    early = datetime(2026, 12, 1, tzinfo=UTC)
    svc = _svc(
        tmp_path,
        {"a" * 64: VIVA, "c" * 64: VIVA},
        {"a" * 64: ("cloud", "f9", early), "c" * 64: ("on_prem", "n1", early)},
    )
    pin = voice_identity.build_pin(svc)
    assert voice_identity.line(svc, pin, "a" * 64, "tr") == (
        voice_identity.Line("viva", True),
        f"/api/v1/clips/{'a' * 64}.mp3",
    )
    assert voice_identity.line(svc, pin, "c" * 64, "tr")[0].speaker == "vela"
    # A cloud render of a key the shipped manifest does not list: as before (not hers under the pin).
    lone = _svc(tmp_path, {"a" * 64: VIVA}, {"e" * 64: ("cloud", "f9", early)})
    assert voice_identity.line(lone, voice_identity.build_pin(lone), "e" * 64, "tr")[
        0
    ] == voice_identity.Line("vela", False)


async def test_the_hearing_count_takes_the_kind_only(app_factory, staff_headers):
    """Issue 396 (voice P0): the booth's hearing count is an api route on the pod: the kind only, 202."""
    from onvizit_api import metrics

    app = app_factory()
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
        before = metrics.HEARING_PROMPTS.labels(kind="far")._value.get()
        r = await client.post(f"/api/v1/sessions/{sid}/hearing", json={"kind": "far"})
        assert r.status_code == 202 and r.json() == {"counted": True}
        assert metrics.HEARING_PROMPTS.labels(kind="far")._value.get() == before + 1
        r = await client.post(f"/api/v1/sessions/{sid}/hearing", json={"kind": "far", "text": "duyamadım"})
        assert r.status_code == 422, "nothing but the kind is taken"
        r = await client.post(f"/api/v1/sessions/{sid}/hearing", json={"kind": "loud"})
        assert r.status_code == 422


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


ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
async def overlay_app(db_url, tmp_path, issuer, inference):
    """The real engine and packs (with their signed overlays) and a clip manifest holding Viva's clips of
    the dahiliye opening prompt (RB-22) and of the follow prompts (decision 111)."""
    from onvizit_protocols import PackRegistry, SessionEngine

    from onvizit_api import static_speech
    from onvizit_api.app import create_app

    static_speech._texts.cache_clear()  # read with the shipped follow prompts on (the mark below)
    registry = PackRegistry.load(ROOT / "content" / "packs")
    opening = registry.open_prompts.prompts["dahiliye"]
    follows = [f.prompt_tr for f in registry.open_prompts.follow["dahiliye"]]
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({clip_sha256(normalise_clip_text(t)): VIVA for t in [opening, *follows]}))
    net = network(issuer, inference)
    app = create_app(
        make_settings(
            db_url,
            tmp_path,
            packs_dir=str(ROOT / "content" / "packs"),
            clips_manifest=str(manifest),
            decision_model=False,
        ),
        engine=SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    app.state.overlay_texts = (opening, follows)
    yield app
    static_speech._texts.cache_clear()
    await app.state.services.db_engine.dispose()
    await net.aclose()


@pytest.mark.integration
@pytest.mark.follow_prompts_on
async def test_an_opening_prompt_with_a_clip_is_vivas_clip(overlay_app, staff_headers):
    """The signed opening prompt replaces the opening question's words, so its clip key is the overlay's:
    with Viva's clip of it in the manifest the booth plays that clip as Viva's."""
    opening, _ = overlay_app.state.overlay_texts
    sha = clip_sha256(normalise_clip_text(opening))
    async with client_for(overlay_app) as client:
        sid = await start(client, staff_headers, booked_department="dahiliye")
        await give_consent(client, sid, [HEALTH_DATA])
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "dahiliye"})
        state = (
            await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "done": True})
        ).json()
        asked = []
        while (
            state["screen"] in ("question", "narrative")
            and (state["question"] or {}).get("item_id") != "chief_complaint"
        ):
            if state["screen"] == "narrative":  # the story opened again for a follow prompt: nothing to add
                narrative = {"source": "typed", "done": True}
                state = (await client.post(f"/api/v1/sessions/{sid}/narrative", json=narrative)).json()
                continue
            q = state["question"]
            asked.append(q["item_id"])
            assert len(asked) < 80
            body = {
                "item_id": q["item_id"],
                "value": safe_value(q),
                "mode": "typed",
                "client_ts": f"o{len(asked)}",
            }
            state = (await client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
        question = state["question"]
        assert question, (state["screen"], asked)
        assert question["item_id"] == "chief_complaint" and question["text_tr"] == opening
        assert question["clip_sha256"] == sha
        assert question["clip_url"] == f"/api/v1/clips/{sha}.mp3" and question["speaker"] == "viva"


@pytest.mark.integration
@pytest.mark.follow_prompts_on
async def test_a_follow_prompt_with_a_clip_is_spoken_as_vivas_clip_without_ai_consent(
    overlay_app, staff_headers
):
    """The follow prompts are signed static lines: spoken from Viva's clip by its text hash, also without
    the AI / cross-border consent (nothing of the patient is in them)."""
    _, follows = overlay_app.state.overlay_texts
    async with client_for(overlay_app) as client:
        sid = await start(client, staff_headers, booked_department="dahiliye")
        await give_consent(client, sid, [HEALTH_DATA])
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "dahiliye"})
        for text in follows:
            sha = clip_sha256(normalise_clip_text(text))
            r = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text})
            assert r.status_code == 200, r.text
            assert r.json() == {"clip_url": f"/api/v1/clips/{sha}.mp3", "speaker": "viva"}


@pytest.mark.integration
@pytest.mark.follow_prompts_on
async def test_a_line_whose_clip_cannot_be_played_here_is_spoken_live_on_request(
    overlay_app, staff_headers, inference
):
    """#425: a pod whose clip files are missing answers every stored clip with 503. The booth then asks for
    the line again with ``live``: it is spoken by the live voice, never the same stored clip once more."""
    _, follows = overlay_app.state.overlay_texts
    text = follows[0]
    shipped = f"/api/v1/clips/{clip_sha256(normalise_clip_text(text))}.mp3"
    async with client_for(overlay_app) as client:
        sid = await start(client, staff_headers, booked_department="dahiliye")
        await give_consent(client, sid, [HEALTH_DATA])
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "dahiliye"})
        stored = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text})
        assert stored.status_code == 200 and stored.json()["clip_url"] == shipped
        before = len(inference.tts_requests)
        said = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text, "live": True})
        assert said.status_code == 200, said.text
        assert said.json()["clip_url"] != shipped
        assert [r["text_tr"] for r in inference.tts_requests[before:]] == [text]


async def test_vela_s_own_line_is_said_by_vela_never_a_stored_clip_or_the_host(app_factory, staff_headers):
    """Owner decision 162 (PR 354, ported for kit 3f.1): the booth asks Vela by name for her own line (her
    introduction in the opening). Vela says it live in the on-prem voice, never a stored clip of the text and
    never the host's voice in her place: no voice, 503; the host's voice is never asked by name."""
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA, AI_CROSS_BORDER])
        text = state["question"]["text_tr"]
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text, "speaker": "vela"})
        assert r.status_code == 200 and r.json()["speaker"] == "vela"
        assert inference.tts_requests[-1] == {"text_tr": text, "language": "tr", "speaker": "vela"}
        assert r.json()["clip_url"] != state["question"].get("clip_url")
        inference.tts_down.add("vela")
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text, "speaker": "vela"})
        assert r.status_code == 503
        assert all(x.get("speaker") == "vela" for x in inference.tts_requests[-2:])
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text, "speaker": "viva"})
        assert r.status_code == 422, "the booth names Vela only; the host's voice is never asked by name"
