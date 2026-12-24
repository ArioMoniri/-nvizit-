"""Owner decision 202: the told confirmations of every department are said by Vida, live on the pod, in his
own male voice of the pod's text-to-speech; they are in no clip list.

The booth speaks a line by its text (``POST /sessions/{id}/tts`` → ``BoothService.speak``). A told
confirmation (the signed templates ``told_confirm`` / ``told_confirm_absent``, and a pack item's own told
line) is asked of the speech service as Vida's (``speaker: vida``) and answered as his. Every other line
keeps its speaker (Viva's lines and Vela's are unchanged); without his voice, or with no colleague in the
booth, the told confirmation stays Vela's, as before. The speech consent rules are unchanged.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols.phrases import told_absent_text, told_confirm_text

from onvizit_api import settings_store
from onvizit_api.auth import Principal
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from tests.pod import case

pytestmark = pytest.mark.integration

PHRASES = Path(__file__).resolve().parents[3] / "content" / "phrases"
OTHER = "Anladım, teşekkür ederim."
#: Speech consent as today on this line: a text that is not a static signed phrase needs the AI consent here.
SCOPES = [HEALTH_DATA, AI_CROSS_BORDER]


def _label(pod, department: str) -> str:
    pack = pod.services.registry.pack(department)
    return next(i.label_tr for i in pack.items.values() if i.kind == "yes_no" and i.label_tr)


async def _speak(pod, sid: str, text: str) -> dict:
    r = await pod.client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text, "language": "tr"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize(("seed", "department"), [(2021, "dahiliye"), (2022, "kardiyoloji")])
async def test_a_told_confirmation_is_said_live_by_vida_in_any_department(pod_factory, seed, department):
    one = case(IdentityGenerator(seed=seed), department, age=52, sex="M")
    pod = pod_factory(one)
    sid, _ = await pod.begin(one.person.tc, scopes=SCOPES)
    label = _label(pod, department)
    for told in (told_confirm_text(PHRASES, "tr", label, "Evet"), told_absent_text(PHRASES, "tr", label)):
        said = await _speak(pod, sid, told)
        assert said["speaker"] == "vida"
        assert pod.inference.tts_requests[-1] == {"text_tr": told, "language": "tr", "speaker": "vida"}
    # Any other line keeps its speaker: never Vida's live voice for it.
    other = await _speak(pod, sid, OTHER)
    assert other["speaker"] != "vida" and pod.inference.tts_requests[-1].get("speaker") != "vida"


async def test_without_his_voice_the_told_confirmation_stays_velas(pod_factory):
    one = case(IdentityGenerator(seed=2023), "dahiliye", age=40, sex="F")
    pod = pod_factory(one)
    sid, _ = await pod.begin(one.person.tc, scopes=SCOPES)
    told = told_confirm_text(PHRASES, "tr", _label(pod, "dahiliye"), "Evet")
    pod.inference.tts_down.add("vida")  # no male on-prem voice: the speech service refuses him
    said = await _speak(pod, sid, told)
    assert said["speaker"] == "vela"
    assert [r.get("speaker") for r in pod.inference.tts_requests[-2:]][0] == "vida"


async def test_with_no_colleague_in_the_booth_the_told_confirmation_stays_velas(pod_factory):
    one = case(IdentityGenerator(seed=2024), "dahiliye", age=40, sex="F")
    pod = pod_factory(one)
    sid, _ = await pod.begin(one.person.tc, scopes=SCOPES)
    who = Principal(sub="op", realm="ops", roles=frozenset({"platform_operator"}))
    async with pod.services.sessionmaker() as db, db.begin():
        version = (await settings_store.snapshot(db)).version
        await settings_store.put(db, "colleague.mode", "off", expected_version=version, actor=who)
    told = told_confirm_text(PHRASES, "tr", _label(pod, "dahiliye"), "Evet")
    said = await _speak(pod, sid, told)
    assert said["speaker"] != "vida"
    assert all(r.get("speaker") != "vida" for r in pod.inference.tts_requests)


def test_the_setting_is_registered_for_the_speech_service():
    from onvizit_api import settings_registry as reg

    spec = reg.REGISTRY["voices.vida.on_prem_voice"]
    assert spec.applied_by == reg.INFERENCE and spec.takes_effect == reg.LIVE
    assert reg.defaults()["voices.vida.on_prem_voice"] == ""
    assert reg.validate("voices.vida.on_prem_voice", "tr-erkek-1") == "tr-erkek-1"
    with pytest.raises(reg.SettingRefused):
        reg.validate("voices.vida.on_prem_voice", "two words")


def test_an_items_own_told_line_counts_as_a_told_confirmation():
    """Pack revision 38's per-item told lines ("…söylediniz. Doğru anladım mı?", clip keys
    ``item:<id>:told`` / ``item:<id>:told_proxy``) are Vida's too, in every language they are signed in."""
    from types import SimpleNamespace

    from onvizit_protocols.compiler import clip_sha256, normalise_clip_text

    from onvizit_api.booth_service import BoothService

    line = "Öksürürken ağzınızdan kan geldiğini söylediniz. Doğru anladım mı?"
    key = clip_sha256(normalise_clip_text(line, "tr"), "tr")
    clips = {
        "item:hemoptysis:told": SimpleNamespace(sha256=key),
        "item:hemoptysis": SimpleNamespace(sha256="0"),
    }
    registry = SimpleNamespace(
        phrases_dir=PHRASES,
        departments=lambda: [SimpleNamespace(code="gogus_hastaliklari")],
        pack=lambda code: SimpleNamespace(clips=clips),
        localized=lambda code, lang: SimpleNamespace(clips={}),
    )
    svc = SimpleNamespace(s=SimpleNamespace(registry=registry))
    told = BoothService.told_confirmation
    assert told(svc, line, "tr") is True  # type: ignore[arg-type]
    assert told(svc, "Öksürürken ağzınızdan kan geliyor mu?", "tr") is False  # type: ignore[arg-type]
    assert told(svc, told_confirm_text(PHRASES, "en", "Fever", "Yes"), "en") is True  # type: ignore[arg-type]


