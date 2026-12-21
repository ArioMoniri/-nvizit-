"""Sim review r26 reader findings, with the round's real replies.

- N2: the signed injury verbs of revision 24 (W4: burk-, incin-, sakatlan-, çarp-) answer only the
  recent-injury question, never the fainting question that also starts "Düşmeden …".
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.understand import understand

LEX = load_lexicons()
INJURY = term("ortopedi", "recent_injury")
FAINTED = term("ortopedi", "fall_fainted")


def read(item, text: str) -> list[object]:
    return [c.value for c in understand(item, text, lexicon=LEX).candidates]


@pytest.mark.parametrize(
    "text",
    [
        "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım",
        "düşmedim, ayağım burkuldu",
        "düşmedim ama maçta sakatlandım",
        "yok düşmedim, kapıya çarptım",
    ],
)
def test_n2_an_injury_verb_never_answers_the_fainting_question(text: str) -> None:
    assert "Düşmeden" in FAINTED.question
    assert "yes" not in read(FAINTED, text), text
    assert read(INJURY, text) == ["yes"], text  # W4 still answers the injury question


def test_n2_a_denied_faint_is_still_a_no() -> None:
    assert read(FAINTED, "hayır bayılmadım, başım dönmedi") == ["no"]


# --------------------------------------------------------------------------- N4


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("uykularım kaçtı, çok gerginim", "uykularım kaçtı, çok gerginim"),
        ("uykum kaçtı, çok gerginim", "uykum kaçtı, çok gerginim"),
        ("uykularım kaçtı, çok gerginim, bir aydır böyle", "uykularım kaçtı, çok gerginim, bir aydır böyle"),
    ],
)
def test_n4_the_complaint_keeps_a_clause_that_tells_a_change_in_the_patient(text: str, kept: str) -> None:
    from onvizit_protocols.narrative_fill import complaint_from_narrative

    got = complaint_from_narrative(text)
    assert got is not None and got[0] == kept, got


def test_n4_filler_before_the_complaint_is_still_left_out() -> None:
    from onvizit_protocols.narrative_fill import complaint_from_narrative

    got = complaint_from_narrative("o olmasa gelemezdim valla. 3 gündür başım ağrıyor")
    assert got is not None and got[0] == "3 gündür başım ağrıyor", got


# --------------------------------------------------------------------------- N3

#: The round's follow-prompt answers (sim runs-r26: rb22-* and the W1 persona) and what each covers item
#: reads from them: told facts for the end check, never asked again cold.
FOLLOW_1 = [
    ("dahiliye", "iki haftadır böyle, giderek arttı, orta şiddette", {"severity_verbal": "orta"}),
    ("genel_cerrahi", "üç aydır var, ağrı hafif", {"severity_verbal": "az"}),
    ("kardiyoloji", "bir aydır, haftada birkaç kere oluyor, hafif", {"severity_verbal": "az"}),
    ("noroloji", "iki aydır, giderek arttı, hafif", {"severity_verbal": "az"}),
    ("dermatoloji", "bir haftadır, kaşıntı orta şiddette", {"severity_verbal": "orta"}),
    ("fiziksel_tip_rehabilitasyon", "iki haftadır, eğilince artıyor, beş gibi", {"severity": 5}),
    ("noroloji", "3 gündür aynı, orta şiddette", {"severity_verbal": "orta"}),
    ("psikiyatri", "bir aydır, giderek kötüleşti", {}),
    ("kadin_dogum", "altı aydır böyle, ağrı yok", {}),
]
FOLLOW_2 = [
    (
        "psikiyatri",
        "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım",
        {"chronic_illness": "no", "current_medicines": "no", "previous_surgery": "no"},
    ),
    (
        "dahiliye",
        "şekerim var, metformin kullanıyorum, beş yıl önce safra kesesi ameliyatı oldum",
        {"chronic_illness": "yes", "current_medicines": "yes", "previous_surgery": "yes"},
    ),
    (
        "genel_cerrahi",
        "tansiyonum var, amlodipin içiyorum, ameliyat olmadım",
        {"chronic_illness": "yes", "current_medicines": "yes", "previous_surgery": "no"},
    ),
    (
        "kadin_dogum",
        "hastalığım yok, ilaç kullanmıyorum, sezaryen oldum",
        {"chronic_illness": "no", "current_medicines": "no", "previous_surgery": "yes"},
    ),
    (
        "dermatoloji",
        "astımım var, ventolin kullanıyorum, ameliyat olmadım",
        {"chronic_illness": "yes", "current_medicines": "yes", "previous_surgery": "no"},
    ),
    ("noroloji", "hastalığım yok, ilaç kullanmıyorum", {"chronic_illness": "no", "current_medicines": "no"}),
]


def _follow_read(dept: str, text: str, covers: list[str]) -> dict[str, object]:
    from onvizit_protocols.narrative_fill import follow_answer_facts

    terms = [term(dept, i) for i in covers]
    got = follow_answer_facts(text, terms, lexicon=LEX)
    for _item, _value, start, end in got:
        assert 0 <= start < end <= len(text)
    return {item: value for item, value, _s, _e in got}


@pytest.mark.parametrize(("dept", "text", "want"), FOLLOW_1)
def test_n3_prompt_one_answer_reads_the_told_severity(dept: str, text: str, want: dict[str, object]) -> None:
    assert _follow_read(dept, text, ["severity", "severity_verbal"]) == want


@pytest.mark.parametrize(("dept", "text", "want"), FOLLOW_2)
def test_n3_prompt_two_answer_reads_illness_operation_and_medicines(
    dept: str, text: str, want: dict[str, object]
) -> None:
    assert _follow_read(dept, text, ["chronic_illness", "previous_surgery", "current_medicines"]) == want


@pytest.mark.parametrize("text", ["yok", "bilmiyorum", "hepsi var mı ki?"])
def test_n3_a_reply_that_names_no_item_reads_nothing(text: str) -> None:
    assert _follow_read("dahiliye", text, ["chronic_illness", "previous_surgery", "current_medicines"]) == {}
