"""Simulation round 20 (rules only), the reply reader and the end-check edits. Each case replays a quoted
reply of the round-20 transcripts (or a probe next to one), read against the real pack items as the booth
reads them.

* C4: to the regular-medicine question, a medicine of the signed lexicon named in the reply ("ventolin. 2
  saatte bi. pek ise yaramiyo") is a checked yes; the negated verb says how well it works, never the answer.
* C5: a side word drops the mirror option ("sol el bileği" is the left hand only); a phrase both mirror
  options share names neither without a side, both with "iki"; "sol bilek" is the left hand or wrist.
* C6: a verb every "when is it worse" answer shares ("artıyor") is no evidence for an option ("elini
  oynatinca, bir sey tutunca artiyor" is never "Dinlenirken de artıyor").
* C12: "ihtimal ne demek 7 haftalik hamileyim": the "X ne demek" part is set aside, the rest is the answer.
* Major: "tansiyonum var baska yok" names high blood pressure only, never "Başka uzun süreli bir hastalık";
  an end-check edit that starts with an explicit "Hayır" / "… değil" applies the "no" with a note.
* Minor: "yok bildigim kadariyla" is a checked, hedged no ("yok bilmiyom alerjim" stays the r15 unknown);
  "bi ay buçuk" is 1.5 months (never "1 ay"); "şimdi dedim ya, …" never keeps "şimdi" in a list.
"""

from __future__ import annotations

import pytest
from test_r9_reader import read, term

from onvizit_protocols.answer_support import fold, keyword_fallback
from onvizit_protocols.edit_reading import read_yes_no_edit
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.story_context import pregnancy_stated
from onvizit_protocols.understand import strip_said_words, understand

N, C = "needs_check", "confident"
LEX = load_lexicons()

MEDS_G = term("gogus_hastaliklari", "current_medicines")
MEDS_N = term("noroloji", "current_medicines")
SITES_O = term("ortopedi", "pain_sites")
SITES_U = term("uroloji", "pain_sites")
AGGRAVATING = term("ortopedi", "aggravating_activity")
PREGNANCY = term("kadin_dogum", "pregnancy")
HEART_HISTORY = term("kardiyoloji", "heart_history")
ALLERGIES_K = term("kardiyoloji", "allergies")
ALLERGIES_D = term("dahiliye", "allergies")
ONSET = term("kardiyoloji", "onset")


def lex_read(item, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


# --------------------------------------------------------------------------- C4


@pytest.mark.parametrize(
    "text",
    [
        "ventolin. 2 saatte bi. pek ise yaramiyo",  # P7, live: "no" (confident)
        "ventolin ama ise yaramiyo",
        "ventolin kullaniyorum ama faydasi yok",
        "ventolin var ama pek işe yaramıyor",
    ],
)
def test_c4_a_named_medicine_is_a_checked_yes_whatever_its_efficacy(text: str) -> None:
    assert lex_read(MEDS_G, text) == [("yes", N)]


@pytest.mark.parametrize("text", ["ilaç yok", "yok", "hayır kullanmıyorum", "ventolin kullanmıyorum"])
def test_c4_a_denied_use_is_never_a_yes(text: str) -> None:
    assert "yes" not in [v for v, _ in lex_read(MEDS_G, text)]


# --------------------------------------------------------------------------- C5


@pytest.mark.parametrize("item", [SITES_O, SITES_U])
def test_c5_a_side_word_drops_the_mirror_option(item) -> None:
    assert [v for v, _ in lex_read(item, "sol el bileği")] == ["sol_el"]  # P4, live: both wrists
    assert [v for v, _ in lex_read(item, "sağ el bileğim")] == ["sag_el"]


def test_c5_sol_bilek_is_the_left_hand_or_wrist() -> None:
    assert [v for v, _ in lex_read(SITES_O, "sol bilek, dedim ya")] == ["sol_el"]  # P4, live: not read


def test_c5_iki_bilegim_is_both() -> None:
    assert sorted(v for v, _ in lex_read(SITES_O, "iki bileğim")) == ["sag_el", "sol_el"]


@pytest.mark.parametrize("text", ["el bileğim", "el bileği ağrıyor"])
def test_c5_a_shared_phrase_without_a_side_never_names_both(text: str) -> None:
    values = [v for v, _ in lex_read(SITES_O, text)]
    assert not {"sag_el", "sol_el"} <= set(values), values
    fallback = [c.value for c in keyword_fallback(SITES_O, text)]
    assert not {"sag_el", "sol_el"} <= set(fallback), fallback


@pytest.mark.parametrize("text", ["sağ ve sol el bileği", "sag el, sol el"])
def test_c5_both_sides_said_keep_both(text: str) -> None:
    assert sorted(v for v, _ in lex_read(SITES_O, text)) == ["sag_el", "sol_el"]


def test_c5_two_sides_each_keep_their_own_site() -> None:
    values = sorted(v for v, _ in lex_read(SITES_O, "sağ diz ve sol el bileğim"))
    assert values == ["sag_diz", "sol_el"], values


# --------------------------------------------------------------------------- C6


@pytest.mark.parametrize(
    "text",
    [
        "elini oynatinca, bir sey tutunca artiyor",  # P4, live: "Dinlenirken de artıyor"
        "Elini oynatınca ve bir şey tutunca artıyor",
    ],
)
def test_c6_a_shared_verb_is_no_evidence_for_an_option(text: str) -> None:
    assert "dinlenme" not in [v for v, _ in lex_read(AGGRAVATING, text)]
    assert "dinlenme" not in [c.value for c in keyword_fallback(AGGRAVATING, text)]


def test_c6_the_rest_option_said_is_still_read() -> None:
    assert "dinlenme" in [v for v, _ in lex_read(AGGRAVATING, "dinlenirken de artiyor")]


# --------------------------------------------------------------------------- C12


def test_c12_the_ne_demek_part_is_set_aside_and_the_rest_read() -> None:
    got = understand(PREGNANCY, "ihtimal ne demek 7 haftalik hamileyim", lexicon=LEX)  # P6, live: not read
    assert got.intent is None, got
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)]


