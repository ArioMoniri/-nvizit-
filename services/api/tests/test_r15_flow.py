"""Simulation round 15 (rules only: the GPU warming all round) over the API with the real engine and
content/packs: question selection, told facts, the RED core and the staff view. Each case replays
quoted replies of the round-15 transcripts.

- M8: a question put as the told check ("Anlattığınıza göre: …: Evet. Doğru mu?") answered with that
  value is the patient's explicit confirmation: no second "Yani …, doğru mu?" and, for a red flag, no
  re-ask with its options. The orthopaedic "where" and the general pain site are one question: once
  ``pain_location`` is answered, a told ``pain_sites`` at the same place waits for the end check.
- M7: a mild pain told after another complaint ("agri var biraz" after the thirst) asks at most two
  abdominal discriminators; its red flags are still asked.
- m1: the menopause question waits behind the department's questions for a woman under 40.
- m2: a neuro or GI red flag told in the story reaches the staff alert in the story turn's own request.
- m3: the staff view names Coraspin as a bleeding risk on a neuro RED (C3's penicillin/Largopen row is
  ``test_r14_facts.test_persona6_replay_penicillin_and_largopen_reach_the_staff_view``).

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import INTERNAL, client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_capture import interpret
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import answer_rest, asked, post_answer, told
from tests.test_r13_flow import until

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def story(client, staff_headers, dept: str, turns: list[str]) -> tuple[str, dict[str, Any]]:
    sid, state = await at_narrative(client, staff_headers, dept)
    for text in turns:
        state = await say(client, sid, text=text)
    if state["screen"] == "narrative":
        state = await say(client, sid, done=True)
    return sid, state


P1_STORY = [
    "merhaba. bogrum sıkıştırıyi merdiven cikarken, aylardir boyle. duruyrum geciyi",
    "sigara iciyrum kirk senedir, birakamadum. tansiyonum da var, tansiyon hapi iciyrum ama adini bilmeyrum",
    "bi de nefesum daraliyi yokusta. kolestrol ilaci da iciyrum ator",
]
P3_STORY = ["agrim var", "sag dizim. 2 aydir. merdivende beter oluyo", "aksamlari sisiyo. parol iciyom arada"]
P4_STORY = [
    "bas donmesi var birkac gundur. ayaga kalkinca biraz oluyo",
    "bi de bu sabah cay icerken sag elim bardagi tutamadi, 15 dakka kadar. konusmam da biraz "
    "pelteklesti hanim dedi. gecti zaten simdi bisey yok",
]
P5_STORY = [
    "valla kizim nerden baslasam. 3 haftadir yemekten sonra su kaburgalarin alti yaniyor, ates gibi.",
    "bi de karnim davul gibi siskin oluyo. gecen hafta iki kere tuvalete gittim kakam komur gibi "
    "kapkaraydi, korktum valla.",
]
P8_STORY = [
    "merhaba. ben su cok icmek, yani cok cok susamak. iki ay oldu",
    "bir de tuvalet cok gitmek. gece de kalkmak, uc dort defa. yorgun olmak hep",
    "kilo da gitmek, pantolon bol oldu. agri var biraz. sukran",
]


# ------------------------------------------------------------------ M8 one confirmation per told item


async def test_m8_a_yes_to_the_told_check_of_a_red_flag_is_its_confirmation(
    make_app, staff_headers, inference
):
    """P4: "evet dogru, sag el. ama gecti" to "Anlattığınıza göre: Tek tarafta ani güçsüzlük veya
    uyuşma: Evet. Doğru mu?" is the explicit yes: taken as is, never asked again with its options."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await story(client, staff_headers, "noroloji", P4_STORY)
        q = state["question"]
        assert q["item_id"] == "sudden_one_side_weakness" and q["confirm_tr"], q
        body = await interpret(client, sid, "sudden_one_side_weakness", "evet dogru, sag el. ama gecti")
        assert body["told_confirmed"] is True
        [c] = body["candidates"]
        assert c["code"] == "yes" and c["confidence"] == "confident" and c["confirm_explicitly"] is False


async def test_m8_a_yes_to_a_told_check_needs_no_second_yani(make_app, staff_headers, inference):
    """P1: "he, yokusta daraliyi dedim" to the told check of breathlessness with the chest pain."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await story(client, staff_headers, "kardiyoloji", P1_STORY)
        state = await until(client, sid, state, "cp_breathless")
        assert state["question"]["confirm_tr"], state["question"]
        body = await interpret(client, sid, "cp_breathless", "he, yokusta daraliyi dedim")
        assert body["told_confirmed"] is True
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("yes", "confident")]


async def test_m8_a_no_to_a_told_check_is_still_checked(make_app, staff_headers, inference):
    """The reading differs from the told value: not the confirmation, the red flag is checked as before."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await story(client, staff_headers, "noroloji", P4_STORY)
        body = await interpret(client, sid, "sudden_one_side_weakness", "yok oyle bisey olmadi ki")
        assert body["told_confirmed"] is False
        assert all(c["confirm_explicitly"] for c in body["candidates"])


