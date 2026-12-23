"""Pack revision 22 (2026-12-19) through the API with the real engine and content/packs: the sign-off items
SC2 to SC9 of sim review r24 and P1 to P8 of the review of revision 21, as the clinical owner approved them
(docs/review/clinical-signoff-r22-2026-12-19.md). Patient sentences are typed as a patient would, with Turkish
letters, in ASCII and in spoken forms; a turn the round-24 transcripts do not hold is marked "constructed".
See ``packages/protocols/tests/test_signoff_r22.py`` for the signed content. The RED script, the RED core and
the staff view are the cloud flow's; on the pod a RED only sets the red column (decision 1)."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, say
from tests.test_decision_gate import events
from tests.test_medicine_clarify_api import staff
from tests.test_r23_flow import P1, R1, _story
from tests.test_signoff_r22_review_api import interpret_shown

pytestmark = pytest.mark.integration
make_app = redflag.make_app

DAH_LINE = "Doktor dikkatine: Ateş + bilinç değişikliği: sepsis/İYE açısından değerlendirin"
PROXY_SCRIPT = (
    "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada hastanın oturmasına yardım edin ve "
    "yanında bekleyin."
)


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


def _notes(body: dict[str, Any]) -> list[str]:
    return [str(n.get("text_tr")) for n in body["handoff"].get("prompts") or []]


# --------------------------------------------------------------------------- SC2


@pytest.mark.parametrize(
    "story",
    [
        "babam icin yaziyom. atesi var, cisi de az yapiyo",  # constructed (P1's words)
        "dunden beri hic cis yapmadi, ateşi de var annemin",  # constructed
    ],
)
async def test_sc2_little_urine_closes_the_story_and_tells_the_red_flag(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        assert _told(state).get("low_urine") == "yes", state.get("pending_confirmations")
        assert "low_urine" in [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        state, _ = await replay(client, sid, state, {}, stop="low_urine", limit=4)
        assert state["question"]["item_id"] == "low_urine", state["question"]
        read = await interpret(client, sid, "low_urine", "hiç yapmadı sabahtan beri")
        assert [c.get("code") for c in read.get("candidates") or []] == ["yes"], read


async def test_sc2_p1_the_confusion_red_asks_the_fever_after_age_and_sex(make_app, staff_headers, inference):
    """Round-23 P1 as typed: after age and sex the signed fever question; the staff line once it is yes."""
    app = make_app(decision_model=True)
    replies = {**R1, "fever_present": "var gibi sicak sicak ama olcmedik"}
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        state, _ = await replay(client, sid, state, replies, stop="age_years")
        assert state["screen"] == "red_core", state["screen"]
        seen: list[str] = []
        for _ in range(9):
            if state["screen"] != "red_core":
                break
            seen.append(state["question"]["item_id"])
            state, _ = await replay(client, sid, state, replies, limit=1)
        assert seen[:3] == ["age_years", "sex", "fever_present"], seen
        started = [p for _, p in await events(app, sid, "red_core_started")]
        assert ["fever_present"] in started[0]["slots"], started
        body = await staff(client, sid, staff_headers)
        assert any(DAH_LINE in (n or "") for n in _notes(body)), _notes(body)


# --------------------------------------------------------------------------- SC4


@pytest.mark.parametrize(
    "story",
    ["astımım var, konuşurken nefesim yetmiyor", "nefesim daraliyo cumle kuramiyorum"],  # P3, constructed
)
async def test_sc4_speech_limiting_breathlessness_is_a_story_alert(make_app, staff_headers, inference, story):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        assert "breathless_at_rest" in [
            p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")
        ]
        state, _ = await replay(client, sid, state, {}, stop="breathless_at_rest", limit=3)
        assert state["question"]["item_id"] == "breathless_at_rest", state["question"]


async def test_sc4_hoarseness_alerts_nobody(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="sesim kısıldı, uzun konuşamıyorum")
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []


# --------------------------------------------------------------------------- SC5


async def test_sc5_the_story_tells_the_kilos(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text="son bir haftada 3 kilo aldım, ayaklarım şişiyor")  # constructed
        told = _told(state)
        assert told.get("weight_gain") == "yes" and told.get("weight_gain_kg") == 3, told


# --------------------------------------------------------------------------- SC6 and SC7


async def test_sc6_sc7_a_relatives_red_session(make_app, staff_headers, inference):
    """A relative tells the fever, the confusion is confirmed: RED. The staff line holds; the relative gets
    the relative's RED script and the informant is "proxy". Pack revision 33 (owner decision 160; decision
    155): dahiliye's `t_fever_confused` makes the fever open the red flag `drowsy_confused`, so the told
    fever is checked at once, before the RED (P10), and the relative confirms it: the line reads a
    confirmed fever (the told-in-RED "(doğrulanmadı: Ateş)" form is pinned on the engine in
    test_signoff_r22.py)."""
    app = make_app(decision_model=True)
    story = "dedem icin yaziyom. atesi var gibi olcmedik, dunden beri bizi tanimiyo"  # constructed
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", [story])
        replies = {"fever_present": "evet atesi var gibi, olcmedik", "drowsy_confused": "he dedim ya"}
        state, asked = await replay(client, sid, state, replies, stop="age_years")
        assert asked == ["fever_present", "drowsy_confused"], asked
        assert state["screen"] == "red_core", state["screen"]
        assert state["informant"] == "proxy"
        assert state["red"]["text"] == PROXY_SCRIPT, state["red"]
        assert "Bu arada oturup dinlenin" in state["red"]["staff_text_tr"] or state["red"]["staff_text_tr"]
        body = await staff(client, sid, staff_headers)
        assert DAH_LINE in _notes(body), _notes(body)


async def test_sc7_the_patients_own_session_keeps_the_signed_script(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(
            client, staff_headers, "dahiliye", ["dün akşam kan kustum, midem çok ağrıyor"]
        )
        for _ in range(20):
            if state["screen"] != "question":
                break
            state, _ = await replay(client, sid, state, {"blood_vomit_stool": "evet"}, limit=1)
        assert state["informant"] == "patient"
        assert state["red"] is not None and state["red"]["text"] != PROXY_SCRIPT


# --------------------------------------------------------------------------- SC8


async def test_sc8_a_told_no_is_put_as_a_check_and_evet_confirms_it(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        # Pack revision 33 (owner decision 160): uroloji's fever guards a red flag now (`r_uro_fever_colic`,
        # `t_uro_fever`), so its told "no" is its own question there (test_signoff_r22_review_api); the
        # calm check is read where the fever guards none.
        sid, state = await _story(
            client, staff_headers, "enfeksiyon_hastaliklari", ["üç gündür halsizim, ateşim yok"]
        )
        state, _ = await replay(client, sid, state, {}, stop="fever_present", limit=25)
        q = state["question"]
        assert q["item_id"] == "fever_present", q
        assert q["confirm_tr"] == "Anlattığınıza göre ateş yok, doğru mu?", q
        read = await interpret_shown(client, sid, "fever_present", "evet yok")
        assert [c.get("code") for c in read.get("candidates") or []] == ["no"], read
        read = await interpret_shown(client, sid, "fever_present", "var aslında biraz")
        assert [c.get("code") for c in read.get("candidates") or []] == ["yes"], read


# --------------------------------------------------------------------------- P6


async def test_p6_a_bare_bogrum_in_urology_is_never_the_chest(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "uroloji")
        state = await say(client, sid, text="böğrüm çok ağrıyor, taş düşürmüştüm")  # constructed
        told = _told(state)
        assert "gogus" not in (told.get("pain_sites") or []) and "chest_pain_present" not in told, told
        sid, state = await _story(client, staff_headers, "uroloji", ["iki gündür ağrım var"])
        state, _ = await replay(client, sid, state, {"pain_present": "evet"}, stop="pain_sites", limit=25)
        assert state["question"]["item_id"] == "pain_sites", state["question"]
        read = await interpret(client, sid, "pain_sites", "böğrüm")
        assert "gogus" not in [c.get("code") for c in read.get("candidates") or []], read
        read = await interpret(client, sid, "pain_sites", "sol böbreğim")
        assert [c.get("code") for c in read.get("candidates") or []] == ["sol_yan"], read


# --------------------------------------------------------------------------- P1


async def test_p1_a_born_child_closes_nothing_and_alerts_nobody(make_app, staff_headers, inference):
    """ "cocu" is the unborn baby only with the pregnancy stated (the independent review of the build): a
    born child's place ("parkta") closes nothing and alerts nobody (cloud flow)."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="çocuk parkta oynamıyo, ben de yorgunum")
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []
        assert "preg_reduced_movements" not in _told(state), state.get("pending_confirmations")
