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
    ("dunden beri", [("yesterday", C)]),  # pack revision 17 (sign-off item 10): "Dün"
    ("dünden beri", [("yesterday", C)]),  # pack revision 17 (sign-off item 10): "Dün"
    ("dün akşam başladı", [("yesterday", C)]),  # pack revision 17 (sign-off item 10): "Dün"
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
    ("since yesterday", [("yesterday", C)]),  # pack revision 17 (sign-off item 10): "Dün"
    ("two weeks", [("weeks", C)]),
    ("a week ago", [("weeks", N)]),
    ("a few months", [("months", C)]),
    ("this morning", [("today", C)]),
    ("3 дня", [("few_days", C)]),
    ("три недели", [("weeks", C)]),
    ("вчера", [("yesterday", C)]),  # pack revision 17 (sign-off item 10): "Dün"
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
    ("امس", [("yesterday", C)]),  # pack revision 17 (sign-off item 10): "Dün"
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
        # Pack revision 17 (sign-off item 10): "dünden beri" is the option "Dün" itself (one day; no amount).
        ("dünden beri", ()),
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
        # r11b C1: a spoken range offers its upper end first (what the signed "gte" rule reads).
        ("severity", "8-9 arasi", [(9, N), (8, N)]),
        ("severity", "yedi sekiz", [(8, N), (7, N)]),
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


@pytest.mark.parametrize("text", ["görevli", "gorevli gelsin", "yardım istiyorum", "I need help"])
def test_asking_for_staff_is_no_intent_and_never_an_answer(text):
    # Owner decision: the hospital has no staff-call feature, so there is no ``call_staff`` intent.
    assert detect_intent(text) is None
    for item in (PAIN, ITEMS["onset"], ITEMS["onset_unit"], ITEMS["severity"]):
        got = understand(item, text)
        assert got.intent is None and got.candidates == (), (item.item_id, text, got)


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
        (1, "yesterday"),  # pack revision 17 (sign-off item 10): one day is "Dün"
        (2, "few_days"),
        (6, "few_days"),
        (8, "weeks"),
        (27, "weeks"),
        (29, "months"),
    ):
        d = parse_duration(f"{days} gündür")
        assert d is not None and onset_buckets(d)[0] == [code], days


# --------------------------------------------------------------------------- live simulation, 2026-12-11
# Every quoted reply of sim-review-2026-12-11 (C4, C6, M3, M5), read against the real pack item.


def term(dept: str, item_id: str) -> ItemTerms:
    locs = [REG.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    return item_terms(REG.pack(dept), item_id, locs)


WEAKNESS = term("noroloji", "sudden_one_side_weakness")
CHEST = term("kardiyoloji", "chest_pain_present")
BLOOD = term("dahiliye", "blood_vomit_stool")
BLEEDING = term("dahiliye", "severe_bleeding")
MEMORY = term("noroloji", "memory_change")
NIGHT = term("ortopedi", "night_pain")
MEDS = term("dahiliye", "current_medicines")
HTN = term("dahiliye", "hypertension")
CHRONIC = term("kardiyoloji", "heart_history")
SEVERITY = term("dahiliye", "severity")


# C4: the negated verb is the symptom ("elim tutmadı" means the weakness happened); a described past
# event with "şimdi yok" / "geçti" is not an absolute no. Never "no"; the model lane or a clarify reads it.
@pytest.mark.parametrize(
    ("item", "text"),
    [
        (WEAKNESS, "Dedim ya, sabah sağ elim tutmadı bardağı. Ama geçti."),
        (CHEST, "dedim ya merdivende sikisiyi. simdi yok"),
        (BLOOD, "dedim ya kızım, geçen hafta iki kere kapkara oldu kömür gibi. kusmadım ama"),
    ],
)
def test_a_described_symptom_is_never_read_as_no(item, text):
    got = understand(item, text)
    assert got.intent is None
    assert "no" not in [c.value for c in got.candidates]


@pytest.mark.parametrize(
    "text",
    ["elim tutmadı", "sağ kolum kalkmadı", "nefes alamadım", "konuşamadım", "bir an göremedim",
     "ayakta duramadım", "ağrı geçmiyor", "kolum eski haline dönmedi", "yutamıyorum"],
)  # fmt: skip
def test_symptom_negations_are_not_a_no(text):
    assert "no" not in [v for v, _ in read(WEAKNESS, text)]
    assert "no" not in [v for v, _ in read(PAIN, text)]


def test_a_symptom_negation_with_a_yes_is_a_checked_yes():
    assert read(WEAKNESS, "evet elim tutmadı") == [("yes", N)]
    assert read(PAIN, "evet, geçmiyor") == [("yes", N)]


def test_the_items_own_verb_negated_is_still_a_no():
    dizzy = ItemTerms("dizziness", "yes_no", labels=("Baş dönmesi",))
    assert read(dizzy, "başım dönmedi") == [("no", C)]


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (CHEST, "şimdi yok", [("no", N)]),  # no event described: a no, but checked
        (CHEST, "şu an yok", [("no", N)]),
        (CHEST, "artık yok", [("no", N)]),
        (PAIN, "şu an ağrım yok", [("no", N)]),
        # an item term affirmed, the only negation "şu an": a checked yes (sim-review r2, R2-C1)
        (CHEST, "merdivende sıkışıyor, şu an yok", [("yes", N)]),
        (CHEST, "dün oldu geçti", []),
        (CHEST, "sıkışma oldu ama şu an iyiyim", [("yes", N)]),
        # "dedim ya / söyledim / yazmıştım" with more content: never confident
        (PAIN, "evet dedim ya basim agriyo", [("yes", N)]),
        (PAIN, "yok dedim ya ates dusunce oynuyo, uyaninca da normal", [("no", N)]),
        (PAIN, "söyledim ya karnım ağrımıyor", [("no", N)]),
        (PAIN, "yazmıştım, ağrım yok midem bulanıyor", [("no", N)]),
        # the bare repetition stays a plain answer
        (PAIN, "yok dedim ya", [("no", C)]),
        (PAIN, "yok dedim", [("no", C)]),
        (BLEEDING, "yok dedim", [("no", N)]),  # red flag: never confident
    ],
)
def test_temporal_qualifiers_and_said_before(item, text, expected):
    assert read(item, text) == expected


