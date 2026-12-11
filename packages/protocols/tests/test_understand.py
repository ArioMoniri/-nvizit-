"""Deterministic answer understanding before the model (regression: "6 gunderu var" to "ne zaman
başladı?" was not understood while the GPU was cold; "ne alakası var" was read as "yes")."""

from __future__ import annotations

from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.understand import (
    detect_intent,
    edit_distance,
    onset_buckets,
    parse_duration,
    tokens,
    understand,
    yes_no_reply,
)

REG = PackRegistry.load(Path(__file__).resolve().parents[3] / "content" / "packs")
PACK = REG.pack("dahiliye")
LOCS = [REG.localized("dahiliye", lang) for lang in ("tr", "en", "ar", "ru")]
ITEMS = {
    i: item_terms(PACK, i, LOCS)
    for i in ("onset", "onset_unit", "onset_amount", "severity", "weight_kg", "height_cm", "allergies", "sex")
}
PAIN = ItemTerms("abdominal_pain", "yes_no", labels=("Karın ağrısı", "Abdominal pain"))
FATIGUE = ItemTerms("fatigue", "yes_no", labels=("Yorgunluk", "Fatigue"))
RED = ItemTerms("syncope", "yes_no", labels=("Bayılma",), red_flag=True)
C, N = "confident", "needs_check"


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


# --------------------------------------------------------------------------- onset (single choice)

ONSET_CASES = [
    # the live failure: a typo after a number of days
    ("6 gunderu var", [("few_days", N)]),
    ("6 gündür var", [("few_days", C)]),
    ("3 gündür", [("few_days", C)]),
    ("3 gundur", [("few_days", C)]),
    ("3 GÜNDÜR", [("few_days", C)]),
    ("3 gundr", [("few_days", N)]),
    ("iki gündür", [("few_days", C)]),
    ("iki haftadir", [("weeks", C)]),
    ("iki haftadır", [("weeks", C)]),
    ("2 haftdir", [("weeks", N)]),
    ("dunden beri", [("few_days", C)]),
    ("dünden beri", [("few_days", C)]),
    ("dün akşam başladı", [("few_days", C)]),
    ("evvelsi gün", [("few_days", C)]),
    ("gecen ay", [("months", C)]),
    ("geçen hafta", [("weeks", C)]),
    ("geçen yıl başladı", [("months", C)]),
    ("gecen sene", [("months", C)]),
    ("bu sabah basladi", [("today", C)]),
    ("bu sabahtan beri", [("today", C)]),
    ("bugün", [("today", C)]),
    ("bugun", [("today", C)]),
    ("3 saattir", [("today", C)]),
    ("yarım saat önce", [("today", C)]),
    ("1 hafta oldu", [("weeks", N)]),  # exactly 7 days: boundary
    ("bir haftadır", [("weeks", N)]),
    ("yaklasik 10 gun", [("weeks", C)]),
    ("yaklaşık on gündür", [("weeks", C)]),
    ("bir buçuk ay", [("months", C)]),
    ("bir bucuk aydir", [("months", C)]),
    ("4 haftadir", [("months", N)]),  # exactly 28 days: boundary
    ("3 aydır", [("months", C)]),
    ("aylardir", [("months", C)]),
    ("yıllardır", [("months", C)]),
    ("2 yildir", [("months", C)]),
    ("5 senedir", [("months", C)]),
    ("günlerdir", [("few_days", C)]),
    ("birkac gun once", [("few_days", C)]),  # the option text, folded
    ("Birkaç gün önce", [("few_days", C)]),
    ("birkac gun", [("few_days", C)]),
    ("birkac hafta once", [("weeks", C)]),
    ("birkac aydir", [("months", C)]),
    ("1-2 hafta", [("weeks", N)]),
    ("iki üç gündür", [("few_days", N)]),
    ("6-7 gündür", [("few_days", N), ("weeks", N)]),  # spans two buckets: the patient chooses
    ("1 hafta 2 gün", [("weeks", C)]),
    ("48 saattir", [("few_days", N)]),
    # en / ru / ar
    ("for 3 days", [("few_days", C)]),
    ("3 days ago", [("few_days", C)]),
    ("since yesterday", [("few_days", C)]),
    ("two weeks", [("weeks", C)]),
    ("a week ago", [("weeks", N)]),
    ("a few months", [("months", C)]),
    ("this morning", [("today", C)]),
    ("3 дня", [("few_days", C)]),
    ("три недели", [("weeks", C)]),
    ("вчера", [("few_days", C)]),
    ("полтора месяца", [("months", C)]),
    ("two and a half weeks", [("weeks", C)]),
    ("три с половиной дня", [("few_days", C)]),
    ("half an hour ago", [("today", C)]),
    ("a couple of days", [("few_days", C)]),
    ("her gün oluyor", []),  # how often, not since when
    ("haftada bir", []),
    ("منذ ثلاثة أيام", [("few_days", C)]),
    ("منذ يومين", [("few_days", C)]),
    ("منذ اسبوعين", [("weeks", C)]),
    ("منذ ٣ أيام", [("few_days", C)]),
    ("امس", [("few_days", C)]),
    # nothing stated: left to the model or asked again
    ("basim agriyo", []),
    ("bilmem ki", [("unknown", C)]),  # offered where the question allows unknown
]


