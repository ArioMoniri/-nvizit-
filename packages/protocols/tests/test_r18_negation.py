"""Simulation round 18 (rules only), negation and morphology in the deterministic readers. Each case replays a
quoted reply of the round-18 transcripts.

* C1: a medicine name is never a negated verb ("kumadin" reads like "-madı"); a name with "dedim ya" is a
  checked yes plus the entry.
* C2: "<name> değil (o başka)" denies that entry.
* M2: a story red flag said in a negated clause ("bayılma falan da olmadı") is no told fact; an affirmed one
  still is.
* M5: Azerbaijani no words and negative present ("yox", "yoxdu", "içmirem", "değilem"), always checked.
* M10: "bi kaç aydır" to a weeks item is a range, never the "bi" as 1.
* m2: a prescriber beside a first-person use verb; "2 gündür" is never a dose.
* m8: the "-abil-" ability suffix keeps its "i" when letters are restored.
"""

from __future__ import annotations

import pytest
from test_r9_reader import read, term

from onvizit_protocols.answer_support import tr_negative_verb
from onvizit_protocols.medicines import list_reply, parse_medicines
from onvizit_protocols.narrative_fill import alert_fact_from_narrative
from onvizit_protocols.normalise_tr import normalise_tr

N, C = "needs_check", "confident"

MEDS = term("ortopedi", "current_medicines")
COUGH = term("gogus_hastaliklari", "cough_weeks")
SYNCOPE = [("bayil",), ("kendimden", "gec")]

# --------------------------------------------------------------------------- C1


def test_c1_a_heard_brand_is_never_a_negated_verb() -> None:
    assert not tr_negative_verb("kumadin")
    assert tr_negative_verb("kullanmadim")  # real negations stay


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("kumadin dedim ya kalp icin", [("yes", N)]),  # P5, live: was a "no"
        ("coumadin içiyorum", [("yes", N)]),
        ("kumadini bıraktım", [("no", N)]),
    ],
)
def test_c1_regular_medicines(text: str, expected: list[tuple[str, str]]) -> None:
    assert read(MEDS, text) == expected


def test_c1_the_name_said_with_dedim_ya_is_offered_as_the_entry() -> None:
    reply = list_reply("current_medicines", "kumadin dedim ya kalp icin")
    assert reply is not None and [e.name for e in reply.entries] == ["Coumadin"]


# --------------------------------------------------------------------------- C2


@pytest.mark.parametrize(
    "text",
    [
        "glifor bi de tansiyon hapi, kutusu evde, coraspin degil o baska",  # P3, live
        "coraspin değil o başka",
        "aspirin değil, tansiyon hapı",
        "coraspin degil",
        "coraspin de değil",
    ],
)
def test_c2_a_denied_name_is_no_entry(text: str) -> None:
    names = [e.name for e in parse_medicines(text)]
    assert "Coraspin" not in names and "Aspirin" not in names


def test_c2_the_other_entries_stay() -> None:
    names = [
        e.name for e in parse_medicines("glifor bi de tansiyon hapi, kutusu evde, coraspin degil o baska")
    ]
    assert names[0] == "Glifor" and len(names) == 2
    assert [e.name for e in parse_medicines("aspirin değil coraspin")] == ["Coraspin"]


# --------------------------------------------------------------------------- M2


@pytest.mark.parametrize(
    "text",
    [
        "kalbim cok carpiyo, bayılma falan da olmadı çok şükür",  # P3, live: raised a syncope alert
        "bayilma olmadi",
        "bayılma yok",
    ],
)
def test_m2_a_denied_story_red_flag_is_no_told_fact(text: str) -> None:
    assert alert_fact_from_narrative(text, "syncope", SYNCOPE) is None


@pytest.mark.parametrize(
    "text",
    [
        "dün bayıldım",
        "bayıldım kusmadım",  # the negated verb is another symptom's
        "kendimden gectim hic hatirlamiyorum",
    ],
)
def test_m2_an_affirmed_story_red_flag_still_alerts(text: str) -> None:
    assert alert_fact_from_narrative(text, "syncope", SYNCOPE) is not None


def test_m2_the_cue_words_themselves_are_no_denial() -> None:
    assert alert_fact_from_narrative("kanama durmuyor", "bleeding", [("kanama", "durmu")]) is not None


# --------------------------------------------------------------------------- M5


@pytest.mark.parametrize("text", ["yox, derman icmirem", "yoxdu dedim ya", "yox", "icmirem"])
def test_m5_azerbaijani_no_is_a_checked_no(text: str) -> None:
    assert read(MEDS, text) == [("no", N)]


def test_m5_a_red_flag_is_never_a_confident_no_from_yox() -> None:
    weakness = term("noroloji", "sudden_one_side_weakness")
    assert all(conf != C for v, conf in read(weakness, "yox") if v == "no")


@pytest.mark.parametrize("word", ["demir", "tamir", "emir"])
def test_m5_a_noun_in_mir_is_no_negation(word: str) -> None:
    assert not tr_negative_verb(word)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("degilem", "değilim"),
        ("icmirem", "içmiyorum"),
        ("isitma", "ateş"),
        ("qarin", "karın"),
        ("terefde", "tarafta"),
        ("edirem", "ediyorum"),
        ("titreyirem", "titriyorum"),
        ("derman", "ilaç"),
    ],
)
def test_m5_azerbaijani_forms_normalised(text: str, expected: str) -> None:
    assert normalise_tr(text) == expected


# --------------------------------------------------------------------------- M10


def test_m10_a_few_months_is_a_checked_range_in_weeks() -> None:
    assert read(COUGH, "bilmiyorum tam, bi kac aydir galiba") == [(12, N), (8, N)]


@pytest.mark.parametrize("text", ["bi kac aydir", "birkac aydir", "bir kaç gündür", "birkaç haftadır"])
def test_m10_a_few_is_never_one(text: str) -> None:
    assert 1 not in [v for v, _ in read(COUGH, text)]


# --------------------------------------------------------------------------- m2


def test_m2_prescriber_beside_own_use_verb() -> None:
    text = "aile hekimi augmentin verdi 2 gündür içiyorum"
    assert read(term("kulak_burun_bogaz", "current_medicines"), text) == [("yes", N)]
    reply = list_reply("current_medicines", text)
    assert reply is not None and [e.name for e in reply.entries] == ["Augmentin"]
    [entry] = parse_medicines(text)
    assert entry.dose is None


def test_m2_someone_elses_medicine_stays_out() -> None:
    assert list_reply("current_medicines", "annem aspirin veriyor") is None
    assert list_reply("current_medicines", "doktor coraspin yazdi ama icmiyorum") is None


# --------------------------------------------------------------------------- m8


@pytest.mark.parametrize(
    ("text", "expected"),
    [("yutabiliyorum", "yutabiliyorum"), ("olabilir", "olabilir"), ("gelebilir", "gelebilir")],
)
def test_m8_the_ability_suffix_keeps_its_i(text: str, expected: str) -> None:
    assert normalise_tr(text) == expected