# C6: a short intent word is matched exactly (with a suffix), never by typo: "kusmadım" is not "duymadım".
def test_short_intent_phrases_are_not_typo_matched():
    assert detect_intent("kusmadım ama") is None
    assert detect_intent("kusmadim") is None
    assert detect_intent("durmadım") is None
    assert detect_intent("duymadım") == "repeat"
    assert detect_intent("anlamdim") == "not_understood"  # a long word still tolerates one typo
    got = understand(BLOOD, "dedim ya kızım, geçen hafta iki kere kapkara oldu kömür gibi. kusmadım ama")
    assert got.intent != "repeat"


# C6: a clear polarity and an intent in one reply: the answer and the intent both.
@pytest.mark.parametrize(
    ("item", "text", "intent"),
    [
        (BLEEDING, "yok. ne alakasi var", "why_asked"),
        (BLEEDING, "yok ne alakasi var", "why_asked"),
        (BLEEDING, "yok kanama ne alaka", "why_asked"),
        (BLEEDING, "yok kanama yok. ne alakası var", "why_asked"),
        (MEMORY, "yok unutkanlik yok, ama bu tumor belirtisi mi neden soruyosunuz", "why_asked"),
        (PAIN, "hayır, ne alakası var", "why_asked"),
    ],
)
def test_an_answer_and_an_intent_are_both_kept(item, text, intent):
    got = understand(item, text)
    assert got.intent == intent
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", N)]


@pytest.mark.parametrize("text", ["alakası yok", "ne alakası var", "ilgisi yok", "neden soruyorsunuz"])
def test_the_intent_phrase_itself_is_not_an_answer(text):
    got = understand(PAIN, text)
    assert got.intent == "why_asked" and got.candidates == ()


# M3: several numbers on a scale: the highest first, checked; an explicit range keeps its order.
# R2-M3: a question about now ("Şu anda ne kadar şiddetli?") offers the number said for now first;
# the peak ("merdivende olunca", "ağrı tutunca") comes after it. Other scales keep the peak first.
PAIN_SCORE = term("dahiliye", "pain_score")


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("simdi sifir. merdivende olunca bes alti", 6),
        ("su an 3 falan ama atak olunca 8-9 oluyo", 9),
        ("su an 3 falan ama atak olunca 8-9", 9),
        ("şu an 2, gece olunca 7", 7),
    ],
)
def test_intermittent_scale_offers_the_peak_first(text, first):
    got = read(PAIN_SCORE, text)
    assert got[0] == (first, N)
    assert {conf for _, conf in got} == {N}


@pytest.mark.parametrize(
    ("text", "values"),
    [
        # the live failures (sim review r2, Karadeniz and migraine)
        ("simdi yok ki. 0. merdivende olunca 5 6 olur", [0, 6, 5]),
        ("su an hafif 2 falan ama agri tutunca 8 9 oluyo", [2, 9, 8]),
        ("simdi sifir. merdivende olunca bes alti", [0, 6, 5]),
        ("su an 3 falan ama atak olunca 8-9 oluyo", [3, 9, 8]),
        ("şu an 2, gece olunca 7", [2, 7]),
        ("en kötü olduğunda 9, artık 4", [4, 9]),
        ("yürüyünce 7 oluyor, şimdi 3", [3, 7]),
    ],
)
def test_a_question_about_now_offers_the_now_value_first(text, values):
    got = read(SEVERITY, text)
    assert [v for v, _ in got] == values
    assert {conf for _, conf in got} == {N}


