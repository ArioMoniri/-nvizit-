"""Simulation round 21 (rules only: the GPU warming all round) over the API with the real engine and
content/packs. Each case replays the quoted story turns and replies of the round-21 transcripts.

- C2: a son writing for his father on Coumadin who hit his head (P3). The told blood thinner is checked
  early (the medicine gate and list in the urgent pool), so the anticoagulant + head-strike RED fires
  when the head strike is answered, not after the end check. A RED rule the told facts would fire
  ("kan sulandırıcı" + "başa darbe") pre-alerts staff in the story turn; triage waits (P2).
- C4: a story closed by the confusion red flag (P5) asks it first; "evet en basta yazdim ya, kafasi
  karisik beni tanimadi" confirms it.
- C7: the end-check edit "Evet, kullanabiliyorum ama zor, tutunca acıyor" on "Basabiliyor ya da
  kullanabiliyor: Hayır" (P7) applies "Evet"; no medicine "kullanabiliyorum", no medicine conflict. A told
  list the patient rejected raises no conflict.
- C10: a relative's story is marked ``informant: proxy`` for staff.
- C11: "yapiyorum ama cok az geliyo, damla damla" / "hayir yapabiliyorum ama az" (P6) tells the low urine
  output flag: asked next, staff alerted. "hicbiri. sadece pek yemek yemiyo" keeps the appetite as a note.
- C12: the RED trigger lists the other answered items of its modules (data only).
- C16: "… ateşi var 38.1 ölçtük" to another question keeps the highest fever; it is not asked again.
- C17: one option posted as its code beside "ne alakası var" is applied, never a 422.

The extraction stub reads nothing unless a case sets it: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import INTERNAL, client_for
from tests.replay_r21 import answer_text, interpret, replay
from tests.test_confirm_redflag import at_narrative, confirm, fact, say
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

P3 = [
    "babam icin yaziyorum, 80 yasinda. bu sabah bahcede dusmus, sag bilegi agriyor cok",
    "dusunce kafasini da merdiven basamagina vurmus. kan sulandirici kullaniyo coumadin",
    "bilegi sismis biraz, oynatamiyo. ne yapalim bilemedik getirdik",
]
R3 = {
    "pain_sites": "Sağ el ya da el bileği",
    "recent_injury": "evet dustu dedim ya",
    "limb_cold_numb": "yok parmaklarini hissediyo",
    "severe_bleeding": "yok kanama yok",
    "severity": "7 diyo",
    "sex": "erkek, babam",
    "allergies": "yok bildigim kadariyla",
    "cannot_bear_weight": "hayir kullanamiyo, bilegini oynatamiyo dedim",
    "current_medicines": "evet coumadin kullaniyo",
    "medicine_list": "coumadin",
    "fall_head_strike": "evet vurdu basamaga, en basta yazdim",
    "head_injury_vomiting": "evet bir kere kusmus dustukten sonra",
    "head_injury_drowsy": "biraz uykulu gibi evet, normalde boyle degil",
    "head_injury_headache": "basim agriyo dedi biraz",
}
# Pack revision 18 (item 1) makes the head-injury danger signs RED on their own; to test the
# anticoagulant + head-strike RED the danger signs are answered "no" here.
R3_NO_SIGNS = {
    **R3,
    "head_injury_loc": "yok bayilmadi",
    "head_injury_vomiting": "yok kusmadi",
    "head_injury_drowsy": "yok gayet uyanik",
}
P5 = "annem icin yaziyorum, 82 yasinda. dunden beri kafasi karisik, bi an beni tanimadi bile. cok korktuk"
P6 = [
    "4 gundur idrar yaparken yaniyor, cis yaparken cok aci veriyo. dun geceden beri de atesim cikti olctum "
    "39.2 cikti",
    "titreme de var, gece tir tir titredim yorganin altinda. bi de sol bogrum agriyor, sirtin yan tarafi",
]
P7 = [
    "dun bisikletten dustum elimin ustune dustum galiba, sol bilegim sismis cok agriyo",
    "bi sey tutunca daha cok aciyo, bardak bile tutamadim sabah. biraz da morardi",
    "kafami falan carpmadim kask vardi zaten. sadece bilek",
]
R7 = {
    "pain_sites": "sol bilek dedim ya",
    "recent_injury": "evet bisikletten dustum",
    "limb_cold_numb": "yok hissediyorum parmaklarimi",
    "severe_bleeding": "yok",
    "age_years": "25",
    "severity": "6 7 gibi, tutunca 8",
    "sex": "erkek",
    "allergies": "yok bildigim",
    "current_medicines": "yok",
    # The reading the live booth took (a checked "no"), so the end check holds it to be corrected.
    "cannot_bear_weight": "hayir kullanamiyo, bilegini oynatamiyo dedim",
    "fall_head_strike": "hayir vurmadim",
    "fall_fainted": "yok ya tekerlek kaydi o yuzden dustum",
    "chronic_illness": "yok saglikliyim",
    "previous_surgery": "olmadim",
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


async def _alerts(client, sid: str) -> list[dict[str, Any]]:
    r = await client.get("/internal/ops/safety", headers=INTERNAL)
    assert r.status_code == 200, r.text
    return [f for f in r.json()["story_red_flags_today"] if f["session_id"] == sid]


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


# ------------------------------------------------------------------ C2


async def test_c2_a_told_blood_thinner_is_checked_early_and_the_red_arms_mid_flow(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P3)
        assert "coumadin" in str(_told(state).get("medicine_list")).lower(), _told(state)
        state, asked = await replay(client, sid, state, R3_NO_SIGNS, limit=30)
        # Live: the medicines waited for the end check and RED came only after it (~20 questions late).
        # The told head strike and its danger signs (red flags since revision 18) come first; the
        # medicines follow, before the core questions.
        # Sim review r24 F2: "evet coumadin kullaniyo" to the gate put as the told-list check confirms the
        # told list too; the list is not asked again.
        assert asked.index("current_medicines") < asked.index("age_years"), asked
        assert "medicine_list" not in asked, asked
        assert state["red"] is not None, asked
        assert state["red"]["staff_handoff"]["trigger"]["rule_id"] == "r_anticoag_head_strike"
        assert asked.index("fall_head_strike") < 8, asked
        assert "confirm" != state["screen"]


async def test_c2_a_red_rule_over_told_facts_pre_alerts_staff_in_the_story_turn(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text=P3[0])
        assert await _alerts(client, sid) == []
        # The head strike as the story reader tells it (its story cue is another change of this round).
        inference.extract_facts = [fact("fall_head_strike", "yes")]
        state = await say(client, sid, text=P3[1])
        inference.extract_facts = []
        flags = await _alerts(client, sid)
        assert len(flags) == 1, flags
        assert flags[0]["text_tr"] == (
            "Doğrulanmamış kırmızı bayrak (hikâyeden): Kan sulandırıcı ya da kan pulcuğu ilacı kullanımı; "
            "Düşme ya da çarpmada başa darbe"
        )
        assert state["red"] is None  # triage waits for the patient's check (P2)
        rows = (await staff(client, sid, staff_headers))["handoff"]["story_red_flags"]
        assert {"on_blood_thinner", "fall_head_strike"} <= {r["item_id"] for r in rows}, rows
        if state["screen"] == "narrative":
            state = await say(client, sid, text=P3[2])
        assert len(await _alerts(client, sid)) == 1  # once per rule


async def test_c2_no_pre_alert_without_the_blood_thinner(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "ortopedi")
        inference.extract_facts = [fact("fall_head_strike", "yes")]
        await say(client, sid, text="dustum kafami vurdum, bilegim agriyor")
        inference.extract_facts = []
        assert await _alerts(client, sid) == []


# ------------------------------------------------------------------ C4


async def test_c4_the_told_confusion_is_asked_first_and_a_restated_yes_confirms_it(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=P5)
        assert state["narrative"]["closed_reason"] == "red_flag"
        # Live: blood_vomit_stool, the T0 core and 13 more questions came first (Q15).
        assert state["question"]["item_id"] == "drowsy_confused"
        text = "evet en basta yazdim ya, kafasi karisik beni tanimadi"  # live: "episodic", asked again
        state, value = await answer_text(client, sid, state["question"], text, "c4")
        assert value == "yes" and state["red"] is not None


# ------------------------------------------------------------------ C7


async def test_c7_an_end_check_yes_edit_applies_and_is_never_a_medicine(make_app, staff_headers, inference):
    # Pack revision 18 (item 6) made the item a choice; P7's live reply now reads "zor" (no YELLOW), and
    # the end-check edit of that fact keeps it off the medicine list and off the staff conflicts.
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P7)
        replies = {**R7, "cannot_bear_weight": "kullanabiliyom ama zor, tutunca aciyo"}
        state, _ = await replay(client, sid, state, replies, limit=40)
        assert state["screen"] == "confirm", state["screen"]
        facts = state["pending_confirmations"]
        text = "Evet, kullanabiliyorum ama zor, tutunca acıyor"
        decisions = [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": text}}
            if f["item_id"] == "cannot_bear_weight"
            else {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in facts
        ]
        r = await confirm(client, sid, decisions)
        assert r.status_code == 200, r.text
        # Live: a new fact "Kullanılan ilaçlar: kullanabiliyorum", then a medicine conflict for staff.
        assert "medicine_list" not in _told(r.json()), _told(r.json())
        s = await staff(client, sid, staff_headers)
        assert s["handoff"]["conflicts"] == []
        assert "y_cannot_bear_weight" not in s["triage"].get("rules_fired", [])


async def test_c7_a_told_list_the_patient_rejected_raises_no_conflict(make_app, staff_headers, inference):
    # the end-check path of a told list (clarification off: an exact name is otherwise asked early)
    async with client_for(make_app(decision_model=True, med_clarify=False)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", [P7[0], "her gun parol iciyorum"])
        assert "medicine_list" in _told(state), _told(state)
        state, _ = await replay(client, sid, state, R7, limit=40)
        assert state["screen"] == "confirm", state["screen"]
        taken_back = {"medicine_list", "current_medicines"}
        decisions = [
            {"fact_id": f["fact_id"], "decision": "reject" if f["item_id"] in taken_back else "confirm"}
            for f in state["pending_confirmations"]
        ]
        r = await confirm(client, sid, decisions)
        assert r.status_code == 200, r.text
        state, asked = await replay(client, sid, r.json(), {"current_medicines": "yok"}, limit=5)
        assert "current_medicines" in asked, asked
        conflicts = (await staff(client, sid, staff_headers))["handoff"]["conflicts"]
        assert "current_medicines" not in {c["item_id"] for c in conflicts}, conflicts


# ------------------------------------------------------------------ C10


@pytest.mark.parametrize(("dept", "text"), [("ortopedi", P3[0]), ("dahiliye", P5)])
async def test_c10_a_relatives_story_is_marked_for_staff(make_app, staff_headers, inference, dept, text):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await _story(client, staff_headers, dept, [text])
        assert (await staff(client, sid, staff_headers))["informant"] == "proxy"


# ------------------------------------------------------------------ C11


async def test_c11_little_urine_under_retention_is_the_low_urine_flag_asked_next(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "uroloji", P6)
        replies = {"fever_present": "evet dedim ya 39.2", "chest_pain_present": "yok gogsum agrimiyo"}
        state, _ = await replay(client, sid, state, replies, stop="urinary_retention", limit=10)
        q = state["question"]
        assert q["item_id"] == "urinary_retention", q
        # The first reply was not read (the booth asked again); the second one was "no".
        assert (await interpret(client, sid, q["item_id"], "yapiyorum ama cok az geliyo, damla damla"))[
            "candidates"
        ] == []
        state, value = await answer_text(client, sid, q, "hayir yapabiliyorum ama az", "c11")
        assert value == "no"
        # Live: the low output was lost and uro_low_urine never asked.
        assert _told(state).get("uro_low_urine") == "yes"
        assert state["question"]["item_id"] == "uro_low_urine"
        assert state["red"] is None  # P2: the told flag is a check
        assert "uro_low_urine" in [f["item_id"] for f in await _alerts(client, sid)]


async def test_c11_none_but_only_x_keeps_x_as_a_note(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["cok halsizim bir haftadir"])
        state, _ = await replay(client, sid, state, {}, stop="digestive_symptoms", limit=25)
        q = state["question"]
        assert q["item_id"] == "digestive_symptoms", q
        state, value = await answer_text(client, sid, q, "hicbiri. sadece pek yemek yemiyo", "c11")
        assert value == ["none"]
        s = await staff(client, sid, staff_headers)
        row = next(i for sec in s["sections"] for i in sec["items"] if i["item_id"] == "digestive_symptoms")
        assert "yemek yemiyo" in str(row.get("value_tr")), row


# ------------------------------------------------------------------ C12


async def test_c12_the_red_trigger_lists_the_other_items_of_its_modules(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text=P3[0])
        # The story tells a module item beside the head strike.
        # The headache after it is told (the vomiting is a RED of its own since revision 18 item 1).
        inference.extract_facts = [fact("fall_head_strike", "yes"), fact("head_injury_headache", "yes")]
        state = await say(client, sid, text=P3[1])
        inference.extract_facts = []
        if state["screen"] == "narrative":
            state = await say(client, sid, done=True)
        state, _ = await replay(client, sid, state, R3_NO_SIGNS, limit=30)
        assert state["red"] is not None
        trigger = state["red"]["staff_handoff"]["trigger"]
        assert trigger["rule_id"] == "r_anticoag_head_strike"
        # Live: only the trigger pair; the vomiting after the head strike was not in the RED block.
        listed = {i["item_id"]: i for i in trigger["module_items"]}
        assert "head_injury_headache" in listed, trigger
        assert "Evet" in str(listed["head_injury_headache"]["value_tr"]), trigger
        assert not {"on_blood_thinner", "fall_head_strike"} & set(listed)


# ------------------------------------------------------------------ C16


async def test_c16_a_fever_measured_in_another_reply_is_kept_and_not_asked(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["annem icin yaziyorum. cok halsiz"])
        state, _ = await replay(client, sid, state, {}, stop="blood_vomit_stool", limit=10)
        q = state["question"]
        assert q["item_id"] == "blood_vomit_stool", q
        text = "yok gormedik. ama asil idrar yaparken yaniyo diyo bi de atesi var 38.1 olctuk"  # P5
        state, _ = await answer_text(client, sid, q, text, "c16")
        assert _told(state).get("fever_max") == 38.1, _told(state)  # live: asked again at Q12
        state, asked = await replay(client, sid, state, {}, limit=40)
        assert "fever_max" not in asked, asked


# ------------------------------------------------------------------ C17


async def test_c17_one_option_posted_beside_why_asked_is_applied(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P7)
        state, _ = await replay(client, sid, state, R7, stop="daily_limits", limit=30)
        q = state["question"]
        assert q["item_id"] == "daily_limits", q
        text = "giyinirken zorlaniyom dugme falan, bi sey kaldiramiyom. yurumekle ne alakasi var"
        body = await interpret(client, sid, q["item_id"], text)
        assert body["intent"] == "why_asked"
        assert sorted(c["code"] for c in body["candidates"]) == ["dressing", "lifting"]
        # The booth offers a single reading back ("Yani …") and posts its code: never a 422 (live: 422).
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "daily_limits",
                "value": "dressing",
                "text": text,
                "mode": "typed",
                "client_ts": "c17",
            },
        )
        assert r.status_code == 200, r.text
        s = await staff(client, sid, staff_headers)
        row = next(i for sec in s["sections"] for i in sec["items"] if i["item_id"] == "daily_limits")
        assert row["status"] == "answered" and str(row["value_tr"]).startswith("Giyinmek"), row