async def test_m8_the_knee_told_once_is_not_asked_again_as_a_pain_site(make_app, staff_headers, inference):
    """P3: "Ağrının yeri: Diz. Doğru mu?" → "dizim dedim ya. evet diz"; the told "Sağ diz" among the pain
    sites is the same place: checked at the end, never asked as a question ("kac kere soracan")."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await story(client, staff_headers, "ortopedi", P3_STORY)
        assert told(state).get("pain_sites") == ["sag_diz"]
        q = state["question"]
        assert q["item_id"] == "pain_location" and q["confirm_tr"], q
        state = await post_answer(
            client,
            sid,
            {
                "item_id": "pain_location",
                "value": "knee",
                "mode": "typed",
                "client_ts": "p1",
                "text": "evet diz",
            },
        )
        state = await answer_rest(client, sid, state, {})
        assert "pain_sites" not in await asked(app, sid)
        # still the patient's to check at the end (P2): nothing recorded unseen
        assert state["screen"] == "confirm"
        assert told(state).get("pain_sites") == ["sag_diz"]


# ------------------------------------------------------------------ M7 a mild secondary pain


async def test_m7_a_mild_secondary_pain_asks_at_most_two_discriminators(make_app, staff_headers, inference):
    """P8 (dahiliye): thirst and urination first, then "agri var biraz": the abdominal red flags are
    asked, its optional discriminators at most twice."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await story(client, staff_headers, "dahiliye", P8_STORY)
        replies = {
            "pain_sites": (["karin"], "karin, biraz"),
            "abdominal_pain": ("yes", "evet dedim ya, karin"),
        }
        state = await answer_rest(client, sid, state, replies)
        seen = await asked(app, sid)
        from onvizit_protocols import PackRegistry

        pack = PackRegistry.load(redflag.PACKS).pack("dahiliye")
        abd = [i for i in seen if pack.items[i].module == "abd_ddx"]
        from onvizit_protocols.decision_model import rule_items

        # Pack revision 16 (item 12): abd_location, abd_vomiting and abd_anorexia are rule inputs now
        # (y_abd_rlq_pattern), always asked like the red flags; the cap is on the rest.
        rule_read = rule_items(pack)
        optional = [
            i for i in abd if pack.items[i].tier == "T2" and not pack.items[i].red_flag and i not in rule_read
        ]
        assert len(optional) <= 2, abd
        assert "abd_faint" in abd, abd  # its red flags stay


async def test_m7_a_pain_told_first_keeps_its_discriminators(make_app, staff_headers, inference):
    """The cap is for a mild pain after another complaint only: a belly pain told first is worked up."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await story(
            client, staff_headers, "dahiliye", ["iki gundur karnim agriyor, sag altta", "bulantim da var"]
        )
        state = await answer_rest(client, sid, state, {"abdominal_pain": ("yes", "evet")})
        seen = await asked(app, sid)
        from onvizit_protocols import PackRegistry

        pack = PackRegistry.load(redflag.PACKS).pack("dahiliye")
        optional = [
            i
            for i in seen
            if pack.items[i].module == "abd_ddx" and pack.items[i].tier == "T2" and not pack.items[i].red_flag
        ]
        assert len(optional) > 2, seen


# ------------------------------------------------------------------ m2 story → staff alert timing


async def _flags(client, sid: str) -> list[str]:
    r = await client.get("/internal/ops/safety", headers=INTERNAL)
    assert r.status_code == 200, r.text
    return [f["item_id"] for f in r.json()["story_red_flags_today"] if f["session_id"] == sid]


@pytest.mark.parametrize(
    ("dept", "turns", "flags"),
    [
        ("noroloji", P4_STORY, ["sudden_one_side_weakness", "sudden_speech_difficulty"]),
        ("gastroenteroloji", P5_STORY, ["blood_vomit_stool"]),
    ],
)
async def test_m2_a_story_red_flag_alerts_staff_in_the_same_turn(
    make_app, staff_headers, inference, dept, turns, flags
):
    """The alert is written by the story turn that told the flag (rules only), before the patient
    confirms anything; nothing before that turn."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text=turns[0])
        assert await _flags(client, sid) == []
        state = await say(client, sid, text=turns[1])
        assert state["red"] is None  # triage waits for the patient's check (P2)
        assert sorted(await _flags(client, sid)) == sorted(flags)
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        assert {r["item_id"] for r in handoff["story_red_flags"]} >= set(flags)


# ------------------------------------------------------------------ m3 staff view on a neuro RED


async def test_m3_coraspin_told_in_the_red_core_is_a_staff_bleeding_risk(make_app, staff_headers, inference):
    """P4: "var, glifo bi de coraspin" in the RED core: the staff handoff names Coraspin."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await story(client, staff_headers, "noroloji", P4_STORY)
        state = await post_answer(
            client,
            sid,
            {"item_id": "sudden_one_side_weakness", "value": "yes", "mode": "typed", "client_ts": "r0"},
        )
        replies = {
            "age_years": 61,
            "sex": "erkek",
            "allergies": "no",
            "current_medicines": "yes",
            "chronic_illness": "yes",
        }
        texts = {
            "current_medicines": "var, glifo bi de coraspin",
            "chronic_illness": "tansiyon var, seker de var",
        }
        n = 0
        while state["screen"] == "red_core" and state.get("question"):
            n += 1
            assert n < 10
            item = state["question"]["item_id"]
            body = {"item_id": item, "mode": "typed", "client_ts": f"c{n}"}
            body["value"] = replies.get(item, redflag.safe_value(state["question"]))
            if item in texts:
                body["text"] = texts[item]
            state = await post_answer(client, sid, body)
        prompts = {
            p["code"]: p["text_tr"] for p in (await staff(client, sid, staff_headers))["handoff"]["prompts"]
        }
        assert "Coraspin" in prompts.get("bleeding_risk", ""), prompts