def test_now_binding_without_temporal_words_keeps_the_highest_first():
    assert read(SEVERITY, "bazen 4 bazen 7") == [(7, N), (4, N)]
    assert read(SEVERITY, "şu an 4") == [(4, C)]


def test_the_now_question_is_read_from_the_signed_text():
    # Pack revision 7 (A1b): "Şikâyetiniz şu anda ne kadar şiddetli? …" still asks about now.
    assert "şu anda" in SEVERITY.question
    custom = ItemTerms("discomfort", "scale", question="Şu an ne kadar rahatsız?", min=0, max=10)
    assert read(custom, "şu an 1, merdivende 8") == [(1, N), (8, N)]
    other = ItemTerms("discomfort", "scale", question="Kaç puan verirsiniz?", min=0, max=10)
    assert read(other, "şu an 1, merdivende 8") == [(8, N), (1, N)]


def test_a_hedged_or_contradicted_scale_number_is_checked():
    assert read(SEVERITY, "ne şiddetli? ağrı yok ki. susamak çok, belki 7") == [(7, N)]
    assert read(SEVERITY, "8-9 arasi") == [(9, N), (8, N)]  # r11b C1: the upper end first
    assert read(SEVERITY, "8 gibi") == [(8, C)]


# M5: colloquial frequency and hearsay are a checked yes.
@pytest.mark.parametrize(
    ("item", "text"),
    [
        (NIGHT, "bazen"),
        # (the regular-use question reads occasional use as a checked no: sim review r7, R7-m5)
        (HTN, "biraz yuksek diyolar"),
        (HTN, "yüksek diyorlar"),
        (HTN, "doktor yüksek söylediler"),
        (MEDS, "soyledim ya agri kesici iciyom neredeyse hergun, parol bazen de apranax"),
    ],
)
def test_colloquial_frequency_and_hearsay_are_a_checked_yes(item, text):
    assert read(item, text) == [("yes", N)]


# Sim review r7 (R7-m5): to the regular-use question ("Her gün ya da düzenli kullandığınız bir ilaç var
# mı?") occasional use is a checked no, with or without a "yok" (a checked yes before r7).
@pytest.mark.parametrize(
    "text", ["agri kesici iciyom arada", "ara sıra içiyorum", "arada bir", "ihtiyaç olunca içiyorum"]
)
def test_occasional_use_is_a_checked_no_to_the_regular_use_question(text):
    # Pack revision 15 (sign-off item 24) reverses R7-m5: a checked yes with an as-needed note.
    assert read(MEDS, text) == [("yes", N)]


def test_frequency_with_a_no_is_not_a_confident_answer():
    assert ("no", C) not in read(PAIN, "bazen oluyor ama şimdi yok")
    assert ("yes", C) not in read(PAIN, "bazen oluyor ama şimdi yok")


# M5: a multi-choice option by its head noun; "başka yok" ends the list, it is not "none".
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tansiyon dedim ya. baska yok", [("hypertension", N)]),
        ("tansiyon", [("hypertension", N)]),
        ("seker var bir de tansiyon", [("diabetes", N), ("hypertension", N)]),
        ("Yüksek tansiyon", [("hypertension", C)]),  # the option said in full: unchanged
    ],
)
def test_multi_choice_head_noun(text, expected):
    assert sorted(read(CHRONIC, text)) == sorted(expected)


def test_a_negated_head_noun_is_not_an_option():
    assert ("hypertension", N) not in read(CHRONIC, "tansiyon yok")


def test_daily_limits_by_head_noun():
    limits = term("ortopedi", "daily_limits")
    assert read(limits, "yuk kaldirmak") == [("lifting", N)]
    assert read(limits, "merdivende zorlaniyorum") == [("stairs", N)]
    # "Oturmak ya da araç kullanmak" (pack revision 7, A6e): read, and checked with the patient
    assert read(limits, "oturmak. direksiyon basinda") == [("sitting_driving", N)]


# --------------------------------------------------------------------------- live simulation r2, 2026-12-11
# Every quoted reply of sim-review-r2-2026-12-11 (R2-C1, R2-C3, R2-M6, m1, m2), read against the real pack
# item. A deliberate abstention is typed (``Understanding.abstain``) so the booth never lets the model lane
# or the keyword reader turn it into a "no".

EXERTION = term("kardiyoloji", "exertional_dyspnea")
LEG = term("ortopedi", "leg_weakness")
TINGLING = term("noroloji", "numbness_tingling")
NUMB = term("ortopedi", "leg_numbness")  # revision 9, A8: numbness split off leg_weakness