@pytest.mark.parametrize(("text", "expected"), ONSET_CASES)
def test_onset(text, expected):
    assert read(ITEMS["onset"], text) == expected


def test_onset_table_is_large_enough():
    assert len(ONSET_CASES) >= 60


@pytest.mark.parametrize(
    ("text", "related"),
    [
        ("6 gunderu var", (("onset_unit", "gun"), ("onset_amount", 6))),
        ("iki haftadır", (("onset_unit", "hafta"), ("onset_amount", 2))),
        ("geçen ay", (("onset_unit", "ay"), ("onset_amount", 1))),
        ("dünden beri", (("onset_unit", "gun"), ("onset_amount", 1))),
        ("birkaç aydır", (("onset_unit", "ay"),)),
        ("bir buçuk ay", (("onset_unit", "ay"),)),
        ("3 saattir", ()),
        ("6-7 gündür", ()),
    ],
)
def test_onset_carries_amount_and_unit_as_candidates(text, related):
    (first, *_) = understand(ITEMS["onset"], text).candidates
    assert first.related == related


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        ("onset_unit", "6 gunderu", [("gun", N)]),
        ("onset_unit", "haftalardır", [("hafta", C)]),
        ("onset_unit", "gün", [("gun", C)]),
        ("onset_unit", "aylar", [("ay", C)]),
        ("onset_unit", "yil", [("yil", C)]),
        ("onset_unit", "months", [("ay", C)]),
        ("onset_amount", "6", [(6, C)]),
        ("onset_amount", "altı", [(6, C)]),
        ("onset_amount", "6 gunderu", [(6, N)]),
        ("onset_amount", "3 hafta", [(3, N)]),
        ("severity", "8", [(8, C)]),
        ("severity", "sekiz", [(8, C)]),
        ("severity", "8 gibi", [(8, C)]),
        ("severity", "8-9 arasi", [(8, N), (9, N)]),
        ("severity", "yedi sekiz", [(7, N), (8, N)]),
        ("severity", "8/10", [(8, C)]),
        ("severity", "ondan yedi", [(7, C)]),
        ("severity", "10 üzerinden 7", [(7, C)]),
        ("severity", "seven out of 10", [(7, C)]),
        ("severity", "15", []),  # out of the 0-10 scale
        ("severity", "bilmiyorum", [("unknown", C)]),
        ("weight_kg", "75 kilo", [(75, C)]),
        ("weight_kg", "yetmiş beş kg", [(75, C)]),
        ("weight_kg", "75 buçuk", [(75.5, C)]),
        ("height_cm", "170", [(170, C)]),
        ("height_cm", "1.70", [(170, N)]),
        ("height_cm", "1,70 m", [(170, N)]),
        ("height_cm", "bir yetmiş", [(170, N)]),
        ("height_cm", "yüz yetmiş santim", [(170, C)]),
        ("height_cm", "one hundred and seventy", [(170, C)]),
        ("weight_kg", "семьдесят пять", [(75, C)]),
        ("weight_kg", "yetmis bes kilo civari", [(75, C)]),
        ("sex", "kadin", [("kadin", C)]),
        ("sex", "erkeg", [("erkek", N)]),
    ],
)
def test_other_items(item, text, expected):
    assert read(ITEMS[item], text) == expected


