"""Simulation round 25 (rules only): the reply reader. Each case replays a quoted reply of the round-25
transcripts (scratchpad sim/runs-r25.json), typed as the patient typed it, against the real packs.

- U1: a two-part red-flag question ("Çocuğunuz … daha az çiş yapıyor mu, ya da ağzı çok kuru …?"): a reply
  that affirms one part with that part's own words ("bugün az yaptı") is a checked yes, never a "no"; a
  reply that denies both parts is a checked no. No word outside the signed question is read.
- D1: "aslında", "artık" and "şu an" beside an insisted pain denial ("başım ağrımıyor ki aslında") never
  stop the premise denial, so owner decision 105's check is asked, never a confident "no".
- D2: "yok düşmedim ki, sadece ayağım burkuldu" to the recent-injury question: an injury verb after the
  denial is never a "no recent injury".
- D4 (reader part): "içmem, neden soruyorsunuz ki" keeps the answer next to the "why" intent.
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.understand import PREMISE_DENIED, understand

LEX = load_lexicons()
CHILD_DEHYDRATION = term("pediatri", "child_dehydration")
CHILD_DRY_MOUTH = term("pediatri", "child_dry_mouth")
INJURY = term("ortopedi", "recent_injury")
MEDICINES = term("ortopedi", "current_medicines")
N, C = "needs_check", "confident"


def read(item, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


# --------------------------------------------------------------------------- U1


@pytest.mark.parametrize(
    ("item", "text"),
    # Pack revision 31 (decision 134, L1 option b): the question is split; the dry mouth is its own item.
    [
        (CHILD_DEHYDRATION, "bugün az yaptı"),
        (CHILD_DEHYDRATION, "az çiş yapıyor"),
        (CHILD_DEHYDRATION, "çişi azaldı"),
        (CHILD_DRY_MOUTH, "ağzı kurumuş"),
        (CHILD_DEHYDRATION, "bugun az yapti"),
    ],
)
def test_u1_one_affirmed_part_of_an_either_or_red_flag_is_a_checked_yes(item, text: str) -> None:
    assert read(item, text) == [("yes", N)], text


@pytest.mark.parametrize("text", ["çişi normal, ağzı kuru değil", "cisi normal agzi kuru degil"])
def test_u1_both_parts_denied_is_never_a_yes_and_asked_again(text: str) -> None:
    # Kit 3f.1 (#271 item 4, MED-DIRECTOR 8009805138: "pin the new reading or restore the no, either is
    # acceptable"): since kit 3f the two-part denial gives no reading, so the question is asked again. A
    # denial asked again never lowers triage; it must never become a yes.
    assert read(CHILD_DEHYDRATION, text) in ([], [("no", N)]), text


@pytest.mark.parametrize(
    "text",
    [
        "çişi normal, ağzı da ıslak",  # "ıslak" (revision 24 W5) denies the dry mouth: a no, never a yes
        "az yapmıyor",
        "çocuğum her zamanki gibi",
        "çişi az mı acaba?",
        "bilmiyorum az mı yaptı",
    ],
)
def test_u1_never_a_yes_without_an_affirmed_part(text: str) -> None:
    assert ("yes", N) not in read(CHILD_DEHYDRATION, text) and ("yes", C) not in read(CHILD_DEHYDRATION, text)


def test_u1_the_plain_replies_read_as_before() -> None:
    assert read(CHILD_DEHYDRATION, "evet bugün az çiş yaptı") == [("yes", N)]
    assert read(CHILD_DEHYDRATION, "hayır") == [("no", N)]


# --------------------------------------------------------------------------- D1


@pytest.mark.parametrize(
    "item_id", ["aura_present", "ha_progressive", "ha_valsalva", "ha_positional", "pain_score"]
)
@pytest.mark.parametrize(
    "text",
    [
        "başım ağrımıyor ki aslında",
        "basim agrimiyor ki aslinda",
        "başım ağrımıyor ki artık",
        "başım ağrımıyor ki şu an",
    ],
)
def test_d1_now_words_never_stop_the_premise_denial(item_id: str, text: str) -> None:
    got = understand(term("noroloji", item_id), text, lexicon=LEX)
    assert got.intent == PREMISE_DENIED and not got.candidates, (item_id, text, got)


def test_d1_the_denial_without_the_now_word_is_unchanged() -> None:
    assert (
        understand(term("noroloji", "aura_present"), "başım ağrımıyor ki", lexicon=LEX).intent
        == PREMISE_DENIED
    )


# --------------------------------------------------------------------------- D2


@pytest.mark.parametrize(
    "text",
    [
        "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım",
        "yok düşmedim ki, sadece ayağım burkuldu",
        "düşmedim, ayağım burkuldu",
        "hayır, ayağım incindi",
        "düşmedim ama maçta sakatlandım",
        "yok düşmedim, kapıya çarptım",
    ],
)
def test_d2_an_injury_verb_after_the_denial_is_never_no_recent_injury(text: str) -> None:
    assert all(v != "no" for v, _ in read(INJURY, text)), text


@pytest.mark.parametrize("text", ["yok düşmedim", "hayır", "yok burkulmadı da düşmedi de"])
def test_d2_a_plain_denial_is_still_a_no(text: str) -> None:
    assert [v for v, _ in read(INJURY, text)] == ["no"], text


def test_d2_the_injury_verbs_read_as_an_injury_signed_in_revision_24() -> None:
    text = "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım"
    assert read(INJURY, text) == [("yes", N)]


# --------------------------------------------------------------------------- D4 (reader part)


@pytest.mark.parametrize("text", ["icmem, neden soruyorsunuz ki", "içmem, neden soruyorsunuz"])
def test_d4_an_answer_beside_why_is_kept(text: str) -> None:
    got = understand(MEDICINES, text, lexicon=LEX)
    assert got.intent == "why_asked"
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", N)]


def test_d4_the_bare_aorist_denial_of_taking_medicines_is_a_checked_no() -> None:
    assert read(MEDICINES, "içmem") == [("no", N)]


@pytest.mark.parametrize(
    ("text", "rest"),
    [
        ("evet yanıyo, kanser mi bu yoksa?", "evet yanıyo"),
        ("yok, bu ciddi mi?", "yok"),
        ("bu ciddi mi?", ""),
        ("kanser mi bu? evet yanıyo", "evet yanıyo"),
    ],
)
def test_d4_the_answer_part_leaves_out_the_asked_pieces(text: str, rest: str) -> None:
    from onvizit_protocols.dialogue import answer_part

    assert answer_part(text) == rest
