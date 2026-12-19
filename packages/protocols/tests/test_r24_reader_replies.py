"""Simulation round 24 (rules only): the reply reader. Each case replays a quoted reply of the round-24
transcripts, typed as the patient typed it, against the real packs and decision tables.

- R1: "bacaklarım şiş" (the adjective, no verb) is a checked yes to the leg-swelling question; "şiş
  değil" stays a no. "onu dedim ya başta. bacaklarım şiş işte" is read from the words after the
  said-word when they answer; a said-word with nothing that answers stays ``said_before`` (the booth
  asks again with the signed clarify wording). The told-check fallback (``told_own``) finds the
  two-word cue "bacaklarım şişti" in the story.
- Fever told with "not measured" (S3, part of F4): "ateşi de var gibi ölçmedik" is a told fever (story
  and reply), and "ölçmedik" to a fever question is never a "no": unknown, checked. "ateşi yok, ölçtük"
  stays a no.
"""

from __future__ import annotations

import pytest
from test_r9_reader import term
from test_r22_story import reply_items, told_story

from onvizit_protocols.item_mentions import told_own
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.understand import understand

LEX = load_lexicons()
LEGS = term("kardiyoloji", "leg_swelling")
FEVER = term("dahiliye", "fever_present")
FEVER_URO = term("uroloji", "fever_present")
CHILD_FEVER = term("pediatri", "child_fever")
STIFF_NECK = term("enfeksiyon_hastaliklari", "fever_stiff_neck")
N, C = "needs_check", "confident"


def read(item, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


def abstain(item, text: str) -> object:
    return understand(item, text, lexicon=LEX).abstain


# --------------------------------------------------------------------------- R1


@pytest.mark.parametrize(
    "text",
    [
        "bacaklarim sis",
        "bacaklarım şiş",
        "bacaklarim sis iste",
        "ayaklarim sis",
        "şiş",
        "evet şiş",
        "bacaklarım şişik",
    ],
)
def test_r1_the_swollen_adjective_is_a_checked_yes(text: str) -> None:
    got = read(LEGS, text)
    assert got and got[0][0] == "yes", (text, got)
    if text != "evet şiş":
        assert got == [("yes", N)], (text, got)


@pytest.mark.parametrize("text", ["bacaklarım şiş değil", "şiş değil", "yok şiş değil"])
def test_r1_a_denied_swelling_stays_no(text: str) -> None:
    assert [v for v, _ in read(LEGS, text)] == ["no"], text


@pytest.mark.parametrize("text", ["bacaklarım şiş mi bilmiyorum", "babamın bacakları şiş"])
def test_r1_a_question_or_someone_elses_legs_is_no_yes(text: str) -> None:
    assert ("yes", N) not in read(LEGS, text) and ("yes", C) not in read(LEGS, text), text


@pytest.mark.parametrize(
    "text",
    [
        "onu dedim ya basta. bacaklarim sis iste",  # P7, live: the same question again
        "dedim ya bacaklarim sis",
        "dedim ya, şiş",
        "az önce söyledim ya bacaklarım şiş",
    ],
)
def test_r1_said_before_with_an_answer_reads_the_answer(text: str) -> None:
    got = understand(LEGS, text, lexicon=LEX)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)], (text, got)
    assert got.abstain is None


@pytest.mark.parametrize("text", ["onu dedim ya basta", "dedim ya basta", "merdivende oluyo dedim ya"])
def test_r1_said_before_with_no_answer_still_abstains(text: str) -> None:
    got = understand(LEGS, text, lexicon=LEX)
    assert not got.candidates and got.abstain == "said_before", (text, got)


def test_r1_said_before_never_reads_a_red_flag_no() -> None:
    flag = term("gogus_hastaliklari", "breathless_at_rest")
    got = understand(flag, "dedim ya yok öyle bir şey", lexicon=LEX)
    assert ("no", C) not in [(c.value, c.confidence) for c in got.candidates]


@pytest.mark.parametrize(
    "clause", ["bacaklarim sisti kizim", "bacaklarim sisti", "bacaklarım şiş", "bi de bacaklarim sisti"]
)
def test_r1_the_told_check_finds_the_limb_swelling_in_the_story(clause: str) -> None:
    from test_r9_reader import REG

    from onvizit_protocols.answer_support import item_terms

    pack = REG.pack("kardiyoloji")
    others = [
        item_terms(pack, i) for i, it in pack.items.items() if it.kind == "yes_no" and i != "leg_swelling"
    ]
    assert told_own(LEGS, clause, others), clause


