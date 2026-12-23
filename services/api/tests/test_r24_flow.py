# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""Simulation round 24 (rules only: the GPU warming all round), the flow, over the API with the real
engine and content/packs. Each case replays the quoted story turns and replies of the round-24 transcripts.

- F2 (P2: a fall, a head strike, "bide ben coumadin kullaniyorum"): the gate put as the check of the told
  list ("Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?") was answered "evet coumadin
  iciyorum her aksam"; live, that answered the gate alone, the list was asked again with the same check
  ("dedim ya coumadin, baska bisey yok") and RED came one answer (about 45 s) late. A yes whose other
  words only name medicines of the told list (the signed lexicon's exact names, with how and when taken)
  confirms the told list too; a new exact name beside them is added to it. Any other word ("ama",
  "değil", "bıraktım") still answers the gate alone.
- F4/S3 (P1, P3): what the patient tells inside the RED core reaches the staff view as the patient's own
  words: the closing reply verbatim, and the told, unconfirmed facts as "told, not confirmed" lines. No
  new clinical rule: staff lines read confirmed answers only, as before.

The extraction stub reads nothing unless a case sets it: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import replay
from tests.test_confirm_redflag import at_narrative, say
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


def _rows(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r["item_id"]: r for sec in summary["sections"] for r in sec["items"]}


# ------------------------------------------------------------------ F2

P2 = [
    "sabah banyoda ayagim kaydi dustum kizim, sag kalcam cok agriyo hic basamiyorum ustune",
    "duserken kafami kuvete vurdum arkadan. bide ben coumadin kullaniyorum kan sulandirici diye verdilerdi",
]
R2 = {
    # Pack revision 22 (sign-off item SC6): a RED rule reads the injury, so the told fall is asked too.
    "recent_injury": "evet dedim ya banyoda kaydim dustum",
    # Pack revision 33 (owner decision 160, on-site round 4): `r_fall_hip_cannot_bear` reads the site, so
    # the told hip ("sag kalcam cok agriyo") is checked at once (P10); the patient confirms it in their words.
    "pain_location": "evet dedim ya sag kalcam",
    "fall_head_strike": "evet dedim ya kafamin arkasini kuvete vurdum",
    "current_medicines": "evet coumadin iciyorum her aksam",
    "medicine_list": "dedim ya coumadin, baska bisey yok",
    "age_years": "yetmis",
    "sex": "kadin",
    "head_injury_vomiting": "evet iki kere kustum, basim da cok agriyo gittikce artiyo",
    "head_injury_loc": "yok bayilmadim",
    "head_injury_drowsy": "yok kafam yerinde, uykum da yok",
    "cannot_bear_weight": "evet hic basamiyorum",
}


async def _at_gate(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, state = await _story(client, staff_headers, "ortopedi", P2)
    state, first = await replay(client, sid, state, R2, stop="current_medicines")
    # Pack revision 33 (decision 160): the told hip site, a RED-rule input of `r_fall_hip_cannot_bear`, is
    # checked between the injury and the head strike.
    assert first == ["recent_injury", "pain_location", "fall_head_strike"], first
    q = state["question"]
    assert q["item_id"] == "current_medicines" and q["confirm_tr"] == LIST_CHECK, q
    return sid, state


async def test_f2_p2_yes_naming_the_told_medicine_confirms_the_list(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at_gate(client, staff_headers)
        state, asked = await replay(client, sid, state, R2, limit=1)
        # Live: "Hangi ilaçları kullanıyorsunuz?" with the same check, then RED one answer late.
        assert asked == ["current_medicines"], asked
        assert state["red"] is not None, state.get("question")
        assert state["red"]["staff_handoff"]["trigger"]["rule_id"] == "r_anticoag_head_strike"
        rows = _rows(await staff(client, sid, staff_headers))
        assert rows["on_blood_thinner"]["value_tr"] == "Evet", rows.get("on_blood_thinner")
        assert rows["medicine_list"]["status"] == "answered", rows["medicine_list"]
        assert "coumadin" in rows["medicine_list"]["value_tr"].lower(), rows["medicine_list"]
        # The rest of the P2 replay: the list is never asked again.
        state, core = await replay(client, sid, state, R2, limit=10)
        assert "medicine_list" not in core and "current_medicines" not in core, core


async def test_f2_a_new_name_beside_the_told_one_is_added_to_the_list(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at_gate(client, staff_headers)
        replies = {**R2, "current_medicines": "evet coumadin iciyorum her aksam bi de lasix"}
        state, asked = await replay(client, sid, state, replies, limit=1)
        assert asked == ["current_medicines"] and state["red"] is not None, (asked, state.get("question"))
        rows = _rows(await staff(client, sid, staff_headers))
        listed = rows["medicine_list"]["value_tr"].lower()
        assert "coumadin" in listed and "lasix" in listed, rows["medicine_list"]
        assert rows["on_blood_thinner"]["value_tr"] == "Evet"


@pytest.mark.parametrize(
    "gate",
    [
        "evet coumadin kullaniyordum ama biraktim",  # stopped
        "evet coumadin iciyorum her aksam ama bazen unutuyorum",  # words beside the names
        "evet lasix iciyorum",  # another medicine only
    ],
)
async def test_f2_any_other_words_answer_the_gate_alone(make_app, staff_headers, inference, gate):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at_gate(client, staff_headers)
        state, _ = await replay(client, sid, state, {**R2, "current_medicines": gate}, stop="medicine_list")
        # (A denied told name, "evet coumadin degil lasix", is not read as a yes at all: the reader
        # abstains; tests/test_r24_flow.py in packages/protocols covers it.)
        assert state["red"] is None and state["screen"] == "question", state["screen"]
        q = state["question"]
        assert q["item_id"] == "medicine_list" and q["confirm_tr"] == LIST_CHECK, q


# ------------------------------------------------------------------ F4 (and S3's staff part)

P3 = [
    "astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum",
    "pek ise yaramıyo. gece oksuruk tutuyo uyuyamıyorum",
    "gecen hafta grip olmustum ondan sonra basladı galiba",
]
R3 = {
    "reliever_per_week": "saymadım. 2 saatte bir cekiyorum iste, o kadar eder herhalde",
    "night_waking_per_week": "yok 1 degil. 2 gecedir her gece uyanıyorum",
    "reliever_failing": "evet dedim ya, pek ise yaramıyo",
    "age_years": "34",
    "sex": "erkek",
    "allergies": "yok",
    "current_medicines": "evet ventolin, mavi fısfıs",
    "chronic_illness": "evet astım dedim ya",
    "red_core_anything_else": "konusurken nefesim yetmiyo. uzun konusamıyorum",
}
CLOSING_P3 = "Hastanın eklediği: “konusurken nefesim yetmiyo. uzun konusamıyorum”"


async def test_f4_p3_the_red_core_closing_reply_is_in_the_staff_red_text_verbatim(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", P3)
        state, asked = await replay(client, sid, state, R3, limit=40)
        assert asked[-1] == "red_core_anything_else" and state["red"] is not None, asked
        text = state["red"]["staff_text_tr"]
        # Live: only in the third-person story paragraph, mid-way ("… Hastanın eklediği: …").
        assert text.startswith("Kurtarıcı sprey kullanımı (haftada)") and CLOSING_P3 in text, text
        # Right after the rule's own items, before any other staff detail.
        before = text[: text.index(CLOSING_P3)]
        assert before.endswith("pek ise yaramıyo). "), text
        s = await staff(client, sid, staff_headers)
        # No new clinical rule: the staff lines are those of the confirmed answers, as before.
        assert s["handoff"]["prompts"] == [
            {"code": "yellow_note", "text_tr": "Kurtarıcı inhaler sık ve yanıtsız"}
        ]


async def test_f4_p2_facts_told_in_the_red_core_reach_staff_as_told_not_confirmed(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        state, asked = await replay(client, sid, state, R2, limit=40)
        assert "head_injury_vomiting" in asked and state["red"] is not None, asked
        s = await staff(client, sid, staff_headers)
        lines = s["handoff"]["told_lines"]
        # "evet iki kere kustum, basim da cok agriyo gittikce artiyo" to the core's vomiting question: the
        # headache it tells is listed with the patient's words, marked unconfirmed.
        head = [x for x in lines if "headache_present" in x["item_ids"]]
        assert len(head) == 1 and head[0]["core"] is True, lines
        assert head[0]["text_tr"].startswith("Hasta anlattı (doğrulanmadı): "), head
        assert "Baş ağrısı" in head[0]["text_tr"] and "ağrıyor" in head[0]["said_tr"], head
        # The same line in the staff RED text (the core reply came after the takeover began).
        assert head[0]["text_tr"] in state["red"]["staff_text_tr"], state["red"]["staff_text_tr"]
        # Staff lines read confirmed answers (SC6, revision 22): the confirmed fall on a blood thinner and
        # the head strike; no line on the told headache. Pack revision 33 (decision 160, on-site round 4):
        # the told hip is checked and confirmed before the core, so with "hic basamiyorum" confirmed in the
        # core the signed RED rule `r_fall_hip_cannot_bear` holds too (its staff note first), and SC6's hip
        # line reads a confirmed site (no longer "doğrulanmadı: Ağrının yeri").
        assert [p["text_tr"] for p in s["handoff"]["prompts"]] == [
            "Düşme ya da darbe sonrası kalça ağrısı ve hiç basamama: kalça kırığı açısından değerlendirin",
            "Kan sulandırıcı kullanırken yaralanma: kanama açısından değerlendirin",
            "Doktor dikkatine: Antikoagülan + başa darbe",
            "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin",
        ]


async def test_f4_no_told_lines_outside_a_red_session(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", P3)
        s = await staff(client, sid, staff_headers)
        assert s["handoff"]["told_lines"] == [], s["handoff"]["told_lines"]
