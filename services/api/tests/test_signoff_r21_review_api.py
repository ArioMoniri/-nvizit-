"""Pack revision 21, review of the build (2026-12-19), through the API with the real engine and
content/packs: what two independent reviewers found in the build of N1, N2 and N4 and code fixed. No signed
text changed (docs/review/clinical-signoff-r21-2026-12-19.md, "Review of the build"). Patient sentences are
the reviewers' own or typed as a patient would (marked "constructed"). See
``packages/protocols/tests/test_signoff_r21_review.py``."""

from __future__ import annotations

import json

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, say
from tests.test_decision_gate import events
from tests.test_medicine_clarify_api import staff
from tests.test_signoff_r21_api import FLUID, MOVE, RELIEVER, _colic, _flagged, _told
from tests.test_staff_handoff import answer

pytestmark = pytest.mark.integration
make_app = redflag.make_app


def _codes(read: dict) -> list[tuple[str | None, str | None]]:
    return [(c.get("code"), c.get("confidence")) for c in read.get("candidates") or []]


# --------------------------------------------------------------------------- N4


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim, çocuğum 2 gündür kıpırdamıyor",
        "7 aylık hamileyim oğlum kıpırdamıyor karnımda",
        "36 haftalık hamileyim kızım hareket etmiyor",
        "çocuk karnımda oynamıyor iki gündür",
        "bebek gıpırdamıyo",
        "hamileyim cocugum dunden beri hic kipirdamiyo",  # constructed
    ],
)
async def test_n4_the_unborn_baby_called_a_child_closes_the_story_and_alerts(
    make_app, staff_headers, inference, story
):
    """Revision 20 closed the story on the first three (no story alert); the first build of revision 21 did
    nothing until the question came 3 to 8 questions later. Now the flag is told: the story closes, the
    flag is alerted (the cloud flow's staff alert; on-prem, the red value) and its question is next."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert alerted == [MOVE], alerted
        assert _told(state).get(MOVE) == "yes", state.get("pending_confirmations")
        body = await staff(client, sid, staff_headers)
        assert MOVE in _flagged(body["handoff"]), body["handoff"]
        assert body["triage"]["level"] != "RED"  # triage waits for the patient's own answer (P2)
        state, _ = await replay(client, sid, state, {}, stop=MOVE, limit=3)
        assert state["question"]["item_id"] == MOVE, state["question"]


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim, oğlum parkta oynamıyor",  # constructed: a born child, where he is
        "hamileyim, çocuğum hasta diye yerimden kıpırdamıyorum",  # constructed: the patient's own movement
        # Pack revision 22 (P1): "çocuk parkta oynamıyo, ben de yorgunum" closes the story again ("cocu"),
        # still with no staff alert (test_signoff_r22_api).
        "oğlum parkta oynamıyor",  # the reviewers' born child: no pregnancy said
        "oğlum hiç hareket etmiyor, hep tablette",  # constructed: no pregnancy said
    ],
)
async def test_n4_a_born_child_or_the_patients_own_movement_alerts_nobody(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []
        assert MOVE not in _told(state), state.get("pending_confirmations")


# --------------------------------------------------------------------------- N1


@pytest.mark.parametrize(
    "story", ["suyum geldi sancım yok", "sularim geliyo sancim yok", "kesem patladı ağrım yok"]
)
async def test_n1_waters_broken_with_no_contraction_is_told_and_alerted(
    make_app, staff_headers, inference, story
):
    """The story closed but told no fact and alerted nobody; the question came 6 questions later."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert alerted == [FLUID], alerted
        assert _told(state).get(FLUID) == "yes", state.get("pending_confirmations")
        state, _ = await replay(client, sid, state, {}, stop=FLUID, limit=3)
        assert state["question"]["item_id"] == FLUID, state["question"]
        # The same words as the reply: a yes (they read as a no, checked).
        for reply in (story, "geldi ama sancım yok", "suyum geldi kanamam yok"):
            assert [v for v, _ in _codes(await interpret(client, sid, FLUID, reply))] == ["yes"], reply
        state = await answer(client, sid, FLUID, "yes", "n1r-yes")
        assert state["red"] is not None, state["screen"]


