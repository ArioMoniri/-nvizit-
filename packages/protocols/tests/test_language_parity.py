"""Every booth language from the same confirmed facts: the patient's story in their own language and the
doctor's Turkish note state the same facts; the note never takes the patient's language; the read-back has
every signed line in every booth language (nothing falls back to Turkish)."""

from __future__ import annotations

import re
from typing import Any

import pytest
from previsit_synthetic import REPO_PACKS, answers_of, packs

from onvizit_protocols.i18n import LANGUAGES
from onvizit_protocols.previsit import OWN_LANGUAGE_TR, own_language_row, sheets
from onvizit_protocols.summary import readback_gaps

DEPARTMENTS = ("dahiliye", "kardiyoloji", "kadin_dogum", "pediatri")
OVERLAYS = REPO_PACKS.parent / "overlays"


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


# ---------------------------------------------------------------- owner decision 144: signed translations


def test_the_open_prompts_reach_en_ar_ru_sessions_signed_and_marked_for_review() -> None:
    import yaml

    from onvizit_protocols.open_prompts import REVIEW_PENDING, load_open_prompts

    doc = load_open_prompts(OVERLAYS / "open_prompts_tr.yaml")
    assert doc is not None and doc.translations is not None
    assert doc.translations.review == REVIEW_PENDING and doc.translations.signoff.decision == 144
    raw = yaml.safe_load((OVERLAYS / "open_prompts_tr.yaml").read_text(encoding="utf-8"))
    for lang in ("en", "ar", "ru"):
        opening = packs().localized("dahiliye", lang).clips["item:chief_complaint:text"].text
        assert opening == raw["translations"]["departments"]["dahiliye"][lang]["prompt"]
        # The signed pack text it replaces is still the one the translation was made over.
        signed = packs().signed_localized("dahiliye", lang).clips["item:chief_complaint:text"].text
        assert signed != opening


def test_an_edited_translation_is_not_used() -> None:
    from onvizit_protocols.open_prompts import active_open_prompts, load_open_prompts

    doc = load_open_prompts(OVERLAYS / "open_prompts_tr.yaml")
    assert doc is not None and doc.translations is not None
    first = next(iter(doc.translations.departments))
    edited = doc.translations.departments[first]["en"].model_copy(update={"prompt": "Tell me."})
    deps = {**doc.translations.departments, first: {**doc.translations.departments[first], "en": edited}}
    tampered = doc.model_copy(
        update={"translations": doc.translations.model_copy(update={"departments": deps})}
    )
    assert active_open_prompts(tampered, [packs().pack(first)]).translated == {}
    assert active_open_prompts(doc, [packs().pack(first)]).translated


def test_the_child_wording_in_arabic_follows_the_childs_recorded_sex() -> None:
    from onvizit_protocols.answerer import select_wording

    pack = packs().pack("pediatri")
    loc = packs().localized("pediatri", "ar")
    wordings = packs().answerer_wordings
    key = "item:age_years:text"
    source = pack.items["age_years"].text_tr
    boy = select_wording(loc, "age_years", key, "child", wordings, source_tr=source)
    girl = select_wording(loc, "age_years", key, "child", wordings, girl=True, source_tr=source)
    assert (boy.text, girl.text, boy.source, girl.source) == ("كم عمرك؟", "كم عمركِ؟", "child", "child")
    # English and Russian have one form; a parent reads the parent wording or the relative's line.
    en = select_wording(
        packs().localized("pediatri", "en"), "age_years", key, "child", wordings, girl=True, source_tr=source
    )
    assert en.text == "How old are you?"
    # Without the item's signed Turkish text the translation is not taken (the entry may reword another).
    assert select_wording(loc, "age_years", key, "child", wordings).source == "signed"


