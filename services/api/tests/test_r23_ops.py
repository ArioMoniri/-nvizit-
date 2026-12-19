"""Simulation round 23 (rules only: the GPU cold or warming all round, about 23 minutes away) over the
API with the real engine and content/packs: AI availability made visible to staff, and staff/patient
text hygiene. Each case replays the quoted words of the round-23 transcripts.

- C5: every session ran on the rules alone and nothing told staff so. The AI state the session saw is
  recorded with each story turn; the staff view says "rules-only intake"; an estimate beyond the signed
  story time limit is a clear staff notice from the first screen on. No GPU is started or kept running
  by any of it.
- m6: "bi hafta oldu dedim" was read back as "Yani: Birkaç hafta önce" (P5); the read-back now carries
  what the answer stores ("1 hafta önce").
- m9: a trigger item showed the patient's words twice (P3: the note and the verbatim rest of the same
  reply); a relative's words were labelled "Hastanın kendi sözleri" in a proxy session (P1); the
  question count read 18 at the end check and 24 on the summary (P6); a condition the list already named
  was stated a second time in the staff story (P5). The label "En kötü anındaki şiddet (sorulan)" the
  patient saw (P6) is the signed pack label, pinned by the summary's golden hash: a sign-off item, not
  changed here.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, confirm, confirm_all, say
from tests.test_decision_gate import events, state_of
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

STORY_CAP_S = 180  # content/interview/narrative.yaml (signed)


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


# ------------------------------------------------------------------ C5: AI availability

P5 = ["sol bögrümde bi agri var bi haftadir, hafif bisey ama gecmiyo"]


async def test_c5_a_rules_only_intake_is_recorded_and_shown_to_staff(make_app, staff_headers, inference):
    app = make_app()
    inference.gpu_state, inference.gpu_eta_s = "launching", 1418  # live: about 23 minutes away
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "uroloji", P5)
        assert state["ai"]["state"] in {"warming", "unavailable"}
        # The state the session saw is in its own log, with the turn it was told at (no patient data).
        [(_, turn)] = await events(app, sid, "narrative_submitted")
        assert (turn["ai_state"], turn["ai_eta_s"]) == ("warming", 1418)
        ai = (await staff(client, sid, staff_headers))["ai"]
        assert ai["intake"] == "rules_only"
        assert (ai["state"], ai["eta_s"]) == ("warming", 1418)
        assert ai["story_turns"] == 1 and ai["story_turns_read_by_ai"] == 0
        assert "kurallarla" in ai["notice_tr"]
    assert inference.gpu_warms <= 1  # warmed as before (staff opening the session), never kept running


async def test_c5_an_eta_beyond_the_story_limit_is_a_staff_notice_from_the_first_screen(
    make_app, staff_headers, inference
):
    app = make_app()
    inference.gpu_state, inference.gpu_eta_s = "launching", 1418
    async with client_for(app) as client:
        sid, state = await at_narrative(client, staff_headers, "uroloji")
        notice = (await state_of(client, sid))["ai_notice"]
        assert notice["code"] == "eta_over_story_cap"
        assert notice["eta_s"] == 1418 and notice["story_cap_s"] == STORY_CAP_S
        assert "24 dk" in notice["text_tr"] and "kurallarla" in notice["text_tr"]
        # An estimate within the story limit is no notice (the model can still read the story).
        inference.gpu_eta_s = STORY_CAP_S
        app.state.services.ai._cached = None
        assert (await state_of(client, sid))["ai_notice"] is None


async def test_c5_an_unreachable_ai_is_a_staff_notice_and_a_ready_one_is_none(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await at_narrative(client, staff_headers, "uroloji")
        assert state["ai"] == {"state": "ready", "eta_s": 0} and state["ai_notice"] is None
        inference.gpu_status_reachable = False
        app.state.services.ai._cached = None
        notice = (await state_of(client, sid))["ai_notice"]
        assert notice["code"] == "ai_unavailable" and "kurallarla" in notice["text_tr"]


async def test_c5_a_story_the_model_read_is_no_rules_only_intake(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _story(client, staff_headers, "uroloji", P5)
        [(_, turn)] = await events(app, sid, "narrative_submitted")
        assert (turn["ai_state"], turn["ai_eta_s"]) == ("ready", 0)
        ai = (await staff(client, sid, staff_headers))["ai"]
        assert ai["intake"] == "ai" and ai["notice_tr"] is None
        assert ai["story_turns"] == 1 and ai["story_turns_read_by_ai"] == 1


async def test_c5_without_ai_consent_the_intake_is_rules_only_by_the_patients_choice(
    make_app, staff_headers, inference
):
    from tests.flows import HEALTH_DATA, give_consent, start

    app = make_app()
    async with client_for(app) as client:
        sid = await start(client, staff_headers, booked_department="uroloji")
        await give_consent(client, sid, [HEALTH_DATA])
        r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "uroloji"})
        assert r.status_code == 200, r.text
        assert r.json()["ai_notice"] is None  # the patient's choice, not an outage
        await say(client, sid, text=P5[0], done=True)
        ai = (await staff(client, sid, staff_headers))["ai"]
        assert ai["intake"] == "rules_only" and ai["state"] == "no_consent"


# ------------------------------------------------------------------ m6: the stored week in the read-back


async def test_m6_one_week_is_read_back_as_one_week(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await _story(client, staff_headers, "uroloji", ["sol bögrümde hafif bi agri var"])
        state, _ = await replay(client, sid, state, {}, stop="onset")
        assert state["question"]["item_id"] == "onset", state["screen"]
        body = await interpret(client, sid, "onset", "bi hafta oldu dedim")  # P5
        (cand,) = body["candidates"]
        assert cand["code"] == "weeks" and cand["label"] == "Birkaç hafta önce"
        assert {"item_id": "onset_amount", "value": 1} in cand["related"]
        assert cand["said_label"] == "1 hafta önce"  # live: "Yani: Birkaç hafta önce, doğru mu?"
        # The option said as it stands has nothing more exact to read back.
        (plain,) = (await interpret(client, sid, "onset", "birkaç hafta önce"))["candidates"]
        assert "said_label" not in plain


# ------------------------------------------------------------------ m9: staff and patient text hygiene

P3 = [
    "astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum",
    "sprey pek ise yaramiyo artik. gece oksuruk tutuyo uyuyamiyorum",
]
R3 = {
    "reliever_per_week": "evet",
    "reliever_failing": "evet dedim ya ise yaramiyo",
    "medicine_list": "ventolin dedim. mavi sprey. baska yok",
    "night_waking_per_week": "son 2 gece uyandim. ondan once yoktu",
}


def _said_groups(value: str) -> list[str]:
    """The words of every "(Hastanın sözleri: …)" group of a staff value, letters and digits only."""
    import re

    from onvizit_protocols.understand import fold

    found = re.findall(r"\((?:Hastanın|Yakınının) sözleri: ([^)]*)\)", value)
    return ["".join(ch for ch in fold(g) if ch.isalnum()) for g in found]


def test_m9_said_groups_reads_the_live_duplicate() -> None:
    live = (  # P3, verbatim from the staff view
        "2 gece (Hastanın sözleri: son 2 gece uyandım. ondan önce yoktu) "
        "(Hastanın sözleri: son 2 gece uyandim; ondan once yoktu)"
    )
    a, b = _said_groups(live)
    assert a == b


async def test_m9_a_trigger_item_shows_the_patients_words_once(make_app, staff_headers, inference):
    # Pack revision 20 (sign-off item 4, owner-approved): live, "2 saatte bir" was counted as 56 a week
    # (16 waking hours), below the signed 84, so the night waking was asked and became the trigger item.
    # Counted over 24 hours it is 84 and RED comes before the night question
    # (test_signoff_r20_wiring_api.py). This case keeps its trigger item with the count the live session
    # had: every three hours is 56 a week.
    story = [P3[0].replace("2 saatte bir", "3 saatte bir"), P3[1]]
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", story)
        state, asked = await replay(client, sid, state, R3, stop="age_years", limit=30)
        assert "night_waking_per_week" in asked, asked
        summary = await staff(client, sid, staff_headers)
        row = _rows(summary)["night_waking_per_week"]
        assert "uyand" in row["value_tr"], row  # the words are kept
        for r in _rows(summary).values():
            groups = _said_groups(str(r.get("value_tr") or ""))
            assert len(groups) == len(set(groups)), r
        if state.get("red"):
            for item in state["red"]["staff_handoff"]["trigger"]["items"]:
                groups = _said_groups(str(item.get("value_tr") or ""))
                assert len(groups) == len(set(groups)), item


def test_m9_the_rest_of_a_reply_already_shown_as_its_note_is_not_repeated() -> None:
    from onvizit_api.staff_view import rest_not_in_note

    note = "son 2 gece uyandım. ondan önce yoktu"
    assert rest_not_in_note("son 2 gece uyandim; ondan once yoktu", note) is None
    # Words the note does not hold are kept, verbatim; only the repeated parts go.
    assert rest_not_in_note("son 2 gece uyandim; kasinti da var", note) == "kasinti da var"
    assert rest_not_in_note("kaşıntı var", None) == "kaşıntı var"
    assert rest_not_in_note("kaşıntı var", "") == "kaşıntı var"


def test_m9_a_different_word_that_only_folds_the_same_is_not_taken_as_repeated() -> None:
    """Review of this branch: "açıyor" (opens) and "acıyor" (hurts) fold to the same letters. A word
    written with its Turkish letters is compared as written; only a word typed without them
    ("uyandim") may stand for the accented one."""
    from onvizit_api.staff_view import rest_not_in_note

    assert rest_not_in_note("açıyor", "acıyor") == "açıyor"
    assert rest_not_in_note("acıyor", "açıyor") == "acıyor"
    assert rest_not_in_note("kapıyı açıyor; uyandim", "uyandım. acıyor") == "kapıyı açıyor"
    assert rest_not_in_note("Uyandım", "uyandım") is None
    assert rest_not_in_note("ISINIYOR", "ısınıyor") is None  # Turkish upper case is still the same word
    assert rest_not_in_note("isiniyor", "ısınıyor") is None  # typed without Turkish letters


P1 = ["dedem icin yaziyom 84 yasinda. dun geceden beri bizi tanimiyo sacma sacma konusuyo"]
R1 = {"drowsy_confused": "he dedim ya"}


async def test_m9_a_relatives_words_are_not_labelled_the_patients_own(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", P1)
        state, asked = await replay(client, sid, state, R1, stop="age_years", limit=10)
        assert state["red"] is not None, asked
        text = state["red"]["staff_text_tr"]
        assert "tanimiyor" in text or "tanımıyor" in text, text  # the clause is still quoted
        assert "Yakınının sözleri: “" in text, text
        assert "Hastanın kendi sözleri" not in text, text  # live: the grandson's words under this label
        assert (await staff(client, sid, staff_headers))["informant"] == "proxy"


OWN = ["sabahtan beri kan kusuyorum"]
R_OWN = {"blood_vomit_stool": "evet"}


async def test_m9_the_patients_own_words_keep_their_label(make_app, staff_headers, inference):
    from onvizit_api.staff_view import staff_red_text

    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", OWN)
        state, asked = await replay(client, sid, state, R_OWN, stop="age_years", limit=10)
        assert state["red"] is not None, asked
        text = state["red"]["staff_text_tr"]
        assert "Hastanın kendi sözleri: “sabahtan beri kan kusuyorum”" in text, text
        assert "Yakınının sözleri" not in text, text
        assert (await staff(client, sid, staff_headers))["informant"] == "patient"
        # The same handoff read for a relative's session changes the label only.
        handoff = state["red"]["staff_handoff"]
        assert staff_red_text(handoff, proxy=False) == text
        assert staff_red_text(handoff, proxy=True) == text.replace(
            "Hastanın kendi sözleri", "Yakınının sözleri"
        )


P6 = [
    "dun merdivenden inerken sol ayak bilegimi burktum, sisti baya",
    "morardı da yan tarafı. ustune zor basiyorum, topallayarak geldim",
]
R6 = {
    "pain_location": "dedim ya sol ayak bilegim",
    "recent_injury": "evet merdivende burktum",
    "age_years": "26",
    "severity": "6 falan, basinca daha cok",
    "sex": "erkek",
    "cannot_bear_weight": "soyledim ya zor basiyorum, topalliyorum",
    "fall_head_strike": "hayir basimi vurmadim",
    "severity_worst": "ilk burktugumda 8 di heralde",
    "chronic_illness": "yok",
    "previous_surgery": "hayir olmadim",
}


async def _p6_to_the_end_check(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, state = await _story(client, staff_headers, "ortopedi", P6)
    state, asked = await replay(client, sid, state, R6, limit=60)
    assert state["screen"] == "confirm", (state["screen"], asked)
    return sid, state


async def test_m9_the_question_count_at_the_end_check_is_the_summarys(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _p6_to_the_end_check(client, staff_headers)
        at_check = state["progress"]
        assert state["pending_confirmations"], "the story told facts still to check"
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        at_summary = r.json()["progress"]
        # P6 live: 18 of 18 at the end check, then 24 of 24 on the summary.
        assert at_check["answered"] == at_summary["answered"], (at_check, at_summary)
        assert at_check["estimated_total"] == at_summary["estimated_total"], (at_check, at_summary)
        assert at_check["answered"] <= at_check["estimated_total"]


TOLD_WITH_DERIVED = ["3 gundur halsizim, yorgunum, tansiyon hapi kullaniyorum"]


async def test_m9_the_count_at_the_end_check_holds_what_a_told_fact_states_with_it(
    make_app, staff_headers, inference
):
    """Review of this branch: a told fact that states further values with it ("3 gündür": the onset
    with its amount and unit) read 26 of 26 at the end check and 28 of 28 on the summary."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", TOLD_WITH_DERIVED)
        state, asked = await replay(client, sid, state, {}, limit=70)
        assert state["screen"] == "confirm", (state["screen"], asked)
        assert any(p.get("related") for p in state["pending_confirmations"]), "a fact with derived values"
        at_check = state["progress"]
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        at_summary = r.json()["progress"]
        assert at_check["answered"] == at_summary["answered"], (at_check, at_summary)
        assert at_check["estimated_total"] == at_summary["estimated_total"], (at_check, at_summary)


