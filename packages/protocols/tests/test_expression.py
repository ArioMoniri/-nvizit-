"""Mascot expression rules (RB-34): one value per spoken line, first matching rule wins."""

from __future__ import annotations

import pytest

from onvizit_protocols.expression import (
    EXPRESSIONS,
    LineSource,
    combine_expressions,
    expression_for,
    guard_expression,
)

Q = "question"

CASES = [
    # 0 text written at run time never gets an emotive variant
    (LineSource("model_followup"), "neutral"),
    (LineSource("model_followup", red_flag=True), "neutral"),
    (LineSource("patient_story"), "neutral"),
    # 1 RED scripts and staff lines
    (LineSource("red_script"), "concerned"),
    (LineSource("phrase", kind="staff", ref="staff_coming"), "concerned"),
    # 2 red-flag items and the warning-signs section, with their options and clarify templates
    (LineSource(Q, kind="yes_no", red_flag=True), "concerned"),
    (LineSource(Q, kind="yes_no", section="warning_signs"), "concerned"),
    (LineSource("option", kind="single_choice", red_flag=True), "concerned"),
    (LineSource("clarify_template", kind="yes_no", red_flag=True), "concerned"),
    # 3 pain severity and sensitive modules
    (LineSource(Q, kind="scale", section="complaint"), "concerned"),
    (LineSource(Q, kind="yes_no", section="pain"), "concerned"),
    (LineSource(Q, kind="yes_no", section="details", module="obstetric_warning"), "concerned"),
    (LineSource(Q, kind="yes_no", section="history", module="after_chemo"), "concerned"),
    # 4 closing lines
    (LineSource("phrase", kind="closing", ref="done"), "celebrating"),
    (LineSource("phrase", kind="closing", ref="closing"), "celebrating"),
    (LineSource("phrase", kind="closing", ref="summary_intro"), "warm"),
    # 5 re-asks and help
    (LineSource("phrase", kind="clarify", ref="clarify"), "encouraging"),
    (LineSource("phrase", kind="instruction", ref="not_heard"), "encouraging"),
    (LineSource("phrase", kind="instruction", ref="fatigue_ok"), "encouraging"),
    (LineSource("clarify_template", kind="yes_no", section="history"), "encouraging"),
    # 6 greeting, onboarding, transition, acknowledgement, confirm; open questions
    (LineSource("phrase", kind="greeting", ref="greeting"), "warm"),
    (LineSource("phrase", kind="onboarding"), "warm"),
    (LineSource("phrase", kind="transition"), "warm"),
    (LineSource("phrase", kind="acknowledgement"), "warm"),
    (LineSource("phrase", kind="confirm"), "warm"),
    (LineSource(Q, kind="free_text", section="complaint"), "warm"),
    # 7 everything else
    (LineSource(Q, kind="yes_no", section="history"), "neutral"),
    (LineSource(Q, kind="number", section="details"), "neutral"),
    (LineSource(Q, kind="single_choice", section="complaint"), "neutral"),
    (LineSource(Q, kind="multi_choice", section="medications"), "neutral"),
    (LineSource("option", kind="single_choice", section="complaint"), "neutral"),
    (LineSource("phrase", kind="instruction", ref="sign"), "neutral"),
    (LineSource("phrase", kind="a_kind_added_later"), "neutral"),
    (LineSource("other"), "neutral"),
]


@pytest.mark.parametrize(("source", "expected"), CASES)
def test_rule_table(source, expected):
    assert expression_for(source) == expected


def test_expression_set_is_closed():
    assert EXPRESSIONS == ("neutral", "warm", "concerned", "encouraging", "celebrating")
    assert {expression_for(s) for s, _ in CASES} == set(EXPRESSIONS)


def test_unknown_origin_is_refused():
    with pytest.raises(ValueError, match="origin"):
        LineSource("pack")


@pytest.mark.parametrize("kind", ["yes_no", "number", "single_choice", "multi_choice", "free_text", "scale"])
@pytest.mark.parametrize("origin", ["question", "option", "clarify_template"])
def test_no_pack_text_is_ever_celebrating(kind, origin):
    for red in (False, True):
        assert expression_for(LineSource(origin, kind=kind, red_flag=red)) != "celebrating"


def test_red_session_never_celebrates():
    assert guard_expression("celebrating", red=True) == "warm"
    assert guard_expression("celebrating", red=False) == "celebrating"
    for e in ("neutral", "warm", "concerned", "encouraging"):
        assert guard_expression(e, red=True) == e
    with pytest.raises(ValueError):
        guard_expression("happy", red=False)


def test_one_text_used_in_several_places_gets_the_most_careful_value():
    assert combine_expressions(["neutral", "concerned", "warm"]) == "concerned"
    assert combine_expressions(["neutral", "encouraging"]) == "encouraging"
    assert combine_expressions(["neutral", "warm"]) == "warm"
    # celebrating only when every use agrees
    assert combine_expressions(["celebrating", "neutral"]) == "neutral"
    assert combine_expressions(["celebrating", "celebrating"]) == "celebrating"
    with pytest.raises(ValueError):
        combine_expressions([])