#: Owner decision 191 (2026-12-23): the en/ar/ru child forms of the revision-31 child questions, as signed
#: (Arabic masculine, Arabic feminine, Russian).
R31_CHILD: dict[str, dict[str, str]] = {
    "child_dehydration": {
        "en": "Are you weeing much less than usual?",
        "ar": "هل تتبول أقل بكثير من المعتاد؟",
        "ar_f": "هل تتبولين أقل بكثير من المعتاد؟",
        "ru": "Ты писаешь гораздо реже обычного?",
    },
    "child_dry_mouth": {
        "en": "Is your mouth very dry, or do no tears come when you cry?",
        "ar": "هل فمك جاف جدًا، أو لا تنزل دموعك عندما تبكي؟",
        "ar_f": "هل فمكِ جاف جدًا، أو لا تنزل دموعكِ عندما تبكين؟",
        "ru": "У тебя очень сухой рот, или нет слёз, когда ты плачешь?",
    },
    "child_belly_pain": {
        "en": "Does your tummy hurt?",
        "ar": "هل يؤلمك بطنك؟",
        "ar_f": "هل يؤلمكِ بطنكِ؟",
        "ru": "У тебя болит живот?",
    },
    "child_stool_blood": {
        "en": "Have you seen blood or a jet-black colour in your poo?",
        "ar": "هل رأيت دمًا أو لونًا أسود قاتمًا في برازك؟",
        "ar_f": "هل رأيتِ دمًا أو لونًا أسود قاتمًا في برازكِ؟",
        "ru": "Была ли в твоём кале кровь или совсем чёрный цвет?",
    },
    "child_belly_distension": {
        "en": "Is your tummy clearly swollen or tight?",
        "ar": "هل بطنك منتفخ أو مشدود بشكل واضح؟",
        "ar_f": "هل بطنكِ منتفخ أو مشدود بشكل واضح؟",
        "ru": "Живот у тебя заметно раздулся или стал тугим?",
    },
    "child_pain_migration": {
        "en": "Did your pain start around your belly button and then move to the lower right side?",
        "ar": "هل بدأ ألمك حول سرتك ثم انتقل إلى الجهة اليمنى السفلى؟",
        "ar_f": "هل بدأ ألمكِ حول سرتكِ ثم انتقل إلى الجهة اليمنى السفلى؟",
        "ru": "Твоя боль началась около пупка, а потом перешла в правую нижнюю часть живота?",
    },
}


#: Child forms signed in Turkish only.
TURKISH_ONLY = {
    "child_green_vomit",
    # C-FLOW v1.0.1, C-MED draft 3 (owner 2026-12-29):
    "child_face_swelling",  # draft 3 signed the Turkish form only (child mode runs in Turkish only).
    "child_testicular_pain",  # draft 3 signed the Turkish form only (child mode runs in Turkish only).
    "child_ingestion",  # draft 3 signed the Turkish form only (child mode runs in Turkish only).
}
#: Revision 31's child form of `child_bilious_vomit` (decision 191) is retired with its item by revision 38
#: (decision 201): green vomit is asked once, by `child_green_vomit`.
RETIRED_R38 = "child_bilious_vomit"


def test_every_translation_is_signed_and_marked_for_review() -> None:
    """Decision 144 for the overlay's first 27 items; decision 191 for the six kept revision-31 child forms
    (decision 189 removed the old two-part ``child_dehydration`` translations)."""
    from onvizit_protocols.answerer import load_overlay, translation_sha256

    overlay = load_overlay(OVERLAYS / "answerer_wording_tr.yaml")
    assert overlay is not None
    found = [(i, lang, t) for i, e in overlay.items.items() for lang, t in e.translations.items()]
    assert len(found) == 3 * len([e for e in overlay.items.values() if e.translations])
    # Revision 40 (decision 212) signed the child form of `child_green_vomit` in Turkish only: no en/ar/ru
    # child form is signed, so a child hears the signed translated parent text there.
    assert {i for i, e in overlay.items.items() if not e.translations} == TURKISH_ONLY
    for item_id, lang, t in found:
        decision = 191 if item_id in R31_CHILD else 144
        assert t.signoff is not None and t.signoff.decision == decision, (item_id, lang)
        if decision == 191:
            assert str(t.signoff.at) == "2026-12-23" and t.signoff.role == "clinician", (item_id, lang)
        assert t.review == "ai_draft_native_review_pending" and t.approved_sha256 == translation_sha256(t)


