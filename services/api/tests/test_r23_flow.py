# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""Simulation round 23 (rules only: the GPU warming all round), the flow, over the API with the real
engine and content/packs. Each case replays the quoted story turns and replies of the round-23 transcripts.

- M8 (P2: a fall, a head strike, "kan sulandirici kullaniyorum coumadin"): live, RED came on the third
  answer after the story (the head strike, the medicine gate, then "Hangi ilaçları kullanıyorsunuz?" as a
  cold question). Now the told list stays pending through the story's close and the gate is put as one
  check of the told list ("Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?"): its "Evet"
  confirms the list and sets the blood-thinner marker, so RED fires on the second answer.
- M6 (P2): the RED core asks the signed head-injury red flags after the confirmed head strike (live: the
  vomiting was never asked). (P1: "sekeri var, bide atesi var gibi sicak sicak ama olcmedik, cisi de az
  yapiyo" kept as a bare "Evet"): every RED-core staff item carries the reply verbatim, and what the reply
  tells for other items is listed as "Hasta anlattı (doğrulanmadı)".
- M3 (alert part) and m7: a RED rule that fires over a told "yes" and a told number alerts the staff from
  the story; the ops safety view names every told input of the rule (``item_ids``).
- M11 (P8: "agrim yok ki. ama cok korkuyorum, 10"): the worst-severity follow-up is not asked once the
  patient said there is no pain.
- m8 (P7: "… 3 kilo aldim" added to the complaint at the end check): the added words are read like a
  reply's ("Kısa sürede kilo alma" told, to check).
- Challenger note (time caps): a story turn queued for the warming GPU with no AI wait open is marked
  ``queued``, so the engine pauses the time caps (packages/protocols/tests/test_r23_flow.py).

The extraction stub reads nothing unless a case sets it: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import INTERNAL, client_for
from tests.replay_r21 import replay
from tests.test_confirm_redflag import at_narrative, confirm, fact, say
from tests.test_decision_gate import events, gate_app  # noqa: F401 (fixture)
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

LIST_CHECK = "Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?"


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


async def _safety(client, sid: str) -> list[dict[str, Any]]:
    r = await client.get("/internal/ops/safety", headers=INTERNAL)
    assert r.status_code == 200, r.text
    return [f for f in r.json()["story_red_flags_today"] if f["session_id"] == sid]


def _rows(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["item_id"]: r for sec in summary["sections"] for r in sec["items"]}


# ------------------------------------------------------------------ M8 (and m7 on the same story)

P2 = [
    "sabah banyoda ayagim kaydi dustum sag kalcam cok agriyo ustune hic basamiyorum",
    "duserken kafami da kuvete vurdum arka tarafini. kan sulandirici kullaniyorum coumadin",
]
R2 = {
    "fall_head_strike": "evet dedim ya kafamin arkasini kuvete vurdum",
    # To the list check ("… Kullanılan ilaçlar: Coumadin. Doğru mu?"); live, to the gate's own check:
    # "evet coumadin iciyorum" (see the case with those words below).
    "current_medicines": "evet",
    "age_years": "70",
    "sex": "kadinim",
    "head_injury_vomiting": "evet iki kere kustum",
    "head_injury_loc": "yok bayilmadim",
    "head_injury_drowsy": "hayir",
    "allergies": "yok",
}


async def test_m8_p2_is_red_on_the_second_answer_after_the_story(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        # The told list is kept through the story's close (live: no check of it was ever offered).
        assert "coumadin" in str(_told(state).get("medicine_list")).lower(), _told(state)
        state, first = await replay(client, sid, state, R2, stop="current_medicines")
        # Pack revision 33 (on-site round 4, signed in decision 160): the hip-fracture RED rule's inputs come
        # first (red completion), then the head strike as before.
        hip_inputs = {"pain_location", "cannot_bear_weight"}
        assert first[-1] == "fall_head_strike" and set(first[:-1]) <= hip_inputs, first
        q = state["question"]
        # The gate is put as one check of the told list: the signed template, the list's signed label and
        # the lexicon's own name; never the patient's words.
        assert q["item_id"] == "current_medicines" and q["confirm_tr"] == LIST_CHECK, q
        assert q["told"]["value"] == "yes" and q["told"]["value_tr"] == "Coumadin", q["told"]
        state, second = await replay(client, sid, state, R2, limit=1)
        assert second == ["current_medicines"]
        assert state["red"] is not None, state["screen"]  # live: one more question ("Hangi ilaçları …?")
        assert state["red"]["staff_handoff"]["trigger"]["rule_id"] == "r_anticoag_head_strike"
        rows = _rows(await staff(client, sid, staff_headers))
        assert rows["on_blood_thinner"]["value_tr"] == "Evet", rows.get("on_blood_thinner")
        assert rows["medicine_list"]["status"] == "answered", rows["medicine_list"]


async def test_m8_a_tapped_yes_to_the_list_check_confirms_the_list(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        state, _ = await replay(client, sid, state, R2, stop="current_medicines")
        q = state["question"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": q["told"]["value"], "mode": "typed", "client_ts": "tap"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["red"] is not None, r.json()["screen"]


# Sim review r24 F2: "evet coumadin iciyorum" (the names alone beside the yes) now confirms the list
# (tests/test_r24_flow.py); words beside the names still answer the gate alone.
@pytest.mark.parametrize("gate", ["evet coumadin iciyorum ama bazen unutuyorum", "evet ama bazen unutuyorum"])
async def test_m8_a_yes_with_other_words_answers_the_gate_only_and_the_list_is_checked_next(
    make_app, staff_headers, inference, gate
):
    """A gate reply with words beside the yes is still followed by the list (pinned by the r21 C2 and r22
    C2 cases: "evet coumadin kullaniyo", then the list question); the list is now the one-tap check of the
    told list, no longer the cold "Hangi ilaçları kullanıyorsunuz?" (P2 live)."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        replies = {**R2, "current_medicines": gate}
        state, _ = await replay(client, sid, state, replies, stop="medicine_list")
        # The words say more than "yes": nothing of the list is taken as confirmed (P2).
        assert state["red"] is None and state["screen"] == "question", state["screen"]
        q = state["question"]
        assert q["item_id"] == "medicine_list" and q["confirm_tr"] == LIST_CHECK, q
        assert "coumadin" in str(q["told"]["value"]).lower(), q["told"]
        # "Evet" to the check is the told list, read like a typed one (its marker with it).
        state, asked = await replay(client, sid, state, {"medicine_list": "evet"}, limit=1)
        assert asked == ["medicine_list"] and state["red"] is not None, (asked, state["screen"])
        rows = _rows(await staff(client, sid, staff_headers))
        assert "coumadin" in rows["medicine_list"]["value_tr"].lower(), rows["medicine_list"]
        assert "evet" not in rows["medicine_list"]["value_tr"].lower(), rows["medicine_list"]
        assert rows["on_blood_thinner"]["value_tr"] == "Evet"


async def test_m8_a_no_to_the_list_check_is_never_no_medicines(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        replies = {**R2, "current_medicines": "evet ama bazen unutuyorum"}
        state, _ = await replay(client, sid, state, replies, stop="medicine_list")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/medicine_list/interpret", json={"text": "hayır"}
        )
        assert r.status_code == 200, r.text
        assert r.json()["candidates"] == [] and r.json()["entries"] is None, r.json()


async def test_m8_a_told_list_with_an_unnamed_medicine_keeps_its_own_questions(
    make_app, staff_headers, inference
):
    story = [P2[0], "duserken kafami da vurdum. xarelto kullaniyorum bi de beyaz bi hap var adini bilmiyorum"]
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", story)
        state, _ = await replay(client, sid, state, R2, stop="current_medicines")
        q = state["question"]
        assert q["item_id"] == "current_medicines"
        assert "Kullanılan ilaçlar" not in str(q.get("confirm_tr")), q  # the gate's own check
        state, _ = await replay(client, sid, state, {"current_medicines": "evet"}, limit=1)
        q = state["question"]
        assert q["item_id"] == "medicine_list" and q.get("confirm_tr") is None, q  # the names are asked


async def test_m7_the_rule_pre_alert_names_every_told_input(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        for text in P2:
            await say(client, sid, text=text)
        alerts = await _safety(client, sid)
        assert [a["rule_id"] for a in alerts] == ["r_anticoag_head_strike"], alerts
        # Live: the harness read ``item_id`` alone and failed "fall_head_strike … without
        # story_red_flag_alerted"; the one event names both told inputs.
        assert set(alerts[0]["item_ids"]) == {"on_blood_thinner", "fall_head_strike"}, alerts
        flags = (await staff(client, sid, staff_headers))["handoff"]["story_red_flags"]
        assert {f["item_id"] for f in flags} <= set(alerts[0]["item_ids"]), flags


# ------------------------------------------------------------------ M6


async def test_m6_the_red_core_asks_the_head_injury_flags_after_the_head_strike(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        state, _ = await replay(client, sid, state, R2, stop="age_years")
        assert state["screen"] == "red_core", state["screen"]
        state, core = await replay(client, sid, state, R2, limit=10)
        # Live: age, sex, allergies, chronic illness; the vomiting was never asked.
        assert core[:5] == [
            "age_years",
            "sex",
            "head_injury_vomiting",
            "head_injury_loc",
            "head_injury_drowsy",
        ], core
        summary = await staff(client, sid, staff_headers)
        rows = _rows(summary)
        assert rows["head_injury_vomiting"]["value_tr"].startswith("Evet"), rows["head_injury_vomiting"]
        assert "iki kere kustum" in rows["head_injury_vomiting"]["value_tr"]
        assert "r_head_injury_vomiting" in summary["triage"]["rules_fired"], summary["triage"]
        assert summary["triage"]["level"] == "RED"


async def test_m6_no_head_strike_no_head_injury_slot(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", ["bacagim buz gibi oldu, morardi"])
        state, _ = await replay(client, sid, state, {"limb_cold_numb": "evet"}, stop="age_years")
        assert state["screen"] == "red_core", state["screen"]
        state, core = await replay(client, sid, state, {"age_years": "60"}, limit=10)
        assert not [i for i in core if i.startswith("head_injury")], core


P1 = ["dedem icin yaziyom 84 yasinda. dun geceden beri bizi tanimiyo sacma sacma konusuyo"]
R1 = {
    "drowsy_confused": "he dedim ya",
    "age_years": "he 84 dedem",
    "sex": "dedem diyom ya erkek",
    "allergies": "yok bildigim kadariyla",
    "current_medicines": "seker hapi iciyo, adini bilmiyom",
    "medicine_list": "dedim ya seker hapi, adini bilmiyom",
    "chronic_illness": "sekeri var, bide atesi var gibi sicak sicak ama olcmedik, cisi de az yapiyo",
}


async def test_m6_a_red_core_reply_is_kept_verbatim_and_its_other_facts_are_told(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        # Pack revision 22 (sign-off item SC2): after a confusion RED the core asks the signed fever question
        # right after age and sex, so the long-term illness falls out of the six (the draft's named cost). The
        # round-23 reply is given to the fever question (constructed): its other facts are still told.
        replies = {**R1, "fever_present": R1["chronic_illness"]}
        state, asked = await replay(client, sid, state, replies, limit=40)
        assert state["screen"] == "red", (state["screen"], asked)
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        core = {r["item_id"]: r for r in handoff["core"]}
        # Live: "Evet" alone; the fever and the low urine were nowhere in the staff view.
        said = core["fever_present"]["value_tr"]
        assert said.startswith("Evet (") and "cisi de az yapiyo" in said and "sekeri var" in said, said
        assert "yok bildigim kadariyla" in core["allergies"]["value_tr"], core["allergies"]
        # Told, never an answer: triage is unchanged by it (P2). The low urine is told by the reply too.
        rows = _rows(await staff(client, sid, staff_headers))
        assert rows["low_urine"]["status"] == "told_unconfirmed", rows.get("low_urine")


async def test_m6_a_bare_core_answer_carries_no_words(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        state, _ = await replay(client, sid, state, {**R1, "allergies": "yok", "age_years": "84"}, limit=40)
        core = {r["item_id"]: r for r in (await staff(client, sid, staff_headers))["handoff"]["core"]}
        assert core["allergies"]["value_tr"] == "Hayır", core["allergies"]
        assert core["age_years"]["value_tr"] == "84 yaş", core["age_years"]


# ------------------------------------------------------------------ M3 (the alert part)


async def test_m3_a_rule_over_a_told_yes_and_a_told_number_alerts_from_the_story(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        # What the story reader takes from "sprey pek ise yaramiyo artik … gece uyuyamiyorum" once it reads
        # the night waking (the model, or the rules after their r23 fix): a told "yes" and a told number.
        inference.extract_facts = [fact("reliever_failing", "yes"), fact("night_waking_per_week", 2)]
        state = await say(client, sid, text="sprey pek ise yaramiyo artik. gece oksuruk tutuyo uyuyamiyorum")
        assert state["red"] is None  # triage waits for the patient's own answers (P2)
        told = _told(state)
        assert told.get("reliever_failing") == "yes" and told.get("night_waking_per_week") == 2, told
        alerts = await _safety(client, sid)
        assert [a["rule_id"] for a in alerts] == ["r_reliever_failing_severe"], alerts
        assert set(alerts[0]["item_ids"]) == {"reliever_failing", "night_waking_per_week"}, alerts
        assert alerts[0]["text_tr"].startswith("Doğrulanmamış kırmızı bayrak (hikâyeden): "), alerts


async def test_m3_the_two_hourly_reliever_count_alerts_once_it_is_told_as_84(
    make_app, staff_headers, inference
):
    """P3: "2 saatte bir ventolin cekiyorum … sprey pek ise yaramiyo artik". The signed threshold is 84 a
    week; the count the story tells for "2 saatte bir" is the reader's (56 live, M2)."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        inference.extract_facts = [fact("reliever_failing", "yes"), fact("reliever_per_week", 84)]
        await say(client, sid, text="2 saatte bir ventolin cekiyorum. sprey pek ise yaramiyo artik")
        alerts = await _safety(client, sid)
        assert [a["rule_id"] for a in alerts] == ["r_reliever_failing_severe"], alerts
        assert set(alerts[0]["item_ids"]) == {"reliever_failing", "reliever_per_week"}, alerts


async def test_m3_a_told_number_below_the_threshold_alerts_nobody(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        inference.extract_facts = [fact("reliever_failing", "yes"), fact("reliever_per_week", 3)]
        await say(client, sid, text="sprey pek ise yaramiyo artik, haftada uc kere kullaniyorum")
        assert await _safety(client, sid) == []


# ------------------------------------------------------------------ M11


@pytest.mark.parametrize(
    ("severity", "asked_worst"),
    [("agrim yok ki. ama cok korkuyorum, 10", False), ("10", True)],
)
async def test_m11_no_worst_severity_once_the_patient_said_there_is_no_pain(
    make_app, staff_headers, inference, severity, asked_worst
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(
            client, staff_headers, "dahiliye", ["iki gundur cok halsizim, basim donuyo"]
        )
        state, asked = await replay(client, sid, state, {"severity": severity}, limit=60)
        assert "severity" in asked and state["screen"] == "confirm", (state["screen"], asked)
        # P8 live: "… en kötü olduğunda ne kadar şiddetli?" twice ("ne siddeti ya agri yok").
        assert ("severity_worst" in asked) is asked_worst, asked


def test_m11_the_denial_is_read_conservatively():
    from onvizit_api.booth_service import no_pain_said

    for text in (
        "agrim yok ki. ama cok korkuyorum, 10",
        "ne siddeti ya agri yok. bebek oynamiyo o kadar",
        "ağrım yok",
        "hiç ağrımıyor, 2",
    ):
        assert no_pain_said(text), text
    for text in (
        "10",
        "karın ağrım yok ama başım ağrıyor, 7",
        "gece ağrı yok",
        "şimdi ağrım yok",
        "ağrım yok ama sancım var",
        "ağrım var, 8",
        "bas agrim yok",
    ):
        assert not no_pain_said(text), text


@pytest.mark.parametrize(("dept", "covered"), [("uroloji", False), ("dahiliye", True)])
async def test_m11_the_colic_rule_input_is_never_covered(make_app, staff_headers, inference, dept, covered):
    """``severity_worst`` feeds uroloji's signed colic rule: never waived there (P10)."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, dept, ["iki gundur cok halsizim"])
        state, asked = await replay(
            client, sid, state, {"severity": "agrim yok ki, 3"}, stop="severity_worst"
        )
        assert "severity" in asked, asked
        covers = [p["item_id"] for _, p in await events(app, sid, "item_covered")]
        assert ("severity_worst" in covers) is covered, covers


# ------------------------------------------------------------------ m8

P7 = [
    "bacaklarim sisti kizim. ikisi de. iki haftadir",
    "merdiven cikarken nefesim daraliyo. gece uc yastikla yatiyom duz yatamiyom",
]


async def test_m8_words_added_to_the_complaint_at_the_end_check_are_read(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "kardiyoloji", P7)
        replies = {"leg_swelling": "evet dedim ya", "exertional_dyspnea": "he"}
        state, _ = await replay(client, sid, state, replies, limit=2)
        # P7 live: the time budget was used up, so the optional weight question was never asked.
        r = await client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": "tired"})
        assert r.status_code == 200, r.text
        state, asked = await replay(client, sid, r.json(), {}, limit=60)
        assert state["screen"] == "confirm" and "weight_gain" not in asked, (state["screen"], asked)
        facts = state["pending_confirmations"]
        complaint = next(f for f in facts if f["item_id"] == "chief_complaint")
        edit = "bacaklarim sisti, merdivende nefesim daraliyo, 3 kilo aldim"
        decisions = [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": edit}}
            if f["fact_id"] == complaint["fact_id"]
            else {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in facts
        ]
        r = await confirm(client, sid, decisions)
        assert r.status_code == 200, r.text
        # Live: the edit stayed free text and "Kısa sürede kilo alma" was "Sorulmadı".
        assert _told(r.json()).get("weight_gain") == "yes", _told(r.json())
        # Told, to check: never recorded unseen (P2). Pack revision 22 (sign-off item SC5): the told weight
        # gain
        # plans its T1 detail questions (how long, how many kilos), asked before the end check.
        assert r.json()["screen"] == "question", r.json()["screen"]
        assert r.json()["question"]["item_id"] == "weight_gain_period", r.json()["question"]


def test_m8_only_the_added_clauses_are_read():
    from onvizit_api.booth_service import added_words

    before = "bacaklarım şişti kızım. ikisi de. iki haftadır"
    assert added_words("bacaklarim sisti kizim, iki haftadir, 3 kilo aldim", before) == "3 kilo aldim"
    assert added_words("bacaklarım şişti kızım. ikisi de", before) == ""


# ------------------------------------------------------------------ time caps while turns are queued


async def test_a_turn_queued_for_the_warming_gpu_pauses_the_time_caps(gate_app, staff_headers, inference):
    from tests.test_decision_gate import at_narrative as at_story
    from tests.test_decision_gate import say as tell
    from tests.test_decision_gate import state_of

    app = gate_app()  # the default maximum wait (90 s)
    inference.gpu_state, inference.gpu_eta_s = "launching", 1400  # r23: about 23 minutes away
    async with client_for(app) as client:
        sid = await at_story(client, staff_headers)
        await state_of(client, sid)
        state = await tell(client, sid, text="bacaklarim sisti. iki haftadir")
        # No AI wait (the estimate is beyond the maximum): the turn is read by the rules and queued.
        assert await events(app, sid, "ai_wait_started") == []
        assert state["narrative"]["queued"] == 1 and state["ai"].get("late_read") == "pending", state["ai"]
        [(_, extracted)] = await events(app, sid, "facts_extracted")
        assert extracted["skipped"] == "ai_warming" and extracted["queued"] is True, extracted


async def test_a_turn_the_model_reads_is_not_queued(gate_app, staff_headers, inference):
    from tests.test_decision_gate import at_narrative as at_story
    from tests.test_decision_gate import say as tell

    app = gate_app()
    async with client_for(app) as client:
        sid = await at_story(client, staff_headers)
        await tell(client, sid, text="bacaklarim sisti. iki haftadir")
        [(_, extracted)] = await events(app, sid, "facts_extracted")
        assert "queued" not in extracted, extracted


# ------------------------------------------------------------------ second review of the branch

HEAD = ["merdivenden dustum kafami vurdum, bayilmisim bir sure"]
RH = {
    "fall_head_strike": "evet",
    "head_injury_loc": "evet bayildim",
    "age_years": "70",
    "sex": "kadinim",
    "allergies": "evet",
    "allergy_list": "penisilin",
    "current_medicines": "evet",
    "medicine_list": "coumadin",
}


async def test_m6_a_head_strike_red_still_asks_the_medicines_inside_the_core(
    make_app, staff_headers, inference
):
    """Second review: with the head-injury follow-ups ahead of the common slots the core ended (six
    questions) before the medicine questions, so a blood thinner the story had not named was never asked
    and ``r_anticoag_head_strike`` no longer fired (on main: asked, the marker "Evet")."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", HEAD)
        state, _ = await replay(client, sid, state, RH, stop="age_years")
        assert state["screen"] == "red_core", state["screen"]
        state, core = await replay(client, sid, state, RH, limit=10)
        assert "current_medicines" in core and "medicine_list" in core, core
        # The head-injury flags not yet answered are still asked (first review, P2).
        assert "head_injury_vomiting" in core and "head_injury_drowsy" in core, core
        assert core[0] == "age_years" and "sex" in core, core
        summary = await staff(client, sid, staff_headers)
        rows = _rows(summary)
        assert rows["on_blood_thinner"]["value_tr"] == "Evet", rows.get("on_blood_thinner")
        assert "r_anticoag_head_strike" in summary["triage"]["rules_fired"], summary["triage"]


async def test_m6_a_told_head_strike_after_a_no_to_the_recent_injury_is_still_asked(
    make_app, staff_headers, inference
):
    """MED-DIRECTOR (kit 3f.1, #271): the story told the head strike and the patient then answered "no" to
    the recent-injury question. Issue #438's deferral (728d7f41) pushed the told head strike to the end
    check, so the head-injury flags were never asked and ``r_anticoag_head_strike`` did not fire with
    Coumadin listed. The head strike opens the head-injury red flags: it is still asked, the flags follow
    and the anticoagulated head strike is RED."""
    replies = {**RH, "recent_injury": "hayir"}
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", HEAD)
        state, asked = await replay(client, sid, state, replies, limit=40)
        assert "recent_injury" in asked, asked
        assert "fall_head_strike" in asked, asked
        assert "head_injury_vomiting" in asked and "head_injury_drowsy" in asked, asked
        summary = await staff(client, sid, staff_headers)
        assert "r_anticoag_head_strike" in summary["triage"]["rules_fired"], summary["triage"]
        assert summary["triage"]["level"] == "RED"


async def test_m6_a_core_list_reply_is_never_told_as_another_list(make_app, staff_headers, inference):
    """Second review: "penisilin" to the core's allergy list question was kept as a told medicine list
    ("Kullanılan ilaçlar: Hasta anlattı (doğrulanmadı): penisilin", "Düzenli ilaç: … Evet")."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", ["bacagim buz gibi oldu, morardi"])
        state, _ = await replay(client, sid, state, {"limb_cold_numb": "evet"}, stop="age_years")
        assert state["screen"] == "red_core", state["screen"]
        replies = {"age_years": "60", "sex": "erkek", "allergies": "evet", "allergy_list": "penisilin"}
        state, core = await replay(client, sid, state, replies, stop="current_medicines")
        assert core[-1] == "allergy_list", core
        summary = await staff(client, sid, staff_headers)
        told = {r["item_id"]: r["value_tr"] for r in summary["handoff"]["told"]}
        assert "medicine_list" not in told and "current_medicines" not in told, told
        rows = _rows(summary)
        assert "penisilin" in rows["allergy_list"]["value_tr"].lower(), rows["allergy_list"]
        for item in ("medicine_list", "current_medicines"):
            assert rows.get(item, {}).get("status") != "told_unconfirmed", rows.get(item)


@pytest.mark.parametrize(
    "reply",
    ["yok coumadin degil xarelto", "hayir yanlis", "hayır coumadin değil", "yok o degil"],
)
async def test_m8_a_no_with_words_to_the_gate_check_is_never_no_medicines(
    make_app, staff_headers, inference, reply
):
    """Second review: the gate is shown as "Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?";
    a "no" with words denies the named list, not medicine use ("yok coumadin degil xarelto": another
    anticoagulant). Live on the branch: read as the gate's "Hayır", the list never asked, no RED."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        state, _ = await replay(client, sid, state, R2, stop="current_medicines")
        assert state["question"]["confirm_tr"] == LIST_CHECK, state["question"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/current_medicines/interpret", json={"text": reply}
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert [c["code"] for c in body["candidates"]] in ([], ["yes"]), body["candidates"]
        assert body["source"] == "rules", body  # declined on purpose: no model call, the booth asks again


@pytest.mark.parametrize("reply", ["yok hic ilac kullanmiyorum", "hayır", "yoo ilac icmiyorum"])
async def test_m8_a_denial_of_medicine_use_is_still_the_gates_no(make_app, staff_headers, inference, reply):
    """The gate's own "no" stays readable: a bare no (the web client asks the gate's own question on it
    before taking it, ``confirmNo``) and a denial of medicine use that names no medicine."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        state, _ = await replay(client, sid, state, R2, stop="current_medicines")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/current_medicines/interpret", json={"text": reply}
        )
        assert r.status_code == 200, r.text
        assert [c["code"] for c in r.json()["candidates"]] == ["no"], r.json()


def test_m8_which_no_declines_the_list_check():
    from onvizit_api.booth_service import list_check_declined

    for text in (
        "yok coumadin degil xarelto",
        "hayir yanlis",
        "yok o degil",
        "ilac o degil",
        "yok oyle demedim",
    ):
        assert list_check_declined(text, None), text
    for text in ("hayır", "yok", "yok hic ilac kullanmiyorum", "hap falan icmiyorum"):
        assert not list_check_declined(text, None), text


def test_m11_words_after_the_denial_cancel_it():
    """Second review: only the words before the denial were checked."""
    from onvizit_api.booth_service import no_pain_said

    for text in (
        "ağrım yok değil, 8",
        "agri yok mu diyorsun var tabi 9",
        "ağrım yok şu an, gece çok oluyor 9",
        "ağrım yok şimdi ama dün 9 du",
        "agrim yok ilacı alınca, 3",
        "ağrım yok ama çok sızlıyor 8",
        "agrim yok ama yaniyor gogsum 8",
        "ağrı yok, sancı çok 9",
        "ağrım yok ama sancım çok",
        "hiç ağrımıyor şimdi, gece 9",
    ):
        assert not no_pain_said(text), text
    for text in ("ağrım yok ki", "agrim yok ki. ama cok korkuyorum, 10", "yok ağrım yok", "ağrım hiç yok, 0"):
        assert no_pain_said(text), text


async def test_m11_a_no_to_pain_now_does_not_cover_the_worst_severity(make_app, staff_headers, inference):
    """Second review: ``severity_worst`` is the signed "Şikâyetiniz en kötü olduğunda …" (the complaint,
    not a pain): "Şu anda ağrı: Hayır" alone never drops it (breathlessness, palpitations)."""
    from onvizit_api.booth_service import no_pain_covers

    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["iki gundur nefesim daraliyo"])
        state, asked = await replay(client, sid, state, {"pain_present": "yok"}, limit=60)
        covers = [p["item_id"] for _, p in await events(app, sid, "item_covered")]
        assert "severity_worst" not in covers, covers
        assert "pain_present" in asked, asked
        pack = app.state.services.registry.pack("dahiliye")
        state = {"screen": "question", "answers": {"pain_present": {"value": "no"}}}
        assert no_pain_covers(pack, state, "pain_present") == []
        assert no_pain_covers(pack, {"screen": "question", "answers": {"severity": {"value": 3}}}, "severity")
