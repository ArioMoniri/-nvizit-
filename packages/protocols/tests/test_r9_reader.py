"""Sim review round 9 (2026-12-12): C1, C2, C3, M2, M3, M4, M6, M8 and the round-8 open medicine bug.
Every quoted reply was typed by a simulated patient (or is a probe next to one), read against the real
pack items as the booth reads them (the department decision table's alert cues included).

* C1: a typo in a symptom-negative verb ("tuttamadı") is never a "no" on one-sided weakness; a red flag
  the story already told "yes" is read "no" only with an explicit no word.
* C2: "yok ama uyanıyor", "yok sadece normal görüyorum": reassurance after a no is never a "yes".
* C3: an end-check edit never adds a code from a kin word ("annemde migren var").
* M2: the dialect reply is read through ``normalise_tr``; a hedge on a cause clause lowers nothing;
  relief with rest ("durunca geçiyor") is a no to the breathlessness-at-rest flag.
* M3: "bir şey" is no number; "şimdi … yok" is a 0; "tuttuğu zaman" is a peak; "now" stops at "ama".
* M4: an exact option blocks a fuzzy one; "olmuyor" negates an option; "kusma sordun" is no answer;
  "Hiçbiri" with another option is never a valid answer.
* M6: "adını bilmiyorum" is about a name, not the question; "hap içiyorum" is a yes.
* M8: a no, then "ama" about something else is a checked no; "olmayi" is a negation.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.decision_model import load_tables, table_terms
from onvizit_protocols.edit_reading import read_choice_edit
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import symptom_negative, understand

CONTENT = Path(__file__).resolve().parents[3] / "content"
REG = PackRegistry.load(CONTENT / "packs")
TABLES = load_tables(CONTENT / "decision")
N = "needs_check"
C = "confident"


def term(dept: str, item_id: str) -> ItemTerms:
    locs = [REG.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    t = item_terms(REG.pack(dept), item_id, locs)
    return table_terms(TABLES[dept], t) if t.red_flag and dept in TABLES else t


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def values(item: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(item, text).candidates]


WEAKNESS = term("noroloji", "sudden_one_side_weakness")
LETHARGY = term("pediatri", "child_lethargy")
VISION = term("noroloji", "vision_change")
CHEST = term("kardiyoloji", "chest_pain_present")
BREATHLESS = term("kardiyoloji", "cp_breathless")
BREATHLESS_REST = term("kardiyoloji", "cp_breathless_rest")
REST_20 = term("kardiyoloji", "cp_rest_20min")
SEVERITY_K = term("kardiyoloji", "severity")
SEVERITY_N = term("noroloji", "severity")
BACK = term("ortopedi", "back_pain_aggravating")
AURA = term("noroloji", "aura_type")
DIGESTIVE = term("dahiliye", "digestive_symptoms")
FAMILY = term("noroloji", "family_history")
CHRONIC = term("dahiliye", "chronic_conditions")
MEDS_K = term("kardiyoloji", "current_medicines")
MEDS = term("dahiliye", "current_medicines")
BREATHING = term("dahiliye", "rapid_breathing")


# --------------------------------------------------------------------------- C1 symptom-negative typos


@pytest.mark.parametrize(
    "text",
    [
        "dedim ya, sabah sağ elim tuttamadı bardağı.",  # P6, as typed
        "sağ elim tuttamadı",
        "sağ elim tutamadi",
        "elimi tutamıyodum",
        "bardağı tutamadım geçti",
        "sağ elim tuamadı",  # a dropped letter
        "kolumu kaldıramadm",
    ],
)
def test_c1_symptom_negative_typos_are_never_a_no(text: str) -> None:
    got = understand(WEAKNESS, text)
    assert "no" not in [c.value for c in got.candidates], text
    assert [c.value for c in got.candidates] in (["yes"], []), text
    if not got.candidates:
        assert got.abstain is not None, text


@pytest.mark.parametrize(
    ("word", "negative"),
    [
        ("tuttamadi", True),
        ("tutamadi", True),
        ("tuamadi", True),
        ("tutamiyodum", True),
        ("kaldiramadm", True),
        ("gelmedi", False),  # "did not come": a plain negation
        ("dinmedi", False),
        ("gelmiyor", False),
        ("olmadi", False),
    ],
)
def test_c1_symptom_negative_matches_doubled_letters_and_one_typo(word: str, negative: bool) -> None:
    assert symptom_negative(word) is negative


TOLD_WEAKNESS = replace(WEAKNESS, told_yes=True)


@pytest.mark.parametrize("text", ["uyuşmadı", "elim uyuşmadı", "kolum tutuyor şimdi, uyuşmuyor"])
def test_c1_a_told_red_flag_is_never_denied_by_a_negative_verb_alone(text: str) -> None:
    got = understand(TOLD_WEAKNESS, text)
    assert not got.candidates and got.abstain is not None, text


@pytest.mark.parametrize("text", ["hayır uyuşmadı", "yok", "hayır olmadı", "olmadı"])
def test_c1_a_told_red_flag_takes_an_explicit_no(text: str) -> None:
    assert read(TOLD_WEAKNESS, text) == [("no", N)], text


def test_c1_the_told_guard_needs_the_told_yes() -> None:
    assert read(WEAKNESS, "uyuşmadı") == [("no", N)]


# --------------------------------------------------------------------------- C2 reassurance after a no


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (LETHARGY, "yok ama uyanıyor"),
        (LETHARGY, "yok, ateşliyken biraz halsiz ama uyanıyo, ateş düşünce oynuyo"),  # P5, as typed
        (VISION, "yok sadece normal görüyorum"),
        (VISION, "yok sadece o simsekler, gecince normal goruyorum"),  # P2, as typed
    ],
)
def test_c2_reassurance_after_a_no_is_never_a_yes(item: ItemTerms, text: str) -> None:
    got = understand(item, text)
    assert "yes" not in [c.value for c in got.candidates], text
    assert [(c.value, c.confidence) for c in got.candidates] in ([("no", N)], []), text


def test_c2_reassurance_reads_a_checked_no() -> None:
    assert read(LETHARGY, "yok ama uyanıyor") == [("no", N)]
    assert read(VISION, "yok sadece normal görüyorum") == [("no", N)]
    assert read(VISION, "yok sadece o simsekler, gecince normal goruyorum") == [("no", N)]


@pytest.mark.parametrize("text", ["yok ama uykusu biraz fazla", "hayır, sadece uykusu var"])
def test_c2_a_red_flag_after_a_leading_no_is_never_a_yes_without_its_cue(text: str) -> None:
    got = understand(LETHARGY, text)
    assert "yes" not in [c.value for c in got.candidates], text


def test_c2_a_red_flag_cue_after_a_leading_no_is_still_a_yes() -> None:
    assert read(LETHARGY, "yok ama çok uykulu, uyanmıyor") == [("yes", N)]


def test_c2_a_plain_item_after_a_no_is_still_a_checked_yes() -> None:
    assert read(CHEST, "yok, sadece merdivende sıkışıyor") == [("yes", N)]


# --------------------------------------------------------------------------- C3 kin words in edits


def test_c3_a_kin_word_never_adds_early_heart() -> None:
    edit = read_choice_edit(FAMILY, ["other"], "annemde migren var")
    assert edit.codes is None  # nothing an option says: the booth asks about that fact again
    assert edit.unmatched == ("annemde migren var",)


def test_c3_a_named_illness_beside_a_kin_word_still_counts() -> None:
    edit = read_choice_edit(FAMILY, ["other"], "babamda şeker var")
    assert edit.codes == ["other", "diabetes"]


def test_c3_a_relatives_illness_is_never_the_patients_own() -> None:
    edit = read_choice_edit(CHRONIC, [], "babamda şeker var")
    assert edit.codes is None or "diabetes" not in edit.codes


# --------------------------------------------------------------------------- M2 dialect, cause hedge, relief


@pytest.mark.parametrize(
    "text",
    [
        "biraz daralayi merdivende. sigaradandur herhal",  # P1, as typed
        "biraz daralıyor merdivende. sigaradandır herhalde",
        "biraz daralayi merdivende",
    ],
)
def test_m2_dialect_breathlessness_with_a_cause_hedge_is_a_checked_yes(text: str) -> None:
    assert read(BREATHLESS, text) == [("yes", N)], text


def test_m2_a_hedge_on_the_symptom_itself_still_lowers_it() -> None:
    assert values(BREATHLESS, "herhalde") == ["unknown"]
    assert read(BREATHLESS, "biraz daralıyor herhalde") == [("yes", N)]


@pytest.mark.parametrize(
    "text",
    [
        "yok, durunca geçiyor",
        "yok durunca geciyi",
        "dinlenince geçiyor",
        "durunca geçiyor",
        "dinlenince azalıyor",
    ],
)
def test_m2_relief_with_rest_is_a_no_to_breathlessness_at_rest(text: str) -> None:
    assert read(BREATHLESS_REST, text) == [("no", N)], text


@pytest.mark.parametrize(
    "text", ["evet dinlensem de gecmedi", "durunca bile geçmiyor", "evet ama durunca geçiyor"]
)
def test_m2_relief_that_fails_is_never_a_no(text: str) -> None:
    assert "no" not in values(BREATHLESS_REST, text), text


# --------------------------------------------------------------------------- M3 numbers


def test_m3_bir_sey_is_no_number_and_now_nothing_is_zero() -> None:
    got = values(SEVERITY_K, "simdi bir sey yok. merdivende olunca 5 6")  # P1, as typed
    assert 1 not in got
    # Sim review r12 (M12, reversing r11b m2): to the "şu anda" severity the now value 0 comes first,
    # then the numbers the patient said for the stairs.
    assert got == [0, 6, 5]
    assert values(SEVERITY_K, "şimdi bir şey yok") == [0]


@pytest.mark.parametrize("text", ["şimdi bişey yok, ağrı tutunca 7", "şu an bi şey yok, merdivende 7"])
def test_m3_bisey_forms_are_no_number(text: str) -> None:
    got = values(SEVERITY_K, text)
    assert 1 not in got and got == [0, 7], text  # r12 M12: the now value 0 first, then the said 7


def test_m3_dugu_zaman_is_a_peak_and_now_stops_at_ama() -> None:
    got = values(SEVERITY_N, "su an 4 diyim ama agri tuttugu zaman 8 9 oluyo")  # P2, as typed
    assert got[0] == 4
    assert set(got) == {4, 8, 9}


def test_m3_now_does_not_carry_across_a_contrast() -> None:
    assert values(SEVERITY_N, "şimdi 3, ama bazen 8")[0] == 3
    assert values(SEVERITY_N, "şimdi hafif ama 8 oluyor")[0] == 8


# --------------------------------------------------------------------------- M4 choices


@pytest.mark.parametrize("text", ["otururken dedim ya", "otururken"])  # P3, as typed
def test_m4_an_exact_option_blocks_a_fuzzy_one(text: str) -> None:
    assert values(BACK, text) == ["sitting"], text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("uyuşma olmuyor", []),
        ("uyusma olmuyo", []),
        ("gozumde isiklar zigzag, demistim bunu. uyusma olmuyo", ["gorme"]),  # P2, as typed
        ("gözümde ışıklar zigzag. uyuşma olmadı", ["gorme"]),
    ],
)
def test_m4_a_negative_verb_negates_its_option(text: str, expected: list[str]) -> None:
    assert values(AURA, text) == expected, text


def test_m4_an_option_the_patient_says_was_asked_is_no_answer() -> None:
    assert values(DIGESTIVE, "hicbiri. kusma simdi sordun ya") == ["none"]  # P7, as typed
    assert values(DIGESTIVE, "kusma sordunuz, yok") == []


def test_m4_none_and_another_option_are_never_offered_together() -> None:
    got = values(DIGESTIVE, "hiçbiri, ishal var")
    assert not ("none" in got and len(got) > 1)


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(REG)


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        (["none"], True),
        (["vomiting"], True),
        (["vomiting", "nausea"], True),
        (["none", "vomiting"], False),
        (["vomiting", "none"], False),
    ],
)
def test_m4_none_with_another_code_is_invalid(engine: SessionEngine, value: list[str], ok: bool) -> None:
    s = engine.replay(Log().start("dahiliye").events)
    assert engine.validate_answer(s, "digestive_symptoms", value) is ok


# --------------------------------------------------------------------------- M6 name unknown


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (MEDS_K, "tansiyon hapı içiyorum adını bilmiyorum"),  # P1 probe
        (MEDS_K, "hap alıyorum adını bilmem"),
        (MEDS, "ilaç içiyorum ama ismini bilmiyorum"),
    ],
)
def test_m6_not_knowing_a_name_is_no_unknown_answer(item: ItemTerms, text: str) -> None:
    assert read(item, text) == [("yes", N)], text


def test_m6_not_knowing_is_still_unknown() -> None:
    assert values(MEDS, "bilmiyorum") == ["unknown"]


def test_r8_open_a_stopped_medicine_is_no_current_use() -> None:
    assert "yes" not in values(MEDS, "tansiyon hapı içiyordum eskiden ama bıraktım")
    assert read(MEDS, "tansiyon hapı içiyordum eskiden ama bıraktım") == [("no", N)]


# --------------------------------------------------------------------------- M8 contrast about something else


def test_m8_a_no_then_ama_about_something_else_is_a_checked_no() -> None:
    assert read(BREATHING, "hayır. ama ağız çok kurumak") == [("no", N)]  # P7, as typed


def test_m8_a_no_then_an_unnamed_verb_still_abstains() -> None:
    got = understand(CHEST, "yok ama yokuşta ağırlaşıyor")
    assert not got.candidates and got.abstain == "episodic"


def test_m8_dialect_negation_with_quick_relief_is_a_no_to_rest_pain() -> None:
    assert read(REST_20, "yok. otururken olmayi. bir iki dakka geciyi dedim") == [("no", N)]  # P1, as typed


@pytest.mark.parametrize("text", ["yarım saat sürdü sonra geçti", "evet, 30 dakika sürdü, sonra geçti"])
def test_m8_long_rest_pain_is_never_a_no(text: str) -> None:
    assert "no" not in values(REST_20, text), text


@pytest.mark.parametrize(("raw", "out"), [("olmayu", "olmuyor"), ("olmuyi", "olmuyor")])
def test_m8_karadeniz_negative_forms_are_normalised(raw: str, out: str) -> None:
    assert normalise_tr(raw) == out


# --------------------------------------------------------------------------- guards on the new readings


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (LETHARGY, "yok ama normalden çok uyuyor"),  # more sleep than usual is the flag itself
        (term("noroloji", "sudden_speech_difficulty"), "hayır ama ağzım kaydı"),  # an alarm word
        (WEAKNESS, "hayır ama ağzım çarpıldı"),
        (BREATHING, "hayır ama nefesim daralıyor"),
        (REST_20, "geçti"),  # a bare "geçti" says nothing of rest
        (REST_20, "durunca geçiyor ama bir kere geçmedi"),
    ],
)
def test_red_flags_are_never_closed_by_the_new_readings(item: ItemTerms, text: str) -> None:
    assert "no" not in values(item, text), text
