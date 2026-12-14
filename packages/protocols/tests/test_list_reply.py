"""A medicine (allergy, condition) name given as the reply to its yes/no question: the near-start fuzzy
lane, the everyday-word stop list, ``list_reply`` and the model lane's guards (owner report: "metoklioprit"
to "Her gün ya da düzenli kullandığınız bir ilaç var mı?" was "Sizi tam anlayamadım")."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols.medicines import (
    LIST_OPENERS,
    NEAR_SCORE,
    OK_SCORE,
    list_opener,
    list_reply,
    load_lexicons,
    model_entry,
    near_start_distance,
    nearest_names,
    parse_conditions,
    parse_medicines,
    plausible_name,
    unknown_words,
)

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"

# --------------------------------------------------------------------------- fuzzy matching


def test_the_live_misspelling_is_offered_as_metoklopramid_never_taken() -> None:
    assert load_lexicons().medicines.ingredient_of("metoklopramid") == "metoklopramid"
    [e] = parse_medicines("metoklioprit")
    assert (e.name, e.ingredient, e.match, e.status) == ("metoklopramid", "metoklopramid", "fuzzy", "check")
    assert e.score == NEAR_SCORE < OK_SCORE and e.suggestions == ("metoklopramid",)
    assert e.heard == "metoklioprit"


@pytest.mark.parametrize(
    ("text", "ingredient", "status"),
    [
        ("parasetamol", "parasetamol", "ok"),
        ("Parol", "parasetamol", "ok"),
        ("paracetamol", "parasetamol", "ok"),  # same sound
        ("metformil", "metformin", "check"),  # one edit, 9 letters
        ("metoklopramit", "metoklopramid", "ok"),
        ("metoklioprit günde 2", "metoklopramid", "check"),
        ("metoklopramidi", "metoklopramid", "ok"),  # a Turkish ending
    ],
)
def test_brand_and_generic_names_match(text: str, ingredient: str, status: str) -> None:
    [e] = parse_medicines(text)
    assert (e.ingredient, e.status) == (ingredient, status)


def test_near_start_lane_limits() -> None:
    # Both long, the same first five letters, at most 40% different.
    assert near_start_distance("metoklioprit", "metoklopramid") == 3
    assert near_start_distance("metok", "metoklopramid") is None  # too short
    assert near_start_distance("metxklioprit", "metoklopramid") is None  # differs within the start
    assert near_start_distance("metoklopramidxyzabc", "metoklopramid") is None  # lengths too far apart
    assert near_start_distance("atorvaxxxxxx", "atorvastatin") is None  # > 40% different


# Ordinary Turkish words (synthetic list) that must never be read as, or offered as, a medicine or a
# condition: words near a lexicon name are on the stop list (``_FUZZY_STOP``).
EVERYDAY = (
    "merhaba teşekkürler tamam anladım lütfen annem babam kardeşim komşum arkadaşım hastane eczane "
    "muayene randevu bekliyorum geldim gidiyorum çalışıyorum uyuyorum kahvaltı akşamüstü bilgisayar "
    "telefon televizyon arabam otobüs minibüs merdiven asansör mutfak banyo yatak battaniye pencere "
    "ekmek peynir zeytin domates salatalık patates makarna pirinç mercimek fasulye nohut elma armut "
    "portakal mandalina karpuz kavun çilek kiraz şeftali kayısı yoğurt ayran kahve limonata gazoz "
    "sigara egzersiz futbol yüzme bisiklet başım boğazım karnım midem göğsüm sırtım bacağım ağrıyor "
    "sızlıyor kaşınıyor öksürüyorum hapşırıyorum yorgunum halsizim pazartesi çarşamba perşembe "
    "cumartesi ağustos öğretmen mühendis emekli öğrenci istanbul ankara izmir antalya kayseri "
    "trabzon samsun bitkisel merhem şurup tahlil röntgen ultrason tomografi ameliyat pansuman "
    "demirci demircilik fıstık fıstığı parmak parmağım paragraf parazit paraşüt kalemlik kalorifer "
    "lavanta lavabo leblebi levrek lahana lokanta lokum losyon melisa menekşe mercan mermer asistan "
    "metropol paranoya parlamento metotlar metodik bahçede marketten pazardan fırından manavdan"
).split()


@pytest.mark.parametrize("word", EVERYDAY)
def test_everyday_words_are_never_names(word: str) -> None:
    assert parse_medicines(word) == [], word
    assert parse_conditions(word) == [], word
    # The model lane may still be asked about an everyday noun ("eczane"); it answers "not a
    # medicine" and nothing is offered. A verb form is never sent.
    if word.endswith(("yorum", "dim", "dım")):
        assert unknown_words("current_medicines", word) == [], word


# --------------------------------------------------------------------------- the yes/no reply


def test_openers_are_the_packs_list_triggers() -> None:
    """Each opener's "yes" activates the module of its list item, asked after it (common packs)."""
    for pack in ("common.yaml", "common_cocuk.yaml"):
        data = yaml.safe_load((PACKS / pack).read_text(encoding="utf-8"))
        items = {i["id"]: i for i in data["items"]}
        precedence = {(p["before"], p["after"]) for p in data.get("precedence") or []}
        for yes_no, target in LIST_OPENERS.items():
            if yes_no not in items:
                continue
            assert items[yes_no]["kind"] == "yes_no"
            if target not in items:
                continue
            module = items[target].get("module")
            assert any(
                t.get("when") == {"item": yes_no, "eq": "yes"} and module in t.get("activate_modules", [])
                for t in data.get("triggers") or []
            ), (pack, yes_no)
            assert (yes_no, target) in precedence, (pack, yes_no)
    assert list_opener("current_medicines") == ("medicine_list", "medicines")
    assert list_opener("allergies") == ("allergy_list", "allergies")
    assert list_opener("chronic_illness") == ("chronic_illness_list", "conditions")
    assert list_opener("pain_present") is None


