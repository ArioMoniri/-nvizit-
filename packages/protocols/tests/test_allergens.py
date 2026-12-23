"""Allergen capture: the signed allergen lexicon and the allergy-list reader (live bug: "pamador" to
"Neye alerjiniz var?" was stored as typed and never recognised as Domates)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from onvizit_protocols.medicines import (
    ALLERGEN_CATEGORIES,
    CATEGORY_TR,
    LexiconError,
    allergen_display,
    default_lexicon_dir,
    entry_line_tr,
    load_lexicons,
    parse_allergies,
    parse_list,
)


def read(text: str) -> list[tuple]:
    return [(e.code, e.ingredient, e.category, e.status) for e in parse_allergies(text)]


# --------------------------------------------------------------------------- the lexicon


def test_allergen_lexicon_v1_1_0_is_signed_by_the_pharmacist_in_revision_15() -> None:
    """Version 1.1.0 (brand and product names, 2026-12-12) changed the signed 1.0.0: a draft without a
    sign-off record until the pharmacist signs the new version (README "Changing a signed lexicon";
    content/packs/SIGNOFF.md "Allergen lexicon v1.1.0"). A draft loads and reads the same way."""
    lex = load_lexicons()
    a = lex.allergens
    # Revision 15 (2026-12-14, sign-off item 33): the pharmacist signed v1.1.0 (roles only).
    assert a is not None and a.status == "signed" and a.version == "1.1.0"
    assert a.signoff == {
        "role": "pharmacist",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-14",
        "revision": 15,
    }
    # revision 14: medicines 1.1.0, with the TİTCK list's date; revision 15: conditions 1.1.1 ("kireç")
    assert (
        lex.version
        == "medicines_tr@1.1.0+medicines_titck_tr@2026-12-11+conditions_tr@1.1.1+allergens_tr@1.1.0"
    )
    assert 80 <= a.size <= 110
    cats = {x.category for x in a.allergens}
    assert cats == set(ALLERGEN_CATEGORIES) and set(CATEGORY_TR) == set(ALLERGEN_CATEGORIES)


def test_contact_and_household_allergens_are_listed() -> None:
    a = load_lexicons().allergens
    assert a is not None
    for said, code in [
        ("deterjan", "laundry_detergent"),
        ("yumuşatıcı", "fabric_softener"),
        ("bulaşık deterjanı", "dish_detergent"),
        ("çamaşır suyu", "bleach"),
        ("klor", "bleach"),
        ("şampuan", "shampoo"),
        ("parfüm", "fragrance"),
        ("deodorant", "fragrance"),
        ("makyaj", "cosmetics"),
        ("kına", "hair_dye"),
        ("oje", "nail_polish"),
        ("nikel", "nickel"),
        ("kemer tokası", "nickel"),
        ("lateks", "latex"),
        ("flaster", "plaster"),
        ("kauçuk", "rubber"),
        ("tiner", "paint"),
        ("batikon", "povidone_iodine"),
        ("alkol", "alcohol"),
        ("güneş kremi", "sunscreen"),
        ("sinek ilacı", "insecticide"),
        ("yün", "wool"),
        ("sülfit", "sulphite"),
        ("renklendirici", "food_additive"),
    ]:
        assert a.code_of(said) == code, said
        assert a.category_of(code) in ("contact",), said


def test_drug_classes_defer_to_the_medicine_lexicon() -> None:
    """An allergen the medicine lexicon reads names its ingredient and is never matched here."""
    lex = load_lexicons()
    assert lex.allergens is not None
    aligned = [x for x in lex.allergens.allergens if x.medicine]
    assert {x.medicine for x in aligned} <= set(lex.medicines.ingredients)
    assert all(x.category == "drug_class" for x in aligned)
    assert "penisilin" in {x.medicine for x in aligned}


def _write(tmp: Path, allergens: dict) -> Path:
    for name in ("medicines_tr.yaml", "conditions_tr.yaml"):
        (tmp / name).write_text((default_lexicon_dir() / name).read_text("utf-8"), "utf-8")
    (tmp / "allergens_tr.yaml").write_text(yaml.safe_dump(allergens, allow_unicode=True), "utf-8")
    return tmp


def _all(**over):
    data = {
        "schema": "onvizit.lexicon.allergens/1",
        "lexicon": "allergens_tr",
        "version": "9",
        "status": "draft",
        "language": "tr",
        "categories": ["food", "drug_class"],
        "allergens": [{"code": "tomato", "name": "Domates", "category": "food", "aliases": ["pamador"]}],
    }
    data.update(over)
    return data


def test_loader_accepts_a_minimal_allergen_lexicon(tmp_path: Path) -> None:
    lex = load_lexicons(_write(tmp_path, _all()))
    assert lex.allergens is not None and lex.allergens.signoff is None
    assert [e.code for e in parse_allergies("pamador", lex)] == ["tomato"]


def test_a_directory_without_allergens_reads_drug_allergies_as_before(tmp_path: Path) -> None:
    for name in ("medicines_tr.yaml", "conditions_tr.yaml"):
        (tmp_path / name).write_text((default_lexicon_dir() / name).read_text("utf-8"), "utf-8")
    lex = load_lexicons(tmp_path)
    assert lex.allergens is None and "allergens" not in lex.version
    assert [e.ingredient for e in parse_allergies("penisilin ve domates", lex)] == ["penisilin"]


@pytest.mark.parametrize(
    "over",
    [
        {"schema": "x"},
        {"status": "signed"},
        {"signoff": {"role": "pharmacist", "recorded_by": "x", "at": "2026-12-12"}},
        {"allergens": []},
        {  # an unquoted name with a comma splits into a cut name and a stray key
            "allergens": [{"code": "c", "name": "Kozmetik (krem", "makyaj)": None, "category": "contact"}]
        },
        {"allergens": [{"code": "x", "name": "X", "category": "nope", "aliases": ["x"]}]},
        {"allergens": [{"code": "tomato", "name": "Domates", "category": "food"}] * 2},
        {  # one alias, two allergens
            "allergens": [
                {"code": "a", "name": "A", "category": "food", "aliases": ["frenk"]},
                {"code": "b", "name": "B", "category": "food", "aliases": ["frenk"]},
            ]
        },
        {  # an alias the medicine lexicon already reads would count twice
            "allergens": [{"code": "p", "name": "P", "category": "drug_class", "aliases": ["penisilin"]}]
        },
        {"allergens": [{"code": "p", "name": "P", "category": "drug_class", "aliases": ["ağrı kesici"]}]},
        {  # an aligned drug class must name an ingredient of the medicine lexicon
            "allergens": [{"code": "p", "name": "P", "category": "drug_class", "medicine": "nope"}]
        },
        {  # an aligned drug class carries no aliases of its own
            "allergens": [
                {
                    "code": "p",
                    "name": "P",
                    "category": "drug_class",
                    "medicine": "penisilin",
                    "aliases": ["x"],
                }
            ]
        },
    ],
)
def test_loader_rejects_bad_allergen_lexicons(tmp_path: Path, over: dict) -> None:
    with pytest.raises(LexiconError):
        load_lexicons(_write(tmp_path, _all(**over)))


# --------------------------------------------------------------------------- reading the allergy list


def test_live_bug_pamador_is_domates_with_the_patients_word_kept() -> None:
    [e] = parse_allergies("pamador")
    assert (e.name, e.code, e.category, e.match, e.status) == ("Domates", "tomato", "food", "exact", "ok")
    assert e.heard == "pamador" and e.display == "Domates (pamador)"
    assert e.as_dict()["display"] == "Domates (pamador)" and e.as_dict()["category"] == "food"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("pomidor ve çilek", [("tomato", None, "food", "ok"), ("strawberry", None, "food", "ok")]),
        ("fistik", [("peanut", None, "food", "ok")]),
        ("fıstığa alerjim var", [("peanut", None, "food", "ok")]),
        ("arı sokunca şişiyorum", [("bee_venom", None, "environment", "ok")]),
        ("penisilin", [(None, "penisilin", "drug_class", "ok")]),
        ("kedi tüyü ve toz", [("cat", None, "environment", "ok"), ("house_dust", None, "environment", "ok")]),
        (
            "domatese, süte ve yumurtaya",
            [("tomato", None, "food", "ok"), ("milk", None, "food", "ok"), ("egg", None, "food", "ok")],
        ),
        ("kontrast madde", [("contrast", None, "drug_class", "ok")]),
        (
            "yeni deterjan ve yumuşatıcı",
            [("laundry_detergent", None, "contact", "ok"), ("fabric_softener", None, "contact", "ok")],
        ),
        ("nikel küpe", [("nickel", None, "contact", "ok")]),
        (
            "Augmentin ve çilek",
            [(None, "amoksisilin + klavulanik asit", "drug_class", "ok"), ("strawberry", None, "food", "ok")],
        ),
        ("köpeğe", [("dog", None, "environment", "ok")]),
    ],
)
def test_allergens_are_read(text: str, want: list[tuple]) -> None:
    assert read(text) == want


def test_a_misspelled_allergen_is_checked_never_taken() -> None:
    [e] = parse_allergies("domatis")
    assert (e.code, e.match, e.status) == ("tomato", "fuzzy", "check")
    assert "Domates" in e.suggestions


def test_an_unknown_word_stays_as_typed() -> None:
    """A word neither lexicon knows gives no entry: the answer keeps the patient's text, as before."""
    assert parse_allergies("zırtapoz") == []
    assert parse_allergies("kavata") == []