def test_item_terms_know_past_event_questions():
    assert WEAKNESS.past_event  # "… güçsüzlük veya uyuşma oldu mu?"
    assert not CHEST.past_event  # "… gibi bir his var mı?"
    assert not BLEEDING.past_event  # a red flag asked about now ("Şu anda …"): "şimdi yok" answers it


# R2-C1: an item term in an affirmative verb form, the only negation a "şu an … yok": a checked yes.
@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CHEST, "dedim ya merdiven cikinca sikisiyi. su an yok"),
        (CHEST, "dedim ya merdivende sikisiyi. simdi yok"),
        (CHEST, "merdivende sıkışıyor, şu an yok"),
        (CHEST, "merdivende sıkışıyor şu an yok"),
        (CHEST, "sıkışma oldu ama şu an iyiyim"),
        (CHEST, "merdiven cikarken bogrum sikisiyi"),
    ],
)
def test_an_affirmed_item_term_with_only_a_now_negation_is_a_checked_yes(item, text):
    got = understand(item, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)]
    assert got.abstain is None


# R2-C1: without an item term the reader abstains, and says why.
@pytest.mark.parametrize(
    ("item", "text", "reason"),
    [
        (CHEST, "dün oldu geçti", "episodic"),
        (PAIN, "dedim ya merdiven cikinca oluyo. su an yok", "episodic"),
        (PAIN, "bazen oluyor ama şimdi yok", "episodic"),
        (PAIN, "ağrı geçmiyor", "symptom_negation"),
        (FATIGUE, "nefes alamadım", "symptom_negation"),
        (PAIN, "merdivende oluyo dedim ya", "said_before"),
    ],
)
def test_a_deliberate_abstention_is_typed(item, text, reason):
    got = understand(item, text)
    assert got.candidates == () and got.intent is None
    assert got.abstain == reason
    assert not got.empty  # an abstention is a reading: nothing else may answer instead


def test_plain_answers_do_not_abstain():
    for text in ("evet", "yok", "şimdi yok", "hayır hiç olmadı", "karnım"):
        assert understand(PAIN, text).abstain is None, text


# R2-M6: a past-event question ("… oldu mu?") answered with "şimdi/geçti/şu an yok" and no explicit past
# denial is no answer; "hiç olmadı" still is a no.
@pytest.mark.parametrize("text", ["hayır, şimdi yok", "yok şu an", "şimdi yok", "hayir su an yok", "geçti"])
def test_now_on_a_past_event_question_is_an_abstention(text):
    got = understand(WEAKNESS, text)
    assert got.candidates == ()
    assert got.abstain == "past_event"


@pytest.mark.parametrize("text", ["hayır hiç olmadı", "hayır", "yok hiç olmadı, şimdi de yok", "olmadı"])
def test_an_explicit_past_denial_is_still_a_no(text):
    assert read(WEAKNESS, text) == [("no", N)]  # red flag: never confident


# m1: a leading dialect "he/hee/hı" with content and no negation is a checked yes.
@pytest.mark.parametrize(
    ("item", "text"),
    [(EXERTION, "he biraz nefesum da daraliyi"), (PAIN, "hee oluyo bazen"), (PAIN, "hı biraz var gibi")],
)
def test_a_leading_he_with_content_is_a_checked_yes(item, text):
    assert read(item, text) == [("yes", N)]


@pytest.mark.parametrize("text", ["he ama şimdi yok", "he yok", "he is in pain"])
def test_a_leading_he_is_no_yes_with_a_negation_or_mid_sentence(text):
    assert ("yes", N) not in read(PAIN, text) and ("yes", C) not in read(PAIN, text)


# m2: an item-term stem in a non-negated verb form is a checked yes.
@pytest.mark.parametrize(
    ("item", "text"),
    [
        (NUMB, "sag ayak uyusuyo dedim ya"),
        (NUMB, "bacağım uyuşuyor"),
        (LEG, "bacağımda güçsüzlük var dedim ya"),
        (TINGLING, "sag ayak uyusuyo dedim ya"),
        (EXERTION, "merdivende nefesim daraliyo"),
    ],
)
def test_an_affirmed_item_term_is_a_checked_yes(item, text):
    assert read(item, text) == [("yes", N)]


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (LEG, "uyuşmuyor", [("no", C)]),
        (LEG, "bacağım uyuşmuyor", [("no", C)]),
        (PAIN, "karnım", []),  # a term without a verb is no answer
        (PAIN, "basim agriyo", []),  # another item's words
    ],
)
def test_a_negated_or_verbless_item_term_is_not_a_yes(item, text, expected):
    assert read(item, text) == expected


