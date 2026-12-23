"""Sim review r27 reader findings, with the round's real replies.

- N9: the signed injury verbs of revision 24 (decision 114, W4: burkuldu, incindi, sakatlandım,
  çarptım) said in the story with the patient's own body part tell ``recent_injury`` (a told fact for
  the patient's check); a bare "düşmedim" to "… bir düşme, çarpma ya da kazadan sonra mı …?" denies a
  fall only, never the blow or the accident: a checked "no", never a confident one.
- N10: a clause of a follow prompt's answer answers a cover only when it names one of the item's words,
  or when its reading needs no word; never a bare "var"/"yok" said of an illness ("tiroidim var").
"""

from __future__ import annotations

from typing import Any

import pytest
from test_r9_reader import REG, term
from test_r14_facts import _specs

from onvizit_protocols.answer_support import guards_red_flag
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import cue_facts_from_narrative
from onvizit_protocols.understand import understand

LEX = load_lexicons()
INJURY = term("ortopedi", "recent_injury")


def read(item: Any, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


def told(dept: str, text: str, pediatric: bool = False) -> dict[str, Any]:
    return {item: value for item, value, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric, "")}


# --------------------------------------------------------------------------- N9


@pytest.mark.parametrize(
    "text",
    [
        "halı sahada dizim burkuldu, şişti",
        "dizim burkuldu",
        "ayağım burkuldu",
        "maçta sakatlandım",
        "dizim incindi",
        "dün merdivende sol bileğim burkuldu",
    ],
)
def test_n9_an_injury_verb_with_the_patients_own_body_part_tells_the_injury(text: str) -> None:
    assert told("ortopedi", text).get("recent_injury") == "yes", text


@pytest.mark.parametrize(
    "text",
    [
        "kalbim çarptı",  # palpitations
        "çarpıntım oluyor",
        "dizim burkulmadı, sadece ağrıyor",  # denied
        "oğlumun dizi burkuldu",  # someone else's
        "dizim burkuldu mu bilmiyorum",  # a question / not known
    ],
)
def test_n9_no_injury_from_a_denied_other_or_unrelated_verb(text: str) -> None:
    assert "recent_injury" not in told("ortopedi", text), text


@pytest.mark.parametrize("text", ["düşmedim", "yok düşmedim", "hayır düşmedim", "düşmedim ki"])
def test_n9_a_bare_fall_denial_is_no_confident_no_to_the_injury_question(text: str) -> None:
    assert "çarpma" in INJURY.question and "kaza" in INJURY.question
    assert read(INJURY, text) == [("no", "needs_check")], text


@pytest.mark.parametrize(
    ("text", "want"),
    [
        # Pack revision 33 (on-site round 4, decision 160): `recent_injury` is read by the RED rule
        # `r_fall_hip_cannot_bear` and opens red flags, so it guards one (``guards_red_flag``) and a bare no
        # is checked like a red flag's, never confident.
        ("hayır", [("no", "needs_check")]),
        ("yok", [("no", "needs_check")]),
        ("düşmedim ama dizim burkuldu", [("yes", "needs_check")]),
    ],
)
def test_n9_a_plain_no_and_a_told_injury_read_as_before(text: str, want: list[tuple[object, str]]) -> None:
    assert guards_red_flag(REG.pack("ortopedi"), "recent_injury")
    assert read(INJURY, text) == want


# --------------------------------------------------------------------------- N10

#: The round's prompt-2 answers whose first clause the cue fill had already read (``chronic_illness``):
#: the clause names no word of the operation item and its "var" is the illness's, never an operation.
N10 = [
    ("kardiyoloji", "tiroidim var, levotiron içiyorum, ameliyat olmadım"),
    ("dermatoloji", "astımım var, ventolin kullanıyorum, ameliyat olmadım"),
    ("genel_cerrahi", "tansiyonum var, amlodipin içiyorum, ameliyat olmadım"),
]


def _follow(dept: str, text: str, covers: list[str], filled: list[str] = ()) -> dict[str, object]:
    from onvizit_protocols.narrative_fill import follow_answer_facts

    terms = [term(dept, i) for i in covers]
    got = follow_answer_facts(text, terms, lexicon=LEX, filled=[term(dept, i) for i in filled])
    return {item: value for item, value, _s, _e in got}


@pytest.mark.parametrize(("dept", "text"), N10)
@pytest.mark.parametrize(
    ("covers", "filled"),
    [
        (["previous_surgery"], ["chronic_illness"]),
        (["previous_surgery", "current_medicines"], ["chronic_illness"]),
        (["previous_surgery"], []),
    ],
    ids=["surgery-only", "surgery-and-medicines", "no-competitor"],
)
def test_n10_an_illness_clause_never_answers_the_operation_item(
    dept: str, text: str, covers: list[str], filled: list[str]
) -> None:
    got = _follow(dept, text, covers, filled)
    assert got.get("previous_surgery") == "no", got
    assert "chronic_illness" not in got


