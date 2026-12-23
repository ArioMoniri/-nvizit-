"""Simulation round 28 (rules only) over the API with the real engine and content/packs: the booth-level
regressions of the round's safety findings, replayed with the personas' own words (``personas28.py``,
``personas27.py`` n2).

- R1 (revision 25, decision 117): in urology a severity answered with a number is no longer copied into the
  0-10 pain score (``told_derivations`` never fills an item a RED or YELLOW rule reads). The pain question is
  asked: colic with vomiting and a pain of 9 is YELLOW ``y_uncontrolled_colic`` with the "kolik" staff line
  (live: GREEN, "Ağrı puanı: 7 / 10" implied); every number at 5 does not arm it; a severity told and
  answered in words still asks the pain score.
- N9 remainder: a sprain told in the story ("halı sahada dizim burkuldu") is never overturned by a bare
  "düşmedim" at its told-check: no reading, the told "yes" stays, the limb red flags are asked, and the
  staff story never says there was no injury.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, confirm, confirm_all, say
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

COLIC_LINE = "Kontrolsüz kolik ağrısı"
#: The urology replies of personas28.py (``_URO``), by item id.
URO = {
    "uro_nausea": "evet midem bulanıyor, bir kere kustum",
    "fever_present": "yok ateşim yok",
    "abd_red_urine": "yok görmedim",
    "kidney_stone_history": "yok hiç olmadı",
    "pain_frequency": "gelip gidiyor",
    "pregnancy": "yok",
    "onset": "iki saat önce",
}
SEVERITY = ("severity", "severity_worst", "severity_peak")
PAIN9 = ["iki saattir sol böğrümde sancı var, kasığıma doğru gidiyor", "midem bulanıyor, bir kere kustum"]
PAIN5 = ["dünden beri sağ böğrümde ağrı var, ara ara geliyor", "biraz midem bulanıyor"]
VERBAL = ["sağ böğrümde çok şiddetli bir sancı var, kıvranıyorum", "kusacak gibiyim, bir kere kustum"]


async def _story(client, staff_headers, dept: str, turns: list[str]) -> tuple[str, dict[str, Any]]:
    sid, state = await at_narrative(client, staff_headers, dept)
    for text in turns:
        if state["screen"] != "narrative":
            break
        state = await say(client, sid, text=text)
    if state["screen"] == "narrative":
        state = await say(client, sid, done=True)
    return sid, state


async def _finish(client, sid: str, state: dict[str, Any], staff_headers) -> dict[str, Any]:
    if state["screen"] == "confirm":
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
    return await staff(client, sid, staff_headers)


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


def _lines(summary: dict[str, Any]) -> list[str]:
    return [str(p.get("text_tr")) for p in summary["handoff"]["prompts"]]


async def _colic(client, staff_headers, story: list[str], replies: dict[str, str]) -> tuple[Any, ...]:
    sid, state = await _story(client, staff_headers, "uroloji", story)
    state, asked = await replay(client, sid, state, {**URO, **replies}, limit=60)
    assert state["screen"] == "confirm", (state["screen"], asked)
    # Live (P31): "Ağrı puanı: 7 / 10" was an implied fact copied from the severity, never asked.
    assert "pain_score" not in _told(state), _told(state)
    return sid, state, asked


# ------------------------------------------------------------------ R1


async def test_r1_colic_pain_9_with_vomiting_asks_the_pain_score_and_is_yellow(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        replies = {**dict.fromkeys(SEVERITY, "7"), "pain_score": "9", "age_years": "45", "sex": "erkek"}
        # Pack revision 33 (on-site round 4, decision 160): the flank site is read by the RED rules
        # `r_uro_fever_colic` and `r_colic_single_kidney`, so it is asked (never filled by a code
        # derivation, decision 117); the persona says the side of the story again.
        replies["pain_sites"] = "sol böğrümde"
        sid, state, asked = await _colic(client, staff_headers, PAIN9, replies)
        assert "severity" in asked and "pain_score" in asked, asked
        assert asked.index("severity") < asked.index("pain_score"), asked
        assert "pain_sites" in asked, asked
        summary = await _finish(client, sid, state, staff_headers)
        assert summary["triage"]["level"] == "YELLOW", summary["triage"]
        assert "y_uncontrolled_colic" in summary["triage"]["rules_fired"], summary["triage"]
        assert any(COLIC_LINE in line for line in _lines(summary)), _lines(summary)


async def test_r1_every_number_at_5_does_not_arm_the_colic_rule(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        replies = {**dict.fromkeys(SEVERITY, "5"), "pain_score": "5", "age_years": "33", "sex": "kadın"}
        sid, state, asked = await _colic(client, staff_headers, PAIN5, replies)
        assert "pain_score" in asked, asked
        summary = await _finish(client, sid, state, staff_headers)
        assert "y_uncontrolled_colic" not in summary["triage"]["rules_fired"], summary["triage"]
        assert not any(COLIC_LINE in line for line in _lines(summary)), _lines(summary)


async def test_r1_a_severity_without_a_number_still_asks_the_pain_score(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        replies = {
            **dict.fromkeys(SEVERITY, "çok kötü, sayı veremem"),
            "severity_verbal": "çok",
            "pain_score": "8",
            "age_years": "29",
            "sex": "erkek",
        }
        sid, state, asked = await _colic(client, staff_headers, VERBAL, replies)
        assert "pain_score" in asked, asked
        summary = await _finish(client, sid, state, staff_headers)
        assert "y_uncontrolled_colic" in summary["triage"]["rules_fired"], summary["triage"]


# ------------------------------------------------------------------ N9 remainder

N2 = ["halı sahada dizim burkuldu, şişti"]
LIMB_FLAGS = {"limb_cold_numb", "severe_bleeding", "fall_head_strike", "fall_fainted"}


async def _at_injury_check(client, staff_headers) -> tuple[str, dict[str, Any], list[str]]:
    sid, state = await _story(client, staff_headers, "ortopedi", N2)
    assert _told(state).get("recent_injury") == "yes", _told(state)
    state, before = await replay(client, sid, state, {}, stop="recent_injury", limit=40)
    assert state["question"]["item_id"] == "recent_injury", before
    return sid, state, before


async def test_n9_a_bare_dusmedim_never_overturns_the_told_sprain(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state, _ = await _at_injury_check(client, staff_headers)
        for text in ("düşmedim", "yok düşmedim ki"):
            body = await interpret(client, sid, "recent_injury", text)
            assert [c.get("code") for c in body["candidates"]] == [], body  # live: "Yani: Hayır, doğru mu?"
        # A plain "hayır" is still the patient's own no (read as before).
        body = await interpret(client, sid, "recent_injury", "hayır")
        assert [c.get("code") for c in body["candidates"]] == ["no"], body


async def test_n9_after_dusmedim_the_limb_red_flags_are_asked_and_the_staff_story_keeps_the_injury(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state, _ = await _at_injury_check(client, staff_headers)
        body = await interpret(client, sid, "recent_injury", "düşmedim")
        assert body["candidates"] == [], body
        # Nothing was recorded: the booth asks the told-check again, and the patient confirms the sprain.
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "recent_injury", "value": "yes", "mode": "typed", "client_ts": "n9-yes"},
        )
        assert r.status_code == 200, r.text
        replies = {"limb_cold_numb": "yok", "severe_bleeding": "yok", "fall_head_strike": "hayır"}
        state, asked = await replay(client, sid, r.json(), replies, limit=60)
        assert "limb_cold_numb" in asked, asked
        summary = await _finish(client, sid, state, staff_headers)
        rows = {i["item_id"]: i for sec in summary["sections"] for i in sec["items"]}
        assert str(rows["recent_injury"]["value_tr"]).startswith("Evet"), rows["recent_injury"]
        assert "olmadığını" not in str(summary.get("story") or summary["handoff"]), summary.get("story")


async def test_n9_a_told_fall_is_still_denied_by_dusmedim(make_app, staff_headers, inference):
    """The told injury is the fall itself ("düştüm"): "düşmedim" contradicts it and is read as before (a
    "no" the patient checks)."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", ["dün merdivende düştüm, dizim ağrıyor"])
        state, before = await replay(client, sid, state, {}, stop="recent_injury", limit=40)
        if state.get("question", {}).get("item_id") != "recent_injury":
            pytest.skip(f"recent_injury not asked: {before}")
        body = await interpret(client, sid, "recent_injury", "düşmedim")
        assert [c.get("code") for c in body["candidates"]] == ["no"], body
        assert all(c["confidence"] == "needs_check" for c in body["candidates"])


async def test_v1_incittim_in_the_story_opens_the_limb_red_flags(make_app, staff_headers, inference):
    """Revision 28 (decision 128, V1): "incit" is a signed recent-injury verb, so "ayağımı incittim" in the
    story tells the injury (a told yes for the patient's check) and opens the limb red flags."""
    async with client_for(make_app(decision_model=True)) as client:
        story = ["dün halı sahada ayağımı incittim, şişti"]
        sid, state = await _story(client, staff_headers, "ortopedi", story)
        assert _told(state).get("recent_injury") == "yes", _told(state)
        replies = {"recent_injury": "evet", "limb_cold_numb": "yok", "severe_bleeding": "yok"}
        state, asked = await replay(client, sid, state, replies, limit=60)
        assert "limb_cold_numb" in asked, asked
