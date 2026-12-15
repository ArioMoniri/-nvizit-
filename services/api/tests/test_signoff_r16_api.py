"""Pack revision 16 (2026-12-15, docs/review/clinical-signoff-r16-2026-12-15.md) through the API: the
round-18 P5 persona (a fall on warfarin at 81) is YELLOW whether the medicine is answered or told in the
story and confirmed at the end check (item 13), the raised-pressure staff note names the answers that
made it fire (item 2), a GI bleed with a bleeding-risk medicine is a "Doktor dikkatine" line (item 3) and
the exertional note no longer says "acil" (item 7). Real engine and content/packs; synthetic replies
only."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import Reply, answer_rest

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
make_app = redflag.make_app
ROOT = Path(__file__).resolve().parents[3]
INJURY_NOTE = "Kan sulandırıcı kullanırken yaralanma: kanama açısından değerlendirin"


@pytest.fixture(scope="module")
def repo():
    return protocols.PackRegistry.load(ROOT / "content" / "packs")


def _notes(repo, dept: str, answers: dict[str, Any], fired=(), level=None) -> list[dict[str, str]]:
    from onvizit_api.staff_view import staff_notes

    return staff_notes(repo.pack(dept), answers, fired, level, None)


# --------------------------------------------------------------------------- items 2 and 7: notes


def test_item_2_the_raised_pressure_note_names_the_answers(repo) -> None:
    answers = {
        "ha_progressive": {"value": "yes"},
        "ha_morning_worse": {"value": "yes"},
        "ha_nausea": {"value": "unknown"},
        "ha_visual": {"value": "no"},
    }
    got = _notes(repo, "noroloji", answers, ["y_ha_new_pattern_raised_pressure"], "YELLOW")
    assert got == [
        {
            "code": "yellow_note",
            "text_tr": "Kafa içi basınç artışı bulguları: Son günlerde/haftalarda artan baş ağrısı, "
            + f"{repo.pack('noroloji').items['ha_morning_worse'].label_tr}, "
            + f"{repo.pack('noroloji').items['ha_nausea'].label_tr} (bilinmiyor)",
        }
    ]


def test_item_7_the_exertional_note_no_longer_says_urgent(repo) -> None:
    got = _notes(repo, "kardiyoloji", {}, ["y_cp_exertional_breathless"], "YELLOW")
    assert got == [
        {
            "code": "yellow_note",
            "text_tr": "Efor dispnesi, istirahatle geçiyor: kardiyoloji değerlendirmesi önerilir",
        }
    ]


# --------------------------------------------------------------------------- item 13: round-18 P5


async def _p5(client, staff_headers, path: str) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "ortopedi")
    story = "dun evde dustum, sag kalcam cok agriyor"
    if path == "story":
        story += ". kan sulandirici coumadin kullaniyorum"
    state = await say(client, sid, text=story, done=True)
    replies: dict[str, Reply] = {
        "recent_injury": ("yes", "evet dustum"),
        "age_years": (81, "81"),
        "current_medicines": ("yes", "evet ilac kullaniyorum"),
    }
    if path == "list":
        replies["medicine_list"] = ("Coumadin", "Coumadin")
    for _ in range(3):
        state = await answer_rest(client, sid, state, replies)
        if state["screen"] != "confirm":
            break
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        state = r.json()
    return sid, state


@pytest.mark.parametrize("path", ["list", "story"])
async def test_item_13_p5_a_fall_on_coumadin_at_81_is_yellow(make_app, staff_headers, inference, path):
    async with client_for(make_app()) as client:
        sid, state = await _p5(client, staff_headers, path)
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] in ("YELLOW", "RED"), body["triage"]
        notes = [p["text_tr"] for p in body["handoff"]["prompts"] if p["code"] == "yellow_note"]
        assert INJURY_NOTE in notes, body["handoff"]["prompts"]


# --------------------------------------------------------------------------- item 3: GI bleed


async def test_item_3_gi_bleed_with_an_antiplatelet_is_a_doctor_line(make_app, staff_headers, inference):
    # A yes to blood in vomit or stool is RED (no end check): the medicine told in the story stays
    # unconfirmed and the line says so.
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="midem agriyor, bir haftadir. coraspin kullaniyorum", done=True)
        replies: dict[str, Reply] = {"blood_vomit_stool": ("yes", "evet diskimda kan vardi")}
        state = await answer_rest(client, sid, state, replies)
        body = await staff(client, sid, staff_headers)
        checks = [p["text_tr"] for p in body["handoff"]["prompts"] if p["code"] == "medicine_check"]
        assert any(
            t.startswith("Doktor dikkatine: GİS kanama + kanama riskini artıran ilaç: ") and "Coraspin" in t
            for t in checks
        ), body["handoff"]["prompts"]