@pytest.mark.parametrize(
    ("item_id", "text", "names"),
    [
        ("current_medicines", "metoklioprit", ["metoklopramid"]),
        ("current_medicines", "Metoklioprit", ["metoklopramid"]),
        ("current_medicines", "metformin", ["metformin"]),
        ("current_medicines", "metformin kullanıyorum", ["metformin"]),
        ("current_medicines", "parol 500 günde 2", ["Parol"]),
        ("current_medicines", "aspirin, metformin", ["Aspirin", "metformin"]),
        ("current_medicines", "aspirin ve metformin kullanıyorum", ["Aspirin", "metformin"]),
        ("current_medicines", "evet metformin", ["metformin"]),
        ("current_medicines", "coraspin her gün", ["Coraspin"]),
        ("current_medicines", "her gün parol içerim", ["Parol"]),
        ("allergies", "penisilin", ["penisilin"]),
        ("allergies", "penisilin alerjim var", ["penisilin"]),
        # the allergen lexicon (2026-12-12): an allergen named alone is yes plus that allergen
        ("allergies", "polen", ["Polen"]),
        ("allergies", "pamador", ["Domates"]),
        ("allergies", "kedi tüyü alerjim var", ["Kedi tüyü"]),
        ("chronic_illness", "şekerim var", ["Diyabet"]),
        ("chronic_illness", "guatr", ["Guatr"]),
    ],
)
def test_a_bare_name_is_yes_plus_the_entries(item_id: str, text: str, names: list[str]) -> None:
    r = list_reply(item_id, text)
    assert r is not None, text
    assert r.list_item_id == LIST_OPENERS[item_id]
    assert [e.name for e in r.entries] == names


