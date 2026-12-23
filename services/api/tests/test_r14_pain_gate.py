"""Simulation round 14 (rules only: the AI reader unavailable all round) over the API with the real engine
and content/packs: pain-gate integrity. Personas 2, 6 and 8 are replayed with their own typed replies
(``runs-r14.json``), the way apps/patient-web posts them (``tests.sim_replay``).

- M3: an itch is never a pain. "agri yok ki, kasinti var dedim. ellerde" to "Ağrınız nerede?" answers
  the gate ("Şu anda ağrı: Hayır", pending, P2) over the told "yes", passes the site question over and
  closes the pain block; a denial after a follow-up was answered takes that answer back
  (``answers_retracted``).
- M4: "Şu anda ağrı" rejected at the end check takes back "Ağrının sıklığı" and "Ağrının niteliği".
- M5: the asthma story's "göğsüm sıkışıyor" opens no chest-pain module (no ``cp_*`` question).
- M6: "su an 3 falan, geceleri 7 8 oluyo" is severity 3 (checked at the end), peak 8.
- m11: vomiting answered in the hyperglycaemia module is not asked again by the abdominal-pain set.

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.sim_replay import Replay, answer
from tests.test_confirm_redflag import confirm, confirm_all, summary_items
from tests.test_medicine_capture import events

pytestmark = pytest.mark.integration
make_app = redflag.make_app

PAIN_BLOCK = ("pain_sites", "pain_frequency", "pain_qualities", "pain_score")

# Persona 2: 35, contact hand dermatitis (itch, no pain).
STORY2 = [
    "kizariklik var",
    "iki elimde de var parmak aralarinda da, cok kasiniyo. 3 haftadir boyle",
    "yeni deterjan ve yumusatici aldim ondan sonra basladi galiba",
]
REPLIES2 = {
    "sudden_face_swelling": "yok",
    "rash_with_mouth_eye_sores": "yok oyle bisey",
    "rash_fever_widespread": "yok ates yok, sadece ellerde",
    "severe_bleeding": "yok kanama yok",
    "severity": "6 diyim, gece kasintidan uyuyamiyom bazen",
    "age_years": "35",
    "sex": "kadin",
    "pregnancy": "yok",
    "allergies": "pamador yiyince agzim kasiniyo, bi de nikel kupe takinca kulaklarim kizariyo",
    "current_medicines": "yok ilac kullanmiyom",
    "skin_appearance": "kuru catlak",
    "pain_sites": "agri yok ki, kasinti var dedim. ellerde",
    "pain_frequency": "agrim yok diyorum ya! kasinti",
    "pain_qualities": "ne alakasi var, agrimiyo. sadece kasiniyo",
    "skin_spreading": "yok baska yere yayilmadi, ellerde",
    "skin_wet_work": "ev isi yapiyom tabi, bulasik camasir hep elimde",
    "chronic_illness": "yok",
    "previous_surgery": "olmadim",
    "periods_stopped": "yok daha 35 yasindayim, duzenli",
    "pain_present": "hayir agri yok",
}
# The same story with a pain told in passing ("ağrı da var"): the pain block opens.
STORY2_PAIN = ["kizariklik var, agri da var", *STORY2[1:]]

# Persona 6: 27, asthma since childhood.
STORY6 = [
    "merhaba, astımım var kucuklukten beri. son zamanlar cok sıkıştırıyo ozellikle geceleri, nefes "
    "alamıyorum hırıltı yapıyo uyanıyorum",
    "babannemlerde pisik var ona gidince daha da kotu oluyo, evde toz olunca da. mavi ventalini "
    "kullanıyorum haftada 4 5 kere oldu son zamanlar",
    "bi de gogsum sıkısıyo gibi oluyo ama gecince geciyo. o kadar",
]
REPLIES6 = {
    "chest_pain_present": "evet dedim ya sıkışma oluyo, agrı degil tam",
    "medicine_list": "ventalin dedim ya. bi de bogazım agrıyodu doktor largopen verdi onu iciyorum hala",
    "breathless_at_rest": "yok su an iyiyim",
    "coughing_blood": "hayır",
    "cp_abrupt_tearing": "yok oyle bisi degil, nefes darlıgıyla beraber sıkısıyo",
    "severe_bleeding": "yok, ne alakası var",
    "onset": "astım cocukluktan beri ama bu kotulesme bi kac haftadır",
    "severity": "su an 3 falan, geceleri 7 8 oluyo",
    "age_years": "27",
    "sex": "erkek",
    "allergies": "penisiline alerjim var, kurdeşen yapıyo. parfum, yumusatıcı kokusu da oksurtuyo beni",
    "cough_present": "var, ozellikle gece",
    "cp_palpation": "agrı yok ki, sıkısma dedim",
    "cp_movement": "ya agrı yok diyorum, hayır",
    "smoking": "hic icmedim",
    "hypertension": "hayır",
    "diabetes": "yok",
    "fever": "demin dedim ates yok",
    "exertional_dyspnea": "merdivende biraz oluyo evet",
    "previous_surgery": "hayır olmadım",
    "onset_weeks_count": "3 hafta falan",
    "cough_weeks": "o da ayni, 3 hafta",
    "pain_present": "yok",
}

# Persona 8: 40, hyperglycaemia picture, limited Turkish.
STORY8 = [
    "merhaba doktor. ben suriye. turkce az biliyor. yani ben cok su icmek, hep susamak, iki ay oldu",
    "tuvalet cok gitmek, gece de kalkmak 3 4 defa. kilo da vermek, 6 kilo gitti yani. cok yorgun ben",
    "biraz agri var. babam seker hastasi, igne yapmak. sukran",
]
REPLIES8 = {
    "pain_sites": "karin, biraz",
    "abdominal_pain": "evet dedim ya, karin biraz",
    "polyuria": "evet evet, tuvalet cok",
    "polydipsia": "evet dedim. su cok icmek, hep agiz kuru",
    "abd_sudden_severe": "hayir",
    "abd_faint": "bayilmak yok. sadece yorgun, cok uyumak istemek",
    "severe_bleeding": "kanama yok. ne alakasi var",
    "severity": "5 yani, orta",
    "age_years": "kirk. 40",
    "sex": "erkek",
    "allergies": "alerji? bilmiyorum. yok galiba",
    "current_medicines": "ilac yok, mafi",
    "fever_present": "ates yok",
    "dka_vomiting": "yok dedim, kusmadim",
    "hyperglycaemia_symptoms": "agiz kuru, onu dedim. goz de biraz bulanik bazen",
    "abd_location": "burada, mide yani. orta ust",
    "abd_radiation": "yok, gitmiyor baska yer",
    "abd_vomiting": "yine mi? kusmadim dedim ya",
    "abd_no_stool_gas": "hayir, normal",
    "previous_surgery": "ameliyat yok",
    "chronic_conditions": "hicbiri",
    "abd_migration": "yok. hep burada, mide. ne alakasi",
    "abd_diarrhoea": "ishal yok. dedim tuvalet normal",
}


async def play(r: Replay, replies: dict[str, str], stop: str | tuple[str, ...] = ()) -> list[str]:
    """Each question answered with the persona's words for it (a safe value where the persona had
    none) until an item of ``stop`` is on screen or the questions end; the items asked, in order."""
    asked: list[str] = []
    stops = (stop,) if isinstance(stop, str) else stop
    while r.state["screen"] == "question" and r.item not in stops:
        item = r.item
        assert item is not None
        asked.append(item)
        assert asked.count(item) < 4, (item, r.log[-3:])
        if item in replies:
            await r.reply(replies[item])
        else:
            await r.safe()
    return asked


async def retractions(app, sid: str) -> list[dict[str, Any]]:
    return [e.payload for e in await events(app, sid) if e.type == "answers_retracted"]


def answered(items: dict[str, dict[str, Any]], item_id: str) -> bool:
    return (items.get(item_id) or {}).get("status") == "answered"


# ------------------------------------------------------------------ M3 persona 2


async def test_m3_persona2_replay_never_asks_an_itch_about_pain(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        r = await Replay.start(client, staff_headers, "dermatoloji", STORY2)
        asked = await play(r, REPLIES2)
        assert not set(asked) & {"pain_frequency", "pain_qualities", "pain_score"}, asked
        assert not set(r.pending()) & {"pain_present", "pain_score", "pain_sites"}, r.pending()
        assert r.state["screen"] == "confirm"
        state = await confirm(client, r.sid, confirm_all(r.state))
        assert state.status_code == 200, state.text
        items = await summary_items(client, r.sid)
        assert not any(answered(items, i) for i in PAIN_BLOCK), {i: items.get(i) for i in PAIN_BLOCK}


async def test_m3_a_denied_pain_answers_the_gate_and_closes_the_block(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        r = await Replay.start(client, staff_headers, "dermatoloji", STORY2_PAIN)
        assert r.pending().get("pain_present") == "yes"
        asked = await play(r, REPLIES2, stop="pain_sites")
        assert r.item == "pain_sites", asked
        done = await r.reply(REPLIES2["pain_sites"])
        assert done["done"] == "premise", done["interpret"]
        assert done["interpret"]["premise"]["skip"] is True
        assert r.pending().get("pain_present") == "no"  # the gate, pending for the end check (P2)
        assert "pain_sites" not in r.pending()
        rest = await play(r, REPLIES2)
        assert not set(rest) & set(PAIN_BLOCK), rest
        checks = {f["item_id"]: f["value"] for f in r.state["pending_confirmations"]}
        assert checks.get("pain_present") == "no"


async def test_m3_a_denial_after_a_follow_up_retracts_it(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        r = await Replay.start(client, staff_headers, "dermatoloji", STORY2_PAIN)
        replies = {**REPLIES2, "pain_sites": "ellerde"}
        await play(r, replies, stop=("pain_frequency", "pain_qualities"))
        assert r.item in ("pain_frequency", "pain_qualities"), r.log[-2:]
        done = await r.reply(REPLIES2["pain_frequency"])  # "agrim yok diyorum ya! kasinti"
        assert done["done"] == "premise", done["interpret"]
        # Owner decision 203: the told pain was confirmed through the answered site ("ellerde"), so it is
        # the patient's own "yes" now, and a denial of it gets decision 105's one check ("Daha önce …
        # söylemiştiniz; şu an … yok mu?"): loose words alone take nothing back.
        assert done["interpret"]["premise"]["confirm"] is True
        assert r.item is not None and r.item.startswith("pc-"), r.item
        assert not await retractions(app, r.sid)
        # "Evet" (no pain now) takes the told pain back and, with it, every answer its gate alone opened.
        r.state = await answer(
            client, r.sid, {"item_id": r.item, "value": "yes", "mode": "typed", "client_ts": "pc1"}
        )
        gone = await retractions(app, r.sid)
        assert gone and gone[-1]["gate"] == "pain_present" and gone[-1]["reason"] == "premise_check"
        assert "pain_sites" in gone[-1]["item_ids"]
        rest = await play(r, replies)
        assert not set(rest) & set(PAIN_BLOCK), rest
        state = await confirm(client, r.sid, confirm_all(r.state))
        assert state.status_code == 200, state.text
        items = await summary_items(client, r.sid)
        assert not any(answered(items, i) for i in PAIN_BLOCK)


# ------------------------------------------------------------------ M4 the end check


async def test_m4_rejecting_the_gate_at_the_end_check_drops_its_follow_ups(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        r = await Replay.start(client, staff_headers, "dermatoloji", STORY2_PAIN)
        replies = {
            **REPLIES2,
            # Owner decision 203: a site answered here would confirm the told pain through it (no "Şu
            # anda ağrı" card left to reject); not knowing where keeps the told gate on the end check.
            "pain_sites": "bilmiyorum",
            "pain_frequency": "kasinti gelip gidiyo",
            "pain_qualities": "diger",
        }
        await play(r, replies)
        assert r.state["screen"] == "confirm"
        decisions = [
            {"fact_id": f["fact_id"], "decision": "reject" if f["item_id"] == "pain_present" else "confirm"}
            for f in r.state["pending_confirmations"]
        ]
        res = await confirm(client, r.sid, decisions)
        assert res.status_code == 200, res.text
        gone = await retractions(app, r.sid)
        assert gone and gone[-1]["reason"] == "gate_rejected", gone
        assert {"pain_frequency", "pain_qualities"} <= set(gone[-1]["item_ids"])
        r.state = res.json()
        if r.state["screen"] == "question":
            assert r.item == "pain_present"
            await r.reply("hayir agri yok")
        if r.state["screen"] == "confirm":
            res = await confirm(client, r.sid, confirm_all(r.state))
            assert res.status_code == 200, res.text
        items = await summary_items(client, r.sid)
        assert not any(answered(items, i) for i in PAIN_BLOCK), {i: items.get(i) for i in PAIN_BLOCK}


# ------------------------------------------------------------------ M5 / M6 persona 6


async def test_m5_m6_persona6_replay_asks_no_chest_pain_and_keeps_the_number_for_now(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        r = await Replay.start(client, staff_headers, "gogus_hastaliklari", STORY6)
        assert "chest_pain_present" not in r.pending() and "pain_sites" not in r.pending(), r.pending()
        asked = await play(r, REPLIES6)
        assert not [i for i in asked if i.startswith("cp_")], asked
        severity = next(e for e in r.log if e["item"] == "severity")
        assert severity["value"] == 3, severity
        # The number for now was picked from three: it waits in the end check too.
        checks = [(f["item_id"], f["value"], f.get("origin")) for f in r.state["pending_confirmations"]]
        assert ("severity", 3, "answer_check") in checks, checks
        state = await confirm(client, r.sid, confirm_all(r.state))
        assert state.status_code == 200, state.text
        items = await summary_items(client, r.sid)
        assert items["severity_peak"]["status"] == "answered" and "8" in str(
            items["severity_peak"]["value_tr"]
        )
        assert not answered(items, "chest_pain_present")


# ------------------------------------------------------------------ m11 persona 8


async def test_m11_persona8_replay_asks_each_vomiting_item_once(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        r = await Replay.start(client, staff_headers, "dahiliye", STORY8)
        asked = await play(r, REPLIES8)
        # Sim review r28 R1 (decision 117): both vomiting items are read by a YELLOW rule in dahiliye and
        # their time frames differ, so neither is filled from the other any more: each is asked once.
        assert asked.count("dka_vomiting") == 1 and asked.count("abd_vomiting") == 1, asked
        checks = {f["item_id"]: (f["value"], f.get("origin")) for f in r.state["pending_confirmations"]}
        assert all(checks.get(i, (None, None))[1] != "implied" for i in ("dka_vomiting", "abd_vomiting")), (
            checks
        )
