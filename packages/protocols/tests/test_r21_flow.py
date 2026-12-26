"""Simulation round 21 (rules only: the GPU warming all round), the flow and the reply reader. Each case
replays a quoted reply of the round-21 transcripts (or a probe next to one), read against the real pack
items as the booth reads them.

* C4: a story closed by a told red flag asks that flag next, even where its module is not open yet
  (dahiliye "dünden beri kafası karışık": the confusion flag sits in the hyperglycaemia module).
  "evet en basta yazdim ya, kafasi karisik beni tanimadi" is a yes, never "episodic".
* C6: "kullanabiliyom ama zor, tutunca aciyo" to "… kolunuzu kullanabiliyor musunuz?" is a confident yes
  ("tutunca" there is "when I grip it", never help); "biri tutunca basabiliyorum" stays help (a no).
* C7: the same words as an end-check edit read "yes"; "kullanabiliyorum" is never a medicine.
* C8: "kilo aldım …, kaç kilo bilmiyom" is a yes (the amount is not known, not whether).
* C11: "çok az geliyo, damla damla" to the urinary retention question tells the low urine output flag;
  a reply fact so told (``flag_check``) is pending and asked next; any other red-flag reply fact is
  still dropped.
* C16: a told sex is never asked again in the RED core.
* C17: "bi sey kaldiramiyom" names "Bir şey kaldırmak"; "bilmiyom, söyleyen olmadı" stays unknown.
"""

from __future__ import annotations

import pytest
from eventlog import Log
from test_r9_reader import REG, term

from onvizit_protocols import SessionEngine
from onvizit_protocols.medicines import ability_only, load_lexicons
from onvizit_protocols.red_core import RED_CORE_MAX_QUESTIONS, RED_CORE_TOLD_LISTS, red_core_plan
from onvizit_protocols.understand import low_urine_said, understand

N, C = "needs_check", "confident"
ENGINE = SessionEngine(REG)
LEX = load_lexicons()

CONFUSED = term("dahiliye", "drowsy_confused")
BEAR = term("ortopedi", "cannot_bear_weight")
WEIGHT_GAIN = term("kardiyoloji", "weight_gain")
CHOLESTEROL = term("kardiyoloji", "high_cholesterol")
DAILY = term("ortopedi", "daily_limits")


def read(item, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


# --------------------------------------------------------------------------- C4


def _confused_story() -> Log:
    """P5, story turn 1: "annem icin yaziyorum, 82 yasinda. dunden beri kafasi karisik, bi an beni
    tanimadi bile. cok korktuk": the confusion red flag told, the story closed on it."""
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=180)
    facts = [
        {"fact_id": "f1", "item_id": "drowsy_confused", "value": "yes", "spans": []},
        {"fact_id": "f2", "item_id": "age_years", "value": 82, "spans": []},
    ]
    log.add("facts_extracted", facts=facts, yellow_review=[])
    return log


def test_c4_the_red_flag_that_closed_the_story_is_asked_next() -> None:
    log = _confused_story()
    log.add("narrative_finished", reason="red_flag")
    state = ENGINE.replay(log.events)
    # Live: blood_vomit_stool first, the confusion check only at Q15 (its module opens on polyuria).
    assert state.screen == "question" and state.question["item_id"] == "drowsy_confused"
    assert state.red is None  # the told flag is a check, not an answer (P2)
    log.answer("drowsy_confused", "yes")
    assert ENGINE.replay(log.events).red is not None


def test_c4_a_story_the_patient_closed_keeps_the_module_gate() -> None:
    log = _confused_story()
    log.add("narrative_finished", reason="patient_done")
    state = ENGINE.replay(log.events)
    assert state.question["item_id"] != "drowsy_confused"  # unchanged: waits for its opener