# --------------------------------------------------------------------------- yes / no / unknown

YES_NO_CASES = [
    ("evet", "yes", C),
    ("Evet", "yes", C),
    ("evt", "yes", C),
    ("evett", "yes", N),
    ("he", "yes", C),
    ("hı hı", "yes", C),
    ("var", "yes", C),
    ("aynen", "yes", C),
    ("yes", "yes", C),
    ("да", "yes", C),
    ("نعم", "yes", C),
    ("hayir", "no", C),
    ("hayır", "no", C),
    ("hayr", "no", C),
    ("yok", "no", C),
    ("yoq", "no", C),
    ("agrim yok", "no", C),
    ("karnım ağrımıyor", "no", C),
    ("hiç olmadı", "no", C),
    ("no", "no", C),
    ("нет", "no", C),
    ("لا", "no", C),
    ("bilmiyorum", "unknown", C),
    ("bilmiyom", "unknown", C),
    ("emin degilim", "unknown", C),
    ("emin değilim", "unknown", C),
    ("olabilir", "unknown", C),
    ("I don't know", "unknown", C),
    ("не знаю", "unknown", C),
    ("لا اعرف", "unknown", C),
]


@pytest.mark.parametrize(("text", "value", "confidence"), YES_NO_CASES)
def test_yes_no(text, value, confidence):
    assert read(PAIN, text) == [(value, confidence)]


@pytest.mark.parametrize("text", ["evet ama yok", "hmm", "karnım", "hi"])
def test_yes_no_needs_a_clear_single_polarity(text):
    assert read(PAIN, text) == []


# Slang and colloquial yes/no, ASCII spellings included (regression: "he" to a "doğru mu?" read-back was
# stored as the free-text answer).
SLANG_YES = ["he", "hee", "heee", "hı", "hıhı", "hı hı", "aynen", "tamam", "evt", "eveet", "yes", "doğru",
             "dogru", "öyle", "oyle"]  # fmt: skip
SLANG_NO = ["yok", "yoo", "hayır", "hayir", "yo", "değil", "degil"]


@pytest.mark.parametrize("text", SLANG_YES)
def test_slang_yes(text):
    assert read(PAIN, text) == [("yes", C)]
    assert yes_no_reply(text) == "yes"


@pytest.mark.parametrize("text", SLANG_NO)
def test_slang_no(text):
    assert read(PAIN, text) == [("no", C)]
    assert yes_no_reply(text) == "no"


@pytest.mark.parametrize(
    "text",
    ["dün he dedi ama ağrıyor", "o da he diyor işte", "he is in pain", "hi", "ateş var", "basim agriyo",
     "neden soruyorsunuz", ""],
)  # fmt: skip
def test_he_inside_a_sentence_is_not_a_yes(text):
    assert yes_no_reply(text) is None
    assert ("yes", C) not in read(PAIN, text) or text == "ateş var"


def test_yes_no_reply_is_only_the_whole_reply():
    assert yes_no_reply("evet doğru") == "yes"
    assert yes_no_reply("hayır değil") == "no"
    assert yes_no_reply("bilmiyorum") == "unknown"
    assert yes_no_reply("evet ama yok") is None
    assert yes_no_reply("evet evet evet evet") is None