@pytest.mark.parametrize(
    ("item_id", "text"),
    [
        ("current_medicines", "ilaç yok"),
        ("current_medicines", "hiç kullanmıyorum"),
        ("current_medicines", "ara sıra ağrı kesici"),  # R7-m5: occasional use is a no
        ("current_medicines", "ara sıra parol"),
        ("current_medicines", "parol lazım olunca"),
        ("current_medicines", "metformin bazen"),
        ("current_medicines", "parol yok"),
        ("current_medicines", "metformin kullanmıyorum"),
        ("current_medicines", "metformin içmem"),
        ("current_medicines", "metformin değil"),
        ("current_medicines", "hayır metformin"),
        ("current_medicines", "annem metformin kullanıyor"),
        ("current_medicines", "galiba metformin"),
        ("current_medicines", "metformin mi?"),
        ("current_medicines", "bilmiyorum"),
        # "tansiyon ilacı" (a class word, no name) is yes plus a class entry since sim review r8 F4:
        # tests/test_r8_reader.py.
        ("current_medicines", "yaz"),  # a 3-letter brand alone is an everyday word
        ("current_medicines", "metformin kullanıyorum çünkü şekerim var dedi doktor bana geçen sene"),
        ("current_medicines", "dün akşam metformin aldım ama iyi gelmedi"),
        ("allergies", "domatese alerjim yok"),
        ("chronic_illness", "annemde şeker var"),
        ("chronic_illness", "şeker yok"),
        ("pain_present", "metformin"),
    ],
)
def test_denials_and_sentences_keep_their_reading(item_id: str, text: str) -> None:
    assert list_reply(item_id, text) is None, text


def test_conditions_are_read_in_turkish_sessions_only() -> None:
    assert list_reply("chronic_illness", "diyabet", language="en") is None
    assert list_reply("current_medicines", "metformin", language="en") is not None


# Property: no reply with a denial, occasional use, not knowing or a relative ever becomes "yes".
NAMES = ["metformin", "parol", "aspirin", "metoklioprit", "Coraspin", "Beloc", "lantus", "penisilin"]
DENIALS = [
    "yok",
    "hayır",
    "değil",
    "kullanmıyorum",
    "içmiyorum",
    "almıyorum",
    "hiç kullanmadım",
    "ara sıra",
    "bazen",
    "lazım olunca",
    "nadiren",
    "bilmiyorum",
    "galiba",
    "sanırım",
    "emin değilim",
    "annem",
    "babamın",
    "kullanmam",
    "içmem",
    "bıraktım ama artık kullanmıyorum",
]
FILL = ["", "her gün", "500 mg", "günde 2", "evet", "ilaç", "kullanıyorum"]


@settings(max_examples=300, deadline=None)
@given(
    item=st.sampled_from(sorted(LIST_OPENERS)),
    names=st.lists(st.sampled_from(NAMES), min_size=1, max_size=3),
    denial=st.sampled_from(DENIALS),
    fill=st.sampled_from(FILL),
    where=st.integers(0, 3),
    sep=st.sampled_from([" ", ", ", ". ", " ve "]),
)
def test_a_denial_is_never_turned_into_yes(item, names, denial, fill, where, sep) -> None:
    words = [*names, fill] if fill else list(names)
    words.insert(min(where, len(words)), denial)
    text = sep.join(words)
    assert list_reply(item, text) is None, text


# --------------------------------------------------------------------------- the model lane's guards


def test_unknown_words_only_from_a_bare_reply() -> None:
    assert unknown_words("current_medicines", "xyzolex") == ["xyzolex"]
    assert unknown_words("current_medicines", "xyzolex kullanıyorum") == ["xyzolex"]
    assert unknown_words("current_medicines", "xyzolex yok") == []
    assert unknown_words("current_medicines", "metformin") == []  # the lexicon reads it already
    assert unknown_words("current_medicines", "merhaba") == []  # an everyday word
    assert unknown_words("current_medicines", "dün akşam xyzolex aldım") == []  # a sentence
    assert unknown_words("chronic_illness", "xyzolex") == ["xyzolex"]
    assert unknown_words("chronic_illness", "xyzolex", language="en") == []  # conditions: Turkish only
    assert unknown_words("pain_present", "xyzolex") == []


