"""Every booth language from the same confirmed facts: the patient's story in their own language and the
doctor's Turkish note state the same facts; the note never takes the patient's language; the read-back has
every signed line in every booth language (nothing falls back to Turkish)."""

from __future__ import annotations

from typing import Any

import pytest
from previsit_synthetic import answers_of, packs

from onvizit_protocols.i18n import LANGUAGES
from onvizit_protocols.previsit import OWN_LANGUAGE_TR, own_language_row, sheets
from onvizit_protocols.summary import readback_gaps

DEPARTMENTS = ("dahiliye", "kardiyoloji", "kadin_dogum", "pediatri")


def _facts(sheet: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted((f["id"], f["polarity"]) for f in sheet["facts"])


@pytest.mark.parametrize("department", DEPARTMENTS)
@pytest.mark.parametrize("kind", ["pos", "neg"])
def test_the_story_states_the_same_facts_in_every_language(department: str, kind: str) -> None:
    pack = packs().pack(department)
    answers = answers_of(pack, kind)
    made = {
        lang: sheets(
            pack,
            answers,
            active=answers,
            localized=packs().localized(department, lang) if lang != "tr" else None,
        )
        for lang in LANGUAGES
    }
    turkish = made["tr"]
    for lang, found in made.items():
        # The patient's story: the same facts, each with the same polarity, in every language.
        assert _facts(found.story) == _facts(turkish.story), lang
        # The doctor's note: the same facts as the Turkish one, from the Turkish pack's lines.
        assert [f["id"] for f in found.note["facts"]] == [f["id"] for f in turkish.note["facts"]], lang
        assert {t["step"] for t in found.note["templates"]} == {t["step"] for t in turkish.note["templates"]}
        # Every fact of the story is in the note with the same polarity (the two texts agree).
        note = dict(_facts(found.note))
        assert all(note[i] == p for i, p in _facts(found.story)), lang


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_the_note_is_turkish_with_the_patients_own_words_marked(lang: str) -> None:
    pack = packs().pack("dahiliye")
    answers = answers_of(pack, "pos")
    found = sheets(pack, answers, active=answers, localized=packs().localized("dahiliye", lang))
    turkish = sheets(pack, answers, active=answers)
    free = {i for i, item in pack.items.items() if item.kind == "free_text"}
    for mine, theirs in zip(found.note["templates"], turkish.note["templates"], strict=True):
        if set(mine["fact_ids"]) & free:
            assert f"({OWN_LANGUAGE_TR})" in mine["text"]
        else:
            # Coded answers, labels and numbers: word for word the Turkish note.
            assert mine["text"] == theirs["text"]
    assert all(f"({OWN_LANGUAGE_TR})" not in t["text"] for t in turkish.note["templates"])


def test_only_answered_free_text_is_marked_once() -> None:
    row = {"item_id": "x", "status": "answered", "value_tr": "it hurts"}
    marked = own_language_row("free_text", row)
    assert marked["value_tr"] == f"it hurts ({OWN_LANGUAGE_TR})"
    assert own_language_row("free_text", marked) == marked
    assert own_language_row("yes_no", row) == row
    assert own_language_row("free_text", {**row, "status": "unknown"})["value_tr"] == "it hurts"


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_read_back_has_every_signed_line_in_every_booth_language(lang: str) -> None:
    assert readback_gaps(lang) == []


def test_a_language_without_the_lines_is_listed_line_by_line() -> None:
    gaps = readback_gaps("de")
    assert "story.TEMPLATES.patient: no de wording" in gaps and len(gaps) >= 10


# ---------------------------------------------------------------- units that agree with their number


@pytest.mark.parametrize(
    ("language", "word", "cases"),
    [
        (
            "ru",
            "дней",
            {1: "день", 2: "дня", 4: "дня", 5: "дней", 11: "дней", 12: "дней", 21: "день", 22: "дня"},
        ),
        ("ru", "лет", {1: "год", 3: "года", 7: "лет", 101: "год", 111: "лет"}),
        ("ru", "кг", {1: "кг", 2: "кг", 5: "кг"}),
        (
            "ar",
            "يوم",
            {0: "يوم", 1: "يوم", 2: "يومان", 3: "أيام", 10: "أيام", 11: "يومًا", 99: "يومًا", 100: "يوم"},
        ),
        ("ar", "أسبوع", {2: "أسبوعان", 5: "أسابيع", 15: "أسبوعًا", 103: "أسابيع"}),
        ("en", "days", {1: "day", 2: "days", 0: "days"}),
        ("tr", "gün", {1: "gün", 2: "gün"}),
    ],
)
def test_a_unit_agrees_with_its_number(language: str, word: str, cases: dict[int, str]) -> None:
    from onvizit_protocols.plurals import unit_word

    assert {n: unit_word(word, n, language) for n in cases} == cases


def test_a_fraction_takes_the_other_form() -> None:
    from onvizit_protocols.plurals import unit_word

    # Russian: the genitive singular; Arabic: the singular; English: the plural.
    assert (unit_word("дней", 2.5, "ru"), unit_word("يوم", 2.5, "ar"), unit_word("days", 1.5, "en")) == (
        "дня",
        "يوم",
        "days",
    )


def test_every_number_unit_of_the_packs_has_its_forms() -> None:
    """Each signed unit word of en/ar/ru that changes with a number has its forms (else it stays signed)."""
    from onvizit_protocols.plurals import UNIT_FORMS

    invariant = {"ru": {"кг", "см"}, "ar": {"ملليغرام لكل ديسيلتر"}, "en": set()}
    for lang in ("en", "ar", "ru"):
        words = {
            packs().localized(d.code, lang).units[i]
            for d in packs().departments()
            for i in packs().localized(d.code, lang).units
        }
        assert words - set(UNIT_FORMS[lang]) <= invariant[lang], lang


def test_the_read_back_says_the_number_with_the_agreeing_word() -> None:
    from onvizit_protocols.story import ago
    from onvizit_protocols.summary import render_value

    pack = packs().pack("kardiyoloji")
    item = pack.items["onset_days_count"]
    for lang, n, want in (
        ("ru", 2, "2 дня"),
        ("ru", 21, "21 день"),
        ("ar", 2, "2 يومان"),
        ("en", 1, "1 day"),
    ):
        assert render_value(item, n, packs().localized("kardiyoloji", lang)) == want
    assert (ago("ar", "gun", 2), ago("ar", "gun", 5), ago("en", "hafta", 1)) == (
        "قبل 2 يومين",
        "قبل 5 أيام",
        "1 week ago",
    )
