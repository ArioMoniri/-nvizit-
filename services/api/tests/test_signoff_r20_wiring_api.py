"""Pack revision 20 (2026-12-19, docs/review/clinical-signoff-r20-2026-12-19.md) through the API, the code
the approved items need, with the real engine and content/packs (rules only: the extraction stub reads
nothing). The story turns and replies are the typed turns of the round-23 transcripts
(``sim/runs-r23.json``) wherever a case says "as typed"; a turn or reply the transcripts do not hold is
marked "constructed" where it is defined.

- Round-23 P8, the unsafe case, end to end (item 1): "hamileyim. sabahtan beri bebek kipirdamiyo. cok
  korkuyorum" alerts the staff under ``preg_reduced_movements``; "azalmak ne hic kipirdamiyo diyorum
  sabahtan beri" to the red-flag question is a checked yes and reaches RED; "bebeğim hareket ediyor"
  (constructed) alerts nobody.
- P3 (items 2 and 4): the two story turns as typed; no night waking is the review's M2 case
  (constructed: live, the patient had woken two nights and RED came from that alone): RED by
  ``r_reliever_failing_severe`` (84 a week, counted over 24 hours).
- P4 (item 3): the three story turns and the replies as typed ("dalga gelince 9 falan, cok kotu"; "bi kere
  kustum" is in the story): ``y_uncontrolled_colic`` with its staff line.
- P2 (item 5): the ortopedi RED core asks weight bearing after the head-injury questions.
- P1 (items 6 and 7): a grandson's session is asked in the third person. The open closing question is the
  core's last, inside its six questions: P1 as typed uses all six on the slots and is not asked it; a
  session with room (constructed) is, and its reply reaches the staff word for word and changes no level.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import INTERNAL, client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, say
from tests.test_decision_gate import events
from tests.test_medicine_clarify_api import staff
from tests.test_r23_flow import P1, P2, R1, R2, _rows, _story
from tests.test_signoff_r20_api import ROOT
from tests.test_staff_handoff import answer

pytestmark = pytest.mark.integration
make_app = redflag.make_app

CLOSING = "Eklemek istediğiniz başka bir şey var mı?"
CLOSING_PROXY = "Hasta hakkında eklemek istediğiniz başka bir şey var mı?"
CLOSING_LABEL = "Hastanın eklediği"
COLIC_LINE = "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
HIP_LINE = "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"
ADDED = "atesi var gibi sicak sicak ama olcmedik, cisi de az yapiyo"


async def _safety(client, sid: str) -> list[dict[str, Any]]:
    r = await client.get("/internal/ops/safety", headers=INTERNAL)
    assert r.status_code == 200, r.text
    return [f for f in r.json()["story_red_flags_today"] if f["session_id"] == sid]


def _flagged(handoff: dict[str, Any]) -> set[str]:
    rows = [*(handoff.get("narrative_alert") or []), *handoff["story_red_flags"]]
    return {r["item_id"] for r in rows}


async def _confirm_all(client, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    if state["screen"] != "confirm":
        return state
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    assert r.status_code == 200, r.text
    return r.json()


async def _to_red_core(client, sid: str, state: dict[str, Any], replies: dict[str, str]) -> dict[str, Any]:
    """Answer the ordinary questions (``replies``, else a safe value) until the RED core begins."""
    for _ in range(60):
        if state["screen"] != "question":
            break
        state, _ = await replay(client, sid, state, replies, limit=1)
    assert state["screen"] == "red_core", state["screen"]
    return state


# --------------------------------------------------------------------------- round-23 P8 (item 1)

P8_STORY = "hamileyim. sabahtan beri bebek kipirdamiyo. cok korkuyorum"  # as typed
P8_REPLY = "azalmak ne hic kipirdamiyo diyorum sabahtan beri"


async def test_p8_the_story_alerts_staff_and_the_reply_is_a_checked_yes_that_reaches_red(
    make_app, staff_headers, inference
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=P8_STORY)
        # Live: ``story_red_flag_alerted: []`` and YELLOW for about twenty questions.
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert [a.get("item_id") for a in alerted] == ["preg_reduced_movements"], alerted
        safety = await _safety(client, sid)
        assert [a["item_id"] for a in safety] == ["preg_reduced_movements"], safety
        body = await staff(client, sid, staff_headers)
        assert "preg_reduced_movements" in _flagged(body["handoff"]), body["handoff"]
        assert body["triage"]["level"] != "RED"  # triage waits for the patient's own answer (P2)
        # The red flag is asked at once.
        state, before = await replay(client, sid, state, {}, stop="preg_reduced_movements", limit=3)
        assert state["question"]["item_id"] == "preg_reduced_movements", (before, state["question"])
        # Live: read as "Hayır" and recorded so.
        read = await interpret(client, sid, "preg_reduced_movements", P8_REPLY)
        cands = read.get("candidates") or []
        # A yes, never a no: checked with the patient ("needs_check") or, with the story's own alert
        # behind it, taken as said ("confident"); either way the answer recorded is "Evet".
        assert [c.get("code") for c in cands] == ["yes"], read
        assert cands[0].get("confidence") in ("needs_check", "confident"), cands
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "preg_reduced_movements",
                "value": "yes",
                "text": P8_REPLY,
                "mode": "typed",
                "client_ts": "p8-1",
            },
        )
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["red"] is not None and state["screen"] in ("red", "red_core"), state["screen"]
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "RED", body["triage"]
        assert "r_preg_reduced_movements" in body["triage"]["rules_fired"], body["triage"]


async def test_p8_a_bare_no_after_the_storys_alert_is_a_conflict_the_staff_see(
    make_app, staff_headers, inference
):
    """Sim review r23 C4, now that the story's alert names the flag (item 1): a "Hayır" to the red-flag
    question the story itself alerted on is shown to the staff as a conflict to check."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=P8_STORY)
        state, _ = await replay(client, sid, state, {}, stop="preg_reduced_movements", limit=3)
        await answer(client, sid, "preg_reduced_movements", "no", "p8-no")
        body = await staff(client, sid, staff_headers)
        conflicts = {c["item_id"]: c["text_tr"] for c in body["handoff"]["conflicts"]}
        assert (
            conflicts.get("preg_reduced_movements") == 'Hikâyede anlattı, soruya "Hayır" dedi: kontrol edin'
        )
        assert "red_flag_story_conflict" in body["triage"]["yellow_review"], body["triage"]


