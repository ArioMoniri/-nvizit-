"""Pack revision 18 (2026-12-16, docs/review/clinical-signoff-r18-2026-12-16.md) through the API: vomiting
after a blow to the head is RED (item 1, round-21 P3); a story with a cold sweat alerts the staff at once
(item 2); the pack's "Doktor dikkatine" lines reach the staff handoff (item 4); "hiç basamıyorum" is still the
weight-bearing YELLOW and "kullanabiliyom ama zor" no longer is (item 6); a relative's words are labelled
"Yakınının sözleri" (item 7). Real engine and content/packs; synthetic replies only."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r11_brief import answer_until, staff_rows
from tests.test_r12_told import Reply, answer_rest

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
make_app = redflag.make_app
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def repo():
    return protocols.PackRegistry.load(ROOT / "content" / "packs")


def _notes(repo, dept: str, answers: dict[str, Any], fired=(), level=None) -> list[dict[str, str]]:
    from onvizit_api.staff_view import staff_notes

    return staff_notes(repo.pack(dept), {k: {"value": v} for k, v in answers.items()}, fired, level, None)


async def _finish(client, sid: str, state: dict[str, Any], replies: dict[str, Reply]) -> dict[str, Any]:
    for _ in range(3):
        state = await answer_rest(client, sid, state, replies)
        if state["screen"] != "confirm":
            break
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        state = r.json()
    return state


# --------------------------------------------------------------------------- item 4: staff lines


def test_item_4_the_staff_lines_are_staff_notes(repo) -> None:
    got = _notes(repo, "ortopedi", {"on_blood_thinner": "yes", "fall_head_strike": "yes"}, [], "RED")
    assert {"code": "staff_line", "text_tr": "Doktor dikkatine: Antikoagülan + başa darbe"} in got
    got = _notes(
        repo,
        "kardiyoloji",
        {"leg_swelling": "yes", "pnd": "yes", "age_years": 72},
        ["y_hf_pattern"],
        "YELLOW",
    )
    assert {
        "code": "staff_line",
        "text_tr": "Doktor dikkatine: Kalp yetmezliği bulguları: ödem + ortopne/PND",
    } in got
    got = _notes(repo, "uroloji", {"fever_present": "yes", "chills": "yes", "pain_sites": ["sag_yan"]})
    assert {
        "code": "staff_line",
        "text_tr": "Doktor dikkatine: Sepsis şüphesi: ateş + titreme + yan ağrısı",
    } in got
    assert _notes(repo, "uroloji", {"fever_present": "yes", "chills": "no", "pain_sites": ["sag_yan"]}) == []


# --------------------------------------------------------------------------- item 1: round-21 P3


async def test_item_1_vomiting_after_a_blow_to_the_head_is_red(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text="dun merdivenden dustum, sol bilegim agriyor", done=True)
        replies: dict[str, Reply] = {
            "recent_injury": ("yes", "evet dustum"),
            "fall_head_strike": ("yes", "evet basimi basamaga vurdum"),
            "head_injury_vomiting": ("yes", "evet bir kere kustum"),
            "on_blood_thinner": ("no", "hayir"),
            "age_years": (45, "45"),
        }
        await _finish(client, sid, state, replies)
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "RED", body["triage"]
        assert "r_head_injury_vomiting" in body["triage"]["rules_fired"], body["triage"]


# --------------------------------------------------------------------------- item 2: the story alert


async def test_item_2_a_cold_sweat_in_the_story_alerts_staff_at_once(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text="gogsum sikisiyo, soguk ter dokuyorum")
        assert state["narrative"]["closed_reason"] == "red_flag"
        body = await staff(client, sid, staff_headers)
        flagged = {r["item_id"] for r in body["handoff"].get("story_red_flags") or []}
        assert "cp_cold_sweat" in flagged, body["handoff"].get("story_red_flags")
        # Triage waits for the patient's check (P2).
        assert body["triage"]["level"] != "RED" or body["triage"]["rules_fired"] != ["r_cp_cold_sweat"]


# --------------------------------------------------------------------------- item 6: the injured limb


@pytest.mark.parametrize(
    ("words", "yellow"),
    [
        (("hic", "hic basamiyorum"), True),
        (("zor", "kullanabiliyom ama zor"), False),
    ],
)
async def test_item_6_only_not_at_all_is_the_yellow(make_app, staff_headers, inference, words, yellow):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text="dun maçta dizimi burktum", done=True)
        replies: dict[str, Reply] = {
            "recent_injury": ("yes", "evet burktum"),
            "cannot_bear_weight": words,
            "fall_head_strike": ("no", "hayir"),
            "age_years": (25, "25"),
        }
        await _finish(client, sid, state, replies)
        body = await staff(client, sid, staff_headers)
        assert ("y_cannot_bear_weight" in body["triage"]["rules_fired"]) is yellow, body["triage"]


# --------------------------------------------------------------------------- item 7: a relative's words


@pytest.mark.parametrize(
    ("story", "label"),
    [
        ("annem icin yaziyorum, sag dizi agriyor", "Yakınının sözleri"),
        ("sağ dizim ağrıyor", "Hastanın sözleri"),
    ],
)
async def test_item_7_a_relatives_words_are_labelled_as_theirs(
    make_app, staff_headers, inference, story, label
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text=story, done=True)
        swollen = ("no", "aksam sisiyo dedim. kizariklik sicaklik yok")
        state = await answer_until(client, sid, state, {}, texts={"hot_swollen_joint": swollen})
        body = await staff(client, sid, staff_headers)
        row = staff_rows(body)["hot_swollen_joint"]
        assert f"({label}: aksam sisiyo dedim)" in row["value_tr"], row
        assert body["informant"] == ("proxy" if label == "Yakınının sözleri" else "patient")
        # Staff only.
        assert "Yakınının" not in json.dumps(await patient_summary(client, sid), ensure_ascii=False)


async def test_item_4_the_anticoagulant_line_reaches_the_staff_handoff(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(
            client, sid, text="dun evde dustum, basimi dolaba carptim, sol bilegim agriyor", done=True
        )
        replies: dict[str, Reply] = {
            "recent_injury": ("yes", "evet dustum"),
            "fall_head_strike": ("yes", "evet basimi carptim"),
            "age_years": (83, "83"),
            "current_medicines": ("yes", "evet ilac kullaniyorum"),
            "medicine_list": ("Coumadin", "Coumadin"),
        }
        await _finish(client, sid, state, replies)
        body = await staff(client, sid, staff_headers)
        prompts = [p["text_tr"] for p in body["handoff"]["prompts"]]
        assert "Doktor dikkatine: Antikoagülan + başa darbe" in prompts, prompts
        assert "Antikoagülan" not in json.dumps(await patient_summary(client, sid), ensure_ascii=False)
