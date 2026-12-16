"""A proposed value is kept only when the patient's own words support it (regression: "basim agriyo"
produced onset=today and severity=5 from a quote that said neither)."""

from __future__ import annotations

from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, fold, interpret_answer, item_terms, supports

REPO_PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"

REG = PackRegistry.load(REPO_PACKS)
PACK = REG.pack("dahiliye")
LOCS = [REG.localized("dahiliye", lang) for lang in ("tr", "en", "ar", "ru")]
ONSET = item_terms(PACK, "onset", LOCS)
SEVERITY = item_terms(PACK, "severity", LOCS)
COMPLAINT = item_terms(PACK, "chief_complaint", LOCS)
HEADACHE = ItemTerms("headache", "yes_no", labels=("Baş ağrısı", "Headache", "صداع", "Головная боль"))

# Headache narratives with no time and no severity, typed carelessly, in every language.
VAGUE = ["basim agriyo", "Başım ağrıyor", "BASIM AGRIYO", "my head hurts", "болит голова", "رأسي يؤلمني"]


def test_fold_ignores_case_diacritics_and_script_variants():
    assert fold("BAŞIM AĞRIYOR") == fold("basim agriyor") == "basim agriyor"
    assert fold("ещё") == "еще"
    assert fold("أسبوع") == fold("اسبوع")


@pytest.mark.parametrize("narrative", VAGUE)
def test_vague_narrative_supports_only_the_complaint(narrative):
    assert supports(ONSET, "today", narrative, narrative) is None
    for code in ONSET.options:
        assert supports(ONSET, code, narrative, narrative) is None
    for n in range(11):
        assert supports(SEVERITY, n, narrative, narrative) is None
    assert supports(COMPLAINT, narrative, narrative, narrative) is not None
    assert interpret_answer(SEVERITY, narrative) == []
    assert interpret_answer(ONSET, narrative) == []


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("bugün sabah başladı", "today"),
        ("3 gündür", "few_days"),
        ("iki haftadır", "weeks"),
        ("birkac aydir", "months"),
        ("it started this morning", "today"),
        ("since yesterday", "yesterday"),  # pack revision 17 (sign-off item 10): "Dün"
        ("несколько недель", "weeks"),
        ("منذ أسبوعين", "weeks"),
    ],
)
def test_choice_needs_its_words(text, code):
    assert supports(ONSET, code, text) is not None
    assert [c.value for c in interpret_answer(ONSET, text)] == [code]


@pytest.mark.parametrize(
    ("text", "n"),
    [("ağrım sekiz gibi", 8), ("8/10", 8), ("about seven", 7), ("семь", 7), ("سبعة", 7), ("bes", 5)],
)
def test_numbers_need_the_number(text, n):
    assert supports(SEVERITY, n, text) is not None
    assert supports(SEVERITY, n + 1, text) is None
    assert interpret_answer(SEVERITY, text)[0].value == n


def test_compound_numbers_are_not_read_as_their_parts():
    fever = ItemTerms("fever_c", "number", labels=("Ateş",), unit="celsius")
    assert supports(fever, 38, "ateşim otuz sekiz") is not None
    assert supports(fever, 8, "ateşim otuz sekiz") is None
    assert supports(fever, 38.5, "otuz sekiz buçuk") is not None
    assert supports(fever, 38.5, "otuz sekiz") is None
    days = ItemTerms("duration", "number", labels=("Süre",), unit="day")
    assert supports(days, 14, "iki haftadır") is not None
    assert supports(days, 14, "iki gündür") is None
    assert supports(days, 10.5, "bir buçuk haftadır") is not None
    assert supports(days, 1, "dünden beri") is not None
    assert supports(SEVERITY, 7, "ondan yedi veririm") is not None
    assert supports(SEVERITY, 7.5, "yedi buçuk") is None  # a scale takes whole numbers


def test_yes_no_is_dropped_or_held_for_explicit_confirmation_unless_clearly_stated():
    def explicit(value, quote, narrative=None):
        found = supports(HEADACHE, value, quote, narrative)
        return None if found is None else found.confirm_explicitly

    assert explicit("yes", "dün düştüm, başım ağrıyor", "dün düştüm, başım ağrıyor. Ateşim yok.") is False
    assert explicit("no", "başım ağrımıyor") is False
    assert explicit("no", "I have no headache") is False
    assert explicit("unknown", "emin değilim") is True  # uncertain, but the topic is not named
    # Quote = the whole narrative: explicit "Yani … doğru mu?" if on topic, dropped otherwise.
    assert explicit("yes", "başım ağrıyor", "başım ağrıyor") is True
    assert explicit("yes", "karnım ağrıyor", "karnım ağrıyor") is None
    # Off-topic or wrong polarity: never silently accepted.
    assert explicit("yes", "karnım ağrıyor") is True
    assert explicit("no", "başım ağrıyor") is True
    assert supports(HEADACHE, "maybe", "başım ağrıyor") is None


def test_red_flag_answers_always_need_explicit_confirmation():
    red = ItemTerms("syncope", "yes_no", labels=("Bayılma", "Fainting"), red_flag=True)
    (cand,) = interpret_answer(red, "evet bayıldım")
    assert cand.value == "yes" and cand.confirm_explicitly
    assert interpret_answer(red, "hayır")[0].value == "no"
    assert interpret_answer(red, "bilmiyorum")[0].value == "unknown"
    assert interpret_answer(red, "hmm") == []


def test_free_text_must_be_the_patients_words():
    assert supports(COMPLAINT, "baş ağrısı", "başım ağrıyor") is not None  # a summary of their words
    assert supports(COMPLAINT, "göğüs ağrısı", "başım dönüyor") is None
    meds = ItemTerms("current_medications", "free_text")
    assert supports(meds, "yok", "Hiçbir ilaç kullanmıyorum") is not None
    assert supports(meds, "yok", "aspirin alıyorum") is None
    assert interpret_answer(COMPLAINT, "  my head hurts ")[0].value == "my head hurts"