@pytest.mark.parametrize(
    # Constructed (the item's tested "no alert" sentences), not transcript turns.
    "story",
    ["hamileyim. bebeğim hareket ediyor", "hamileyim, bebegim hareket ediyor iyi"],
)
async def test_p8_a_moving_baby_alerts_nobody(make_app, staff_headers, inference, story):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await _safety(client, sid) == []
        assert await events(app, sid, "story_red_flag_alerted") == []
        body = await staff(client, sid, staff_headers)
        assert "preg_reduced_movements" not in _flagged(body["handoff"]), body["handoff"]
        assert body["triage"]["level"] != "RED"


async def test_p8_a_moving_baby_said_to_the_question_is_a_no(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="hamileyim, kontrol icin geldim", done=True)
        replies = {"pregnancy": "evet hamileyim"}
        state, _ = await replay(client, sid, state, replies, stop="preg_reduced_movements", limit=40)
        assert state["question"]["item_id"] == "preg_reduced_movements", state["question"]
        read = await interpret(client, sid, "preg_reduced_movements", "azalmadı, normal oynuyor")
        assert [c.get("code") for c in read.get("candidates") or []] == ["no"], read


# --------------------------------------------------------------------------- round-23 P3 (items 2 and 4)

P3 = [
    "astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum",
    "sprey pek ise yaramiyo artik. gece oksuruk tutuyo uyuyamiyorum",
]
R3 = {
    "reliever_failing": "evet dedim ya ise yaramiyo",  # as typed
    # Constructed, the review's M2 case: live the patient said "son 2 gece uyandim. ondan once yoktu" and
    # RED came from the night waking alone. Here she has not woken, so RED must come from the 84.
    "night_waking_per_week": "hic uyanmadim",
    # Constructed: live, the told check "56 kez" was answered "evet" after two failed replies.
    "reliever_per_week": "2 saatte bir",
}


