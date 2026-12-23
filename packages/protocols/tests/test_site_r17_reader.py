"""On-site round 17 (style patients: slang, off-topic, angry, elderly, "historian"; every reply sent
through ``/answers/{id}/interpret`` before the intended tap): of 458 replies, 11 MISREADs, all by the
deterministic reader. Each is read here through the route's deterministic lanes (``site_r17_lanes``),
with the outcome the patient meant.

- Slang denials ("olmaz öyle şey" ×2): a checked "no", never the "yes" its "öyle" was read as; so are
  "öyle şey olmaz", "yok öyle bir şey", "hiç olmadı", "katiyen", "asla", "yok canım", "ne gezer".
- A question put back to the staff («Önceki raporlarım nerede, sizin sistemde yok mu?», "… kim
  bakacak?", a trailing "?"): a side question, never an answer.
- A narrative about something else with a stray "var" / "yok" / "doğru" («dün bizim sokakta düğün
  vardı», «o zaman da çalışmıyordu doğru dürüst»): off topic, never an answer.
- The last explicit polarity wins («… gözlük numaram değişti sadece. Hayır, bulanıklık yok.» is a no).

When in doubt the reader gives nothing (the booth asks again), never a guess; a red flag never gets a
yes or a no from such a reply (``test_unclear_replies_never_answer_a_red_flag``). The site report quotes
six of the eleven replies word for word (``SITE``); the other five are only described ("off-topic /
historian sentences with a stray 'yok', 'değişti' or 'doğru'", "a question back to staff ('… yok mu?',
'… kim bakacak?')"), and ``PATTERN`` holds one reply of each described kind.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from site_r17_lanes import lanes, values
from test_r9_reader import REG, term

from onvizit_protocols import dialogue
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.understand import (
    _last_polarity,
    off_topic_narrative,
    slang_denial,
    understand,
    yes_no_reply,
)

LEX = load_lexicons()
FEVER = term("dahiliye", "fever_present")
COUGH = term("dahiliye", "cough_present")
VISION = term("noroloji", "vision_change")
RED_EYE = term("goz_hastaliklari", "painful_red_eye_vision")  # a red flag
WEAKNESS = term("noroloji", "sudden_one_side_weakness")  # a red flag
#: "Bu baş ağrısı, daha önce bildiğiniz baş ağrılarınızdan farklı mı?": the site's "doğru dürüst" yes.
PATTERN_CHANGE = term("noroloji", "ha_pattern_change")
ITEMS = {"fever": FEVER, "cough": COUGH, "vision": VISION, "red_eye": RED_EYE, "pattern": PATTERN_CHANGE}
NO = ("answer", ["no"])
CHECKED_NO = ("answer", (("no", "needs_check"),))

GOZLUK = "Altı ay önce gözlüğümü yeniletmiştim, gözlük numaram değişti sadece. Hayır, bulanıklık yok."

#: The replies the site report quotes, with the item kind they were asked about and what was meant.
SITE = [
    ("s1", "olmaz öyle şey", tuple(ITEMS), NO),
    ("s2", "Olmaz öyle şey.", tuple(ITEMS), NO),
    ("s3", "Önceki raporlarım nerede, sizin sistemde yok mu?", tuple(ITEMS), ("side_question", [])),
    ("s4", "dün bizim sokakta düğün vardı", tuple(ITEMS), ("off_topic", [])),
    ("s5", "o zaman da çalışmıyordu doğru dürüst", tuple(ITEMS), ("off_topic", [])),
    ("s6", GOZLUK, ("vision", "red_eye", "pattern"), NO),
]
#: One reply of each kind the report describes without quoting it.
PATTERN = [
    ("p7", "Geçen sefer de sordular, sizde kayıt yok mu?", tuple(ITEMS), ("side_question", [])),
    ("p8", "Doktor bey geçen sefer bakmıştı, şimdi kim bakacak?", tuple(ITEMS), ("side_question", [])),
    ("p9", "o zaman doktor doğru dürüst bakmadı", tuple(ITEMS), ("off_topic", [])),
    # A stray "değişti": the glasses changed, not the eyes; asked again.
    ("p10", "gözlük numaram değişti sadece", ("vision", "red_eye", "pattern"), ("none", [])),
    # A slang denial beside a yes says both: asked again, never the keyword reader's "no".
    ("p11", "olmaz öyle şey, çok öksürüyorum", ("cough",), ("abstain:mixed_parts", [])),
]


@pytest.mark.parametrize(
    ("case", "text", "kinds", "meant"), SITE + PATTERN, ids=[c[0] for c in SITE + PATTERN]
)
def test_site_r17_misreads(case: str, text: str, kinds: tuple[str, ...], meant: Any) -> None:
    for kind in kinds:
        outcome, found = lanes(ITEMS[kind], text, LEX)
        assert (outcome, [v for v, _ in found]) == meant, (case, kind, text)
        if ITEMS[kind].red_flag:
            assert all(c == "needs_check" for _, c in found)


@pytest.mark.parametrize(
    "text",
    [
        "olmaz",
        "olmaz öyle şey",
        "öyle şey olmaz",
        "öyle bir şey olmaz",
        "yok öyle bir şey",
        "yok öyle şey",
        "hiç olmadı",  # the reader's own no words: as before
        "hiç olmadı öyle bir şey",
        "katiyen",
        "asla",
        "yok canım",
        "yok yahu",
        "ne gezer",
        "olmaz öyle şey, hiç olmadı",
    ],
)
def test_colloquial_denials_are_a_checked_no(text: str) -> None:
    for item in (FEVER, COUGH, VISION, RED_EYE):
        outcome, found = lanes(item, text, LEX)
        assert (outcome, [v for v, _ in found]) == NO, (item.item_id, text)
        if item.red_flag:
            assert found == (("no", "needs_check"),), (item.item_id, text)  # a red flag's no is checked


def test_a_bare_denial_closes_a_told_list_check_and_why_stays_an_intent() -> None:
    assert yes_no_reply("olmaz öyle şey") == "no"
    assert yes_no_reply("yok öyle bir şey") == "no"
    # "ne alakası var" asks why (the booth gives the reason, then the same question): never a denial.
    for item in (FEVER, RED_EYE):
        assert lanes(item, "ne alakası var", LEX) == ("why_asked", ())
    # "olur mu öyle şey" stays the side question it was.
    assert lanes(FEVER, "olur mu öyle şey", LEX)[0] == "side_question"
    assert not slang_denial("öyle bir şey")  # no negation: no answer of its own


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("Önceki raporlarım nerede, sizin sistemde yok mu?", "doctor"),
        ("Önceki raporlarım nerede sizin sistemde yok mu", "doctor"),
        ("Geçen sefer de sordular, sizde kayıt yok mu?", "doctor"),
        ("kim bakacak bana?", "wait"),
        ("Doktor bey geçen sefer bakmıştı, şimdi kim bakacak?", "wait"),
    ],
)
def test_a_question_back_to_the_staff_is_a_side_question(text: str, topic: str) -> None:
    assert (dialogue.side_question(text) or dialogue.question_back(text)) == topic
    for item in ITEMS.values():
        assert values(item, text, LEX) == [], (item.item_id, text)


def test_a_question_back_keeps_the_answer_said_beside_it() -> None:
    # Sim review r25 D4: the answer in a piece of its own is kept, checked.
    assert lanes(COUGH, "evet öksürüyorum, sizin sistemde yok mu?", LEX) == (
        "side_question",
        (("yes", "needs_check"),),
    )
    assert dialogue.question_back("evet var") is None
    assert dialogue.question_back("kim bilir") is None


@pytest.mark.parametrize(
    "text",
    [
        "dün bizim sokakta düğün vardı",
        "o zaman da çalışmıyordu doğru dürüst",
        "o zaman doktor doğru dürüst bakmadı",
    ],
)
def test_a_narrative_about_something_else_is_off_topic(text: str) -> None:
    for item in ITEMS.values():
        assert off_topic_narrative(item, text), (item.item_id, text)
        assert lanes(item, text, LEX) == ("off_topic", ())
        assert [u.value for u in understand(item, text, (), LEX).candidates if u.value != "unknown"] == []


@pytest.mark.parametrize(
    ("text", "item", "meant"),
    [
        # The answer slot: the polarity alone with time or degree words, or opening a clause.
        ("dün akşam vardı", FEVER, ["yes"]),
        ("geçen hafta biraz vardı", COUGH, ["yes"]),
        ("evet, dün bizim sokakta düğün vardı", FEVER, ["yes"]),
        ("Hayır.", RED_EYE, ["no"]),
        # The patient's own words, a relative's, or a number: never a narrative about something else.
        ("annemde vardı", FEVER, []),
        ("dün gece 38 derece vardı", FEVER, ["yes"]),
    ],
)
def test_the_answer_slot_is_read_as_before(text: str, item: Any, meant: list[str]) -> None:
    assert not off_topic_narrative(item, text)
    assert values(item, text, LEX) == meant


def test_the_last_explicit_polarity_wins_unless_the_item_is_affirmed_before_it() -> None:
    assert values(VISION, GOZLUK, LEX) == ["no"]
    assert _last_polarity(VISION, GOZLUK, (), LEX) == "no"
    # Said both of the item itself: the rule takes no side.
    assert _last_polarity(VISION, "Gözlerim bulanık görüyor. Hayır, bulanıklık yok.", (), LEX) is None
    assert lanes(VISION, "Gözlük numaram değişti. Evet, bulanıklık var.", LEX)[1][0][0] == "yes"
    # "Hayır, bulanıklık yok" names nothing of fever: never a no to it.
    assert "no" not in values(FEVER, "Geçen ay ateşim vardı, ilaçla geçti. Hayır, bulanıklık yok.", LEX)


# --------------------------------------------------------------------------- the sweep

SWEEP = Path(__file__).parent / "data" / "site_r17_sweep.json"
#: The readings of the corpus that the round-17 rules change on purpose (reviewed one by one).
CHANGED: dict[str, str] = json.loads((Path(__file__).parent / "data" / "site_r17_changed.json").read_text())


def test_sweep_no_other_reading_of_the_reader_test_corpus_changes() -> None:
    """Every reply-like string of the reader tests (``test_r*_reader``, ``test_understand*``,
    ``test_dialogue``, ``test_answer_support``), read on four items (fever, cough, vision change, the
    painful red eye flag) as the reader before round 17 read it (``data/site_r17_sweep.json``): the same
    outcome and values, except the readings listed in ``data/site_r17_changed.json`` with the reason."""
    before = json.loads(SWEEP.read_text())
    changed = []
    for text, by_item in before.items():
        for key, (outcome, found) in by_item.items():
            dept, item_id = key.split("/")
            now = lanes(term(dept, item_id), text, LEX)
            if [now[0], [list(x) for x in now[1]]] != [outcome, found] and f"{key} {text}" not in CHANGED:
                changed.append((key, text, (outcome, found), now))
    assert changed == []


# --------------------------------------------------------------------------- never a guess

RED_FLAGS = sorted(
    (d.code, i)
    for d in REG.departments()
    for i, it in REG.pack(d.code).items.items()
    if it.kind == "yes_no" and it.red_flag
)
_STRAY = ["vardı", "yoktu", "yok", "var", "doğru", "değişti", "olmadı", "doğru dürüst değildi"]
_ELSEWHERE = [
    "dün bizim sokakta düğün",
    "geçen sene otobüs seferleri",
    "o zamanlar mahallede bakkal",
    "eskiden burada park",
    "televizyonda dizi",
    "komşunun arabası",
]
_ASKED = ["sizin sistemde yok mu?", "kim bakacak?", "raporlarım nerede?", "bu kayıtlarda var mı?"]


@st.composite
def unclear_replies(draw: Any) -> str:
    kind = draw(st.sampled_from(["narrative", "question", "slang_and_yes"]))
    if kind == "narrative":
        return f"{draw(st.sampled_from(_ELSEWHERE))} {draw(st.sampled_from(_STRAY))}"
    if kind == "question":
        return f"{draw(st.sampled_from(_ELSEWHERE))}, {draw(st.sampled_from(_ASKED))}"
    return f"olmaz öyle şey, {draw(st.sampled_from(['evet var', 'oluyor tabii', 'var tabii']))}"


@settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.sampled_from(RED_FLAGS), unclear_replies())
def test_unclear_replies_never_answer_a_red_flag(flag: tuple[str, str], text: str) -> None:
    """A reply that is no answer (a narrative about something else, a question back to the staff, a slang
    denial beside a yes) never gives a red flag a yes or a no: the booth asks again and the flag stays
    unanswered ("Bilmiyorum" / unknown at the end, as before). No red-flag reading is ever confident."""
    item = term(*flag)
    outcome, found = lanes(item, text, LEX)
    assert [v for v, _ in found if v in ("yes", "no")] == [], (flag, text, outcome, found)
    assert all(c == "needs_check" for _, c in found)


def test_red_flag_question_abstention_is_kept() -> None:
    # Sim review r7 R7-C1: "felç mi bu?" only asks whether it is the flag: the reader's abstention, never
    # the side line of a question put back to the staff.
    assert lanes(WEAKNESS, "felç mi bu?", LEX)[0] == understand_outcome(WEAKNESS, "felç mi bu?")


def understand_outcome(item: Any, text: str) -> str:
    got = understand(item, text, (), LEX)
    return f"abstain:{got.abstain}" if got.abstain else (got.intent or "answer")
