"""Pack revision 17 (2026-12-15, docs/review/clinical-signoff-r17-2026-12-15.md) through the API: the
round-20 P4 persona (a fall with a blow to the head on Coumadin) is RED whether the medicine is answered
or told in the story and confirmed at the end check (item 1); a fever with fluids not kept down is RED in
urology (item 4); the reliever staff line (item 7); a stated pregnancy is written "Gebe olduğunu
belirtiyor." in the staff story (item 12). Real engine and content/packs; synthetic replies only."""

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
RELIEVER_NOTE = "Kurtarıcı inhaler sık ve yanıtsız"


@pytest.fixture(scope="module")
def repo():
    return protocols.PackRegistry.load(ROOT / "content" / "packs")


def _notes(repo, dept: str, answers: dict[str, Any], fired=(), level=None) -> list[dict[str, str]]:
    from onvizit_api.staff_view import staff_notes

    return staff_notes(repo.pack(dept), answers, fired, level, None)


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


# --------------------------------------------------------------------------- item 7: the staff line


def test_item_7_the_reliever_line(repo) -> None:
    got = _notes(
        repo, "gogus_hastaliklari", {"reliever_failing": {"value": "yes"}}, ["y_reliever_failing"], "YELLOW"
    )
    assert got == [{"code": "rule_note", "text_tr": RELIEVER_NOTE}]


# --------------------------------------------------------------------------- item 1: round-20 P4


@pytest.mark.parametrize("path", ["list", "story"])
async def test_item_1_a_head_strike_on_coumadin_is_red(make_app, staff_headers, inference, path):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        story = "dun evde dustum, basimi dolaba carptim, sol bilegim agriyor"
        if path == "story":
            story += ". kan sulandirici coumadin kullaniyorum"
        state = await say(client, sid, text=story, done=True)
        replies: dict[str, Reply] = {
            "recent_injury": ("yes", "evet dustum"),
            "fall_head_strike": ("yes", "evet basimi carptim"),
            "age_years": (83, "83"),
            "current_medicines": ("yes", "evet ilac kullaniyorum"),
        }
        if path == "list":
            replies["medicine_list"] = ("Coumadin", "Coumadin")
        await _finish(client, sid, state, replies)
        body = await staff(client, sid, staff_headers)
        from tests.test_medicine_capture import events as _events

        for e in await _events(app, sid):
            print("F4DEBUG", path, e.seq, e.type, {k: v for k, v in e.payload.items() if k != "text_ref"})
        state = (await client.get(f"/api/v1/sessions/{sid}")).json()
        print("F4DEBUG", path, "facts", state.get("pending_confirmations"), body["triage"])
        assert body["triage"]["level"] == "RED", body["triage"]


# --------------------------------------------------------------------------- item 4: urology severity


async def test_item_4_fever_and_fluids_not_kept_down_is_red(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "uroloji")
        state = await say(client, sid, text="4 gundur idrar yaparken yaniyor, sol yanim agriyor", done=True)
        replies: dict[str, Reply] = {
            "fever_present": ("yes", "evet atesim var"),
            "uro_no_fluids": ("yes", "evet ne icsem kusuyorum"),
        }
        await _finish(client, sid, state, replies)
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "RED", body["triage"]


# --------------------------------------------------------------------------- item 12: staff story


async def test_item_12_a_stated_pregnancy_in_the_staff_story(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="kontrol icin geldim, bulantim var", done=True)
        replies: dict[str, Reply] = {
            "sex": ("kadin", "kadin"),
            "age_years": (31, "31"),
            "pregnancy": ("yes", "evet hamileyim"),
            "gestation_weeks": (7, "7"),
        }
        await _finish(client, sid, state, replies)
        body = await staff(client, sid, staff_headers)
        assert "Gebe olduğunu belirtiyor." in body["story_text_tr"], body["story_text_tr"]
        assert "Gebelik olasılığı olduğunu" not in body["story_text_tr"]