# R2-C3: a clear answer with "why are you asking?": both, the answer checked.
@pytest.mark.parametrize(
    ("item", "text"),
    [
        (BLEEDING, "yok. ne alakasi var kanamaynan"),
        (BLEEDING, "hayir kanama yok, ne alakasi var ki"),
        (BLEEDING, "yok. ne alakasi var"),
        (MEMORY, "yok pek sanmam, ama bunlar tumor belirtisi mi neden soruyosunuz"),
    ],
)
def test_r2_answer_with_why_asked(item, text):
    got = understand(item, text)
    assert got.intent == "why_asked"
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", N)]


# Sim review r3 M5: dialect body and verb stems name the option; a dropped body word is never confident.
@pytest.mark.parametrize(
    ("item_id", "text", "expected"),
    [
        # Revision 9 (C3): "bağrım/boğrum", "göğsüm" are signed aliases of `gogus`: read as said in full.
        ("pain_sites", "bogrum ile sol kol", [("gogus", C), ("sol_kol", C)]),
        ("pain_sites", "göğsüm ve sol kol", [("gogus", C), ("sol_kol", C)]),
        ("pain_sites", "ayak ve sol kol", [("sol_kol", N)]),  # "ayak" is no option: checked
        ("pain_sites", "göğüs ve sol kol", [("gogus", C), ("sol_kol", C)]),  # said in full: unchanged
        ("pain_qualities", "sikisiyi dedim", [("sikistirici", N)]),
        ("pain_qualities", "zonkluyor", [("zonklayici", N)]),
    ],
)
def test_dialect_stems_in_a_multi_choice(item_id, text, expected):
    assert read(term("kardiyoloji", item_id), text) == expected


def test_a_stem_is_not_a_word_start_of_another_word():
    # "belki" is not "Bel"; "kolay" is not "kol".
    assert read(term("kardiyoloji", "pain_sites"), "belki") == []


# --------------------------------------------------------------------------- live simulation r3, 2026-12-11
# Every quoted reply of sim-review-r3-2026-12-11 (C1, C3, C4, M7, M8) read against the real pack item, plus
# the correction intent ("ateş yok dedim" about an item answered before). A wrong confident "no" on a red
# flag is the worst error: when unsure the reader abstains or asks for a check, never invents a polarity.

FEVER = term("dahiliye", "fever_present")
ANY_PAIN = term("dahiliye", "pain_present")
PREGNANCY = term("dahiliye", "pregnancy")


# C1: "mafi" (and "yoktur", "mevcut değil", "ma fi") is a no; the item's own word never makes it a yes.
@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        # Pack revision 22 (sign-off item SC2): dahiliye's fever is a RED-rule input now (``r_low_urine``)
        # whose "yes" opens the red flag ``low_urine``, so a "no" to it is read as carefully as a red
        # flag's: checked.
        (FEVER, "ateş mafi", [("no", N)]),
        (FEVER, "mafi", [("no", N)]),
        (FEVER, "ateş mafiş", [("no", N)]),
        (FEVER, "ateş ma fi", [("no", N)]),
        (FEVER, "ateş yoktur", [("no", N)]),
        (FEVER, "ateş mevcut değil", [("no", N)]),
        (FEVER, "ne ateşi? ateş yok dedim, mafi yani yok", [("no", N)]),
    ],
)
def test_r3_mafi_is_a_no(item, text, expected):
    got = understand(item, text)
    assert [(c.value, c.confidence) for c in got.candidates] == expected
    assert got.abstain is None and got.intent is None


def test_r3_kan_mafi_to_the_blood_flag_is_no_reading_or_a_checked_no_never_a_yes():
    """C-MED ruling on #271 (8015390773, the same form as MED-DIRECTOR's r25 U1 ruling 8009805138): «kan mafi»
    to the blood red flag is no reading (the flag is asked again) or a checked no, never a yes."""
    got = understand(BLOOD, "kan mafi")
    assert [(c.value, c.confidence) for c in got.candidates] in ([], [("no", N)])
    assert all(c.value != "yes" for c in got.candidates) and got.intent is None


@pytest.mark.parametrize("text", ["ateş mafi", "kan mafi", "ateş ma fi", "ateş yoktur", "ateş mevcut değil"])
def test_r3_keyword_reader_reads_mafi_as_no(text):
    from onvizit_protocols.answer_support import interpret_answer

    for item in (FEVER, BLOOD):
        assert [c.value for c in interpret_answer(item, text)] == ["no"], (item.item_id, text)


@pytest.mark.parametrize("text", ["ateş", "ateş falan filan", "ateş hmm", "ateşi xyz", "ateş tbt"])
def test_r3_the_items_own_word_alone_is_never_a_yes(text):
    """C1: the keyword reader said "yes" for "ateş mafi" because the reply named the item. The item word
    with unreadable or other words is no answer: yes needs a yes word or an affirmative verb."""
    from onvizit_protocols.answer_support import interpret_answer

    assert "yes" not in [c.value for c in interpret_answer(FEVER, text)]
    assert "yes" not in [v for v, _ in read(FEVER, text)]