@pytest.mark.parametrize(
    ("dept", "text"),
    [("kadin_dogum", "sezaryen oldum"), ("dahiliye", "beş yıl önce safra kesesi ameliyatı oldum")],
)
def test_n10_an_operation_named_without_the_items_word_still_answers_it(dept: str, text: str) -> None:
    assert _follow(dept, text, ["previous_surgery"], ["chronic_illness"]) == {"previous_surgery": "yes"}


@pytest.mark.parametrize("text", ["var", "yok", "evet var"])
def test_n10_a_bare_var_or_yok_answers_no_cover(text: str) -> None:
    assert _follow("kardiyoloji", text, ["previous_surgery"]) == {}


# --------------------------------------------------------------------------- D1

GASTRO_PAIN = ["abd_vomiting", "abd_no_stool_gas"]


@pytest.mark.parametrize("item_id", GASTRO_PAIN)
def test_d1_since_the_pain_began_is_a_pain_premise(item_id: str) -> None:
    """P30 (gastroenteroloji): "aslında ağrım yok ki" to "Bu ağrı başladığından beri kustunuz mu?" denies
    the pain the question takes for granted: a premise denial, never a confident "no"."""
    item = term("gastroenteroloji", item_id)
    assert "başladığından beri" in item.question
    got = understand(item, "aslında ağrım yok ki", lexicon=LEX)
    assert got.intent == "premise_denied" and got.premise is not None, got
    assert got.candidates == ()


def test_d1_a_complaint_since_it_began_still_presupposes_nothing() -> None:
    from onvizit_protocols.understand import presupposition

    assert presupposition("Şikâyetiniz başladığından beri nasıl seyretti?") is None
    assert presupposition("Bu ağrı başladığından beri kustunuz mu?") == "agri"


def test_d1_once_the_pain_is_gone_by_the_check_an_ordinary_item_is_passed_over() -> None:
    """Decision 105: after Vela's check is answered "yes, no pain now" on a red-flag question, the earlier
    yes stays (for the red flags); a premise denial on an ordinary item may still pass it over
    (``gone``), never a red flag or an item a RED rule reads."""
    from onvizit_protocols.engine import premise_skip_allowed

    pack = REG.pack("noroloji")
    yes = {"headache_present": "yes"}
    for item_id in ("aura_present", "ha_progressive", "ha_wakes_from_sleep"):
        assert not premise_skip_allowed(pack, item_id, "headache_present", yes, {})
        assert premise_skip_allowed(pack, item_id, "headache_present", yes, {}, gone=True)
    for item_id in ("worst_headache", "ha_thunderclap", "ha_fever_stiff_neck"):
        assert not premise_skip_allowed(pack, item_id, "headache_present", yes, {}, gone=True)


# --------------------------------------------------------------------------- N11


def _frontier(answers: dict[str, Any], asked: int) -> Any:
    from onvizit_protocols.frontier import FrontierInput, compute_frontier

    inp = FrontierInput(
        answers=answers,
        skipped=frozenset(),
        planner_added=(),
        elapsed_s=0.0,
        questions_answered=asked,
        finish_early=False,
    )
    return compute_frontier(REG.pack("uroloji"), inp)


#: The renal-colic persona (personas25.py "renal-colic-yellow"): a right flank pain in waves, nausea and one
#: vomit, the current severity not given ("bilmiyorum", a harness artefact), the 0-10 pain score 9.
COLIC = {
    "chief_complaint": "sabahtan beri sağ böğrüm dalga dalga ağrıyor",
    "pain_present": "yes",
    "pain_sites": ["sag_yan"],
    "uro_nausea": "yes",
    "severity": "unknown",
}


#: The required questions answered, as by the persona at its 24th question (the family block is asked last,
#: on top of the budget).
ASKED = {
    "urinary_retention": "no",
    "onset": "unknown",
    "age_years": 38,
    "sex": "kadin",
    "pregnancy": "no",
    "allergies": "no",
    "current_medicines": "yes",
    "medicine_list": "ağrı kesici",
    "severity_verbal": "unknown",
    "pain_score": 9,
    "chronic_illness": "no",
    "diabetes": "no",
    "hypertension": "no",
    "previous_surgery": "no",
    "fever_present": "no",
    "abd_red_urine": "no",
    "kidney_stone_history": "yes",
    # Pack revision 33 (on-site round 4, decision 160): the colic risk question a flank pain opens, a RED-rule
    # input asked first (red completion), so it is answered long before the 24th question.
    "single_kidney": "no",
}


def test_n11_the_budget_keeps_room_for_an_armed_yellow_rule_input() -> None:
    """Sim review r27 N11 (P4): the nausea told, the uncontrolled-colic YELLOW rule waits only for a worst
    severity of 8 or more: its question keeps its room in the question budget (25 in uroloji with a
    complaint), so another optional question gives way at the 24th question, never the worst severity.
    Revision 25 (decision 117): the rule also reads the 0-10 pain score, so the scenario keeps a score
    under 8 (the rule half armed); with the persona's 9 it already fires and nothing waits."""
    from onvizit_protocols.frontier import live_yellow_inputs

    fired = {**COLIC, **ASKED}  # the persona's pain score 9 with the nausea: the colic rule fires
    assert fired["pain_score"] >= 8 and not live_yellow_inputs(REG.pack("uroloji"), fired)
    f = _frontier({**COLIC, **ASKED, "pain_score": 5}, 24)
    assert "severity_worst" in f.active
    assert "severity_worst" in f.askable, f.askable
    assert "pain_qualities" in f.active and "pain_qualities" not in f.askable