def test_the_retired_green_vomit_child_form_is_gone() -> None:
    """Decision 201: revision 31's `child_bilious_vomit` is retired with its child form."""
    from onvizit_protocols.answerer import load_overlay

    overlay = load_overlay(OVERLAYS / "answerer_wording_tr.yaml")
    assert (
        overlay is not None
        and RETIRED_R38 not in overlay.items
        and RETIRED_R38 not in packs().pack("pediatri").items
    )


@pytest.mark.parametrize("item_id", sorted(R31_CHILD))
def test_each_revision_31_child_question_has_its_own_child_form_in_every_language(item_id: str) -> None:
    """Decision 191: a child hears the signed child form in en, ar (a girl the feminine) and ru, never the
    parent text; the Russian lines have no gendered past form (there is no feminine Russian variant)."""
    from onvizit_protocols.answerer import select_wording

    want = R31_CHILD[item_id]
    pack = packs().pack("pediatri")
    source = pack.items[item_id].text_tr
    key = f"item:{item_id}:text"
    wordings = packs().answerer_wordings
    for lang in ("en", "ar", "ru"):
        loc = packs().localized("pediatri", lang)
        boy = select_wording(loc, item_id, key, "child", wordings, source_tr=source)
        girl = select_wording(loc, item_id, key, "child", wordings, girl=True, source_tr=source)
        assert boy.source == "child" and boy.text == want[lang], (lang, boy)
        assert girl.text == want["ar_f" if lang == "ar" else lang], (lang, girl)
        parent = select_wording(loc, item_id, key, "parent", wordings, source_tr=source)
        assert parent.text != boy.text, (lang, parent)
    assert want["ar_f"] != want["ar"]
    # Russian past tense marks the speaker's gender with -л/-ла: none on a "ты" subject here.
    assert not re.search(r"\bты\s+\w+(л|ла)\b|\b(видел|видела|была|был)\s+ты\b", want["ru"]), want["ru"]


def test_the_redrafted_prompts_are_signed_on_their_own_under_decision_147() -> None:
    from onvizit_protocols.open_prompts import PromptTranslation, load_open_prompts

    doc = load_open_prompts(OVERLAYS / "open_prompts_tr.yaml")
    assert doc is not None and doc.translations is not None
    own = {
        code
        for code, by in doc.translations.departments.items()
        if all(t.signoff is not None and t.signoff.decision == 147 for t in by.values())
    }
    assert own == {"dis_hekimligi", "genel_cerrahi", "plastik_cerrahi"}
    for code in own:
        for lang, t in doc.translations.departments[code].items():
            assert t.status is None and t.review == "ai_draft_native_review_pending"
            # Active: the session reads it in place of the pack's opening.
            assert packs().localized(code, lang).clips["item:chief_complaint:text"].text == t.prompt
    # A line still waiting for the owner names no decision and is never used.
    waiting = PromptTranslation(
        source_sha256="a" * 64, prompt="Tell me.", status="pending_owner", signoff={"role": "clinician"}
    )
    assert waiting.signoff is not None and waiting.signoff.decision is None


def test_a_pending_translation_is_left_out_of_the_session() -> None:
    from onvizit_protocols.open_prompts import active_open_prompts, load_open_prompts, translations_sha256

    doc = load_open_prompts(OVERLAYS / "open_prompts_tr.yaml")
    assert doc is not None and doc.translations is not None
    by = doc.translations.departments["dis_hekimligi"]
    held = {
        lang: t.model_copy(
            update={
                "status": "pending_owner",
                "signoff": t.signoff.model_copy(update={"decision": None, "at": None}),
            }
        )
        for lang, t in by.items()
    }  # type: ignore[union-attr]
    found = doc.translations.model_copy(
        update={"departments": {**doc.translations.departments, "dis_hekimligi": held}}
    )
    found = found.model_copy(update={"approved_sha256": translations_sha256(found)})
    active = active_open_prompts(
        doc.model_copy(update={"translations": found}), [packs().pack("dis_hekimligi")]
    )
    assert active.translated == {}