@pytest.mark.parametrize("clause", ["bacaklarim sismiyor", "tek bacagim sisti", "babamin bacaklari sisti"])
def test_r1_the_told_check_finds_no_leg_swelling_in_other_words(clause: str) -> None:
    from test_r9_reader import REG

    from onvizit_protocols.answer_support import item_terms

    pack = REG.pack("kardiyoloji")
    others = [
        item_terms(pack, i) for i, it in pack.items.items() if it.kind == "yes_no" and i != "leg_swelling"
    ]
    assert not told_own(LEGS, clause, others), clause


# --------------------------------------------------------------------------- fever, not measured

P1 = "sekeri var. atesi de var gibi olcmedik, cisi de az yapiyo"
P1_STORY = "dedem icin yaziyom 84 yasinda. dun gecedenberi bizi tanimiyo sacma sacma konusuyo"


def test_fever_the_p1_reply_tells_the_fever() -> None:
    found = reply_items("dahiliye", P1_STORY, "chronic_illness", P1)
    assert found.get("fever_present") == "yes", found


@pytest.mark.parametrize(
    "text",
    [
        "atesi de var gibi olcmedik",
        "atesi var gibi olcmedik",
        "ateşi var ama ölçmedik",
        "ateşi var ölçemedik",
    ],
)
def test_fever_not_measured_is_no_denial_in_a_reply(text: str) -> None:
    assert reply_items("dahiliye", P1_STORY, "chronic_illness", text).get("fever_present") == "yes", text


@pytest.mark.parametrize(
    "text",
    ["ateşim var gibi ölçmedim", "ateşim var galiba termometreyle bakmadık", "ateşim var ölçmedim ama"],
)
def test_fever_not_measured_is_no_denial_in_the_story(text: str) -> None:
    assert told_story("dahiliye", [text], pediatric=False).get("fever_present") == "yes", text


@pytest.mark.parametrize("text", ["ateşim yok, ölçtük", "ateşim yok"])
def test_fever_a_denied_fever_stays_a_told_no(text: str) -> None:
    assert told_story("dahiliye", [text], pediatric=False).get("fever_present") == "no", text


@pytest.mark.parametrize("item", [FEVER, FEVER_URO, CHILD_FEVER, STIFF_NECK], ids=lambda t: t.item_id)
@pytest.mark.parametrize(
    "text",
    [
        "ölçmedik",
        "olcmedim",
        "derece koymadık",
        "termometreyle bakmadık ama sıcak",
        "sıcak gibi ama ölçmedim",
        "ölçemedik ki",
    ],
)
def test_fever_not_measured_is_never_a_no(item, text: str) -> None:
    got = read(item, text)
    assert all(v != "no" for v, _ in got), (item.item_id, text, got)


@pytest.mark.parametrize("item", [FEVER, FEVER_URO], ids=lambda t: t.item_id)
@pytest.mark.parametrize("text", ["ölçmedik", "derece koymadık"])
def test_fever_not_measured_alone_is_a_checked_unknown(item, text: str) -> None:
    assert read(item, text) == [("unknown", N)], text


@pytest.mark.parametrize("item", [FEVER, FEVER_URO, CHILD_FEVER], ids=lambda t: t.item_id)
@pytest.mark.parametrize(
    "text", ["ateşi var gibi ölçmedik", "atesi de var gibi olcmedik", "ateşi var ama ölçmedik"]
)
def test_fever_with_not_measured_is_a_checked_yes(item, text: str) -> None:
    assert read(item, text) == [("yes", N)], (item.item_id, text)


@pytest.mark.parametrize("item", [FEVER, FEVER_URO], ids=lambda t: t.item_id)
def test_fever_a_no_with_not_measured_is_checked(item) -> None:
    got = read(item, "ateşim yok ölçmedim ama")
    assert got and all(c == N for _, c in got), got


@pytest.mark.parametrize("item", [FEVER, FEVER_URO], ids=lambda t: t.item_id)
@pytest.mark.parametrize("text", ["ateşi yok, ölçtük", "yok", "yok ölçtük normal", "hayır"])
def test_fever_a_plain_no_is_unchanged(item, text: str) -> None:
    assert [v for v, _ in read(item, text)] == ["no"], text


def test_fever_the_antipyretic_item_is_untouched() -> None:
    given = term("pediatri", "antipyretic_given")
    assert [v for v, _ in read(given, "vermedik")] == ["no"]
