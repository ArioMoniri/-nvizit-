"""Pack revision 21 (2026-12-19) through the API with the real engine and content/packs: the new sign-off
items N1, N2 and N4 of the review of revision 20 and the seventh RED-core question, as the clinical owner
approved them (docs/review/clinical-signoff-r21-2026-12-19.md). Patient sentences are typed as a patient
would, with Turkish letters, in ASCII and in spoken forms; a turn the round-23 transcripts do not hold is
marked "constructed". See ``packages/protocols/tests/test_signoff_r21.py`` for the signed content."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, say
from tests.test_decision_gate import events
from tests.test_medicine_clarify_api import staff
from tests.test_r23_flow import P1, R1, _rows, _story
from tests.test_signoff_r20_api import safe_value
from tests.test_signoff_r20_wiring_api import (
    ADDED,
    CLOSING,
    CLOSING_LABEL,
    CLOSING_PROXY,
    COLIC_LINE,
    _to_red_core,
)
from tests.test_staff_handoff import answer

pytestmark = pytest.mark.integration
make_app = redflag.make_app

MOVE, FLUID, RELIEVER = "preg_reduced_movements", "preg_fluid_leak", "reliever_failing"
CLOSING_ITEM = "red_core_anything_else"


def _flagged(handoff: dict[str, Any]) -> set[str]:
    rows = [*(handoff.get("narrative_alert") or []), *handoff["story_red_flags"]]
    return {r["item_id"] for r in rows}


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


# --------------------------------------------------------------------------- N1: the waters


@pytest.mark.parametrize(
    "story",
    [
        "38 haftalık hamileyim, sularım geldi",
        "kesem patladı galiba",
        "hamileyim alttan su geliyo durmadan",
        "suyum bosaldi sabah",
        "suyum gelmeye başladı, sancım da var",
    ],
)
async def test_n1_waters_broken_closes_the_story_and_tells_the_red_flag(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert alerted == [FLUID], alerted
        assert _told(state).get(FLUID) == "yes", state.get("pending_confirmations")
        body = await staff(client, sid, staff_headers)
        assert FLUID in _flagged(body["handoff"]), body["handoff"]
        assert body["triage"]["level"] != "RED"  # triage waits for the patient's own answer (P2)
        state, _ = await replay(client, sid, state, {}, stop=FLUID, limit=3)
        assert state["question"]["item_id"] == FLUID, state["question"]
        read = await interpret(client, sid, FLUID, "evet kesem patladı")
        assert [c.get("code") for c in read.get("candidates") or []] == ["yes"], read
        state = await answer(client, sid, FLUID, "yes", "n1-yes")
        assert state["red"] is not None, state["screen"]


@pytest.mark.parametrize("story", ["hamileyim, suyum gelmedi daha", "çok su içiyorum, sık idrara çıkıyorum"])
async def test_n1_no_leak_alerts_nobody(make_app, staff_headers, inference, story):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []
        assert FLUID not in _told(state), state.get("pending_confirmations")


# --------------------------------------------------------------------------- N2: the reliever rows


@pytest.mark.parametrize(
    "story",
    [
        "astımım var. fısfıs hiç işe yaramıyo artık",
        "astimim var. pompa pek etki etmiyo",
        "koahım var, spreyin etkisi azaldı son günlerde",
        "astımım var. ventolinden fayda görmüyorum",
        "astımım var. dün gece sprey işe yaramadı",
    ],
)
async def test_n2_a_failing_reliever_closes_the_story_and_is_asked_first(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        # A RED-rule input, not a red flag: no staff alert (cloud flow) from the row alone.
        assert await events(app, sid, "story_red_flag_alerted") == []
        state, _ = await replay(client, sid, state, {}, stop=RELIEVER, limit=3)
        assert state["question"]["item_id"] == RELIEVER, state["question"]


@pytest.mark.parametrize(
    "story",
    [
        "burun spreyi işe yaramıyor",
        "nezleyim, burun spreyi ise yaramiyo artik",
        "boğaz spreyi etki etmiyor, boğazım çok ağrıyor",
        "sinek spreyi işe yaramıyor evde, öksürüyorum",
        "saç spreyi yetmiyor",
    ],
)
async def test_n2_a_spray_that_is_no_inhaler_tells_no_failing_reliever(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text=story)
        # Revision 20: each closed the story and the first three told a failing reliever.
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        state = await say(client, sid, done=True) if state["screen"] == "narrative" else state
        assert RELIEVER not in _told(state), state.get("pending_confirmations")
        assert await events(app, sid, "story_red_flag_alerted") == []


@pytest.mark.parametrize(
    "story",
    [
        "astımım var. burun spreyi işe yaramıyor ama ventolin yetmiyor artık",
        "astımım var, boğaz spreyi aldım. ventolin hiç işe yaramıyo",
    ],
)
async def test_n2_an_inhaler_that_fails_beside_another_spray_is_still_told(
    make_app, staff_headers, inference, story
):
    """Never a lost yes: the deny words cancel only the cue said with them."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        assert _told(state).get(RELIEVER) == "yes", state.get("pending_confirmations")
        state, _ = await replay(client, sid, state, {}, stop=RELIEVER, limit=3)
        assert state["question"]["item_id"] == RELIEVER, state["question"]