def test_model_choices_are_lexicon_names_and_guarded() -> None:
    names = nearest_names("metoklioprit")
    assert "metoklopramid" in names[:5] and len(names) == 20
    assert plausible_name("metoklioprit", "metoklopramid")
    assert not plausible_name("parol", "metformin")
    e = model_entry("metoklioprit", "metoklopramid")
    assert (e.name, e.ingredient, e.status, e.reason) == ("metoklopramid", "metoklopramid", "check", "model")
    # A name not in the lexicon, or implausible, is never shown: the patient's own words, unverified.
    for name in ("Metoklozin", "metformin", None):
        u = model_entry("metoklioprit", name)
        assert (u.name, u.ingredient, u.status, u.reason, u.heard) == (
            None,
            None,
            "check",
            "unverified",
            "metoklioprit",
        )


# --------------------------------------------------------------------------- voice (speech-to-text output)


@pytest.mark.parametrize(
    ("text", "name", "dose", "unit"),
    [
        ("metoklopramit", "metoklopramid", None, None),  # final devoicing as STT writes it
        ("parol bin", "Parol", 1000, None),
        ("parol bin miligram", "Parol", 1000, "mg"),
        ("glukofaj bin", "Glucophage", 1000, None),
        ("kumadin beş miligram", "Coumadin", 5, "mg"),
        ("metformin beş yüz", "metformin", 500, None),
        ("beloc yarım", "Beloc", 0.5, None),
        ("şey hani metformin bin", "metformin", 1000, None),
        ("koraspin yüz", "Coraspin", 100, None),
        ("lasiks kırk", "Lasix", 40, None),
        ("ötiroks elli", "Euthyrox", 50, None),
    ],
)
def test_names_as_speech_to_text_writes_them(text, name, dose, unit) -> None:
    r = list_reply("current_medicines", text)
    assert r is not None, text
    [e] = r.entries
    assert (e.name, e.dose, e.unit) == (name, dose, unit)


@pytest.mark.parametrize("text", ["ensülin", "insülin yirmi beş ünite", "ensulin gece"])
def test_insulin_heard_any_way_is_yes_plus_an_insulin_entry(text) -> None:
    r = list_reply("current_medicines", text)
    assert r is not None and r.entries[0].drug_class == "insulin", text


# --------------------------------------------------------------------------- past diagnoses, ICD-10


@pytest.mark.parametrize(
    ("text", "code", "icd"),
    [
        ("şeker", "diabetes", None),
        ("tansiyon", "hypertension", None),
        ("astım", "asthma", None),
        ("guatr", "goitre", None),
        ("diyabet", "diabetes", None),
        ("hipertansiyon", "hypertension", None),
        ("KOAH", "copd", None),
        ("E11", "diabetes", "E11"),
        ("e11.9", "diabetes", "E11.9"),
        ("e on bir", "diabetes", "E11"),
        ("I10", "hypertension", "I10"),
        ("ı on", "hypertension", "I10"),
        ("ı10", "hypertension", "I10"),
        ("J45", "asthma", "J45"),
        ("je kırk beş", "asthma", "J45"),
        ("J44", "copd", "J44"),
        ("e sıfır üç", "hypothyroidism", "E03"),
        ("ne on sekiz", "ckd", "N18"),  # revision 14: N18 is chronic kidney disease, its own entry
        ("ı kırk sekiz", "arrhythmia", "I48"),
        ("kodu ı yirmi beş", "coronary", "I25"),
        ("diyabet E11", "diabetes", "E11"),
    ],
)
def test_conditions_by_everyday_medical_name_or_icd_code(text, code, icd) -> None:
    r = list_reply("chronic_illness", text)
    assert r is not None, text
    [e] = r.entries
    assert (e.code, e.icd) == (code, icd)