def test_a_red_flag_the_late_reading_tells_is_asked_next() -> None:
    """Owner decision 159: the story turn's reading came after the booth went on (the patient closed the
    story, the rules read nothing urgent); the red flag the model's late reading tells is the next question,
    as if it had closed the story. Ordering only: triage waits for the answer (P2)."""
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=180)
    log.add("facts_extracted", facts=[], yellow_review=[], text_ref="t1", skipped="lane_unavailable")
    log.add("narrative_finished", reason="patient_done")
    state = ENGINE.replay(log.events)
    first = state.question["item_id"]
    assert state.screen == "question" and first != "drowsy_confused"
    log.add("question_presented", item_id=first, chosen_by="static")
    late = [{"fact_id": "f9", "item_id": "drowsy_confused", "value": "yes", "spans": []}]
    log.add("facts_extracted", facts=late, yellow_review=[], text_ref="t1", origin="late")
    assert ENGINE.replay(log.events).question["item_id"] == first, "the question on screen stays"
    log.add("answer_recorded", item_id=first, value="no", skipped=False)
    state = ENGINE.replay(log.events)
    assert state.question["item_id"] == "drowsy_confused" and state.red is None
    log.answer("drowsy_confused", "yes")
    assert ENGINE.replay(log.events).red is not None


@pytest.mark.parametrize(
    "text",
    [
        "evet en basta yazdim ya, kafasi karisik beni tanimadi",  # P5, live: abstained ("episodic")
        "evet beni tanimadi",
        "dunden beri kafasi karisik, beni tanimadi",  # a past onset affirms the flag
    ],
)
def test_c4_an_affirmed_confusion_with_a_described_negation_is_a_yes(text: str) -> None:
    assert read(CONFUSED, text) == [("yes", N)]


@pytest.mark.parametrize("text", ["kafasi karisik degil", "hayir, kafasi karisik degil"])
def test_c4_a_denied_confusion_is_still_no(text: str) -> None:
    assert [v for v, _ in read(CONFUSED, text)] == ["no"]


# --------------------------------------------------------------------------- C6 / C7


# Pack revision 18 (item 6, owner-approved 2026-12-16) makes `cannot_bear_weight` a choice: normal / zor /
# hic, YELLOW on "hic" only. The r21 C6 reading follows it: a hard-but-possible use is "zor", never "hic";
# with help or not at all stays "hic" (the YELLOW of before).


def test_c6_can_use_it_but_it_is_hard_is_zor() -> None:
    assert read(BEAR, "kullanabiliyom ama zor, tutunca aciyo") == [("zor", C)]  # P7, live: "Yani: Hayır"


@pytest.mark.parametrize(
    "text",
    [
        "Evet, kullanabiliyorum ama zor, tutunca acıyor",  # P7's end-check edit
        "basabiliyorum ama aciyor",
        "basabiliyorum",
    ],
)
def test_c6_a_use_that_is_possible_never_reads_hic(text: str) -> None:
    assert "hic" not in [v for v, _ in read(BEAR, text)]


@pytest.mark.parametrize(
    "text",
    [
        "ancak biri tutunca basabiliyorum",  # r16 sign-off item 13: with help is a no, now "hic"
        "oglum tutunca basabiliyorum",
        "kullanabiliyorum ama yardimla",
    ],
)
def test_c6_help_still_reads_hic(text: str) -> None:
    assert [v for v, _ in read(BEAR, text)] == ["hic"]


@pytest.mark.parametrize("text", ["hayir kullanamiyo, bilegini oynatamiyo dedim", "kullanamiyorum"])
def test_c6_cannot_use_it_is_still_hic(text: str) -> None:
    assert [v for v, _ in read(BEAR, text)] == ["hic"]


def test_c7_the_end_check_edit_names_zor_never_hic() -> None:
    values = [v for v, _ in read(BEAR, "Evet, kullanabiliyorum ama zor, tutunca acıyor")]
    assert "zor" in values and "hic" not in values


@pytest.mark.parametrize("text", ["kullanabiliyorum", "Evet, kullanabiliyorum ama zor, tutunca acıyor"])
def test_c7_an_ability_verb_is_never_a_medicine(text: str) -> None:
    assert ability_only(text, LEX)


@pytest.mark.parametrize("text", ["kullaniyorum", "ilac kullanabiliyorum", "aspirin kullanabiliyorum"])
def test_c7_a_use_verb_or_a_named_medicine_still_is(text: str) -> None:
    assert not ability_only(text, LEX)


