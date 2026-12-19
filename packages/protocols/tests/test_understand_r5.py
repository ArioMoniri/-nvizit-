"""Sim review round 5 (2026-12-11): R5-C1, R5-M2, R5-M3. Every quoted reply, read against the real pack
item with the red-flag cues of its department's signed decision table (as the booth reads it).

* R5-C1: on a red-flag item, a clause that affirms the flag's own cues ("dışkım kömür gibiydi") wins over
  a denial in another clause ("kan görmedim"): a checked "yes", never a "no". Without cues a mixed reply
  is an abstention, never a "no".
* R5-M2: "dedim ya" with an earlier item's word is a correction only when it restates that item with a
  polarity word ("ateş yok dedim"), not a time clause ("ateşi düşünce oynuyo dedim ya").
* R5-M3: the patient's own words win: "babam gibi bende de şeker var" is the patient's diabetes, checked.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.decision_model import alert_cues, load_tables
from onvizit_protocols.understand import understand

CONTENT = Path(__file__).resolve().parents[3] / "content"
REG = PackRegistry.load(CONTENT / "packs")
TABLES = load_tables(CONTENT / "decision")
N = "needs_check"


def term(dept: str, item_id: str, cues: bool = True) -> ItemTerms:
    locs = [REG.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    t = item_terms(REG.pack(dept), item_id, locs)
    return replace(t, cues=alert_cues(TABLES[dept], item_id)) if cues and dept in TABLES else t


def read(item: ItemTerms, text: str, answered: tuple[ItemTerms, ...] = ()) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, answered).candidates]


BLOOD = term("dahiliye", "blood_vomit_stool")
BLOOD_NO_TABLE = term("dahiliye", "blood_vomit_stool", cues=False)


# --------------------------------------------------------------------------- R5-C1


R5_C1_MELENA = [
    "kan görmedim, dışkım kömür gibiydi",  # probe
    "kusmadım, kan görmedim. dışkım siyahtı",  # probe
    # P4's live reply, verbatim
    "Dedim ya … kapkara oldu … kömür gibi. Kan görmedim ama kırmızı değildi. Kusmadım.",
    "kapkara oldu ama kan yok",  # probe (was already a yes)
    "kan yok, katran gibi",
    "kan görmedim dışkım kömür gibiydi",  # no comma: the denial before the cue is another statement
    "kan görmedim ama dışkım simsiyahtı",
    "kırmızı kan yok. siyah dışkı oldu",
    "kusmukta kan yok, kakam kapkaraydı",
    "dedim ya kızım, geçen hafta iki kere kapkara oldu kömür gibi. kusmadım ama",  # sim r1 C6
]


@pytest.mark.parametrize("item", [BLOOD, BLOOD_NO_TABLE], ids=["table_cues", "built_in_cues"])
@pytest.mark.parametrize("text", R5_C1_MELENA)
def test_r5_c1_black_stool_is_a_checked_yes_whatever_else_is_denied(item, text):
    got = understand(item, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)], text
    assert got.abstain is None and got.intent is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("siyah dışkı yok", [("no", N)]),  # the cue itself denied
        ("kan yok, kapkara da değildi", [("no", N)]),
        ("kömür gibi değildi, kan da görmedim", [("no", N)]),
        ("hiç siyah dışkım olmadı", [("no", N)]),
        ("kan mafi", [("no", N)]),  # r3-03
        ("yok yok, kan mafi. ama gözüm biraz bulanık olmak bazen", [("no", N)]),  # r3-08: about the eye
        ("hayır", [("no", N)]),
        ("evet", [("yes", N)]),
    ],
)
def test_r5_c1_a_denied_cue_or_another_topic_keeps_its_reading(text, expected):
    assert read(BLOOD, text) == expected


def test_r5_c1_a_cue_verb_negated_by_its_suffix_is_no_affirmation():
    """ "kendimden geçmedim" (syncope cue "kendimden geç") is a denial, never the cue said."""
    syncope = term("kardiyoloji", "syncope")
    assert "yes" not in [c.value for c in understand(syncope, "hayır, kendimden geçmedim").candidates]
    assert read(syncope, "bayılmadım") == [("no", N)]
    assert read(syncope, "göğsüm ağrımadı ama bayıldım") == [("yes", N)]


def _red_flag_items_with_cues() -> list[tuple[str, str, tuple[str, ...]]]:
    out = []
    for dept, table in sorted(TABLES.items()):
        pack = REG.pack(dept)
        for item_id in sorted({i for a in table.alerts for i in a.items}):
            item = pack.items.get(item_id)
            if item is None or not item.red_flag:
                continue
            out += [(dept, item_id, cue) for cue in alert_cues(table, item_id)]
    return out


RED_FLAG_CUES = _red_flag_items_with_cues()
DENIALS = [
    "yok, ama {cue}",
    "hayır. {cue}",
    "{label} yok, {cue}",
    "hiç olmadı ama {cue}",
    "yok yok. {cue} oldu",
]


def test_r5_c1_every_department_red_flag_with_cues_is_covered():
    assert len({(d, i) for d, i, _ in RED_FLAG_CUES}) >= 25
    assert ("dahiliye", "blood_vomit_stool") in {(d, i) for d, i, _ in RED_FLAG_CUES}


@pytest.mark.parametrize(("dept", "item_id", "cue"), RED_FLAG_CUES, ids=lambda v: str(v))
def test_r5_c1_p6_a_red_flag_cue_after_a_denial_is_never_no(dept, item_id, cue):
    """P6: a red flag affirmed by its own signed cue is never read as "no", whatever the other clause
    denies; it is a checked yes for the patient to confirm."""
    item = term(dept, item_id)
    label = item.labels[0].split()[0].lower()
    for pattern in DENIALS:
        text = pattern.format(cue=" ".join(cue), label=label)
        got = understand(item, text)
        values = [c.value for c in got.candidates]
        assert "no" not in values, (dept, item_id, text)
        assert values == ["yes"], (dept, item_id, text, got)
        assert {c.confidence for c in got.candidates} == {N}


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("enfeksiyon_hastaliklari", "fever_stiff_neck", "ateşim yok, ama boynum kaskatı"),
        ("kardiyoloji", "cp_cold_sweat", "terleme yok. nefesim daralıyor biraz"),
        ("noroloji", "worst_headache", "hayır, ama başım çatlıyor"),
        # Pack revision 20 (sign-off item 1): the reduced-movements flag has reader cues now; its reply
        # "yok, bebek az oynuyor bugün" is a checked yes (test_signoff_r20, test_r23_reader).
    ],
)
def test_r5_c1_without_cues_a_mixed_red_flag_reply_abstains(dept, item_id, text):
    """No signed cue for the item: a denial beside other content is no reading (asked again), never a no."""
    # Pack revision 18 (sign-off item 2): the cold-sweat cues are story only (`reader: false`): the reply
    # reader, as the booth builds it (``table_terms``), has no cue for the flag.
    item = replace(term(dept, item_id, cues=False), cues=alert_cues(TABLES[dept], item_id, reader=True))
    assert item.red_flag and not item.cues
    got = understand(item, text)
    assert got.candidates == () and got.abstain is not None, got


def test_r5_c1_without_cues_a_plain_denial_is_still_a_checked_no():
    item = term("noroloji", "worst_headache")
    assert read(item, "hayır") == [("no", N)]
    assert read(item, "yok, hiç olmadı") == [("no", N)]


def test_r5_c1_non_red_flag_items_are_unchanged():
    pain = term("dahiliye", "pain_present")
    assert read(pain, "ağrı yok dedim. bacak bazen karıncalanmak ama") == [("no", N)]  # r3-09


# --------------------------------------------------------------------------- R5-M2

LETHARGY = term("pediatri", "child_lethargy")
CHILD_FEVER = term("pediatri", "child_fever")
P5 = "yok ateşi düşünce oynuyo dedim ya, ateşliyken biraz halsiz o kadar"


def test_r5_m2_a_time_clause_with_dedim_is_no_correction():
    got = understand(LETHARGY, P5, (CHILD_FEVER,))
    assert got.corrects_item is None
    assert read(LETHARGY, P5, (CHILD_FEVER,)) == read(LETHARGY, P5) == [("no", N)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ateş yok dedim", ("child_fever", "no")),
        ("ateşi var dedim ya", ("child_fever", "yes")),
        ("ne ateşi? ateş yok dedim, mafi yani yok", ("child_fever", "no")),
        ("ateş de yok dedim", ("child_fever", "no")),
    ],
)
def test_r5_m2_a_restated_earlier_item_is_still_a_correction(text, expected):
    cough = ItemTerms("cough", "yes_no", labels=("Öksürük",))
    assert understand(cough, text, (CHILD_FEVER,)).corrects_item == expected


@pytest.mark.parametrize(
    "text",
    [
        "ateşi düşünce oynuyor dedim ya",  # no polarity word for the fever
        "ateşliyken uyuyor dedim",
        "yok dedim ateşi olunca böyle",  # the polarity word is not about the fever
    ],
)
def test_r5_m2_no_correction_without_the_items_term_and_a_polarity_word_before_dedim(text):
    cough = ItemTerms("cough", "yes_no", labels=("Öksürük",))
    assert understand(cough, text, (CHILD_FEVER,)).corrects_item is None


# --------------------------------------------------------------------------- R5-M3

CHRONIC_DM = term("dahiliye", "chronic_conditions")
DIABETES = term("dahiliye", "diabetes")
HTN = term("dahiliye", "hypertension")


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (CHRONIC_DM, "babam gibi bende de şeker var", [("diabetes", N)]),  # probe
        (DIABETES, "babam gibi bende de şeker var", [("yes", N)]),  # probe
        (HTN, "annem gibi benim de tansiyonum var", [("yes", N)]),  # probe
        (CHRONIC_DM, "annem gibi bende de tansiyon var", [("hypertension", N)]),
        (CHRONIC_DM, "bende de şeker var babam gibi", [("diabetes", N)]),
        (CHRONIC_DM, "babamda şeker var ben de tansiyon hastasıyım", [("hypertension", N)]),
        (DIABETES, "babamda var bende yok", [("no", N)]),
    ],
)
def test_r5_m3_the_patients_own_words_win_over_a_named_relative(item, text, expected):
    got = understand(item, text)
    assert [(c.value, c.confidence) for c in got.candidates] == expected
    assert got.abstain is None


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CHRONIC_DM, "babam şeker var"),
        (CHRONIC_DM, "benim babamda şeker var"),  # "benim" is "my father's", not the patient's own
        (DIABETES, "babam şeker var"),
        (DIABETES, "benim annemde şeker var"),
    ],
)
def test_r5_m3_a_relatives_history_alone_still_abstains(item, text):
    got = understand(item, text)
    assert got.candidates == () and got.abstain == "other_person"


def test_r5_c1_a_red_flag_cue_said_with_why_asked_is_still_a_checked_yes():
    got = understand(BLOOD, "kan görmedim, dışkım kömür gibiydi. ne alakası var")
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)]
    assert got.intent == "why_asked"
    got = understand(BLOOD, "yok. ne alakası var")
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", N)]