@pytest.mark.parametrize(
    "text",
    [
        "yok",
        "hiçbir şeye alerjim yok",
        "bilmiyorum",
        "evet var ama şu an aklıma gelmiyor",
        "bazen kaşıntı oluyor",
        "doktor söylemişti ama hatırlamıyorum",
        "sabahları hapşırıyorum",
        "domatese alerjim yok",
        "annemin çilek alerjisi var",
        "bahçede çalışırken",
        "parmak",
        "telefon",
    ],
)
def test_no_false_matches_for_common_words(text: str) -> None:
    assert parse_allergies(text) == [], [e.as_dict() for e in parse_allergies(text)]


def test_parse_list_reads_allergies_with_both_lexicons() -> None:
    assert [(e.ingredient, e.code) for e in parse_list("allergies", "penisilin ve polen")] == [
        ("penisilin", None),
        (None, "pollen"),
    ]


def test_same_allergen_twice_is_one_entry() -> None:
    [e] = parse_allergies("domates yani pamador")
    assert e.code == "tomato"


@pytest.mark.parametrize(
    ("name", "said", "shown"),
    [
        ("Domates", "pamador", "Domates (pamador)"),
        ("Domates", "domatese", "Domates"),
        ("Ev tozu (akar)", "toz", "Ev tozu (akar)"),
        ("Arı sokması", "arı", "Arı sokması"),
        ("Buğday (gluten)", "gluten", "Buğday (gluten)"),
        ("Yer fıstığı", "fistik", "Yer fıstığı (fistik)"),
        ("Domates", "", "Domates"),
        ("Domates", None, "Domates"),
    ],
)
def test_allergen_display(name: str, said: str | None, shown: str) -> None:
    assert allergen_display(name, said) == shown


