"""Simulation round 16 (rules only), the records layer through the API.

- M4: a reply asking why the question is asked ("ne alakası var kolesterolle?") fills no long-term illness; a
  list reply that denies having any ("benim hastalığım yok ki") answers its parent "no" and stores no list.
- M9: an option named only in part is never coded (neither from the answer nor an edit); the words stay with
  the fact for staff, and an edit naming no option keeps the fact with the words as a note (``noted``).
"""

from __future__ import annotations

from typing import Any

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import answer_rest, staff_rows, told
from tests.test_r14_facts import _finish

make_app = redflag.make_app

P2_STORY = (
    "kizariklik var",
    "ellerimde oldu iki elde de, parmak aralarinda falan. cok kasiniyo",
    "3 hafta oldu heralde. yeni deterjan ve yumusatici aldim ondan sonra basladi gibi",
)
P2_CHOLESTEROL = "ne alakasi var kolesterolle? yok bilmiyom olcturmedim"
P2_LIST = "ne hastaligi? benim hastaligim yok ki, sadece bu ellerdeki"
P2_APPEARANCE = "kirmizi, biraz da kurudu catladi parmak aralari"
P2_EDIT = "kirmizi, kuru ve catlak; kabarik degil"


async def _p2(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
    for k, text in enumerate(P2_STORY):
        state = await say(client, sid, text=text, done=k == len(P2_STORY) - 1)
    return sid, state


async def test_m4_why_asked_cholesterol_reply_tells_no_long_term_illness(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p2(client, staff_headers)
        state = await answer_rest(client, sid, state, {"high_cholesterol": ("no", P2_CHOLESTEROL)})
        assert state["screen"] == "confirm", state["screen"]
        facts = told(state)
        assert "chronic_illness" not in facts and "chronic_illness_list" not in facts, facts


async def test_m4_a_denied_list_answers_its_parent_no_and_stores_no_list(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p2(client, staff_headers)
        replies = {"chronic_illness": ("yes", "evet"), "chronic_illness_list": (P2_LIST, P2_LIST)}
        state = await answer_rest(client, sid, state, replies)
        state = await _finish(client, sid, state)
        rows = staff_rows(await staff(client, sid, staff_headers))
        assert rows["chronic_illness"]["value_tr"].startswith("Hayır"), rows["chronic_illness"]
        assert "hastalığım yok" in str(rows["chronic_illness"]["value_tr"])  # the words, for staff
        listed = rows.get("chronic_illness_list")
        assert listed is None or listed.get("status") != "answered", listed


# Pack revision 15 (sign-off item 20) split "Kırmızı ve kabarık" into "Kırmızı" and "Kabarık": the redness the
# r16 patient said is now an option named in full, so an end-check edit naming it applies it.


async def test_m9_the_redness_edit_applies_the_split_option(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p2(client, staff_headers)
        state = await answer_rest(client, sid, state, {"skin_appearance": (["kuru_catlak"], P2_APPEARANCE)})
        assert state["screen"] == "confirm", state["screen"]
        pending = [f for f in state["pending_confirmations"] if f["item_id"] == "skin_appearance"]
        assert all("kirmizi_kabarik" not in (f["value"] or []) for f in pending), pending
        decisions = [
            {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
            if f["item_id"] != "skin_appearance"
        ]
        decisions += [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": P2_EDIT}} for f in pending
        ]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        for result in r.json()["edit_results"]:
            assert result["status"] == "applied" and result["value"] == ["kuru_catlak", "kirmizi"], result
        await _finish(client, sid, r.json())
        rows = staff_rows(await staff(client, sid, staff_headers))
        shown = str(rows["skin_appearance"]["value_tr"])
        assert "Kuru" in shown and "Kırmızı" in shown and "Kabarık" not in shown, shown


async def test_m9_an_edit_naming_only_the_redness_adds_it(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p2(client, staff_headers)
        state = await answer_rest(client, sid, state, {"skin_appearance": (["kuru_catlak"], P2_APPEARANCE)})
        pending = [f for f in state["pending_confirmations"] if f["item_id"] == "skin_appearance"]
        assert pending, state["pending_confirmations"]
        decisions = [
            {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
            if f["item_id"] != "skin_appearance"
        ]
        decisions += [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": "kirmizi"}} for f in pending
        ]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        for result in r.json()["edit_results"]:
            assert result["status"] == "applied" and result["value"] == ["kuru_catlak", "kirmizi"], result