def test_r3_keyword_reader_still_reads_an_affirmed_item_word():
    from onvizit_protocols.answer_support import interpret_answer

    assert [c.value for c in interpret_answer(FEVER, "ateşim var")] == ["yes"]
    assert [c.value for c in interpret_answer(FEVER, "ateşlendim")] == ["yes"]
    assert [c.value for c in interpret_answer(FEVER, "ateş yükseliyor")] == ["yes"]


# C3: an explicit yes with past or resolution words to a past-event or red-flag question is a checked yes
# (it happened). R2-M6 and R2-C1 unchanged.
@pytest.mark.parametrize(
    "text",
    [
        "evet dedim ya, sağ elim bu sabah. ama geçti",
        "evet, dün oldu, düzeldi",
        "evet bu sabah oldu geçti",
        "evet oldu ama şimdi yok",
    ],
)
def test_r3_a_yes_with_geçti_to_a_past_event_question_is_a_checked_yes(text):
    got = understand(WEAKNESS, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)]
    assert got.abstain is None


def test_r3_past_event_now_and_denial_rules_are_kept():
    assert understand(WEAKNESS, "hayır, şimdi yok").abstain == "past_event"  # R2-M6
    assert read(WEAKNESS, "hayır hiç olmadı") == [("no", N)]
    assert read(CHEST, "dedim ya merdiven cikinca sikisiyi. su an yok") == [("yes", N)]  # R2-C1
    assert understand(CHEST, "dün oldu geçti").abstain == "episodic"


# C4: a no word, then sadece/ama/ancak/yalnız with the item affirmed: a checked yes; with only an
# affirmative verb and no item term: an abstention. Never a confident no, from any reader.
@pytest.mark.parametrize(
    ("text", "expected", "abstain"),
    [
        ("yok, sadece merdivende sıkışıyor", [("yes", N)], None),
        ("yok sadece merdivende sikisiyi", [("yes", N)], None),
        ("hayır, yalnız yokuşta göğsüm sıkışıyor", [("yes", N)], None),
        ("yok ancak merdivende göğsüm ağrıyor", [("yes", N)], None),
        ("yok ama yokuşta ağırlaşıyor", [], "episodic"),
    ],
)
def test_r3_a_no_then_an_affirmed_contrast_is_never_a_no(text, expected, abstain):
    from onvizit_protocols.answer_support import interpret_answer

    got = understand(CHEST, text)
    assert [(c.value, c.confidence) for c in got.candidates] == expected
    assert got.abstain == abstain
    assert "no" not in [c.value for c in interpret_answer(CHEST, text)]


def test_r3_a_contrast_that_is_itself_negated_stays_a_no():
    assert read(CHEST, "yok, ama şimdi iyiyim") == [("no", N)]
    assert read(CHEST, "yok ama göğsüm ağrımıyor") == [("no", C)]


# M7: the polarity comes from the clause that names the item (or the first); a later "bazen" clause about
# another symptom does not block it. "bazen" about the item itself still abstains.
@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (BLOOD, "yok yok, kan mafi. ama gözüm biraz bulanık olmak bazen", [("no", N)]),
        (ANY_PAIN, "ağrı yok dedim. bacak bazen karıncalanmak ama", [("no", N)]),
        (CHEST, "yok. merdivende bazen göğsüm sıkışıyor", [("yes", N)]),
    ],
)
def test_r3_the_clause_that_names_the_item_decides(item, text, expected):
    got = understand(item, text)
    assert [(c.value, c.confidence) for c in got.candidates] == expected
    assert got.abstain is None


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (PAIN, "bazen oluyor ama şimdi yok"),
        (PAIN, "dedim ya merdiven cikinca oluyo. su an yok"),
        (ANY_PAIN, "ağrı bazen oluyor. şimdi yok"),
        # another clause with an affirmed verb is not set aside for a "no"
        (CHEST, "yok. merdivende bazen zorlanıyorum"),
    ],
)
def test_r3_bazen_about_the_item_still_abstains(item, text):
    got = understand(item, text)
    assert got.candidates == ()
    assert got.abstain == "episodic"


# M8: a hedge lowers confidence; it does not replace a stated polarity with "unknown".
@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (EXERTION, "biraz oyle. sigaradandur herhalde", [("yes", N)]),
        (PREGNANCY, "yok sanmiyorum", [("no", N)]),
        (PREGNANCY, "sanmıyorum", [("no", N)]),
        (PREGNANCY, "sanmam", [("no", N)]),
        (PREGNANCY, "zannetmem", [("no", N)]),
        (PAIN, "var galiba", [("yes", N)]),
        (PAIN, "yok herhalde", [("no", N)]),
        (PAIN, "galiba", [("unknown", C)]),
        (PAIN, "bilmiyorum", [("unknown", C)]),
        (PAIN, "emin değilim", [("unknown", C)]),
    ],
)
def test_r3_hedges_lower_confidence(item, text, expected):
    assert read(item, text) == expected