def test_staff_line_shows_the_patients_word_and_the_category() -> None:
    assert (
        entry_line_tr({"name": "Domates", "said": "pamador", "code": "tomato", "category": "food"})
        == "Domates (pamador) · besin"
    )
    assert entry_line_tr({"name": "penisilin", "ingredient": "penisilin", "category": "drug_class"}) == (
        "penisilin · ilaç"
    )
    # a medicine-list line is unchanged
    assert entry_line_tr({"name": "Glifor", "ingredient": "metformin"}) == "Glifor (metformin)"


def test_deterministic() -> None:
    text = "pamador, fistik, kedi tüyü ve penisilin"
    assert [e.as_dict() for e in parse_allergies(text)] == [e.as_dict() for e in parse_allergies(text)]


# --------------------------------------------------------------------------- told allergies (any answer)

from onvizit_protocols.allergy_recall import (  # noqa: E402
    RECALL_DEPARTMENTS,
    RECALL_HINT,
    RECALL_WORDS,
    recall_for,
)
from onvizit_protocols.narrative_fill import (  # noqa: E402
    allergy_facts_from_narrative,
    medicine_clauses,
    reaction_link,
    reply_facts_from_text,
)

SPECS = [
    {"item_id": "allergies", "kind": "yes_no"},
    {"item_id": "allergy_list", "kind": "free_text", "label_tr": "Alerjiler"},
    {"item_id": "current_medicines", "kind": "yes_no"},
    {"item_id": "medicine_list", "kind": "free_text", "label_tr": "Kullanılan ilaçlar"},
]


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("yeni deterjan kullanınca kaşınıyorum", "yeni deterjan kullanınca kaşınıyorum"),
        ("yumuşatıcıdan sonra döküntü oldu", "yumuşatıcıdan sonra döküntü oldu"),
        ("nikel küpe takınca kızarıyor", "nikel küpe takınca kızarıyor"),
        ("arı sokunca şişiyorum", "arı sokunca şişiyorum"),
        ("başım ağrıyor. polene alerjim var", "polene alerjim var"),
        ("penisilin iğnesi olunca kaşındım", "penisilin iğnesi olunca kaşındım"),
    ],
)
def test_an_exposure_linked_to_a_reaction_is_a_told_allergy(text: str, said: str) -> None:
    found = {i: v for i, v, _ in allergy_facts_from_narrative(text, SPECS, load_lexicons())}
    assert found["allergies"] == "yes"
    assert found["allergy_list"].casefold() == said.casefold()