async def test_m9_a_rejected_told_fact_is_a_known_limit_of_the_count(make_app, staff_headers, inference):
    """Known limit, pinned: the count at the end check assumes every told fact shown there is
    confirmed. A fact the patient rejects is not an answer, so the summary's count is lower by it
    (and by what it stated with it); the count never grows after the end check."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", TOLD_WITH_DERIVED)
        state, asked = await replay(client, sid, state, {}, limit=70)
        assert state["screen"] == "confirm", (state["screen"], asked)
        at_check = state["progress"]
        body = confirm_all(state)
        rejected = [
            d
            for d in body
            if d["fact_id"]
            in {p["fact_id"] for p in state["pending_confirmations"] if p["item_id"] == "fatigue"}
        ]
        assert rejected
        for d in rejected:
            d["decision"] = "reject"
        r = await confirm(client, sid, body)
        assert r.status_code == 200, r.text
        at_summary = r.json()["progress"]
        assert at_summary["answered"] <= at_check["answered"], (at_check, at_summary)
        assert at_summary["answered"] <= at_summary["estimated_total"]


P5_TURNS = [
    "sol bögrümde bi agri var bi haftadir, hafif bisey ama gecmiyo",
    "künt bi agri, dalga dalga gelmiyo hep ayni, kasiga da vurmuyo. atesim yok",
]
R5 = {
    "fever_present": "yok dedim ya, atesim yok",
    "onset": "bi hafta oldu dedim",
    "age_years": "55",
    "severity": "hafif ya, 3 falan",
    "sex": "erkek",
    "allergies": "bildigim yok",
    "current_medicines": "tansiyon hapi iciyom sabahlari",
    "diabetes": "yok seker yok",
    "previous_surgery": "olmadim",
    "medicine_list": "dedim ya tansiyon hapi, adini bilmiyom",
}


async def test_m9_a_condition_is_stated_once_in_the_staff_story(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "uroloji", P5_TURNS)
        state, asked = await replay(client, sid, state, R5, limit=60)
        assert state["screen"] == "confirm", (state["screen"], asked)
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        summary = await staff(client, sid, staff_headers)
        rows = _rows(summary)
        assert rows["hypertension"]["value_tr"] == "Evet", rows.get("hypertension")
        story = summary["story_text_tr"]
        # P5 live: "… şunları belirtiyor: Yüksek tansiyon. Yüksek tansiyon olduğunu belirtiyor."
        assert story.lower().count("yüksek tansiyon") + story.lower().count("hipertansiyon") == 1, story
        # The patient's own read-back says it at most once too.
        readback = str((await patient_summary(client, sid)).get("readback_text_tr") or "")
        assert readback.lower().count("yüksek tansiyon") + readback.lower().count("hipertansiyon") <= 1, (
            readback
        )


def test_m9_condition_once_only_drops_what_the_list_names() -> None:
    from onvizit_api.staff_view import condition_once

    def summary(listed: str, **yes: str) -> dict[str, Any]:
        items = [{"item_id": "chronic_illness_list", "status": "answered", "value_tr": listed}]
        labels = {"hypertension": "Yüksek tansiyon", "diabetes": "Diyabet (şeker hastalığı)"}
        items += [
            {"item_id": i, "status": "answered", "label_tr": labels[i], "value_tr": v} for i, v in yes.items()
        ]
        return {"sections": [{"items": items}]}

    head = "Uzun süreli hastalık olarak şunları belirtiyor: Yüksek tansiyon."
    live = f"{head} Yüksek tansiyon olduğunu belirtiyor. Alerji olmadığını belirtiyor."
    assert condition_once(live, summary("Yüksek tansiyon", hypertension="Evet")) == (
        f"{head} Alerji olmadığını belirtiyor."
    )
    # A sentence that joins the listed condition with one the list does not name stays whole (r18 m11).
    both = f"{head} Yüksek tansiyon ve diyabet (şeker hastalığı) olduğunu belirtiyor. Hasta 55 yaşında."
    assert condition_once(both, summary("Yüksek tansiyon", hypertension="Evet", diabetes="Evet")) == both
    # Two conditions the list names both: the sentence says nothing new.
    two = "Uzun süreli hastalık olarak şunları belirtiyor: Yüksek tansiyon, diyabet."
    joined = f"{two} Yüksek tansiyon ve diyabet (şeker hastalığı) olduğunu belirtiyor. Hasta 55 yaşında."
    assert condition_once(
        joined, summary("Yüksek tansiyon, diyabet", hypertension="Evet", diabetes="Evet")
    ) == (f"{two} Hasta 55 yaşında.")
    # Nothing changes without a list, with a "no", or when the list names something else.
    assert condition_once(live, {"sections": []}) == live
    assert condition_once(live, summary("Yüksek tansiyon", hypertension="Hayır")) == live
    assert condition_once(live, summary("astım", hypertension="Evet")) == live
    # Another symptom's sentence is never touched.
    other = f"{head} Ayrıca bulantı olduğunu belirtiyor."
    assert condition_once(other, summary("Yüksek tansiyon", hypertension="Evet")) == other


def test_m9_a_short_word_inside_another_word_is_not_taken_as_repeated() -> None:
    from onvizit_api.staff_view import rest_not_in_note

    assert rest_not_in_note("ev", "sevdim, evde yok") == "ev"  # whole words only
    assert rest_not_in_note("ONDAN ÖNCE yoktu!", "son 2 gece uyandım. ondan önce yoktu") is None