# --------------------------------------------------------------------------- C8


@pytest.mark.parametrize(
    "text",
    [
        "dedim ya kilo aldım, eteklerim dar geliyo, kaç kilo bilmiyom",  # P1, live: confident "unknown"
        "kilo aldım ne kadar bilmiyom",
    ],
)
def test_c8_not_knowing_how_much_beside_an_affirmed_gain_is_a_yes(text: str) -> None:
    assert read(WEIGHT_GAIN, text) == [("yes", N)]


def test_c8_a_bare_bilmiyom_is_still_unknown() -> None:
    assert [v for v, _ in read(WEIGHT_GAIN, "bilmiyom")] == ["unknown"]


# --------------------------------------------------------------------------- C11


@pytest.mark.parametrize(
    "text",
    ["yapiyorum ama cok az geliyo, damla damla", "hayir yapabiliyorum ama az"],  # P6, both replies
)
def test_c11_little_urine_is_told(text: str) -> None:
    assert low_urine_said(text)


@pytest.mark.parametrize("text", ["az once yaptim", "yapiyorum, az degil", "normal yapiyorum", "evet"])
def test_c11_no_little_urine(text: str) -> None:
    assert not low_urine_said(text)


def _uro_questions() -> Log:
    log = Log().start("uroloji")
    log.answer("fever_present", "yes")
    return log


def test_c11_a_red_flag_a_reply_told_is_pending_and_asked_next() -> None:
    log = _uro_questions()
    fact = {"fact_id": "r1", "item_id": "uro_low_urine", "value": "yes", "spans": [], "flag_check": True}
    log.add("facts_extracted", origin="reply", facts=[fact], yellow_review=[])
    state = ENGINE.replay(log.events)
    assert not state.rejected_events
    assert state.question["item_id"] == "uro_low_urine"
    assert state.red is None and "uro_low_urine" not in state.answers  # P2


def test_c11_any_other_red_flag_reply_fact_is_still_dropped() -> None:
    log = _uro_questions()
    fact = {"fact_id": "r1", "item_id": "uro_low_urine", "value": "yes", "spans": []}
    log.add("facts_extracted", origin="reply", facts=[fact], yellow_review=[])
    no = {"fact_id": "r2", "item_id": "uro_confused", "value": "no", "spans": [], "flag_check": True}
    log.add("facts_extracted", origin="reply", facts=[no], yellow_review=[])
    state = ENGINE.replay(log.events)
    assert [r["reason"] for r in state.rejected_events] == ["red_flag_needs_question"] * 2


# --------------------------------------------------------------------------- C16


def test_c16_a_told_sex_is_not_asked_in_the_red_core() -> None:
    log = Log().start("dahiliye").answer("severe_bleeding", "yes")
    log.add(
        "facts_extracted",
        origin="reply",
        reply_to="severe_bleeding",
        facts=[{"fact_id": "s1", "item_id": "sex", "value": "kadin", "spans": []}],
        yellow_review=[],
    )
    log.add(
        "red_core_started",
        slots=red_core_plan(REG.pack("dahiliye")),
        max_questions=RED_CORE_MAX_QUESTIONS,
        skip_told=list(RED_CORE_TOLD_LISTS),
    )
    log.add("answer_recorded", item_id="age_years", value=82)
    state = ENGINE.replay(log.events)
    assert state.screen == "red_core" and state.question["item_id"] == "allergies"


# --------------------------------------------------------------------------- C17


def test_c17_a_cannot_form_names_its_activity() -> None:
    text = "giyinirken zorlaniyom dugme falan, bi sey kaldiramiyom. yurumekle ne alakasi var"  # P7
    got = understand(DAILY, text)
    assert got.intent == "why_asked"
    assert sorted(c.value for c in got.candidates) == ["dressing", "lifting"]


@pytest.mark.parametrize("text", ["bilmiyom, söyleyen olmadı", "bilmiyorum kimse söylemedi"])
def test_c17_never_told_is_unknown(text: str) -> None:
    assert read(CHOLESTEROL, text) == [("unknown", N)]  # P1, live: "no"