@pytest.mark.parametrize(
    "text",
    [
        "kaşıntı için krem kullanıyorum",  # a medicine taken, no link
        "deterjan kullanınca kaşınmıyorum",  # denied
        "annem deterjan kullanınca kaşınıyor",  # someone else's
        "kaşınıyorum",  # no exposure
        "deterjan aldım",  # no reaction
        "yemekten sonra kaşıntı oluyor",  # an exposure the lexicons do not name
        "bence kaşıntı deterjan",  # "bence" is no link
    ],
)
def test_no_told_allergy_without_an_own_named_linked_exposure(text: str) -> None:
    assert allergy_facts_from_narrative(text, SPECS, load_lexicons()) == []


def test_told_allergy_only_for_items_of_the_pack() -> None:
    assert allergy_facts_from_narrative("deterjan kullanınca kaşınıyorum", SPECS[2:], load_lexicons()) == []


def test_a_reply_to_another_question_tells_the_allergy() -> None:
    found = reply_facts_from_text(
        "yok. ama yeni deterjan kullanınca kaşınıyorum", SPECS, lexicon=load_lexicons(), answered="fever"
    )
    assert {i for i, _, _ in found} >= {"allergies", "allergy_list"}
    # never on a reply to the allergy question itself: its own list is read there
    found = reply_facts_from_text(
        "deterjan kullanınca kaşınıyorum", SPECS, lexicon=load_lexicons(), answered="allergies"
    )
    assert not {i for i, _, _ in found} & {"allergies", "allergy_list"}


def test_an_allergy_clause_is_never_a_medicine_taken() -> None:
    assert medicine_clauses("penisilin iğnesi olunca kaşındım", load_lexicons()) == []
    assert medicine_clauses("kaşıntı için krem kullanıyorum", load_lexicons()) != []
    assert reaction_link(["polene", "alerjim", "var"]) and not reaction_link(["kasinti", "icin", "krem"])


# --------------------------------------------------------------------------- recall chips


def test_recall_chips_in_the_contact_airway_and_skin_departments() -> None:
    assert RECALL_DEPARTMENTS == {"dermatoloji", "gogus_hastaliklari", "kulak_burun_bogaz"}
    r = recall_for("allergy_list", "dermatoloji", "tr")
    assert r is not None and r["hint"] == RECALL_HINT["tr"] and r["words"][0] == "Çamaşır deterjanı"
    assert recall_for("allergy_list", "kardiyoloji", "tr") is None
    assert recall_for("medicine_list", "dermatoloji", "tr") is None
    assert recall_for("allergy_list", "kulak_burun_bogaz", "ar")["words"] == list(RECALL_WORDS["ar"])  # type: ignore[index]
    assert recall_for("allergy_list", "gogus_hastaliklari", "de")["words"] == list(RECALL_WORDS["tr"])  # type: ignore[index]


def test_recall_chips_are_signed_in_four_languages() -> None:
    assert set(RECALL_WORDS) == set(RECALL_HINT) == {"tr", "en", "ar", "ru"}
    assert len({len(v) for v in RECALL_WORDS.values()}) == 1


@pytest.mark.parametrize("word", RECALL_WORDS["tr"])
def test_each_turkish_recall_chip_reads_as_one_entry(word: str) -> None:
    [e] = parse_allergies(word)
    assert e.category in ("contact", "environment", "food", "drug_class"), e.as_dict()
    # a class word ("Ağrı kesici") is a nameless entry with its class, as in the medicine list
    assert e.status == "ok" or (e.reason, e.drug_class) == ("class_only", "analgesic"), e.as_dict()


# --------------------------------------------------------------------------- v1.1.0: brand and product names