async def test_p3_two_hourly_with_a_failing_reliever_and_no_night_waking_is_red(
    make_app, staff_headers, inference
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", P3)
        told = {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}
        # Live: the told check showed "56 kez" (16 waking hours), below the signed 84 for good.
        assert told.get("reliever_per_week") == 84, told
        assert state["question"]["item_id"] == "reliever_failing", state["question"]
        read = await interpret(client, sid, "reliever_failing", R3["reliever_failing"])
        assert [c.get("code") for c in read.get("candidates") or []] == ["yes"], read
        state = await answer(client, sid, "reliever_failing", "yes", "p3-1")
        asked = ["reliever_failing"]
        for n in range(12):
            if state["screen"] != "question":
                break
            q = state["question"]
            asked.append(q["item_id"])
            if q["item_id"] == "night_waking_per_week":
                state = await answer(client, sid, q["item_id"], 0, f"p3-n{n}")
            elif q["item_id"] == "reliever_per_week":
                read = await interpret(client, sid, "reliever_per_week", R3["reliever_per_week"])
                cands = read.get("candidates") or []
                assert cands and cands[0].get("value") == 84, read
                state = await answer(client, sid, q["item_id"], cands[0]["value"], f"p3-n{n}")
            else:
                state, _ = await replay(client, sid, state, {}, limit=1)
        assert state["red"] is not None, (state["screen"], asked)
        # RED within the first questions after the story: the failing reliever and the RED inputs only.
        assert len(asked) <= 3, asked
        assert set(asked) <= {"reliever_failing", "night_waking_per_week", "reliever_per_week"}, asked
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "RED", body["triage"]
        assert "r_reliever_failing_severe" in body["triage"]["rules_fired"], body["triage"]
        rows = _rows(body)
        assert rows["reliever_per_week"]["value_tr"].startswith("84"), rows["reliever_per_week"]
        # Not through night waking (live, RED came from it alone): it is 0 or was never needed.
        night = rows["night_waking_per_week"]
        assert night["status"] != "answered" or night["value_tr"].startswith("0"), night


async def test_p3_three_hourly_is_not_red(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(
            client, staff_headers, "gogus_hastaliklari", ["astimim var. sprey pek ise yaramiyo artik"]
        )
        values = {"reliever_failing": "yes", "night_waking_per_week": 0, "reliever_per_week": 56}
        for n in range(4):
            if state["screen"] != "question" or state["question"]["item_id"] not in values:
                break
            item = state["question"]["item_id"]
            state = await answer(client, sid, item, values[item], f"p3b-{n}")
        assert state["red"] is None, state["screen"]
        body = await staff(client, sid, staff_headers)
        assert "r_reliever_failing_severe" not in body["triage"]["rules_fired"], body["triage"]


# --------------------------------------------------------------------------- round-23 P4 (item 3)

P4 = [  # as typed
    "sabahtan beri sag bogrum dalga dalga agriyo cok fena, kasiga vuruyo",
    "midem de bulanıyo bi kere kustum sabah. ates yok",
    "3 sene once bobregimden tas dusurmustum ona benziyo gibi",
]
R4 = {  # as typed
    "fever_present": "yok dedim ya, ates yok",
    "urinary_retention": "yoo normal yapıyorum",
    "severity": "dalga gelince 9 falan, cok kotu",
    "sex": "kadın",
    "age_years": "38",
    "pregnancy": "yok hamile değilim",
    "allergies": "bildiğim yok",
    "current_medicines": "duzenli yok, sabah bi agri kesici ictim o kadar",
    "chronic_illness": "yok, sadece o bobrek tasi olmustu",
    "previous_surgery": "hayır olmadım",
    "chronic_illness_list": "dedim ya, bobrek tasi. 3 sene once dusurdum",
    "diabetes": "yok seker yok",
    "hypertension": "o da yok",
    # Constructed: live, the vomiting was told in the story ("bi kere kustum sabah") and confirmed at the
    # end check; should the booth ask it as a told check instead, the patient says yes.
    "uro_nausea": "evet",
    # Pack revision 33 (owner decision 160, on-site round 4): the told flank, read by `r_uro_fever_colic` and
    # `r_colic_single_kidney`, is checked at once (P10); the patient confirms it in their words.
    "pain_sites": "evet dedim ya sag bogrum",
}


async def test_p4_nine_in_a_wave_and_vomiting_once_fire_the_colic_rule_and_its_line(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, state = await _story(client, staff_headers, "uroloji", P4)
        state, asked = await replay(client, sid, state, R4, limit=80)
        assert "severity" in asked, asked
        state = await _confirm_all(client, sid, state)
        body = await staff(client, sid, staff_headers)
        rows = _rows(body)
        assert rows["severity"]["value_tr"].startswith("9"), rows["severity"]
        assert rows["uro_nausea"]["value_tr"].startswith("Evet"), rows["uro_nausea"]
        assert body["triage"]["level"] == "YELLOW", body["triage"]
        assert "y_uncontrolled_colic" in body["triage"]["rules_fired"], body["triage"]
        assert COLIC_LINE in [p["text_tr"] for p in body["handoff"]["prompts"]], body["handoff"]["prompts"]


# --------------------------------------------------------------------------- round-23 P2 (item 5)


async def test_p2_the_red_core_asks_weight_bearing_after_the_head_injury_questions(
    make_app, staff_headers, inference
):
    # Pack revision 33 (owner decision 160, on-site round 4): the told hip and the told "hiç basamıyorum" are
    # RED-rule inputs of `r_fall_hip_cannot_bear`, so both are checked at once, before the RED (P10); the
    # patient confirms what they told. The weight-bearing answer is therefore confirmed even earlier than
    # revision 20 item 5's core slot, and the core does not ask it again.
    replies = {**R2, "pain_location": "evet dedim ya sag kalcam", "cannot_bear_weight": "hic basamiyorum"}
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", P2)
        state, before = await replay(client, sid, state, replies, stop="age_years")
        assert state["screen"] == "red_core", state["screen"]
        assert before[:2] == ["pain_location", "cannot_bear_weight"], before
        state, core = await replay(client, sid, state, replies, limit=6)
        assert core[:5] == [
            "age_years",
            "sex",
            "head_injury_vomiting",
            "head_injury_loc",
            "head_injury_drowsy",
        ], core
        assert "cannot_bear_weight" not in core, core
        body = await staff(client, sid, staff_headers)
        rows = _rows(body)
        assert rows["cannot_bear_weight"]["value_tr"].startswith("Hiç basamıyorum"), rows[
            "cannot_bear_weight"
        ]
        assert rows["cannot_bear_weight"]["status"] == "answered"
        assert body["triage"]["level"] == "RED"


def test_p2_the_hip_line_shows_once_the_injury_and_the_hip_are_confirmed_too():
    """The line reads confirmed answers only: the injury, the hip (asked before RED here) and the
    weight-bearing answer the RED core now asks."""
    import onvizit_protocols as protocols

    from onvizit_api.staff_view import staff_notes

    repo = protocols.PackRegistry.load(ROOT / "content" / "packs")
    answers = {
        "recent_injury": "yes",
        "fall_head_strike": "yes",
        "on_blood_thinner": "yes",
        "pain_sites": ["sag_kalca"],
        "cannot_bear_weight": "hic",
    }
    notes = staff_notes(
        repo.pack("ortopedi"),
        {k: {"value": v} for k, v in answers.items()},
        ["r_anticoag_head_strike"],
        "RED",
        None,
    )
    assert {"code": "staff_line", "text_tr": HIP_LINE} in notes, notes


# --------------------------------------------------------------------------- round-23 P1 (items 6 and 7)


async def test_p1_a_relatives_session_is_asked_in_the_third_person(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        turns = [p for _, p in await events(app, sid, "narrative_submitted")]
        assert [t.get("informant") for t in turns] == ["proxy"], turns
        # Live: "Son günlerde kendinizi … hissettiniz mi?" and "Kaç yaşındasınız?" to the grandson.
        assert state["question"]["item_id"] == "drowsy_confused", state["question"]
        assert (
            state["question"]["text_tr"]
            == "Hastada son günlerde aşırı uykululuk ya da kafa karışıklığı oldu mu?"
        )
        state, _ = await replay(client, sid, state, R1, stop="age_years")
        assert state["screen"] == "red_core" and state["question"]["text_tr"] == "Hastanın yaşı kaç?"
        seen = {}
        for _ in range(8):
            if state["screen"] != "red_core":
                break
            q = state["question"]
            seen[q["item_id"]] = q["text_tr"]
            # Constructed: the reply to the closing question (the transcript has none). Pack revision 22
            # (SC2):
            # the round-23 chronic-illness reply is given to the fever question, now asked after the sex.
            replies = {**R1, "fever_present": R1["chronic_illness"], "red_core_anything_else": "yok"}
            state, _ = await replay(client, sid, state, replies, limit=1)
        assert seen["sex"] == "Hastanın cinsiyeti nedir?", seen
        assert seen["allergies"].startswith("Hastanın herhangi bir ilaca"), seen
        # P1 as typed uses the core's six questions on its slots (the medicine list is asked). Pack
        # revision 21 (owner decision 64): the closing question follows them as a seventh (revision 20:
        # inside the six, so this session was not asked it).
        # Pack revision 22 (sign-off item SC2): the signed fever question after a confusion RED; the
        # long-term illness falls out of the six (the draft's named cost). The fever question has no signed
        # relative's wording, so it is asked in the patient's wording (proposed for the next revision). Pack
        # revision 31 (decision 134, R9): it has the signed relative's line now (test_r31_flow).
        assert list(seen) == [
            "age_years",
            "sex",
            "fever_present",
            "allergies",
            "current_medicines",
            "medicine_list",
            "red_core_anything_else",
        ], seen
        assert seen["fever_present"] == "Hastanın ateşi var mı, ya da son günlerde ateşlendi mi?", seen
        assert seen["red_core_anything_else"] == CLOSING_PROXY, seen
        assert state["screen"] == "red", state["screen"]
        body = await staff(client, sid, staff_headers)
        assert body["informant"] == "proxy"
        # The staff labels say whose words they are (pack revision 18, item 7): the relative's.
        core = {row["item_id"]: row for row in body["handoff"]["core"]}
        assert "(Yakınının sözleri: " in core["fever_present"]["value_tr"], core["fever_present"]
        assert "Hastanın sözleri" not in str(body["handoff"]["core"])
        # What the grandson added to the reply still reaches the staff in his words.
        assert "atesi var gibi" in core["fever_present"]["value_tr"], core["fever_present"]


async def test_p1_the_patients_own_session_keeps_the_siz_wording(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        own = ["annem de boyleydi. benim iki gundur karnim agriyor, cok halsizim"]
        sid, state = await _story(client, staff_headers, "dahiliye", own)
        turns = [p for _, p in await events(app, sid, "narrative_submitted")]
        assert all(t.get("informant") != "proxy" for t in turns), turns
        state, _ = await replay(client, sid, state, {}, stop="age_years")
        assert state["question"]["text_tr"] == "Kaç yaşındasınız?", state["question"]
        assert (await staff(client, sid, staff_headers))["informant"] == "patient"


async def test_p1_the_closing_reply_reaches_the_staff_word_for_word(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        # Constructed from P1: no regular medicine, so the core has room for the closing question as its
        # sixth; the core's own questions answered barely, so the added words are the closing reply's alone.
        replies = {
            **R1,
            "current_medicines": "yok",
            "chronic_illness": "sekeri var",
            "red_core_anything_else": ADDED,
        }
        state, asked = await replay(client, sid, state, replies, stop="red_core_anything_else", limit=40)
        assert state["screen"] == "red_core", (state["screen"], asked)
        # Pack revision 22 (sign-off item SC2): the fever question after the sex; the closing one is the
        # seventh.
        assert len(asked[asked.index("age_years") :]) == 6, asked
        q = state["question"]
        assert (q["item_id"], q["kind"], q["text_tr"]) == (
            "red_core_anything_else",
            "free_text",
            CLOSING_PROXY,
        )
        before = (await staff(client, sid, staff_headers))["triage"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "red_core_anything_else",
                "value": ADDED,
                "mode": "typed",
                "client_ts": "p1-last",
            },
        )
        assert r.status_code == 200, r.text
        state = r.json()
        # Asked once, as the last question: the RED screen follows.
        assert state["screen"] == "red", state["screen"]
        body = await staff(client, sid, staff_headers)
        core = {row["item_id"]: row for row in body["handoff"]["core"]}
        assert core["red_core_anything_else"]["label_tr"] == CLOSING_LABEL, core
        assert core["red_core_anything_else"]["value_tr"] == ADDED, core["red_core_anything_else"]
        rows = _rows(body)
        assert rows["red_core_anything_else"]["value_tr"] == ADDED, rows["red_core_anything_else"]
        # No rule reads it: the level and the rules are what they were.
        assert body["triage"]["level"] == before["level"] == "RED"
        assert body["triage"]["rules_fired"] == before["rules_fired"]
        started = [p for _, p in await events(app, sid, "red_core_started")]
        assert [s.get("closing_item") for s in started] == ["red_core_anything_else"], started


async def test_the_closing_question_in_the_patients_own_session(make_app, staff_headers, inference):
    said = "Bir de iki gündür ateşim var, idrarım çok azaldı."
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["karnim agriyor"])
        state = await _to_red_core(client, sid, state, {"blood_vomit_stool": "evet"})
        core: list[str] = []
        for n in range(9):
            if state["screen"] != "red_core":
                break
            q = state["question"]
            core.append(q["item_id"])
            if q["item_id"] == "red_core_anything_else":
                assert q["text_tr"] == CLOSING and q["kind"] == "free_text", q
                state = await answer(client, sid, q["item_id"], said, f"own-{n}")
            else:
                state, _ = await replay(client, sid, state, {"age_years": "40", "sex": "erkek"}, limit=1)
        assert core[-1] == "red_core_anything_else" and core.count("red_core_anything_else") == 1, core
        assert len(core) - 1 <= 6, core  # six slot questions at most, then the closing one (revision 21)
        assert state["screen"] == "red"
        body = await staff(client, sid, staff_headers)
        core_rows = {row["item_id"]: row for row in body["handoff"]["core"]}
        # Word for word: the patient's own spelling, never a tidied or summarised form.
        assert core_rows["red_core_anything_else"]["value_tr"] == said, core_rows["red_core_anything_else"]


async def test_the_patient_can_stop_before_the_closing_question(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["karnim agriyor"])
        state = await _to_red_core(client, sid, state, {"blood_vomit_stool": "evet"})
        r = await client.post(f"/api/v1/sessions/{sid}/red/core/stop")
        assert r.status_code == 200, r.text
        assert r.json()["screen"] == "red"
        rows = _rows(await staff(client, sid, staff_headers))
        assert rows.get("red_core_anything_else", {}).get("status") != "answered"