def test_c12_the_question_alone_still_asks() -> None:
    assert understand(PREGNANCY, "ihtimal ne demek?", lexicon=LEX).intent == "not_understood"


@pytest.mark.parametrize(("dept", "item_id"), [("dahiliye", "fever_present"), ("noroloji", "vision_change")])
def test_c12_the_told_pregnancy_stands_when_another_item_is_asked(dept: str, item_id: str) -> None:
    """3f.2e, C-MED (v1.0.0 sweep): to another item the question about a word stays a clarify request
    (re-asked, no answer, so no flag recorded); the pregnancy it tells is still read as told: the
    pregnancy item reads it, checked, and the story states it."""
    text = "ihtimal ne demek 7 haftalik hamileyim"
    got = understand(term(dept, item_id), text, lexicon=LEX)
    assert (got.intent, got.candidates) == ("not_understood", ())
    told = understand(PREGNANCY, text, lexicon=LEX)
    assert [(c.value, c.confidence) for c in told.candidates] == [("yes", N)]
    assert pregnancy_stated([fold(w) for w in text.split()])


# --------------------------------------------------------------------------- Major: başka yok


def test_baska_yok_never_adds_another_chronic_illness() -> None:
    text = "tansiyonum var baska yok"  # P5, live: hypertension + other_chronic
    assert [v for v, _ in lex_read(HEART_HISTORY, text)] == ["hypertension"]
    assert "other_chronic" not in [c.value for c in keyword_fallback(HEART_HISTORY, text)]


def test_baska_said_as_an_illness_is_still_other_chronic() -> None:
    assert "other_chronic" in [
        c.value for c in keyword_fallback(HEART_HISTORY, "başka uzun süreli hastalık var")
    ]


# --------------------------------------------------------------------------- Major: an explicit "no" edit


@pytest.mark.parametrize(
    "text",
    [
        "Hayir duzenli degil, ara sira minoset iciyom",  # P3, live: "noted", the yes kept
        "Hayır, ara sıra içiyorum",
        "düzenli değil, ara sıra minoset",
    ],
)
def test_an_edit_starting_with_an_explicit_no_applies_no_with_a_note(text: str) -> None:
    edit = read_yes_no_edit(MEDS_N, text)
    assert (edit.value, edit.noted) == ("no", True), edit


def test_an_explicit_no_edit_never_lowers_a_red_flag() -> None:
    flag = term("kardiyoloji", "chest_pain_present")
    assert read_yes_no_edit(flag, "hayır değil, sıkışıyor arada").value != "no"


def test_a_yes_edit_stays_a_yes() -> None:
    assert read_yes_no_edit(MEDS_N, "evet minoset iciyom").value == "yes"


# --------------------------------------------------------------------------- minors


@pytest.mark.parametrize("text", ["yok bildigim kadariyla", "yok, bildiğim kadarıyla"])  # P8, live: a firm no
def test_a_no_with_as_far_as_i_know_is_a_checked_hedged_no(text: str) -> None:
    got = understand(ALLERGIES_D, text, lexicon=LEX).candidates
    assert [(c.value, c.confidence, c.hedged, c.end_check) for c in got] == [("no", N, True, True)]


def test_yok_bilmiyom_alerjim_stays_the_signed_r15_reading() -> None:
    # The review asks for a checked no here; sim review r15 m4 (test_r15_reader, test_understand) pins
    # "yok bilmeyrum alerji" as unknown, checked. Left as it is (reported): the patient still checks it.
    got = understand(ALLERGIES_K, "yok bilmiyom alerjim", lexicon=LEX).candidates  # P5
    assert [(c.value, c.confidence, c.end_check) for c in got] == [("unknown", N, True)]


def test_a_bare_not_knowing_stays_unknown() -> None:
    assert [v for v, _ in read(ALLERGIES_K, "bilmiyorum")] == ["unknown"]


@pytest.mark.parametrize("text", ["dedim ya bi ay buçuk oldu", "bir ay buçuk"])  # P5, live: 1 ay
def test_bucuk_after_the_unit_adds_a_half(text: str) -> None:
    reading = understand(ONSET, text)
    assert reading.duration is not None and reading.duration.amount == 1.5, reading
    got = reading.candidates
    assert [c.value for c in got] == ["months"], got
    # As "bir buçuk ay" (test_understand pins it): a half amount is no whole onset_amount, never "1 ay".
    assert dict(got[0].related).get("onset_amount") is None, got


def test_simdi_before_a_said_word_is_no_list_entry() -> None:
    kept = strip_said_words("simdi dedim ya, tansiyon ilaci ile aspirin")  # P5, live: "şimdi" a medicine
    assert kept == "tansiyon ilaci ile aspirin", kept