def test_an_icd_code_alone_is_checked_and_an_unmapped_one_kept_as_said() -> None:
    [e] = parse_conditions("E11")
    assert (e.name, e.code, e.icd, e.status, e.reason) == ("Diyabet", "diabetes", "E11", "check", "icd")
    [u] = parse_conditions("K58")
    assert (u.name, u.code, u.icd, u.status, u.reason, u.heard) == (
        None,
        None,
        "K58",
        "check",
        "icd_unmapped",
        "K58",
    )
    r = list_reply("chronic_illness", "K58")
    assert r is not None and r.entries[0].name is None
    # Spoken, an unmapped code is never read (too easily a number in a sentence).
    assert parse_conditions("ka elli sekiz") == []


@pytest.mark.parametrize(
    "text",
    ["e 10 yıldır", "de 10", "o 10 yıl önce oldu", "bende 10 yıldır şeker var ama", "ve on iki tane"],
)
def test_numbers_in_sentences_are_not_codes(text) -> None:
    assert not any(e.icd for e in parse_conditions(text)), text


def test_icd_table_routes_only_to_lexicon_conditions() -> None:
    from onvizit_protocols.icd10 import ICD_RANGES, condition_of, valid_code

    known = {c.code for c in load_lexicons().conditions.conditions}
    assert {c for _, _, c in ICD_RANGES} <= known
    for lo, hi, _ in ICD_RANGES:
        assert valid_code(lo) and valid_code(hi) and lo <= hi
    assert condition_of("E14.9") == "diabetes" and condition_of("E15") is None
    assert condition_of("I15") == "hypertension" and condition_of("I16") is None
    assert not valid_code("U07") and not valid_code("E1") and not valid_code("EE11")


COND_NAMES = ["şeker", "diyabet", "tansiyon", "astım", "E11", "e on bir", "I10", "J45", "KOAH", "guatr"]
COND_DENIALS = ["yok", "yoktur", "değil", "hayır", "olmadı", "bilmiyorum", "galiba", "annemde", "babamda"]


@settings(max_examples=300, deadline=None)
@given(
    names=st.lists(st.sampled_from(COND_NAMES), min_size=1, max_size=2),
    denial=st.sampled_from(COND_DENIALS),
    where=st.integers(0, 2),
    sep=st.sampled_from([" ", ", ", ". "]),
)
def test_a_condition_denial_is_never_turned_into_yes(names, denial, where, sep) -> None:
    words = list(names)
    words.insert(min(where, len(words)), denial)
    text = sep.join(words)
    assert list_reply("chronic_illness", text) is None, text


def test_model_lane_for_conditions_is_lexicon_only() -> None:
    assert "Diyabet" in nearest_names("diyabetus", kind="conditions")[:3]
    e = model_entry("diyabetus", "Diyabet", kind="conditions")
    assert (e.name, e.code, e.reason) == ("Diyabet", "diabetes", "model")
    for name in ("Şeker koması", "Astım"):
        u = model_entry("diyabetus", name, kind="conditions")
        assert (u.name, u.code, u.reason) == (None, None, "unverified")


@pytest.mark.parametrize(
    ("item_id", "text", "ok"),
    [
        ("diabetes", "diyabet", True),
        ("diabetes", "E11", True),
        ("diabetes", "e on bir", True),
        ("diabetes", "şeker hastalığı", True),
        ("diabetes", "I10", False),  # another condition: not this item's yes
        ("diabetes", "şekerim yok", False),
        ("hypertension", "ı on", True),
        ("hypertension", "tansiyon", True),
        ("hypertension", "E11", False),
    ],
)
def test_single_diagnosis_items_take_their_own_condition(item_id, text, ok) -> None:
    r = list_reply(item_id, text)
    assert (r is not None) == ok, text
    if r is not None:
        assert r.list_item_id is None and r.entries[0].code == item_id