@pytest.mark.parametrize(
    ("text", "code", "display"),
    [
        ("yumos", "fabric_softener", "Yumuşatıcı (yumos)"),  # the live reply
        ("Yumoş", "fabric_softener", "Yumuşatıcı (Yumoş)"),
        ("yumoşa alerjim var", "fabric_softener", "Yumuşatıcı (yumoşa)"),
        ("Vernel", "fabric_softener", "Yumuşatıcı (Vernel)"),
        ("softlan", "fabric_softener", "Yumuşatıcı (softlan)"),
        ("Omo", "laundry_detergent", "Çamaşır deterjanı (Omo)"),
        ("aryel", "laundry_detergent", "Çamaşır deterjanı (aryel)"),
        ("persil", "laundry_detergent", "Çamaşır deterjanı (persil)"),
        ("alo", "laundry_detergent", "Çamaşır deterjanı (alo)"),
        ("bingo", "laundry_detergent", "Çamaşır deterjanı (bingo)"),
        ("ABC", "laundry_detergent", "Çamaşır deterjanı (ABC)"),
        ("tursil", "laundry_detergent", "Çamaşır deterjanı (tursil)"),
        ("ace", "bleach", "Çamaşır suyu (klor) (ace)"),
        ("domestoz", "bleach", "Çamaşır suyu (klor) (domestoz)"),
        ("fairy", "dish_detergent", "Bulaşık deterjanı (fairy)"),
        ("pril", "dish_detergent", "Bulaşık deterjanı (pril)"),
        ("finish", "dishwasher_detergent", "Bulaşık makinesi deterjanı (finish)"),
        ("protex", "soap", "Sabun (protex)"),
        ("elidor", "shampoo", "Şampuan (elidor)"),
        ("head & shoulders", "shampoo", "Şampuan (head & shoulders)"),
        ("rexona", "fragrance", "Parfüm (koku) (rexona)"),
        ("koleston", "hair_dye", "Saç boyası (PPD) (koleston)"),
        ("nivea", "cosmetics", "Kozmetik (krem, makyaj) (nivea)"),
        ("nutella", "hazelnut_cocoa_spread", "Fındıklı kakao kreması (fındık, süt) (nutella)"),
        ("ayran", "milk", "Süt (ayran)"),
    ],
)
def test_brand_and_product_names_read_as_their_category(text: str, code: str, display: str) -> None:
    [e] = parse_allergies(text)
    assert (e.code, e.status, e.match, e.display) == (code, "ok", "exact", display)


def test_two_brands_of_one_category_keep_both_words() -> None:
    [e] = parse_allergies("omo ve ariel")
    assert (e.code, e.display) == ("laundry_detergent", "Çamaşır deterjanı (omo, ariel)")


def test_a_denied_brand_is_not_an_allergy() -> None:
    assert parse_allergies("yumoşa alerjim yok") == []


def test_names_with_a_comma_load_whole() -> None:
    a = load_lexicons().allergens
    assert a is not None
    names = {x.code: x.display for x in a.allergens}
    assert names["cosmetics"] == "Kozmetik (krem, makyaj)"
    assert names["food_additive"] == "Katkı maddesi (koruyucu, renklendirici)"


@pytest.mark.parametrize("answered", ["allergy_list", "allergy_more"])
def test_the_allergy_lists_own_words_are_never_the_medicine_list(answered: str) -> None:
    """#432 (api shard 5): with the allergy list asked before the medicines, its "penisilin" became a told
    medicine list, the medicines were never asked, and the staff-only penicillin cross-check lost its
    medicine side. The words of an allergen list never fill the medicine list."""
    specs = SPECS
    found = reply_facts_from_text("penisilin", specs, lexicon=load_lexicons(), answered=answered)
    assert "medicine_list" not in {i for i, _, _ in found}
    # T2-VERIFY: the natural voice reply to "Alerjiniz var mı?" names the allergen, never a medicine taken.
    found = reply_facts_from_text("evet penisilin", specs, lexicon=load_lexicons(), answered="allergies")
    assert not {"medicine_list", "current_medicines"} & {i for i, _, _ in found}
    # A reply to another question still tells a medicine it names.
    found = reply_facts_from_text(
        "yok. her sabah beloc içiyorum", specs, lexicon=load_lexicons(), answered="fever"
    )
    assert "medicine_list" in {i for i, _, _ in found}