def test_vidas_on_prem_voice_must_be_male():
    """Owner decisions 164 and 202: a voice the pod's list names as female is refused for Vida, with the
    reason; a male or unlisted one is kept (an unlisted one is a warning of unknown sex)."""
    from onvizit_api import settings_registry as reg

    assert ("voices.vida.on_prem_voice", "vida", "on_prem") in reg.VOICE_KEYS
    assert reg.REGISTRY["voices.vida.on_prem_voice"].page == "Settings › Voice"
    current = {**reg.defaults(), "voices.on_prem_sexes": {"tr-kadin": "female", "tr-erkek": "male"}}
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate("voices.vida.on_prem_voice", "tr-kadin", current=current)
    assert refused.value.message_tr.startswith("Vida erkek bir karakter")
    assert reg.validate("voices.vida.on_prem_voice", "tr-erkek", current=current) == "tr-erkek"
    unknown = {**current, "voices.vida.on_prem_voice": "tr-yeni"}
    assert ("voices.vida.on_prem_voice", "voice_sex_unknown") in [
        (k, c.code) for k, c in reg.voice_checks(unknown)
    ]


async def test_a_told_confirmation_asked_of_vela_is_still_vidas(pod_factory):
    """The booth asks Vela by name for a line it has no clip for (owner addendum 2026-12-22, item 7); a told
    confirmation never has one, so decision 202 must win over that ask. Any other line asked of Vela is
    hers."""
    one = case(IdentityGenerator(seed=2025), "dahiliye", age=47, sex="F")
    pod = pod_factory(one)
    sid, _ = await pod.begin(one.person.tc, scopes=SCOPES)
    told = told_confirm_text(PHRASES, "tr", _label(pod, "dahiliye"), "Evet")
    for text, who in ((told, "vida"), (OTHER, "vela")):
        r = await pod.client.post(
            f"/api/v1/sessions/{sid}/tts", json={"text_tr": text, "language": "tr", "speaker": "vela"}
        )
        assert r.status_code == 200, r.text
        assert r.json()["speaker"] == who
        assert pod.inference.tts_requests[-1] == {"text_tr": text, "language": "tr", "speaker": who}