# Correction intent: "X yok dedim" about an item answered before (not the current one) is surfaced, never
# applied, and the reply is not read as an answer to the current item.
def test_r3_a_correction_of_an_earlier_item_is_surfaced():
    cough = ItemTerms("cough", "yes_no", labels=("Öksürük",))
    got = understand(cough, "ne ateşi? ateş yok dedim, mafi yani yok", answered=(FEVER,))
    assert got.corrects_item == ("fever_present", "no")
    assert got.candidates == ()
    assert not got.empty
    got = understand(cough, "ateş var dedim ya", answered=(FEVER,))
    assert got.corrects_item == ("fever_present", "yes")


def test_r3_no_correction_without_an_earlier_item_or_for_the_current_one():
    cough = ItemTerms("cough", "yes_no", labels=("Öksürük",))
    assert understand(cough, "ateş yok dedim", answered=()).corrects_item is None
    got = understand(FEVER, "ne ateşi? ateş yok dedim, mafi yani yok", answered=(FEVER,))
    # Pack revision 22 (sign-off item SC2): the dahiliye fever guards the new red flag ``low_urine``
    # (checked).
    assert got.corrects_item is None and read(FEVER, "ateş yok dedim") == [("no", N)]
    # the current item named too: the reply answers it, no correction
    got = understand(cough, "öksürük yok, ateş de yok dedim", answered=(FEVER,))
    assert got.corrects_item is None and [c.value for c in got.candidates] == ["no"]
    # a plain answer to the current item that names no earlier item
    assert understand(cough, "yok dedim", answered=(FEVER,)).corrects_item is None


def test_r3_a_hedged_number_is_still_checked():
    assert read(SEVERITY, "belki 7") == [(7, N)]
    assert read(SEVERITY, "7 galiba") == [(7, N)]
    assert read(SEVERITY, "7") == [(7, C)]


# --------------------------------------------------------------------------- sim review r4: R4-C1, R4-m1

# R4-C1: a relative's history ("babam şeker var", "annemde tansiyon var") and a negated history ("bana
# söylenmedi", "şeker hastalığı yok") are never an option of the patient's own history. The reader
# abstains (no model lane, no keyword reader) or, when another clause names the patient's own option,
# gives that option checked.
CHRONIC_DM = term("dahiliye", "chronic_conditions")
DIABETES = term("dahiliye", "diabetes")


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CHRONIC_DM, "bana söylenmedi. babam şeker var, ben bilmiyorum"),  # P7, verbatim
        (CHRONIC_DM, "annemde tansiyon var"),  # orchestrator probe
        (CHRONIC_DM, "babamın şeker hastalığı var"),
        (CHRONIC_DM, "eşim tansiyon hastası"),
        (CHRONIC_DM, "kardeşimde böbrek hastalığı var"),
        (CHRONIC_DM, "dedem şeker hastasıydı"),
        (CHRONIC_DM, "baba tarafında şeker var"),
        (CHRONIC_DM, "ailemde tansiyon çok"),
        (CHRONIC, "babam kalp krizi geçirdi"),
    ],
)
def test_r4_a_relatives_history_is_never_the_patients_option(item, text):
    got = understand(item, text)
    assert got.candidates == ()
    assert got.abstain == "other_person"


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CHRONIC_DM, "bana söylenmedi"),
        (CHRONIC_DM, "bana şeker hastalığı söylenmedi"),
        (CHRONIC_DM, "şeker hastalığı yok"),
        (CHRONIC_DM, "yüksek tansiyon yok"),
        (CHRONIC_DM, "şeker hastalığı olmadı"),
        (CHRONIC_DM, "tansiyon değil"),
        (CHRONIC_DM, "şeker de yok"),
        (CHRONIC, "kalp krizi geçirmedim"),
    ],
)
def test_r4_a_negated_or_untold_option_is_never_chosen(item, text):
    got = understand(item, text)
    assert got.candidates == ()
    assert got.abstain == "negated_option"


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        # the patient's own clause still counts, always checked
        (CHRONIC_DM, "bende tansiyon var, babamda şeker", [("hypertension", N)]),
        (CHRONIC_DM, "şeker hastalığı değil, tansiyon var", [("hypertension", N)]),
        (CHRONIC_DM, "şeker var, tansiyon yok", [("diabetes", N)]),
        (CHRONIC_DM, "tansiyon var başka yok", [("hypertension", N)]),
        # nothing about anyone else or a negation: unchanged
        (CHRONIC_DM, "şeker hastalığı", [("diabetes", C)]),
        (CHRONIC_DM, "tansiyon", [("hypertension", N)]),
        (CHRONIC_DM, "hiçbiri", [("none", C)]),
        (CHRONIC_DM, "hiçbiri yok", [("none", C)]),  # "Hiçbiri" is never set aside for a negation
    ],
)
def test_r4_the_patients_own_clause_still_names_an_option(item, text, expected):
    got = understand(item, text)
    assert [(c.value, c.confidence) for c in got.candidates] == expected
    assert got.abstain is None


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (HTN, "annemde tansiyon var"),  # orchestrator probe
        (HTN, "babam tansiyon hastası"),
        (DIABETES, "babam şeker var"),
        (DIABETES, "babamın şekeri var, annemin de"),
    ],
)
def test_r4_a_relatives_history_is_no_yes_no_answer(item, text):
    got = understand(item, text)
    assert got.candidates == ()
    assert got.abstain == "other_person"


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (DIABETES, "babamda var, bende yok", [("no", N)]),
        (DIABETES, "hayır, babamda var", [("no", N)]),
        (HTN, "annemde de var, bende de var", [("yes", N)]),
        # "not told" is no confident no: the patient may never have been checked
        (HTN, "bana söylenmedi", [("no", N)]),
        (DIABETES, "şekerim olduğu söylenmedi", [("no", N)]),
        # unchanged without a relative or "söylenmedi"
        (HTN, "yok", [("no", C)]),
        (HTN, "tansiyonum var", [("yes", N)]),
    ],
)
def test_r4_yes_no_with_a_relative_or_not_told_is_checked(item, text, expected):
    assert read(item, text) == expected