def test_n11_an_input_of_a_rule_that_can_no_longer_fire_is_cut_as_before() -> None:
    f = _frontier({**COLIC, **ASKED, "pain_score": 5, "uro_nausea": "no"}, 24)
    assert {"severity_worst", "pain_qualities"} <= set(f.askable)  # optional, room for one more
    f = _frontier({**COLIC, **ASKED, "pain_score": 5, "uro_nausea": "no"}, 25)
    assert "severity_worst" in f.active and "severity_worst" not in f.askable


def test_n11_a_told_nausea_keeps_the_worst_severity_too() -> None:
    from onvizit_protocols.frontier import FrontierInput, compute_frontier

    # revision 25: a pain score under 8, so the rule still waits for the worst severity
    answers = {k: v for k, v in {**COLIC, **ASKED, "pain_score": 5}.items() if k != "uro_nausea"}
    inp = FrontierInput(
        answers=answers,
        skipped=frozenset(),
        planner_added=(),
        elapsed_s=0.0,
        questions_answered=23,  # the told nausea still to check: one more question kept
        finish_early=False,
        told={"uro_nausea": "yes"},
    )
    f = compute_frontier(REG.pack("uroloji"), inp)
    assert "severity_worst" in f.askable and "pain_qualities" not in f.askable


# --------------------------------------------------------------------------- complaint opening


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("kızım getirdi beni ama 3 gündür başım ağrıyor", "3 gündür başım ağrıyor"),
        ("oğlum getirdi beni ama iki haftadır öksürüyorum", "iki haftadır öksürüyorum"),
        ("annem getirdi beni ama karnım ağrıyor", "karnım ağrıyor"),
        ("kızım getirdi beni. 3 gündür başım ağrıyor", "3 gündür başım ağrıyor"),
    ],
)
def test_who_brought_the_patient_is_no_part_of_the_complaint(text: str, kept: str) -> None:
    """Who came with the patient ("kızım getirdi beni") is an opening, never the complaint: left out as
    the other filler clauses are, also before "ama" in the same clause."""
    from onvizit_protocols.narrative_fill import complaint_from_narrative

    got = complaint_from_narrative(text)
    assert got is not None and got[0] == kept, got


@pytest.mark.parametrize(
    "text", ["uykularım kaçtı ama çok gerginim", "uykularım kaçtı, çok gerginim", "dizim şişti ama ağrımıyor"]
)
def test_a_change_in_the_patient_before_ama_is_kept(text: str) -> None:
    from onvizit_protocols.narrative_fill import complaint_from_narrative

    got = complaint_from_narrative(text)
    assert got is not None and got[0] == text, got


# --------------------------------------------------------------------------- N13


@pytest.mark.parametrize(
    ("dept", "item_id"), [("dahiliye", "chronic_conditions"), ("kardiyoloji", "heart_history")]
)
@pytest.mark.parametrize("text", ["yok", "hayır", "yok galiba"])
def test_n13_a_bare_no_to_a_history_checklist_is_none(dept: str, item_id: str, text: str) -> None:
    """P28: "yok" to "Daha önce size bunlardan hangileri söylendi?" is "Hiçbiri" (checked), as the family
    history question already reads it."""
    item = term(dept, item_id)
    assert "none" in item.options
    assert read(item, text) == [("none", "needs_check")], text


@pytest.mark.parametrize("item_id", ["general_symptoms"])
def test_n13_a_bare_no_to_a_symptom_checklist_reads_as_before(item_id: str) -> None:
    """Only the history checklists: a symptom checklist ("Bunlardan hangileri sizde var?") is not changed."""
    assert read(term("endokrinoloji", item_id), "yok") == []


def test_n13_a_told_no_long_term_illness_implies_none_of_the_conditions() -> None:
    from eventlog import Log

    from onvizit_protocols import SessionEngine
    from onvizit_protocols.told_derivations import told_derivations

    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="n1", source="typed")
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": "f1", "item_id": "chronic_illness", "value": "no", "spans": [{"start": 0, "end": 4}]}
        ],
    )
    log.add("narrative_finished", reason="patient_done")
    state = SessionEngine(REG).replay(log.events)
    assert "chronic_conditions" in state.active_items
    assert ("chronic_conditions", ["none"], "chronic_illness") in told_derivations(
        REG.pack("dahiliye"), state
    )
    # Never beside an answered "yes" for one of its conditions.
    log.add("question_presented", item_id="diabetes", chosen_by="static")
    log.add("answer_recorded", item_id="diabetes", value="yes", skipped=False)
    state = SessionEngine(REG).replay(log.events)
    assert all(i != "chronic_conditions" for i, _v, _s in told_derivations(REG.pack("dahiliye"), state))
