"""Pack revision 19 (2026-12-18, docs/review/clinical-signoff-r19-2026-12-18.md) through the API: an
uncontrolled colic is YELLOW with its staff line and a fever with confusion gives the dahiliye staff line
(items 2 and 3); a failing reliever is followed by the night waking (item 1, round-22 P5); a relative's
"sacmaliyo, bizi tanimiyo" alerts the staff from the story (item 5, round-22 P8); the kardiyoloji RED core
asks the radiation and the nausea after age and sex (item 12, round-22 P3). Real engine and content/packs;
synthetic replies only."""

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
FEVER_CONFUSION_LINE = "Doktor dikkatine: Ateş + bilinç değişikliği: sepsis/İYE açısından değerlendirin"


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
        state = await answer(client, sid, item, values.get(item, safe_value(q)), f"r19-{n}")
    return state, asked


# --------------------------------------------------------------------------- items 2 and 3: staff lines


def test_item_2_the_colic_line_is_a_staff_note(repo) -> None:
    answers = {"severity_peak": 9, "uro_nausea": "yes", "pain_sites": ["sol_yan"]}
    got = _notes(repo, "uroloji", answers, ["y_uncontrolled_colic"], "YELLOW")
    assert {"code": "staff_line", "text_tr": COLIC_LINE} in got
    assert {"code": "staff_line", "text_tr": COLIC_LINE} not in _notes(
        repo, "uroloji", {"severity_peak": 9, "uro_nausea": "no"}
    )


def test_item_3_the_fever_and_confusion_line_is_a_staff_note(repo) -> None:
    got = _notes(
        repo, "dahiliye", {"fever_present": "yes", "drowsy_confused": "yes"}, ["r_drowsy_confused"], "RED"
    )
    assert {"code": "staff_line", "text_tr": FEVER_CONFUSION_LINE} in got
    assert _notes(repo, "dahiliye", {"fever_present": "yes", "drowsy_confused": "no"}) == []


async def test_item_2_uncontrolled_colic_reaches_the_staff_and_stays_off_the_patient_page(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "uroloji")
        # Pack revision 21 (N3): the staff line also needs a flank pain among the confirmed pain sites, so
        # the story names the flank in a form the site reader reads as one ("böğür"; "sol yanimda" is read
        # as "Diğer": see test_signoff_r21_api).
        state = await say(client, sid, text="sol bogrumde cok kotu agri var", done=True)
        # Pack revision 33 (owner decision 160, on-site round 4): `r_uro_fever_colic` and
        # `r_colic_single_kidney` read the flank sites, so the told flank is checked at once (P10) instead
        # of at the end check; the patient confirms the flank they told (a safe first option would deny it).
        values = {"uro_nausea": "yes", "severity": 9, "severity_worst": 9, "pain_sites": ["sol_yan"]}
        state, asked = await _answer_through(client, sid, state, values)
        assert {"uro_nausea", "severity_worst"} <= set(asked), asked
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


# --------------------------------------------------------------------------- item 1: round-22 P5


async def test_item_1_the_night_waking_follows_a_failing_reliever(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(
            client, sid, text="astimim var, nefesim daraliyo, ventolin pek ise yaramiyo artik", done=True
        )
        values = {
            "wheeze": "yes",
            "reliever_failing": "yes",
            "night_waking_per_week": 0,
            "reliever_per_week": 10,
        }
        state, asked = await _answer_through(client, sid, state, values)
        assert "reliever_failing" in asked, str(asked)
        k = asked.index("reliever_failing")
        # The inputs that would complete r_reliever_failing_severe and are not yet answered come next.
        left = {"night_waking_per_week", "reliever_per_week"} - set(asked[:k])
        assert left and set(asked[k + 1 : k + 1 + len(left)]) == left, str(asked)


# --------------------------------------------------------------------------- item 5: round-22 P8


@pytest.mark.parametrize(
    "story", ["annem icin yaziyorum. 2 gundur sacmaliyo, bizi tanimiyo gibi bazen", "babam bizi tanimiyo"]
)
async def test_item_5_a_relatives_dialect_confusion_alerts_staff(make_app, staff_headers, inference, story):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        body = await staff(client, sid, staff_headers)
        handoff = body["handoff"]
        flagged = {
            r["item_id"] for r in [*(handoff.get("narrative_alert") or []), *handoff["story_red_flags"]]
        }
        assert "drowsy_confused" in flagged, handoff.get("narrative_alert")
        # Triage waits for the check (P2): no RED from the story alone.
        assert "r_drowsy_confused" not in body["triage"]["rules_fired"], body["triage"]


# --------------------------------------------------------------------------- item 12: round-22 P3


async def test_item_12_the_red_core_asks_radiation_and_nausea(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text="gogsum sikisiyo", done=True)
        values = {"chest_pain_present": "yes", "cp_cold_sweat": "yes", "age_years": 58, "sex": "erkek"}
        n = 0
        while state["screen"] == "question" and n < 40:
            n += 1
            q = state["question"]
            state = await answer(client, sid, q["item_id"], values.get(q["item_id"], safe_value(q)), f"q{n}")
        assert state["screen"] == "red_core", state["screen"]
        # Age and sex first, then the department's radiation and nausea (age and sex answered before RED
        # are not asked again).
        _, asked = await _answer_through(client, sid, state, values)
        before = [i for i in ("age_years", "sex") if i not in asked]
        assert [*before, *asked][:4] == ["age_years", "sex", "cp_radiation", "cp_nausea"], asked
