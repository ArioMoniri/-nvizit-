"""The allergen lexicon over the API (live bug: "pamador" to "Neye alerjiniz var?" was stored as typed and
never recognised): interpret reads allergens with their category, the confirmed entry keeps the patient's
word ("Domates (pamador)") for staff and the panel, the allergy question in dermatology, chest diseases
and ENT offers recall chips, and an exposure linked to a reaction in another reply is a told allergy
(pending, P2)."""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import pending, reply, to_question
from tests.test_medicine_capture import interpret, panel_item

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def test_allergy_list_reads_allergens_with_category(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "allergy_list")
        assert state["question"]["recall_tr"] is None  # genel: no recall chips
        body = await interpret(client, sid, "allergy_list", "pamador, kedi tüyü ve penisilin")
        assert "+allergens_tr@" in body["lexicon_version"]
        got = [(e["name"], e["code"], e["ingredient"], e["category"], e["status"]) for e in body["entries"]]
        assert got == [
            ("Domates", "tomato", None, "food", "ok"),
            ("Kedi tüyü", "cat", None, "environment", "ok"),
            ("penisilin", None, "penisilin", "drug_class", "ok"),
        ]
        assert body["entries"][0]["display"] == "Domates (pamador)"
        # a word neither lexicon knows: no entry, the text stays as typed
        assert (await interpret(client, sid, "allergy_list", "zırtapoz"))["entries"] == []


async def test_a_confirmed_allergen_keeps_the_patients_word_for_staff_and_the_panel(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        body = {
            "item_id": "allergy_list",
            "value": "Domates (pamador), deterjan",
            "mode": "typed",
            "client_ts": "al1",
            "text": "pamador, deterjan",
            "entries": [
                {
                    "said": "pamador",
                    "name": "Domates",
                    "code": "tomato",
                    "match": "exact",
                    "score": 1.0,
                    "decision": "confirmed",
                },
                {
                    "said": "deterjan",
                    "name": "Çamaşır deterjanı",
                    "match": "exact",
                    "score": 1.0,
                    "decision": "confirmed",
                },
                {"said": "xyz", "name": "Xyz", "code": "made-up", "decision": "typed"},
            ],
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [lst] = [x for x in summary["handoff"]["lists"] if x["item_id"] == "allergy_list"]
        lines = [(x["line_tr"], x["code"], x["category"], x["category_tr"]) for x in lst["entries"]]
        assert lines == [
            ("Domates (pamador) · besin", "tomato", "food", "besin"),
            ("Çamaşır deterjanı · temas / ev ürünü", "laundry_detergent", "contact", "temas / ev ürünü"),
            ("Xyz", None, None, None),  # an unknown code is dropped; the typed name stays
        ]
        names = [e["name"] for e in panel_item(r.json(), "allergy_list")["entries"]]
        assert names == ["Domates (pamador)", "Çamaşır deterjanı", "Xyz"]


@pytest.mark.parametrize(
    ("dept", "chips"), [("dermatoloji", True), ("gogus_hastaliklari", True), ("kulak_burun_bogaz", True)]
)
async def test_recall_chips_with_the_allergy_question(make_app, staff_headers, inference, dept, chips):
    async with client_for(make_app()) as client:
        _, state = await to_question(client, staff_headers, inference, "allergy_list", dept)
        q = state["question"]
        assert (q["recall_tr"] is not None) is chips
        assert q["recall_tr"][0] == "Çamaşır deterjanı"
        assert q["recall_hint_tr"].startswith("Çoğu kişinin aklına gelmeyenler")


async def test_an_exposure_in_another_reply_is_a_told_allergy(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        # Kit 3f: the allergy question now comes before the medicines one (the rules' blocks, #424), so the
        # exposure is said to a question asked before it, where it can still be told.
        sid, _ = await to_question(client, staff_headers, inference, "severity")
        text = "5 diyeyim. ama yeni deterjan kullanınca kaşınıyorum"
        state = await reply(client, sid, "severity", 5, text, "t1")
        told = pending(state)
        assert told["allergies"]["value"] == "yes"
        # told, not answered: it reaches triage only once the patient confirms it (P2)
        done = [
            i["item_id"]
            for s in state["collected"]["sections"]
            for i in s["items"]
            if i.get("status") == "done"
        ]
        assert "allergies" not in done


async def test_an_exposure_in_the_story_is_a_told_allergy(make_app, staff_headers, inference):
    from tests.test_confirm_redflag import at_narrative, say

    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
        inference.extract_facts = []
        state = await say(
            client, sid, text="kollarımda döküntü var. yumuşatıcıdan sonra başladı, kaşınıyor", done=True
        )
        assert pending(state).get("allergies", {}).get("value") != "yes"  # no reaction and link in one clause
        sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
        state = await say(client, sid, text="kollarım kaşınıyor. yumuşatıcıdan sonra döküntü oldu", done=True)
        assert pending(state)["allergies"]["value"] == "yes"
