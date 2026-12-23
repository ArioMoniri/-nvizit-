"""Pack revision 20 (2026-12-19, docs/review/clinical-signoff-r20-2026-12-19.md) through the API, the
signed content only: a baby that does not move alerts the staff from the story under its own red flag and
is asked first (item 1, round-23 P8); a reliever that no longer helps closes the story and is asked first
(item 2, round-23 P3); the colic rule and its staff line fire on the current severity (item 3, round-23
P4); the hip line and the diuretic line reach the staff (items 5 and 9); "Bilmiyorum" to the severity
number asks it in words (item 8). Real engine and content/packs; synthetic replies only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_clarify_api import staff
from tests.test_staff_handoff import answer

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
make_app = redflag.make_app
ROOT = Path(__file__).resolve().parents[3]
COLIC_LINE = "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
HIP_LINE = "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"
DIURETIC_LINE = (
    "Doktor dikkatine: Diüretik kullanırken kısa sürede kilo artışı: kalp yetmezliği açısından değerlendirin"
)


@pytest.fixture(scope="module")
def repo():
    return protocols.PackRegistry.load(ROOT / "content" / "packs")


def _notes(repo, dept: str, answers: dict[str, Any], fired=(), level=None) -> list[dict[str, str]]:
    from onvizit_api.staff_view import staff_notes

    return staff_notes(repo.pack(dept), {k: {"value": v} for k, v in answers.items()}, fired, level, None)


async def _answer_through(
    client, sid: str, state: dict[str, Any], values: dict[str, Any], *, stop: str | None = None
) -> tuple[dict[str, Any], list[str]]:
    """Answer each question (``values`` or its safe value) until ``stop`` is asked or the questions end."""
    asked: list[str] = []
    n = 0
    while state["screen"] in ("question", "red_core") and n < 80:
        n += 1
        q = state["question"]
        item = q["item_id"]
        asked.append(item)
        if item == stop:
            break
        state = await answer(client, sid, item, values.get(item, safe_value(q)), f"r20-{n}")
    return state, asked


def _flagged(handoff: dict[str, Any]) -> set[str]:
    rows = [*(handoff.get("narrative_alert") or []), *handoff["story_red_flags"]]
    return {r["item_id"] for r in rows}


# --------------------------------------------------------------------------- item 1: round-23 P8


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim. sabahtan beri bebek kipirdamiyo",  # P8, as typed: no staff alert, YELLOW for 20 questions
        "34 haftalik hamileyim, bebegim hic hareket etmiyor",
        "hamileyim, bebek hareketleri azaldi",
    ],
)
async def test_item_1_the_baby_not_moving_alerts_staff_from_the_story(
    make_app, staff_headers, inference, story
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        body = await staff(client, sid, staff_headers)
        assert "preg_reduced_movements" in _flagged(body["handoff"]), body["handoff"]
        # Triage waits for the check (P2): no RED from the story alone.
        assert "r_preg_reduced_movements" not in body["triage"]["rules_fired"], body["triage"]
        # The red flag is the next question; a "yes" is RED.
        assert state["screen"] == "question", state["screen"]
        state, asked = await _answer_through(client, sid, state, {}, stop="preg_reduced_movements")
        assert "preg_reduced_movements" in asked[:2], asked
        state = await answer(client, sid, "preg_reduced_movements", "yes", "r20-yes")
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "RED", body["triage"]


@pytest.mark.parametrize("story", ["hamileyim, bebegim hareket ediyor iyi", "hamileyim bebek kipirdiyor"])
async def test_item_1_a_moving_baby_does_not_alert(make_app, staff_headers, inference, story):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        body = await staff(client, sid, staff_headers)
        assert "preg_reduced_movements" not in _flagged(body["handoff"]), body["handoff"]


@pytest.mark.parametrize(
    ("story", "flag"),
    [("hamileyim kanamam var", "preg_vaginal_bleeding"), ("hamileyim, suyum geldi", "preg_fluid_leak")],
)
async def test_item_1_bleeding_and_fluid_alert_under_their_own_flag(
    make_app, staff_headers, inference, story, flag
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        body = await staff(client, sid, staff_headers)
        assert flag in _flagged(body["handoff"]), body["handoff"]


# --------------------------------------------------------------------------- item 2: round-23 P3


async def test_item_2_a_failing_reliever_closes_the_story_and_is_asked_first(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="astimim var. sprey pek ise yaramiyo artik")
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        assert state["screen"] == "question", state["screen"]
        assert state["question"]["item_id"] == "reliever_failing", state["question"]
        # Not a red flag: no staff pre-alert from the row alone (that needs the told numbers too); the
        # staff view lists the told item with its signed label.
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        assert handoff["story_red_flags"] == [], handoff["story_red_flags"]
        told = {r["item_id"]: r["label_tr"] for r in handoff.get("narrative_alert") or []}
        assert told == {"reliever_failing": "Kurtarıcı spreyin etkisinde azalma"}, handoff
        # Confirmed, the revision-19 completion asks the two RED inputs next.
        values = {"reliever_failing": "yes", "night_waking_per_week": 0, "reliever_per_week": 10}
        state, asked = await _answer_through(client, sid, state, values)
        k = asked.index("reliever_failing")
        assert set(asked[k + 1 : k + 3]) == {"night_waking_per_week", "reliever_per_week"}, asked


# --------------------------------------------------------------------------- item 3: round-23 P4


def test_item_3_the_colic_line_on_the_current_severity(repo) -> None:
    answers = {"severity": 9, "uro_nausea": "yes", "pain_sites": ["sol_yan"]}
    got = _notes(repo, "uroloji", answers, ["y_uncontrolled_colic"], "YELLOW")
    assert {"code": "staff_line", "text_tr": COLIC_LINE} in got
    assert {"code": "staff_line", "text_tr": COLIC_LINE} not in _notes(
        repo, "uroloji", {"severity": 9, "uro_nausea": "no"}
    )


async def test_item_3_p4_nine_with_vomiting_fires_the_colic_rule(make_app, staff_headers, inference):
    """P4: "dalga gelince 9 falan", "bi kere kustum"; the worst-severity question (T2) is not what the rule
    depends on any more: it is answered below 8 here."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "uroloji")
        # Pack revision 21 (N3): the staff line also needs a flank pain among the confirmed pain sites, so
        # the story names the flank in a form the site reader reads as one ("böğür"; "sol yanimda" is read
        # as "Diğer": see test_signoff_r21_api).
        state = await say(client, sid, text="sol bogrumde cok kotu agri var", done=True)
        # Pack revision 33 (owner decision 160, on-site round 4): `r_uro_fever_colic` and
        # `r_colic_single_kidney` read the flank sites, so the told flank is checked at once (P10) instead
        # of at the end check; the patient confirms the flank they told (a safe first option would deny it).
        values = {"uro_nausea": "yes", "severity": 9, "severity_worst": 5, "pain_sites": ["sol_yan"]}
        state, asked = await _answer_through(client, sid, state, values)
        assert {"uro_nausea", "severity"} <= set(asked), asked
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "YELLOW", body["triage"]
        assert "y_uncontrolled_colic" in body["triage"]["rules_fired"], body["triage"]
        prompts = [p["text_tr"] for p in body["handoff"]["prompts"]]
        assert COLIC_LINE in prompts, prompts
        assert "Kontrolsüz kolik" not in json.dumps(await patient_summary(client, sid), ensure_ascii=False)