async def test_n2_round_23_p3_still_reaches_red(make_app, staff_headers, inference):
    """Round-23 P3, as typed: the pre-alert of revision 20 is kept with the two rows and the deny list."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        turns = [
            "astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum",
            "sprey pek ise yaramiyo artik. gece oksuruk tutuyo uyuyamiyorum",
        ]
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", turns)
        assert _told(state).get("reliever_per_week") == 84, _told(state)
        rules = [p.get("rule_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert rules == ["r_reliever_failing_severe"], rules


# --------------------------------------------------------------------------- N3: the colic line


async def _colic(client, staff_headers, story: str) -> dict[str, Any]:
    """A urology session: ``story``, then 9 now with vomiting; the told facts confirmed at the end check."""
    sid, _ = await at_narrative(client, staff_headers, "uroloji")
    state = await say(client, sid, text=story, done=True)
    values = {"uro_nausea": "yes", "severity": 9, "severity_worst": 9}
    for n in range(80):
        if state["screen"] not in ("question", "red_core"):
            break
        q = state["question"]
        # Pack revision 33 (owner decision 160, on-site round 4): `r_uro_fever_colic` and
        # `r_colic_single_kidney` read the pain sites, so the told site is checked at once (P10) instead of at
        # the end check; the patient confirms the site they told (a safe first option would deny it).
        told = {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}
        value = values.get(q["item_id"], told.get("pain_sites") if q["item_id"] == "pain_sites" else None)
        state = await answer(client, sid, q["item_id"], safe_value(q) if value is None else value, f"n3-{n}")
    if state["screen"] == "confirm":
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
    return await staff(client, sid, staff_headers)


@pytest.mark.parametrize(
    "story", ["sol bogrumde cok kotu agri var, kustum", "belim çok ağrıyor, dalga dalga geliyor"]
)
async def test_n3_a_colic_with_a_flank_pain_keeps_its_line(make_app, staff_headers, inference, story):
    async with client_for(make_app()) as client:
        body = await _colic(client, staff_headers, story)
        assert body["triage"]["level"] == "YELLOW", body["triage"]
        assert "y_uncontrolled_colic" in body["triage"]["rules_fired"], body["triage"]
        assert COLIC_LINE in [p["text_tr"] for p in body["handoff"]["prompts"]], body["handoff"]["prompts"]


async def test_n3_a_severe_pain_that_is_no_flank_pain_gets_no_colic_line(make_app, staff_headers, inference):
    """A severe groin pain with vomiting (the review's case is a testicular pain, pinned on the pack in
    test_signoff_r21.py). The level is not lowered: the YELLOW rule is as signed in revision 20."""
    async with client_for(make_app()) as client:
        body = await _colic(client, staff_headers, "sag kasigim cok agriyor, kustum")
        assert body["triage"]["level"] == "YELLOW", body["triage"]
        assert "y_uncontrolled_colic" in body["triage"]["rules_fired"], body["triage"]
        assert COLIC_LINE not in [p["text_tr"] for p in body["handoff"]["prompts"]], body["handoff"][
            "prompts"
        ]


async def test_n3_the_limit_fixed_in_revision_22_a_sided_yan_is_the_flank(make_app, staff_headers, inference):
    """Revision 21 named a limit for the owner: "sol yanım çok ağrıyor" was read as "Diğer", so this colic
    patient got no colic line. Pack revision 22 (item P6, option (i)): a sided "yan" is the flank, so the
    line shows again (as in revision 20). The patient is YELLOW by the rule, which was not narrowed."""
    async with client_for(make_app()) as client:
        body = await _colic(client, staff_headers, "sol yanım çok ağrıyor, kustum")
        assert body["triage"]["level"] == "YELLOW", body["triage"]
        assert "y_uncontrolled_colic" in body["triage"]["rules_fired"], body["triage"]
        assert COLIC_LINE in [p["text_tr"] for p in body["handoff"]["prompts"]], body["handoff"]["prompts"]


# --------------------------------------------------------------------------- N4: the movement row


@pytest.mark.parametrize(
    "story",
    [
        "kasıklarım ağrıyor yerimden kıpırdamıyorum",  # the review's sentence
        "kasiklarim agriyo yerimden kipirdamiyom",
        "belim tutuldu, iki gündür hiç hareket etmiyorum",
        # Pack revision 22 (P1): "çocuk parkta oynamıyo, ben de yorgunum" closes the story again ("cocu"),
        # still with no staff alert (test_signoff_r22_api).
    ],
)
async def test_n4_the_patients_own_movement_alerts_nobody(make_app, staff_headers, inference, story):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        # Revision 20: the story closed and the staff were alerted (cloud flow) under the movements flag.
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []
        assert MOVE not in _told(state), state.get("pending_confirmations")
        body = await staff(client, sid, staff_headers)
        assert MOVE not in _flagged(body["handoff"]), body["handoff"]


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim. sabahtan beri bebek kipirdamiyo. cok korkuyorum",  # round-23 P8, as typed
        "bebeğim dünden beri hiç hareket etmiyor",
        "bebek tekme atmiyo artik",
        "bebeğimin hareketini hissetmiyorum",
        # No baby word in the sentence: the reader's own layer still tells it (the story says the
        # pregnancy or names the baby, and the verb is not the patient's own).
        "hamileyim. sabahtan beri hic kipirdamiyo",
        "8 aylık hamileyim, dünden beri hiç hareket etmiyor",
        "bebeğim 32 haftalık. dünden beri hiç oynamıyo",
    ],
)
async def test_n4_a_baby_that_does_not_move_still_alerts(make_app, staff_headers, inference, story):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert alerted == [MOVE], alerted
        assert _told(state).get(MOVE) == "yes", state.get("pending_confirmations")
        state, _ = await replay(client, sid, state, {}, stop=MOVE, limit=3)
        assert state["question"]["item_id"] == MOVE, state["question"]


async def test_n4_a_story_with_no_baby_and_no_pregnancy_is_still_asked_and_read(
    make_app, staff_headers, inference
):
    """The cost of N4 (of the build's subject stem; not an approved text), pinned: "hiç kıpırdamıyo" with
    neither the baby nor the pregnancy in the story no longer closes it. The flag's question is still asked
    once the pregnancy is confirmed, and the same words as a reply are a yes, never a no: the session is
    RED."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="sabahtan beri hic kipirdamiyo, kontrole geldim")  # constructed
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        state = await say(client, sid, done=True) if state["screen"] == "narrative" else state
        replies = {"sex": "kadın", "age_years": "29", "pregnancy": "evet hamileyim"}
        state, asked = await replay(client, sid, state, replies, stop=MOVE, limit=40)
        assert (state.get("question") or {}).get("item_id") == MOVE, (asked, state["screen"])
        for reply in ("hic kipirdamiyo", "azalmak ne hic kipirdamiyo diyorum sabahtan beri"):
            read = await interpret(client, sid, MOVE, reply)
            cands = read.get("candidates") or []
            assert [c.get("code") for c in cands] == ["yes"], (reply, read)
        state = await answer(client, sid, MOVE, "yes", "n4-yes")
        assert state["red"] is not None, state["screen"]
        body = await staff(client, sid, staff_headers)
        assert "r_preg_reduced_movements" in body["triage"]["rules_fired"], body["triage"]


# --------------------------------------------------------------------------- the seventh question


async def test_rc_round_23_p1_is_asked_the_closing_question_as_the_seventh(
    make_app, staff_headers, inference
):
    """Round-23 P1 as typed uses the core's six questions on its slots; revision 20 then showed the RED
    screen. The closing question is now always the last, the seventh here, in the relative's wording."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        state, _ = await replay(client, sid, state, R1, stop="age_years")
        assert state["screen"] == "red_core", state["screen"]
        seen: list[str] = []
        for _ in range(9):
            if state["screen"] != "red_core" or state["question"]["item_id"] == CLOSING_ITEM:
                break
            seen.append(state["question"]["item_id"])
            state, _ = await replay(client, sid, state, R1, limit=1)
        # Pack revision 22 (sign-off item SC2): the signed fever question after age and sex (the draft's
        # named cost: the long-term illness falls out); the closing question is still the seventh.
        assert seen == [
            "age_years",
            "sex",
            "fever_present",
            "allergies",
            "current_medicines",
            "medicine_list",
        ], seen
        assert state["screen"] == "red_core", state["screen"]
        q = state["question"]
        assert (q["item_id"], q["kind"], q["text_tr"]) == (CLOSING_ITEM, "free_text", CLOSING_PROXY)
        assert state["red_core"]["max_questions"] == 6 and state["red_core"]["asked"] == 6, state["red_core"]
        before = (await staff(client, sid, staff_headers))["triage"]
        state = await answer(client, sid, CLOSING_ITEM, ADDED, "rc-7")  # constructed: the reply
        assert state["screen"] == "red", state["screen"]
        body = await staff(client, sid, staff_headers)
        core = {row["item_id"]: row for row in body["handoff"]["core"]}
        assert core[CLOSING_ITEM]["label_tr"] == CLOSING_LABEL and core[CLOSING_ITEM]["value_tr"] == ADDED
        assert _rows(body)[CLOSING_ITEM]["value_tr"] == ADDED
        # No rule reads it: the level and the rules are what they were.
        assert body["triage"]["level"] == before["level"] == "RED"
        assert body["triage"]["rules_fired"] == before["rules_fired"]
        started = [p for _, p in await events(app, sid, "red_core_started")]
        assert [(s.get("closing_item"), s.get("closing_beyond_max")) for s in started] == [
            (CLOSING_ITEM, True)
        ], started
        assert started[0]["max_questions"] == 6


async def test_rc_a_core_with_room_still_ends_on_the_closing_question(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["karnim agriyor"])
        state = await _to_red_core(client, sid, state, {"blood_vomit_stool": "evet"})
        core: list[str] = []
        for n in range(10):
            if state["screen"] != "red_core":
                break
            q = state["question"]
            core.append(q["item_id"])
            if q["item_id"] == CLOSING_ITEM:
                assert q["text_tr"] == CLOSING, q
                state = await answer(client, sid, CLOSING_ITEM, "başka bir şey yok", f"rc-{n}")
            else:
                state, _ = await replay(client, sid, state, {"age_years": "40", "sex": "erkek"}, limit=1)
        assert core[-1] == CLOSING_ITEM and core.count(CLOSING_ITEM) == 1, core
        assert len(core) - 1 <= 6, core  # the clinical slots stay at most six
        assert state["screen"] == "red"


async def test_rc_the_patient_can_stop_before_the_seventh_question(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        state, _ = await replay(client, sid, state, R1, stop=CLOSING_ITEM, limit=40)
        assert state["screen"] == "red_core" and state["question"]["item_id"] == CLOSING_ITEM
        r = await client.post(f"/api/v1/sessions/{sid}/red/core/stop")
        assert r.status_code == 200, r.text
        assert r.json()["screen"] == "red"
        rows = _rows(await staff(client, sid, staff_headers))
        assert rows.get(CLOSING_ITEM, {}).get("status") != "answered"
