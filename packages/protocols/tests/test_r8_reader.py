"""Sim review round 8 (2026-12-12): F4, F5, F6. Every quoted reply was typed by a simulated patient (or is
a probe next to one), read against the real pack items as the booth reads them.

* F4: clear answers the reader rejected, causing triple asks: stretched letters ("evettt"), "hayır" with
  the item said to be fine ("hayır. kafa iyi", "nefes normal"), a bare "yok" to a "var mı?" choice with a
  "Hiçbiri" option, an answer said with "ne alakası var" on a choice item, a bare medicine class
  ("tansiyon hapi") to the regular-use question, and "bilmiyorum. hiç ölçmek yok".
* F5: as-needed use ("ateş çıkınca", "gerektikçe", "ağrıyınca … veriyorum") is never regular use.
* F6: a "yes" on ``drowsy_confused`` needs a real cue ("uykulu", "kafam karışık"); sleeplessness and
  fatigue ("uyku mafi", "yorgun") are none.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.decision_model import alert_cues, load_tables
from onvizit_protocols.item_vocab import yes_cue_missing
from onvizit_protocols.medicines import list_reply
from onvizit_protocols.normalise_tr import collapse_repeats, normalise_tr
from onvizit_protocols.understand import occasional_use, says_not_known, understand

CONTENT = Path(__file__).resolve().parents[3] / "content"
REG = PackRegistry.load(CONTENT / "packs")
TABLES = load_tables(CONTENT / "decision")
N = "needs_check"
C = "confident"


def term(dept: str, item_id: str) -> ItemTerms:
    locs = [REG.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    t = item_terms(REG.pack(dept), item_id, locs)
    return replace(t, cues=alert_cues(TABLES[dept], item_id)) if dept in TABLES else t


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


DROWSY = term("dahiliye", "drowsy_confused")
BREATHING = term("dahiliye", "rapid_breathing")
FAMILY = term("dahiliye", "family_history")
MEDS = term("dahiliye", "current_medicines")
GLUCOSE = term("dahiliye", "known_glucose")
ALLERGIES = term("dahiliye", "allergies")
WEAKNESS = term("noroloji", "sudden_one_side_weakness")


# --------------------------------------------------------------------------- F4.1 stretched letters


@pytest.mark.parametrize(
    ("raw", "collapsed"),
    [
        ("evettt", "evet"),
        ("yokkk", "yok"),
        ("hayırrr", "hayır"),
        ("eveeet", "eveet"),  # a vowel run keeps two letters ("saaat" → "saat")
        ("saaat", "saat"),
        ("dikkkat", "dikkat"),
        ("YOKKK", "YOK"),
        ("hiii", "hii"),  # a short yes sound keeps its stretch: "hii" is the sound, "hi" a greeting
        ("heeee", "hee"),
        ("yooo", "yoo"),
    ],
)
def test_f4_runs_of_three_or_more_letters_collapse(raw: str, collapsed: str) -> None:
    assert collapse_repeats(raw) == collapsed


@pytest.mark.parametrize(
    "word", ["evet", "yok", "saat", "dikkat", "anne", "hemşire", "taa", "3333", "100", "aa", "maaş"]
)
def test_f4_legit_words_and_numbers_are_kept(word: str) -> None:
    assert collapse_repeats(word) == word


def test_f4_normalise_tr_collapses_stretched_letters() -> None:
    assert normalise_tr("evettt") == "evet"
    assert normalise_tr("yokkk") == "yok"
    assert normalise_tr("evettt dedim") == "evet dedim"
    assert normalise_tr("saat 3 oldu") == "saat 3 oldu"  # untouched


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (ALLERGIES, "evettt", [("yes", C)]),
        (ALLERGIES, "yokkk", [("no", C)]),
        (ALLERGIES, "hayırrr", [("no", C)]),
        (BREATHING, "evettt", [("yes", N)]),  # a red flag: always checked
        (BREATHING, "yokkk", [("no", N)]),
        (ALLERGIES, "hiii", [("yes", C)]),  # the yes sound as before
        (ALLERGIES, "yooo", [("no", C)]),
    ],
)
def test_f4_stretched_yes_and_no_are_read(item: ItemTerms, text: str, expected: list) -> None:
    assert read(item, text) == expected


# --------------------------------------------------------------------------- F4.2 "hayır … normal/iyi"


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (DROWSY, "hayır. kafa iyi"),  # P7, live (abstained past_event)
        (DROWSY, "hayir kafam iyi"),
        (DROWSY, "yok, kafam yerinde"),
        (DROWSY, "kafa karışık yok. sadece yorgun, gece uyumak az"),  # P7, live (abstained episodic)
        (BREATHING, "nefes normal"),  # live (nothing)
        (BREATHING, "hayır nefesim normal"),
        (BREATHING, "yok nefesim rahat"),
    ],
)
def test_f4_the_item_said_to_be_fine_is_a_checked_no(item: ItemTerms, text: str) -> None:
    got = understand(item, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", N)], text
    assert got.abstain is None


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (BREATHING, "nefes normal değil"),  # not fine: never a no
        (BREATHING, "nefesim iyi değil"),
        (DROWSY, "kafam hiç iyi değil"),
    ],
)
def test_f4_the_item_said_not_to_be_fine_is_never_a_no(item: ItemTerms, text: str) -> None:
    assert ("no", N) not in read(item, text) and ("no", C) not in read(item, text)


def test_f4_r2_m6_now_on_a_past_event_question_still_abstains() -> None:
    assert understand(WEAKNESS, "hayır, şimdi yok").abstain == "past_event"
    assert understand(WEAKNESS, "hayir su an yok").abstain == "past_event"
    assert understand(WEAKNESS, "geçti").abstain == "past_event"


def test_f4_hayir_with_iyiyim_on_a_past_event_question_is_a_checked_no() -> None:
    assert read(DROWSY, "hayır iyiyim") == [("no", N)]


def test_f4_drowsy_denial_beside_a_real_cue_is_never_a_no() -> None:
    # "kafa karışık yok" beside a real drowsiness cue in another clause: not a plain no.
    assert ("no", N) not in read(DROWSY, "kafa karışık yok. ama çok uykulu, hep uyukluyor")


# --------------------------------------------------------------------------- F4.3 bare no → "none"


@pytest.mark.parametrize("text", ["yok", "hayır", "yok galiba", "yokkk", "yok yok", "hayır yok"])
def test_f4_a_bare_no_to_a_var_mi_choice_is_none_checked(text: str) -> None:
    got = understand(FAMILY, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("none", N)], text
    assert got.abstain is None


@pytest.mark.parametrize("text", ["evet", "babam şeker hastası", "bilmiyorum", "yok ama babamda şeker var"])
def test_f4_other_replies_to_the_choice_are_not_none(text: str) -> None:
    assert "none" not in [c.value for c in understand(FAMILY, text).candidates], text


def test_f4_a_bare_no_needs_a_var_mi_question_with_a_none_option() -> None:
    no_none = replace(FAMILY, options={k: v for k, v in FAMILY.options.items() if k != "none"})
    assert read(no_none, "yok") == []
    other_question = replace(FAMILY, question="Hangileri? Birden fazlasını seçebilirsiniz.")
    assert read(other_question, "yok") == []


# --------------------------------------------------------------------------- F4.4 answer with intent


def test_f4_an_answer_with_why_asked_on_a_multi_choice_keeps_both() -> None:
    got = understand(FAMILY, "ne alakası var. bilmem, yok")  # live (intent only)
    assert got.intent == "why_asked"
    assert [(c.value, c.confidence) for c in got.candidates] == [("none", N)]


def test_f4_an_answer_with_why_asked_on_a_single_choice_keeps_both() -> None:
    onset = term("dahiliye", "onset")
    got = understand(onset, "ne alakası var, 3 gündür")
    assert got.intent == "why_asked"
    assert [(c.value, c.confidence) for c in got.candidates] == [("few_days", N)]


def test_f4_why_asked_alone_on_a_choice_is_only_the_intent() -> None:
    got = understand(FAMILY, "ne alakası var")
    assert got.intent == "why_asked" and got.candidates == ()


def test_f4_yes_no_answer_with_intent_is_kept() -> None:
    got = understand(ALLERGIES, "yok. ne alakası var")
    assert got.intent == "why_asked" and [(c.value, c.confidence) for c in got.candidates] == [("no", N)]


# --------------------------------------------------------------------------- F4.5 a bare medicine class


@pytest.mark.parametrize(
    "text", ["tansiyon hapi", "tansiyon hapı", "şeker ilacı", "kan sulandırıcı", "tansiyon ilacı kullanıyom"]
)
def test_f4_a_bare_medicine_class_is_yes_checked_plus_an_entry(text: str) -> None:
    got = understand(MEDS, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)], text
    r = list_reply("current_medicines", text)
    assert r is not None and r.list_item_id == "medicine_list", text
    assert [e.reason for e in r.entries] == ["class_only"] and r.entries[0].drug_class


@pytest.mark.parametrize(
    "text",
    [
        "tansiyon hapi yok",  # a negation
        "tansiyon hapi kullanmıyorum",
        "annemin tansiyon hapı",  # a relative
        "tansiyon hapı mı?",  # a question
    ],
)
def test_f4_a_class_with_a_denial_or_occasional_use_is_not_yes(text: str) -> None:
    assert ("yes", N) not in read(MEDS, text) and ("yes", C) not in read(MEDS, text), text
    assert list_reply("current_medicines", text) is None, text


def test_f4_a_class_alone_is_no_entry_for_the_allergy_question() -> None:
    assert list_reply("allergies", "tansiyon hapı") is None


# --------------------------------------------------------------------------- F4.6 "bilmiyorum. hiç ölçmedim"


@pytest.mark.parametrize(
    "text",
    ["bilmiyorum. hiç ölçmek yok", "bilmiyorum hiç ölçmedim", "bilmiyorum, ölçmek yok", "bilmem ölçtürmedim"],
)
def test_f4_not_known_then_never_measured_is_unknown(text: str) -> None:
    assert says_not_known(text)
    assert read(GLUCOSE, text) == [("unknown", N)], text


def test_f4_a_measured_value_is_still_read() -> None:
    assert read(GLUCOSE, "250 çıktı") == [(250, C)]


# --------------------------------------------------------------------------- F5 as-needed use


@pytest.mark.parametrize(
    "text",
    [
        "ateş çıkınca şurup veriyorum",
        "ateşi çıkınca ateş düşürücü veriyorum",
        "gerektikçe ağrı kesici içiyorum",
        "ağrıyınca parol içiyorum",
        "başım ağrıyınca ilaç alıyorum",
        "ihtiyaç halinde kullanıyorum",
        "ateş yükselince şurup veriyorum",
    ],
)
def test_f5_as_needed_use_is_never_regular_use(text: str) -> None:
    assert occasional_use(text), text
    # Pack revision 15 (sign-off item 24, reverses R7-m5): a checked yes, never regular use; the
    # entry carries the as-needed note (test_signoff_r15).
    assert read(MEDS, text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text",
    [
        "her sabah kalkınca tansiyon hapı içiyorum",  # regular, with a when-converb
        "sabah kalkınca ilacımı içiyorum",  # getting up is no symptom
        "dışarı çıkınca maske takıyorum",
    ],
)
def test_f5_a_when_converb_that_is_no_symptom_is_not_as_needed(text: str) -> None:
    assert not occasional_use(text), text


# --------------------------------------------------------------------------- F6 drowsy needs a real cue


@pytest.mark.parametrize(
    "text",
    [
        "uyku mafi. hep yorgun ben",  # P7, live: closed the story as a red flag
        "uyku yok",
        "uykusuzum",
        "uyuyamıyorum",
        "çok yorgunum",
        "gece uyumak az",
    ],
)
def test_f6_sleeplessness_or_fatigue_is_no_drowsiness_cue(text: str) -> None:
    assert yes_cue_missing("drowsy_confused", "yes", text, [(0, len(text))])


@pytest.mark.parametrize(
    "text",
    [
        "çok uykulu",
        "sürekli uyukluyor",
        "uyandıramıyoruz",
        "kafam karışık",
        "kafası karıştı",
        "şaşkın şaşkın bakıyor",
        "ne yaptığını bilmiyor",
        "uyku yok ama kafam çok karışık",
    ],
)
def test_f6_a_real_cue_keeps_the_yes(text: str) -> None:
    assert not yes_cue_missing("drowsy_confused", "yes", text, [(0, len(text))])


def test_f6_the_cue_is_read_in_the_clause_of_the_span() -> None:
    text = "kafam karışık değil. uyku mafi, hep yorgun"
    start = text.index("uyku")
    assert yes_cue_missing("drowsy_confused", "yes", text, [(start, start + 9)])
    text = "dün akşamdan beri çok uykulu"
    assert not yes_cue_missing("drowsy_confused", "yes", text, [(text.index("uykulu"), len(text))])


def test_f6_only_a_yes_on_a_listed_item_needs_a_cue() -> None:
    assert not yes_cue_missing("drowsy_confused", "no", "uyku yok", [(0, 8)])
    assert not yes_cue_missing("fatigue", "yes", "çok yorgunum", [(0, 12)])


@pytest.mark.parametrize("text", ["uyku mafi. hep yorgun ben", "uyku yok, çok yorgunum"])
def test_f6_the_reader_never_reads_sleeplessness_as_drowsy_yes(text: str) -> None:
    # P7's reply to the drowsiness question: no sleep and tired is a checked no, never a yes.
    assert read(DROWSY, text) == [("no", N)], text