# --------------------------------------------------------------------------- items 5 and 9: staff lines


def test_item_5_the_hip_line_is_a_staff_note(repo) -> None:
    answers = {"recent_injury": "yes", "pain_sites": ["sag_kalca"], "cannot_bear_weight": "hic"}
    got = _notes(repo, "ortopedi", answers, ["y_cannot_bear_weight"], "YELLOW")
    assert {"code": "staff_line", "text_tr": HIP_LINE} in got
    for other in ({**answers, "cannot_bear_weight": "zor"}, {**answers, "recent_injury": "no"}):
        assert {"code": "staff_line", "text_tr": HIP_LINE} not in _notes(repo, "ortopedi", other)


async def test_item_9_weight_gain_on_a_diuretic_reaches_the_staff(make_app, staff_headers, inference):
    # Round-23 P7: Lasix and Beloc, "3 kilo aldım".
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text="ayaklarim sisiyo, nefesim daraliyo yatinca", done=True)
        values = {
            "leg_swelling": "yes",
            "orthopnea": "yes",
            "weight_gain": "yes",
            "current_medicines": "yes",
            "medicine_list": "lasix, beloc",
        }
        state, asked = await _answer_through(client, sid, state, values)
        assert "weight_gain" in asked, asked
        body = await staff(client, sid, staff_headers)
        checks = [p["text_tr"] for p in body["handoff"]["prompts"] if p["code"] == "medicine_check"]
        assert any(t.startswith(f"{DIURETIC_LINE}: ") and "Lasix" in t for t in checks), body["handoff"][
            "prompts"
        ]
        assert "Diüretik" not in json.dumps(await patient_summary(client, sid), ensure_ascii=False)


# --------------------------------------------------------------------------- item 8: round-23 P7


async def test_item_8_dont_know_to_the_number_asks_it_in_words(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="halsizim, bir haftadir", done=True)
        values = {"severity": "unknown", "severity_verbal": "cok"}
        state, asked = await _answer_through(client, sid, state, values)
        assert "severity_verbal" in asked and asked.index("severity") < asked.index("severity_verbal"), asked
        assert "red_core_anything_else" not in asked, asked
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "YELLOW", body["triage"]
        assert "y_high_severity_verbal" in body["triage"]["rules_fired"], body["triage"]
        assert "y_high_severity" not in body["triage"]["rules_fired"], body["triage"]