def test_red_flags_are_never_confident():
    assert read(RED, "evet") == [("yes", N)]
    assert read(RED, "hayır") == [("no", N)]


# --------------------------------------------------------------------------- intents

INTENT_CASES = [
    ("ne alakası var", "why_asked"),
    ("ne alakasi var", "why_asked"),
    ("ne alaka ya", "why_asked"),
    ("alakası yok", "why_asked"),
    ("neden soruyorsunuz", "why_asked"),
    ("niye soruyosun", "why_asked"),
    ("bununla ne ilgisi var", "why_asked"),
    ("hayır, ne alakası var", "why_asked"),
    ("why are you asking", "why_asked"),
    ("what does that have to do with my headache", "why_asked"),
    ("зачем вы спрашиваете", "why_asked"),
    ("ne demek", "not_understood"),
    ("ne demek bu", "not_understood"),
    ("anlamadım", "not_understood"),
    ("anlamadim", "not_understood"),
    ("anlamdim", "not_understood"),
    ("hangisi ne", "not_understood"),
    ("nasıl yani", "not_understood"),
    ("ne demek istiyorsunuz", "not_understood"),
    ("?", "not_understood"),
    ("??", "not_understood"),
    ("what do you mean", "not_understood"),
    ("не понимаю", "not_understood"),
    ("لم افهم", "not_understood"),
    ("tekrar eder misiniz", "repeat"),
    ("bir daha söyler misiniz", "repeat"),
    ("repeat", "repeat"),
    ("повторите", "repeat"),
    ("görevli", "call_staff"),
    ("gorevli gelsin", "call_staff"),
    ("yardım istiyorum", "call_staff"),
    ("I need help", "call_staff"),
    ("yoruldum", "stop"),
    ("bitirmek istiyorum", "stop"),
    ("хватит", "stop"),
]


@pytest.mark.parametrize(("text", "intent"), INTENT_CASES)
def test_intents_are_never_answers(text, intent):
    for item in (PAIN, ITEMS["onset"], ITEMS["onset_unit"], ITEMS["severity"]):
        got = understand(item, text)
        assert got.intent == intent, (item.item_id, text)
        assert got.candidates == ()


@pytest.mark.parametrize("text", ["evet", "6 gündür", "ağrım yok", "it doesn't stop at night", "yorgunum"])
def test_answers_are_not_intents(text):
    assert detect_intent(text) is None


def test_an_intent_word_that_answers_the_question_is_an_answer():
    assert detect_intent("yoruldum", FATIGUE.labels) is None


# --------------------------------------------------------------------------- building blocks


def test_folding_and_typo_distance():
    assert tokens("GÜNDÜR, İKİ ŞEY") == ["gundur", "iki", "sey"]
    assert tokens("6'dır 1,5") == ["6", "dir", "1.5"]
    assert edit_distance("gundr", "gundur") == 1
    assert edit_distance("hayri", "hayir") == 1  # neighbours swapped
    assert edit_distance("kitten", "sitting") == 3


def test_duration_amounts_and_rule():
    d = parse_duration("6 gunderu var")
    assert d is not None and (d.unit, d.amount, d.typo) == ("day", 6, True)
    d = parse_duration("bir buçuk ay")
    assert d is not None and (d.unit, d.amount) == ("month", 1.5)
    assert parse_duration("başım ağrıyor") is None
    assert parse_duration("3 gün önce başladı, 2 haftadır ateş") is None  # two durations: unclear
    for days, code in (
        (0.5, "today"),
        (1, "few_days"),
        (6, "few_days"),
        (8, "weeks"),
        (27, "weeks"),
        (29, "months"),
    ):
        d = parse_duration(f"{days} gündür")
        assert d is not None and onset_buckets(d)[0] == [code], days
