"""Simulation round 13 (rules only) over the API with the real engine and content/packs: medicines and
allergies. Each case replays the quoted replies of the round-13 transcripts.

- C1: "penisiline alerjim var" to the allergy question, "ventalin … largopen verdi onu içiyorum hala" to
  the regular-medicine yes/no question and "az önce söyledim, ventalin bi de largopen" to the list
  question end as entries Ventolin and Largopen, and the staff view carries the signed "Doktor
  dikkatine" penicillin group line, whatever the level.
- M5: the list keeps every medicine and goes to the end check when a name was read fuzzily; a
  medicine clause never fills the chronic-illness list; "Kullanılan ilaçlar" is not covered without a
  name.
- m7: the allergy list keeps the reaction words.

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import Reply, answer_rest, told

pytestmark = pytest.mark.integration
make_app = redflag.make_app

ALLERGY_REPLY = (
    "penisiline alerjim var, kurdeşen döktürmüştü. bi de pisik tüyü ve ev tozu dokunuyo, "
    "parfüm yumuşatıcı kokusu da öksürtüyo"
)
MEDICINE_REPLY = (
    "mavi fısfıs ventalin kullanıyorum, son zamanlar haftada 4 5 kere. bi de boğazım için doktor "
    "largopen verdi onu içiyorum hala"
)
LIST_REPLY = "az önce söyledim, ventalin bi de largopen"


async def _p6(
    client, staff_headers, confirm: bool = True, edit: str | None = None
) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
    state = await say(
        client,
        sid,
        text="merhaba, astımım var kucuklukten beri. son zamanlar cok kötülestı geceleri nefes alamıyorum",
        done=True,
    )
    replies: dict[str, Reply] = {
        "allergies": ("yes", ALLERGY_REPLY),
        "current_medicines": ("yes", MEDICINE_REPLY),
        "medicine_list": (LIST_REPLY, LIST_REPLY),
    }
    state = await answer_rest(client, sid, state, replies)
    if confirm and state["screen"] == "confirm":
        decisions = [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": edit}}
            if edit is not None and f["item_id"] == "allergy_list"
            else {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
        ]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        state = r.json()
        # Pack revision 16 (item 13): the confirmed allergy list meets Largopen (penicillin group): the clash
        # marker is set at the end check and asks the current-reaction questions (pack revision 15 item 1).
        state = await answer_rest(client, sid, state, {}, tag="x")
    return sid, state


@pytest.mark.parametrize(
    "edit", [None, "penisiline alerjim var, kurdeşen yapıyor, bir de pisik tüyü ve ev tozu dokunuyor"]
)
async def test_c1_penicillin_allergy_and_largopen_reach_the_staff_view(
    make_app, staff_headers, inference, edit
):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p6(client, staff_headers, edit=edit)
        assert state["screen"] == "summary", state["screen"]
        body = await staff(client, sid, staff_headers)
        handoff = body["handoff"]
        lists = {x["item_id"]: x for x in handoff["lists"]}
        names = [e.get("name") for e in (lists.get("medicine_list") or {}).get("entries") or []]
        assert "Largopen" in names and "Ventolin" in names, lists
        checks = [p["text_tr"] for p in handoff["prompts"] if p["code"] == "medicine_check"]
        assert any("Largopen" in t and t.startswith("Doktor dikkatine") for t in checks), handoff["prompts"]
        assert body["triage"]["level"] in ("GREEN", "YELLOW")


async def test_c1_the_yes_reply_keeps_the_names_as_the_told_list(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="öksürüğüm var, geceleri nefes alamıyorum", done=True)
        n = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "current_medicines":
            n += 1
            assert n < 80
            q = state["question"]
            body = {
                "item_id": q["item_id"],
                "value": redflag.safe_value(q),
                "mode": "typed",
                "client_ts": f"y{n}",
            }
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert state["screen"] == "question", "the medicine question is asked"
        body = {
            "item_id": "current_medicines",
            "value": "yes",
            "text": MEDICINE_REPLY,
            "mode": "typed",
            "client_ts": "cm",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        listed = told(r.json()).get("medicine_list")
        assert listed is not None, r.json()["pending_confirmations"]
        shown = next(
            f["value_tr"] for f in r.json()["pending_confirmations"] if f["item_id"] == "medicine_list"
        )
        assert "ventalin" in shown.casefold() and "largopen" in shown.casefold(), shown


async def test_m5_a_fuzzy_medicine_list_goes_to_the_end_check(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p6(client, staff_headers, confirm=False)
        assert state["screen"] == "confirm"
        pending = [f for f in state["pending_confirmations"] if f["item_id"] == "medicine_list"]
        assert len(pending) == 1 and "Ventolin" in pending[0]["value_tr"], state["pending_confirmations"]


async def test_m7_the_told_allergy_list_keeps_the_reaction(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p6(client, staff_headers, confirm=False)
        allergy = [f["value_tr"] for f in state["pending_confirmations"] if f["item_id"] == "allergy_list"]
        assert allergy and "kurdeşen" in allergy[0], state["pending_confirmations"]


async def test_m7_pamador_and_nickel_reach_staff_as_lexicon_entries(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
        state = await say(client, sid, text="kizariklik var, cok kasiniyo, 3 haftadir", done=True)
        said = "pamador yeyince agzim kasiniyo, bi de nikel kupe takinca kulaklarim kizariyo"
        state = await answer_rest(client, sid, state, {"allergies": ("yes", said)})
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
        lists = {x["item_id"]: x for x in (await staff(client, sid, staff_headers))["handoff"]["lists"]}
        names = json.dumps(lists.get("allergy_list"), ensure_ascii=False)
        assert "Domates" in names and "Nikel" in names, lists


async def test_m5_rize_chest_pain_medicines(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        await say(
            client,
            sid,
            text="merhaba. bogrumda sikisma var aylardir, merdiven cikarken geliyi, durunca geçiyi",
        )
        state = await say(
            client,
            sid,
            text="nefesum da daraliyi o zaman. 40 senedur sigara iciyrum, tansiyonum da var, tansiyon hapi "
            "kullaniyrum adini bilmeyrum",
        )
        covered = [c["item_id"] for c in state["narrative"]["covered"]]
        assert "medicine_list" not in covered, covered  # no name was given
        state = await say(client, sid, text="bi de kolestrol ilaci ator iciyrum. hepsi bu", done=True)
        illness = told(state).get("chronic_illness_list")
        if illness is not None:
            shown = next(
                f["value_tr"]
                for f in state["pending_confirmations"]
                if f["item_id"] == "chronic_illness_list"
            )
            assert "ilac" not in shown.casefold() and "ator" not in shown.casefold(), shown
        listed = (
            "dedim ya, tansiyon hapi bi de ator. hah tansiyon hapinin adi belok galiba, sabahlari bi tane, "
            "ufak beyaz hap, kardiyolog verdi"
        )
        state = await answer_rest(client, sid, state, {"medicine_list": (listed, listed)})
        assert state["screen"] == "confirm"
        pending = [f["value_tr"] for f in state["pending_confirmations"] if f["item_id"] == "medicine_list"]
        assert pending, state["pending_confirmations"]
        shown = pending[-1]
        assert "Beloc" in shown or "belok" in shown.casefold(), shown
        for word in ("hah", "galiba", "dedim"):
            assert word not in shown.casefold().split(), shown


async def test_m5_knee_parol_and_a_one_off_majesik(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        await say(client, sid, text="agrim var")
        await say(client, sid, text="sag dizim agriyo 2 aydir. merdivende beter")
        state = await say(
            client, sid, text="aksamlari sisiyo. parol iciyom arada bi de majesik ictim bi kere", done=True
        )
        n = 0
        while state["screen"] == "question":
            n += 1
            assert n < 80
            q = state["question"]
            value = redflag.safe_value(q)
            body = {"item_id": q["item_id"], "mode": "typed", "client_ts": f"k{n}"}
            if q["item_id"] == "medicine_list":
                # the told list names a close match: the list is asked now (r11b M7), as the patient said it
                value = "arada parol, bi kere de majesik ictim"
                body["text"] = value
            body["value"] = value
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert state["screen"] == "confirm"
        shown = next(
            (f["value_tr"] for f in state["pending_confirmations"] if f["item_id"] == "medicine_list"),
            json.dumps(state["pending_confirmations"], ensure_ascii=False),
        )
        assert "parol" in shown.casefold() and "Majezik" in shown, shown