@pytest.mark.parametrize(
    "story", ["doktor suyum gelmeyebilir dedi", "suyum gelmeyecek mi artık, günüm geçti"]
)
async def test_n1_a_leak_that_is_not_coming_closes_no_story(make_app, staff_headers, inference, story):
    """The approved cue "suyum gelmeye" matched the negative future and possibility too."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []
        assert FLUID not in _told(state), state.get("pending_confirmations")


async def test_n1_an_unsure_wetness_is_not_read_as_a_no(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="hamileyim kontrole geldim")  # constructed
        state = await say(client, sid, done=True) if state["screen"] == "narrative" else state
        replies = {"sex": "kadın", "age_years": "29", "pregnancy": "evet hamileyim"}
        state, asked = await replay(client, sid, state, replies, stop=FLUID, limit=40)
        assert (state.get("question") or {}).get("item_id") == FLUID, asked
        for reply in ("yok ama iç çamaşırım ıslak", "yok sadece biraz ıslaklık"):
            read = _codes(await interpret(client, sid, FLUID, reply))
            assert "no" not in [v for v, _ in read] and ("yes", "confident") not in read, (reply, read)
        for reply in ("yok", "gelmedi", "suyum gelmedi sancım yok"):
            assert [v for v, _ in _codes(await interpret(client, sid, FLUID, reply))] == ["no"], reply


# --------------------------------------------------------------------------- N2


@pytest.mark.parametrize(
    "story",
    ["burun sprey ise yaramiyo", "burun spreyleri işe yaramıyor", "nezleyim burun spreyim etki etmiyor"],
)
async def test_n2_a_nose_spray_in_the_forms_a_patient_says_tells_no_failing_reliever(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        state = await say(client, sid, done=True) if state["screen"] == "narrative" else state
        assert RELIEVER not in _told(state), state.get("pending_confirmations")


async def test_n2_an_inhaler_beside_nose_sprays_is_still_told(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        story = "astımım var. burun spreyleri işe yaramıyor ama ventolin yetmiyor artık"  # constructed
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        assert _told(state).get(RELIEVER) == "yes", state.get("pending_confirmations")


async def test_n2_the_reliever_question_reads_the_rows_own_words_as_yes(make_app, staff_headers, inference):
    """A session whose story said nothing about the reliever: "yetmiyor", "hiç etki etmiyor" and the
    others read as a confident no. The item feeds the RED rule ``r_reliever_failing_severe``."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="hırıltım var nefesim daralıyor")  # constructed
        state = await say(client, sid, done=True) if state["screen"] == "narrative" else state
        state, asked = await replay(
            client, sid, state, {"wheeze": "evet", "dyspnea_present": "evet"}, stop=RELIEVER, limit=60
        )
        assert (state.get("question") or {}).get("item_id") == RELIEVER, asked
        for reply in (
            "yetmiyor",
            "hiç etki etmiyor",
            "ise yaramiyo",
            "rahatlatmıyor",
            "fayda etmiyor",
            "kar etmiyor",
            "pek açmıyor",
            "eskisi gibi değil",
            "etkisi kalmadı",
            "hayır işe yaramıyor",
        ):
            assert _codes(await interpret(client, sid, RELIEVER, reply)) == [("yes", "needs_check")], reply
        for reply in ("kullanmıyorum ki", "spreyim yok", "eskisi kadar değil galiba"):
            assert ("no", "confident") not in _codes(await interpret(client, sid, RELIEVER, reply)), reply
        for reply in ("hayır", "yok"):
            assert _codes(await interpret(client, sid, RELIEVER, reply)) == [("no", "confident")], reply
        assert _codes(await interpret(client, sid, RELIEVER, "işe yarıyor")) == []
        state = await answer(client, sid, RELIEVER, "yes", "n2r-yes")
        body = await staff(client, sid, staff_headers)
        assert "y_reliever_failing" in body["triage"]["rules_fired"], body["triage"]


# --------------------------------------------------------------------------- N4: the reply reader


async def test_n4_the_movement_question_reads_the_reviewers_replies(make_app, staff_headers, inference):
    """The reviewers (the same in revision 20): "gıpırdamıyo", "tekmelemiyor", "hiç yok" read as a no;
    "fark etmedim", "dikkat etmedim", "yok ama bugün biraz az gibi" as a no; "hareket ediyor" as a yes."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="hamileyim kontrole geldim")  # constructed
        state = await say(client, sid, done=True) if state["screen"] == "narrative" else state
        replies = {"sex": "kadın", "age_years": "29", "pregnancy": "evet hamileyim", FLUID: "hayır"}
        state, asked = await replay(client, sid, state, replies, stop=MOVE, limit=40)
        assert (state.get("question") or {}).get("item_id") == MOVE, asked
        for reply in ("gıpırdamıyo", "tekmelemiyor", "hiç yok", "yok ama bugün biraz az gibi"):
            assert _codes(await interpret(client, sid, MOVE, reply)) == [("yes", "needs_check")], reply
        for reply in ("fark etmedim", "dikkat etmedim"):
            assert _codes(await interpret(client, sid, MOVE, reply)) == [("unknown", "needs_check")], reply
        for reply in ("hareket ediyor", "normal hareket ediyor"):
            assert _codes(await interpret(client, sid, MOVE, reply)) == [("no", "needs_check")], reply
        state = await answer(client, sid, MOVE, "yes", "n4r-yes")
        assert state["red"] is not None, state["screen"]


# --------------------------------------------------------------------------- N1: the other two rows


@pytest.mark.parametrize(
    ("story", "flag"),
    [
        ("hamileyim kanama var ağrım yok", "preg_vaginal_bleeding"),  # constructed
        ("bebeğim kıpırdamıyor kanamam yok", MOVE),  # constructed
    ],
)
async def test_n1_the_same_mechanism_on_the_other_obstetric_flags(
    make_app, staff_headers, inference, story, flag
):
    """Another symptom denied beside the flag ("ağrım yok") denied the flag too: the story closed with no
    story alert. Now the flag is told and alerted, as for the waters."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert flag in alerted, alerted
        assert _told(state).get(flag) == "yes", state.get("pending_confirmations")


# --------------------------------------------------------------------------- S2 and N3


async def test_s2_a_red_flag_said_to_the_listener_is_alerted(make_app, staff_headers, inference):
    """Round 24 S2: "kızım" said to the listener beside the patient's own words lost the story alert."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="nefes alamiyorum kizim")
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert alerted == ["breathless_at_rest"], alerted


async def test_n3_the_flank_typed_with_its_letters_is_not_quoted_as_the_chest(
    make_app, staff_headers, inference
):
    """The reviewers: staff read "böğrüm ağrıyor" as "göğsüm ağrıyor". The site the signed lexicon fills
    is not changed here (proposed for the next revision, P6)."""
    async with client_for(make_app()) as client:
        body = await _colic(client, staff_headers, "böğrüm çok ağrıyor, kustum")
        text = json.dumps(body, ensure_ascii=False)
        assert "göğsüm" not in text, text[:2000]
        assert body["triage"]["level"] == "YELLOW", body["triage"]
