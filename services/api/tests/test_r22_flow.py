"""Simulation round 22 (rules only: the GPU warming all round) over the API with the real engine and
content/packs. Each case replays the quoted story turns and replies of the round-22 transcripts.

- C2: a daughter writing for her mother on Coumadin who hit her head and vomited (P1). Live, RED fired on
  the vomiting and the told Coumadin list was passed over in the RED core: the anticoagulant pathway was
  never confirmed. Now the told thinner completes ``r_anticoag_head_strike`` right after the strike
  (C3); where RED fires first through another rule (the vomiting, with the early medicine checks off as
  on the live booth), the told list is asked in the RED core right after age (never passed over as told), so
  ``on_blood_thinner`` is confirmed and the staff line "Antikoagülan + başa darbe" shows. The rule-level
  story pre-alert stays in the RED staff block beside the trigger.

- C3: a man on Xarelto who hit his head lightly (P2): once "evet hafif vurdum" confirms the strike, the
  told medicine gate and list come before the further head-injury flags, so the anticoagulant +
  head-strike RED fires within two questions (live: five).
- C8: the end-check edit "Sag ayak bilegi" on "Ağrının yeri: Sağ ayak" (P7) is the right foot only
  (live: the right foot and the right hand); an edit whose one compound reads as two new sites ("sag kol
  bilegi") is not committed: the fact is shown again (``needs_clarification``).
- Minor: "yok duzenli bisey kullanmiyom, dun bi agri kesici ictim o kadar" (P4): the single dose said
  with the "no" is kept, but it is no story-list conflict for staff.
- Minor: a blood thinner told in the story ("aspirin, lasix kullanıyom", P6) opens the signed bleeding
  screen; the told list is checked during the questions, so the bleeding question comes before the end
  check (live: after it).

The extraction stub reads nothing unless a case sets it: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import replay
from tests.test_confirm_redflag import at_narrative, confirm, say
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

P1 = [
    "merhaba annem icin yaziyorum, 78 yasinda. bu sabah halıya takilip dustu, bilegi agriyo sol bilegi",
    "bi de dusunce kafasini masaya carpti, alninda sislik var biraz. kan sulandirici kullaniyo coumadin",
]
R1 = {
    "pain_sites": "sol el bilegi dedim ya. kafasida biraz agriyo",
    "recent_injury": "evet dustu",
    "fall_head_strike": "evet masaya carpti",
    "head_injury_loc": "hayir bayilmadi",
    "head_injury_drowsy": "hayir",
    "head_injury_vomiting": "evet bi kere kusti dustukten sonra",
    "age_years": "78",
    "allergies": "bilmiyorum, yok galiba",
    "current_medicines": "evet coumadin",
    "medicine_list": "coumadin",
    "chronic_illness": "evet kalbinden, ritim bozuklugu mu ne oyle bisey",
}


async def _story(client, staff_headers, dept: str, turns: list[str]) -> tuple[str, dict[str, Any]]:
    sid, state = await at_narrative(client, staff_headers, dept)
    for text in turns:
        if state["screen"] != "narrative":
            break
        state = await say(client, sid, text=text)
    if state["screen"] == "narrative":
        state = await say(client, sid, done=True)
    return sid, state


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


# ------------------------------------------------------------------ C2


async def test_c2_p1_the_anticoagulant_red_is_confirmed(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P1)
        state, asked = await replay(client, sid, state, R1, limit=40)
        s = await staff(client, sid, staff_headers)
        # Live: RED on the vomiting only, "doktor_dikkatine" empty.
        assert "r_anticoag_head_strike" in s["triage"]["rules_fired"], (asked, s["triage"])
        lines = [p.get("text_tr") for p in s["handoff"]["prompts"]]
        assert any("Antikoagülan + başa darbe" in str(t) for t in lines), lines


async def test_c2_a_told_blood_thinner_is_confirmed_in_the_red_core_after_another_red(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True, med_clarify=False)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P1)
        assert "coumadin" in str(_told(state).get("medicine_list")).lower(), _told(state)
        state, before = await replay(client, sid, state, R1, stop="age_years")
        assert state["screen"] == "red_core", (state["screen"], before)
        assert state["red"]["staff_handoff"]["trigger"]["rule_id"] == "r_head_injury_vomiting", before
        state, core = await replay(client, sid, state, R1, limit=10)
        # P1 live: age, allergies, the medicine gate, chronic illness; the told Coumadin list was passed
        # over and the blood thinner never confirmed.
        # Sim review r24 F2: "evet coumadin" to the gate put as the told-list check confirms the list.
        assert core[:2] == ["age_years", "current_medicines"] and "medicine_list" not in core, core
        rows = {
            r["item_id"]: r
            for sec in (await staff(client, sid, staff_headers))["sections"]
            for r in sec["items"]
        }
        assert rows["on_blood_thinner"]["value_tr"] == "Evet", rows.get("on_blood_thinner")


async def test_c2_the_rule_level_pre_alert_stays_beside_the_red_trigger(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True, med_clarify=False)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P1)
        state, _ = await replay(client, sid, state, R1, stop="age_years")
        assert state["red"] is not None
        handoff = state["red"]["staff_handoff"]
        assert handoff["trigger"]["rule_id"] == "r_head_injury_vomiting", handoff["trigger"]
        alerts = handoff["trigger"]["story_alerts"]
        assert [a["rule_id"] for a in alerts] == ["r_anticoag_head_strike"], alerts
        assert alerts[0]["text_tr"].startswith("Doğrulanmamış kırmızı bayrak (hikâyeden): "), alerts
        assert alerts[0]["text_tr"] in str(state["red"].get("staff_text_tr") or state["red"]), state["red"]
        summary = await staff(client, sid, staff_headers)
        assert summary["handoff"]["trigger"]["story_alerts"] == alerts


P2 = [
    "dun merdivenden dustum, sag omzum cok agriyor kaldiramiyorum",
    "kafami da hafif vurdum duserken ama bisey yok gibi. kan sulandirici kullaniyorum xarelto",
    "72 yasindayim. omuz morardi biraz, kolumu yukari kaldiramiyorum",
]
R2 = {
    "recent_injury": "evet merdivenden dustum dedim ya",
    "pain_location": "evet omuz, sag omuz",
    "fall_head_strike": "evet hafif vurdum",
    "head_injury_loc": "hayir bayilmadim",
    "head_injury_drowsy": "yok oyle bisey",
    "head_injury_vomiting": "hayır kusmadım",
    "current_medicines": "evet xarelto",
    "medicine_list": "xarelto dedim ya. bi de tansiyon hapi var adini bilmiyorum",
}


async def test_c3_the_told_thinner_completes_the_anticoagulant_red_right_after_the_strike(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        state, asked = await replay(client, sid, state, R2, stop="age_years", limit=30)
        assert state["red"] is not None, asked
        assert state["red"]["staff_handoff"]["trigger"]["rule_id"] == "r_anticoag_head_strike"
        after = asked[asked.index("fall_head_strike") + 1 :]
        assert len(after) <= 2, asked  # live: LOC, drowsy, vomiting, the gate, then the list


P7 = [
    "dun basketbol oynarken sag bilegimi burktum, ayagim ters dondu sanki",
    "simdi baya sisti, biraz da morardi. basabiliyorum ama zor, topallayarak yuruyorum. dun aksam buz koydum",
]
R7 = {
    "pain_location": "ayak bilegi dedim ya, sag ayak bilegi",
    "recent_injury": "evet basket oynarken burktum",
    "limb_cold_numb": "yok oyle bisey",
    "severe_bleeding": "hayir kanama yok",
    "age_years": "29",
    "severity": "6 diyim",
    "sex": "kadin",
    "current_medicines": "yok kullanmiyorum",
    "pregnancy": "hayir yok",
    "allergies": "bildigim bi alerjim yok",
    "cannot_bear_weight": "soyledim ya basabiliyorum ama zor",
    "fall_head_strike": "hayir kafami vurmadim",
    "pain_present": "bilegim agriyor ya zaten, baska yer yok",
    "previous_surgery": "olmadim",
    "chronic_illness": "yok saglikliyim",
}


@pytest.mark.parametrize(
    ("text", "status", "value"),
    [("Sag ayak bilegi", "noted", ["sag_ayak"]), ("sag kol bilegi", "needs_clarification", None)],
)
async def test_c8_an_end_check_site_edit_never_adds_what_the_words_did_not_name(
    make_app, staff_headers, inference, text, status, value
):
    async with client_for(make_app(decision_model=True)) as client:
        # The told site as P7's first end-check edit left it ("Ağrının yeri: Sağ ayak", to check).
        sid, state = await _story(client, staff_headers, "ortopedi", [*P7, "sag ayagim agriyor"])
        state, asked = await replay(client, sid, state, R7, limit=40)
        assert state["screen"] == "confirm", (state["screen"], asked)
        sites = next(f for f in state["pending_confirmations"] if f["item_id"] == "pain_sites")
        assert sites["value"] == ["sag_ayak"], sites
        decisions = [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": text}}
            if f["fact_id"] == sites["fact_id"]
            else {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
        ]
        r = await confirm(client, sid, decisions)
        assert r.status_code == 200, r.text
        result = next(x for x in r.json()["edit_results"] if x["fact_id"] == sites["fact_id"])
        # "noted": the words read as the value the fact held (the foot), kept beside it; never a wrist.
        assert (result["status"], result["value"] if value else None) == (status, value), result
        if value is None:  # held: shown again as a check
            assert sites["fact_id"] in {f["fact_id"] for f in r.json()["pending_confirmations"]}


P4 = [
    "dunden beri sol bogrum cok agriyo, dalga dalga geliyo, durup durup tutuyo",
    "agri asagi kasiga dogru iniyo. iki kere de kustum",
]


async def test_minor_a_single_dose_in_the_same_answer_is_no_conflict(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "uroloji", P4)
        said = "yok duzenli bisey kullanmiyom, dun bi agri kesici ictim o kadar"
        state, asked = await replay(client, sid, state, {"current_medicines": said}, limit=40)
        assert "current_medicines" in asked, asked
        conflicts = (await staff(client, sid, staff_headers))["handoff"]["conflicts"]
        assert "current_medicines" not in {c["item_id"] for c in conflicts}, conflicts


P6 = [
    "3 haftadır bacaklarım şişti, biraz yürüyünce nefesim daralıyo",
    "geceleri yatamıyom, oturarak uyuyorum. bazen gece bogulur gibi uyaniyom, kalkıp pencereyi açıyom",
    "4 kilo aldim bu arada. 5 sene önce kalp krizi geçirdim, aspirin, lasix kullanıyom",
]


async def test_minor_the_bleeding_screen_a_told_thinner_opens_comes_before_the_end_check(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "kardiyoloji", P6)
        replies = {"current_medicines": "evet", "medicine_list": "aspirin, lasix"}
        state, asked = await replay(client, sid, state, replies, limit=40)
        assert state["screen"] == "confirm", (state["screen"], asked)
        assert "severe_bleeding" in asked, asked  # live: asked after the end check