# R4-m1: "yok … bilmiyorum" is not a confident unknown. Sim review r15 m4 (supersedes R4-m1 for the
# allergy question): the patient does not know of an allergy, so it is unknown, checked, never a firm no.
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("alerji yok bilmiyorum, hiç olmadı", [("unknown", N)]),  # P7, verbatim
        ("yok bilmeyrum alerji", [("unknown", N)]),  # P1, verbatim
        ("bilmiyorum yok", [("unknown", N)]),
        # unchanged: unknown alone, or unknown beside a yes
        ("bilmiyorum", [("unknown", C)]),
        ("emin değilim", [("unknown", C)]),
        ("fikrim yok", [("unknown", C)]),
    ],
)
def test_r4_m1_no_with_bilmiyorum_is_a_checked_no(text, expected):
    assert read(ITEMS["allergies"], text) == expected


# R4-M1 (sim review r4): "current_medicines" asks about *regular* use ("Her gün ya da düzenli kullandığınız
# bir ilaç var mı?"). A regular-use word ("her gün", "sürekli", "düzenli") not denied in its clause is a
# checked yes, also after "dedim ya" or beside a "başka yok"; "ara sıra/bazen" or a denied regular word
# with a no is a checked no (the occasional use is detail, not regular use). Never an abstention.
MEDICINES = term("dahiliye", "current_medicines")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # the round-4 replies (P3, P5, P2), each an abstention before
        ("yok. agri kesici iciyom ara sira", [("yes", N)]),  # r15 item 24 (reverses R7-m5)
        ("düzenli yok, sadece ateş düşürücü şurup veriyorum", [("no", N)]),
        ("dedim ya agri kesici iciyorum neredeyse hergun parol majezik", [("yes", N)]),
        # regular use said in the patient's own words
        ("her gün içiyorum", [("yes", N)]),
        ("sürekli kullanıyorum", [("yes", N)]),
        ("düzenli", [("yes", N)]),
        ("neredeyse her gün", [("yes", N)]),
        ("her sabah bir hap", [("yes", N)]),
        ("her gün tansiyon ilacı içiyorum, başka yok", [("yes", N)]),
        ("sürekli değil, bazen", [("yes", N)]),  # r15 item 24 (reverses R7-m5)
        ("düzenli kullanmıyorum, ara sıra ağrı kesici", [("yes", N)]),
        # plain answers keep their reading and confidence
        ("evet", [("yes", C)]),
        ("yok", [("no", C)]),
        ("duzenli yok", [("no", C)]),
        ("her gün değil", [("no", C)]),
        ("bilmiyorum", [("unknown", C)]),
        # a no, then "sadece" and a medicine taken: never a no
        ("yok sadece tansiyon ilacı içiyorum", [("yes", N)]),
    ],
)
def test_r4_regular_use_reading_for_current_medicines(text, expected):
    got = understand(MEDICINES, text)
    assert [(c.value, c.confidence) for c in got.candidates] == expected
    assert got.abstain is None


def test_r4_regular_use_words_are_read_only_for_current_medicines():
    # "her gün" on a symptom question stays what it was; "bazen … yok" still abstains there.
    assert read(PAIN, "her gün") == []
    assert understand(PAIN, "bazen oluyor ama şimdi yok").abstain == "episodic"
    assert understand(PAIN, "merdivende oluyo dedim ya").abstain == "said_before"
