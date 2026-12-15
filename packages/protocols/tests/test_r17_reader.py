"""Simulation round 17 (rules only), the reader. Each case replays a quoted reply of the round-17 transcripts.

* C2: a negated verb of another symptom ("kusmadım") never answers the nausea item "no"; the item's own
  verb affirmed ("bulanıyo") is a checked yes; no "no" is confident beside an affirmed symptom verb.
* M1: end-check edits: "çıkarken" is no removal word; an option said in full ("Merdiven çıkarken ya da
  inerken") is never cut at its own "ya da".
* M2: a multi-choice option named by its head word ("merdiven") is read beside one said in full.
* M4: clear dialect replies read (checked) instead of abstaining; red flags keep needing an explicit no.
* m1: "yok başka yok" to the other-allergies question names no allergy.
* m9: "kusmuk ne?" alone asks what the word means (``not_understood``), never an answer.
"""

from __future__ import annotations

import pytest
from test_r9_reader import read, term

from onvizit_protocols.edit_reading import read_choice_edit
from onvizit_protocols.medicines import allergy_more_none, load_lexicons, new_allergies
from onvizit_protocols.understand import understand

N, C = "needs_check", "confident"

NAUSEA = term("beyin_cerrahisi", "ha_nausea")
VOMIT = term("beyin_cerrahisi", "ha_vomiting")
AGGRAVATING = term("ortopedi", "aggravating_activity")

# --------------------------------------------------------------------------- C2


@pytest.mark.parametrize(
    "text",
    [
        "biraz bulaniyo sabahlari, kusmadim",  # P7, live: was a confident no
        "biraz bulanıyor sabahları, kusmadım",
        "midem bulaniyo biraz, kusmadim",
        "biraz bulaniyo sabahlari",
    ],
)
def test_c2_affirmed_nausea_beside_a_denied_vomiting_is_a_checked_yes(text: str) -> None:
    assert read(NAUSEA, text) == [("yes", N)]


def test_c2_both_denied_is_still_a_no() -> None:
    assert read(NAUSEA, "kusmak yok, bulantı da yok") == [("no", C)]


def test_c2_a_denied_vomiting_alone_is_never_a_nausea_no() -> None:
    assert "no" not in [v for v, _ in read(NAUSEA, "kusmadim")]


def test_c2_the_nausea_item_denied_in_its_own_verb_stays_no() -> None:
    assert read(NAUSEA, "yok, midem bulanmiyor") == [("no", C)]


@pytest.mark.parametrize(
    "text",
    [
        "kusmak yok. biraz mide bulantı bazen",  # r13 M3: nausea is another complaint to the vomiting item
        "kusmadim, midem bulaniyo biraz",
    ],
)
def test_c2_r13_nausea_as_another_complaint_still_holds_for_vomiting(text: str) -> None:
    assert read(VOMIT, text) == [("no", N)]


# --------------------------------------------------------------------------- M1, the edits


def test_m1_cikarken_is_no_removal_and_the_option_is_not_cut() -> None:
    edit = read_choice_edit(AGGRAVATING, ["yurume"], "Merdiven çıkarken ya da inerken, yürürken")
    assert edit.codes == ["yurume", "merdiven"], edit


def test_m1_cikar_as_a_whole_word_still_removes() -> None:
    edit = read_choice_edit(AGGRAVATING, ["yurume", "merdiven"], "merdiven çıkar")
    assert edit.codes == ["yurume"], edit


def test_m1_an_option_said_in_full_then_denied_is_removed() -> None:
    edit = read_choice_edit(AGGRAVATING, ["yurume", "merdiven"], "merdiven çıkarken ya da inerken değil")
    assert edit.codes == ["yurume"], edit


# --------------------------------------------------------------------------- M2


@pytest.mark.parametrize(
    "text",
    [
        "merdiven dedim ya. yururken de",  # P3, live: was only "yurume"
        "merdiven, yururken",
        "yururken ve merdivende",
        "yürürken de merdivende de",
    ],
)
def test_m2_the_head_word_option_is_read_beside_the_full_one(text: str) -> None:
    # Pack revision 16 (sign-off item 6): "merdiven", "merdivende" are signed aliases of the option now,
    # so both options are read in full (confident) where the head word alone was checked.
    assert read(AGGRAVATING, text) == [("yurume", "confident"), ("merdiven", "confident")]


def test_m2_a_denied_head_word_is_not_read() -> None:
    assert [v for v, _ in read(AGGRAVATING, "merdiven değil, yürürken")] == ["yurume"]


# --------------------------------------------------------------------------- M4


@pytest.mark.parametrize(
    ("dept", "item_id", "text", "expected"),
    [
        ("dahiliye", "nocturia", "dedim ya, gece iki uc defa kalkmak", [("yes", N)]),
        ("dahiliye", "abd_sudden_severe", "yok, birden degil. biraz agri, hafif", [("no", N)]),
        ("gogus_hastaliklari", "controller_inhaler", "yok sadece mavi olan var", [("no", N)]),
        ("dermatoloji", "skin_wet_work", "ev hanimiyim, bulasik camasir hep bende", [("yes", N)]),
    ],
)
def test_m4_clear_dialect_replies_read_checked(dept: str, item_id: str, text: str, expected: list) -> None:
    assert read(term(dept, item_id), text) == expected


def test_m4_drowsy_confused_without_a_denial_of_the_flag_is_never_a_no() -> None:
    # "yorgun" is no denial of drowsiness: the red flag needs an explicit negation of itself for a "no".
    assert "no" not in [
        v for v, _ in read(term("dahiliye", "drowsy_confused"), "yorgun olmak cok, ama kafa normal")
    ]


@pytest.mark.parametrize(
    "text",
    [
        "yok, birden degil. ama cok siddetli",
        "birden degil ama cok siddetli agri",
    ],
)
def test_m4_the_severe_flag_said_beside_the_denial_is_never_a_no(text: str) -> None:
    assert "no" not in [v for v, _ in read(term("dahiliye", "abd_sudden_severe"), text)]


def test_m4_a_denied_wet_work_is_no_yes() -> None:
    assert ("yes", N) not in read(term("dermatoloji", "skin_wet_work"), "hayır, bulaşık yapmıyorum")


# --------------------------------------------------------------------------- m1


@pytest.mark.parametrize("text", ["yok baska yok", "hayır, başka yok", "yok"])
def test_m1_no_other_allergy_names_none(text: str) -> None:
    assert allergy_more_none(text)


@pytest.mark.parametrize("text", ["bilmiyorum", "pisik ve toz dedim ya, başka yok", "çilek"])
def test_m1_not_a_bare_none(text: str) -> None:
    assert not allergy_more_none(text)


def test_m1_allergens_already_listed_are_not_added_again() -> None:
    lex = load_lexicons()
    assert new_allergies("pisik ve toz dedim ya, başka yok", "kedi tüyü, toz", lex) == []
    assert [e.code for e in new_allergies("çilek de var", "kedi tüyü, toz", lex)] == ["strawberry"]


# --------------------------------------------------------------------------- m9


@pytest.mark.parametrize("text", ["kusmuk ne?", "kusmuk nedir?"])
def test_m9_asking_what_the_word_means_is_not_understood(text: str) -> None:
    got = understand(term("dahiliye", "blood_vomit_stool"), text)
    assert got.intent == "not_understood" and not got.candidates


def test_m9_neither_nor_is_still_an_answer() -> None:
    assert understand(NAUSEA, "ne bulantı ne kusma").intent is None
