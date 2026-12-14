"""Sim review round 7 (2026-12-12): R7-C1, R7-M1, R7-M3, R7-M4, R7-m5, R7-m6. Every quoted patient reply,
read against the real pack items (and the department decision tables' cues, as the booth reads them).

* R7-C1: a red-flag cue inside a question or a fear ("bu felç mi?", "felç olur muyum diye korkuyorum")
  never affirms the flag. Beside a denial it is a checked no; alone the reader abstains (``question``).
  A cue the patient affirms keeps winning ("sağ elim tutmadı, felç mi bu?" is a checked yes, R5-C1).
* R7-M1: limited-Turkish not knowing ("bilmemek", "ben bilmemek") and, for a diagnosis item, "never
  tested" ("hiç test olmamak") are a checked unknown, never a confident no; also in an end-check edit.
* R7-M3: Karadeniz "-ayi/-eyi", the negative "-mayi/-meyi" (clause end) and "-erum/-arum".
* R7-M4: "şimdi söyledim" (I just said) is no time cue; "aynı soru" is glue.
* R7-m5: to the regular-use question, occasional use ("ara sıra", "arada", "bazen", "lazım olunca",
  "nadiren") is a checked no, with or without a "yok".
* R7-m6: said-words ("dedim", "söyledim", "dedim ya") are no part of a list's free text.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.decision_model import alert_cues, load_tables
from onvizit_protocols.edit_reading import read_yes_no_edit
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import says_not_known, strip_said_words, understand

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


WEAKNESS = term("noroloji", "sudden_one_side_weakness")
SEIZURE = term("pediatri", "child_seizure")
DIABETES = term("dahiliye", "diabetes")
HTN = term("dahiliye", "hypertension")
CHRONIC_ILLNESS = term("dahiliye", "chronic_illness")
MEDS = term("dahiliye", "current_medicines")


# --------------------------------------------------------------------------- R7-C1


@pytest.mark.parametrize(
    "text",
    [
        "hayir yok. bu felc mi yoksa?? korkutmayin beni",  # P2, live (a false RED)
        "hayir yok. bu felc mi yoksa??",  # probe
        "yok. bu felc mi",  # probe
        "yok ama felç olur muyum diye korkuyorum",  # probe
        "hayır, felç mi geçiriyorum?",
        "yok yok. inme mi bu?",
        "hayır öyle bir şey olmadı, felç diye korkuyorum",
    ],
)
def test_r7_c1_a_denial_beside_a_frightened_question_is_a_checked_no(text: str) -> None:
    got = understand(WEAKNESS, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", N)], text
    assert got.abstain is None


@pytest.mark.parametrize(
    "text", ["felç mi bu?", "bu felç mi", "felç olur muyum diye korkuyorum", "felç olabilir mi?", "felç?"]
)
def test_r7_c1_a_frightened_question_alone_abstains_never_yes(text: str) -> None:
    got = understand(WEAKNESS, text)
    assert got.candidates == () and got.abstain == "question", text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("sağ elim tutmadı, felç mi bu?", [("yes", N)]),  # an affirmed symptom cue plus a fear: yes
        ("elim tutmadı felç mi geçirdim acaba", [("yes", N)]),
        ("felç geçirdim", [("yes", N)]),
        ("hayir yok", [("no", N)]),
        ("hayir yok. korkutmayin beni", [("no", N)]),
    ],
)
def test_r7_c1_affirmed_cues_and_plain_answers_keep_their_reading(text: str, expected: list) -> None:
    assert read(WEAKNESS, text) == expected


def test_r7_c1_a_fit_asked_about_beside_a_denial_is_no() -> None:
    assert read(SEIZURE, "yok, havale mi geçiriyor?") == [("no", N)]
    assert read(SEIZURE, "havale geçirdi") == [("yes", N)]


# --------------------------------------------------------------------------- R7-M1


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (DIABETES, "bilmemek"),  # P7, probe
        (DIABETES, "ben bilmemek"),  # P7, live (the abstained reply before "hiçbiri")
        (DIABETES, "hiç test olmamak"),  # probe
        (DIABETES, "bilmemek, hiç test olmamak. babam şeker hastası"),  # P7's end-check edit
        (DIABETES, "bilmiyor"),
        (DIABETES, "bilmez"),
        (DIABETES, "bilmeyrum"),
        (HTN, "hiç doktora gitmedim"),
        (HTN, "hiç tahlil olmadı"),
        (CHRONIC_ILLNESS, "hiç test olmadım"),
        (CHRONIC_ILLNESS, "hiç tetkik yaptırmadım"),
    ],
)
def test_r7_m1_not_knowing_and_never_tested_is_a_checked_unknown(item: ItemTerms, text: str) -> None:
    assert read(item, text) == [("unknown", N)], text


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (DIABETES, "bilmiyorum", [("unknown", C)]),  # unchanged
        (DIABETES, "yok", [("no", C)]),
        (DIABETES, "hiç test olmadım ama şekerim yok", [("no", N)]),  # the explicit no still counts
        # Sim review r15 m4 (supersedes R6-M6 for allergies): not knowing of an allergy is unknown.
        (term("dahiliye", "allergies"), "yok bilmeyrum oyle bisey", [("unknown", N)]),
        (term("dahiliye", "fever_present"), "hiç test olmadım", []),  # not a diagnosis item: no unknown
    ],
)
def test_r7_m1_other_readings_stay(item: ItemTerms, text: str, expected: list) -> None:
    got = read(item, text)
    if expected:
        assert got == expected, text
    else:
        assert ("unknown", N) not in got and ("unknown", C) not in got, text


def test_r7_m1_the_end_check_edit_reads_unknown() -> None:
    edit = read_yes_no_edit(DIABETES, "bilmemek, hiç test olmamak. babam şeker hastası")
    assert edit.value == "unknown"


@pytest.mark.parametrize(
    ("text", "unsure"),
    [
        ("ben bilmemek", True),
        ("bilmemek", True),
        ("hiç test olmamak", True),
        ("hiç tahlil yaptırmadım", True),
        ("hiçbiri", False),
        ("hiçbiri yok", False),
    ],
)
def test_r7_m1_says_not_known(text: str, unsure: bool) -> None:
    assert says_not_known(text) is unsure


# --------------------------------------------------------------------------- R7-M3


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("biraz nefesim daralayi merdivende. ter yok", "biraz nefesim daralıyor merdivende. ter yok"),  # P1
        (
            "otururken olmayi, durunca birkac dakkada geciyi",
            "otururken olmuyor, durunca birkaç dakikada geçiyor",
        ),
        ("tansiyonum var, tansiyon hapi icerum", "tansiyonum var, tansiyon hapı içiyorum"),  # P1
        ("iki aydir", "iki aydır"),
        ("tirda oturuyom", "tırda oturuyorum"),
        ("yokusta sikisiyi", "yokuşta sıkışıyor"),
        ("artik yok", "artık yok"),
        # never a progressive: an accusative before its verb, a noun, a root that is no verb
        ("sigara icmeyi biraktim", "sigara içmeyi biraktim"),
        ("olayi anlattim", "olayı anlattim"),
        ("kapiyi actim", "kapiyi actim"),
    ],
)
def test_r7_m3_karadeniz_forms(text: str, expected: str) -> None:
    assert normalise_tr(text) == expected


# --------------------------------------------------------------------------- R7-M4


@pytest.mark.parametrize(
    ("text", "confidence"),
    [
        ("yok, şimdi söyledim. aynı soru", N),  # P7, live (an abstention before)
        ("yok, şimdi söyledim", N),
        ("yok az önce dedim", N),
        ("yok. aynı soru", C),
        ("aynı soru. yok", C),
    ],
)
def test_r7_m4_just_said_is_no_time_cue(text: str, confidence: str) -> None:
    got = understand(CHRONIC_ILLNESS, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", confidence)], text
    assert got.abstain is None


def test_r7_m4_now_stays_a_time_cue() -> None:
    pain = term("dahiliye", "pain_present")
    assert understand(pain, "merdivende ağrıyor, şimdi yok").abstain == "episodic"


# --------------------------------------------------------------------------- R7-m5


@pytest.mark.parametrize(
    "text",
    [
        "agri kesici iciyom ara sira",  # P3, live (a yes before)
        "agri kesici iciyom arada",
        "ağrı kesici bazen içiyorum",
        "lazım olunca ağrı kesici içiyorum",
        "nadiren ağrı kesici alıyorum",
        "arada bir",
        "ihtiyaç olunca içiyorum",
        "yok. agrikesici iciyom arada",  # R6, unchanged
        "yok. ağrı kesici içiyom ara sıra",
    ],
)
def test_r7_m5_occasional_use_is_a_checked_no(text: str) -> None:
    # Pack revision 15 (2026-12-14, sign-off item 24) reverses R7-m5: occasional or as-needed use is a
    # checked yes, with the as-needed note on the medicine entry (test_signoff_r15).
    assert read(MEDS, text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text",
    [
        "soyledim ya agri kesici iciyom neredeyse hergun, parol bazen de apranax",  # regular use wins
        "her gün tansiyon ilacı içiyorum, ağrı kesici ara sıra",
        "dedim ya tansiyon hapi iciyrum",
        "bu arada tansiyon hapı içiyorum",  # "bu arada": by the way, no occasional use
    ],
)
def test_r7_m5_regular_use_stays_yes(text: str) -> None:
    assert read(MEDS, text) == [("yes", N)], text


# --------------------------------------------------------------------------- R7-m6


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ağrı kesici dedim. adını bilmem", "ağrı kesici. adını bilmem"),  # P3, live
        ("dedim ya aspirin", "aspirin"),
        ("parol, söyledim ya", "parol"),
        ("metformin söylemiştim, bir de aspirin", "metformin, bir de aspirin"),
        ("aspirin", "aspirin"),
        ("dedim", "dedim"),  # nothing left: kept as said
    ],
)
def test_r7_m6_said_words_leave_a_list_text(text: str, expected: str) -> None:
    assert strip_said_words(text) == expected
