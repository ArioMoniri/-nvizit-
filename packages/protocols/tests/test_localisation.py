"""RB-58 / RB-59: localisation of a told pain or complaint (draft overlay, off until signed)."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.localisation import (
    LOCALISATION_FILE,
    Note,
    active_localisation,
    approved_sha256,
    complaint_suffix,
    due,
    fills,
    load_localisation,
    place_label,
    place_tr,
    read,
    record_lines,
    story_note,
)
from onvizit_protocols.open_prompts import RoleSignOff

ROOT = Path(__file__).resolve().parents[3]
FILE = ROOT / "content" / "overlays" / LOCALISATION_FILE
PACKS = ROOT / "content" / "packs"


@pytest.fixture(scope="module")
def draft():
    doc = load_localisation(FILE)
    assert doc is not None
    return doc


@pytest.fixture(scope="module")
def doc(draft):
    """The draft as a signed copy, in memory only (the repository's file stays a draft)."""
    signed = draft.model_copy(
        update={
            "localisation": draft.localisation.model_copy(update={"enabled": True}),
            "approved": True,
            "signoff": RoleSignOff(role="clinician", at=dt.date(2026, 12, 21), decision=1),
        }
    )
    return signed.model_copy(update={"approved_sha256": approved_sha256(signed)})


@pytest.fixture(scope="module")
def registry():
    return PackRegistry.load(PACKS)


def test_the_file_in_the_repository_is_signed_and_switched_on(draft) -> None:
    """Owner decision 123: signed word for word by role (never a name), switched on, hash exact.
    Decision 125 (the "siz" revision) waits for its signature as PENDING, and a pending file is never used."""
    assert draft.approved is True and draft.localisation.enabled is True
    assert draft.signoff is not None and draft.signoff.role == "clinician"
    assert draft.signoff.decision in (123, 125)
    if draft.approved_sha256 == "PENDING":
        assert active_localisation(draft) is None
    else:
        assert draft.approved_sha256 == approved_sha256(draft)
        assert active_localisation(draft) is draft


def test_a_pending_signature_is_never_used(doc) -> None:
    assert active_localisation(doc.model_copy(update={"approved_sha256": "PENDING"})) is None


SIZ = re.compile(r"\w(ınız|iniz|unuz|ünüz)")  # "başınızın", "elinizin", "boynunuzun", "yüzünüzün"


def test_every_place_question_says_siz_and_has_a_parent_and_a_relative_variant(draft) -> None:
    """Owner decision 125: the patient is "siz" ("karnınızın"); a parent is asked about "çocuğunuzun" body
    and a relative about "yakınınızın" body, in every language (Vela speaks the variants live)."""
    for area in draft.areas:
        # The eye and ear questions name no body of anyone ("Şikâyet hangi gözde?"): nothing to address.
        assert SIZ.search(area.question["tr"]) or area.id in {"eye", "ear"}, area.id
        assert area.question_child is not None and area.question_relative is not None, area.id
        for variant in (area.question_child, area.question_relative):
            assert set(variant) == {"tr", "en", "ar", "ru"}, area.id
            assert all(v.strip() for v in variant.values()), area.id
        assert "çocuğunuzun" in area.question_child["tr"], area.id
        assert "yakınınızın" in area.question_relative["tr"], area.id
        assert "child" in area.question_child["en"] and "relative" in area.question_relative["en"], area.id


def test_an_unsigned_copy_is_never_used(draft) -> None:
    unsigned = draft.model_copy(update={"approved": False, "signoff": None, "approved_sha256": None})
    assert active_localisation(unsigned) is None


def test_a_signed_copy_is_used_only_over_exactly_its_words(doc) -> None:
    assert active_localisation(doc) is doc
    changed = doc.model_copy(update={"record": doc.record.model_copy(update={"pain": "Yer: {place}."})})
    assert active_localisation(changed) is None
    off = doc.model_copy(update={"localisation": doc.localisation.model_copy(update={"enabled": False})})
    assert active_localisation(off) is None


def test_every_patient_facing_text_has_tr_en_ar_ru(draft) -> None:
    for area in draft.areas:
        assert set(area.question) == {"tr", "en", "ar", "ru"}
    for region in draft.regions:
        assert set(region.label) == {"tr", "en", "ar", "ru"}


def test_every_body_part_the_owner_named_has_regions(draft) -> None:
    codes = {r.code for r in draft.regions}
    for base in (
        "bas_sakak", "goz", "kulak", "yanak", "cene", "boyun_yan", "gogus", "sirt", "bel", "yan", "karin_ust",
        "karin_alt", "kasik", "omuz", "kol_ust", "dirsek", "onkol", "el_bilegi", "el", "el_avuc", "basparmak",
        "parmaklar", "kalca", "uyluk", "diz", "baldir", "ayak_bilegi", "ayak", "topuk", "taban",
        "ayak_parmak",
    ):  # fmt: skip
        assert {f"{base}_sag", f"{base}_sol"} <= codes, base
    assert {
        "bas_alin",
        "bas_ense",
        "boyun_on",
        "gogus_orta",
        "karin_gobek",
        "karin_mide_ustu",
        "tum_vucut",
    } <= codes
    assert {a.id for a in draft.areas} >= {
        "head", "face", "eye", "ear", "neck", "chest", "upper_back", "lower_back", "abdomen", "groin", "arm",
        "hand", "leg", "foot", "skin", "body",
    }  # fmt: skip


def test_fills_name_only_real_pack_items_and_options(draft, registry) -> None:
    """Every structured value an answer may give is an item and option of a signed pack."""
    options: dict[str, set[str]] = {}
    for dept in [d.code for d in registry.departments()]:
        for item_id, item in registry.pack(dept).items.items():
            options.setdefault(item_id, set()).update(o.code for o in item.options)
            if item.kind == "yes_no":
                options[item_id] |= {"yes", "no"}
    for region in draft.regions:
        for by_item in region.fills.values():
            for item, value in by_item.items():
                assert item in options, (region.code, item)
                values = value if isinstance(value, list) else [value]
                assert set(values) <= options[item], (region.code, item, values)
    for area in draft.areas:
        if area.side_item is not None:
            si = area.side_item
            assert {v for v in (si.one, si.both, si.sag, si.sol) if v} <= options[si.item], area.id


@pytest.mark.parametrize(
    ("area", "text", "codes", "laterality"),
    [
        ("head", "sağ şakağımda", ("bas_sakak_sag",), "one"),
        ("head", "sağ tarafta", ("bas_yan_sag",), "one"),
        ("head", "iki tarafı da", ("bas_yan_sag", "bas_yan_sol"), "both"),
        ("head", "alnımda", ("bas_alin",), None),
        ("head", "sol gözümün etrafında", ("goz_sol",), "one"),
        ("head", "başımın arkasında", ("bas_ense",), None),
        ("abdomen", "göbeğin etrafı", ("karin_gobek",), None),
        ("abdomen", "sağ alt tarafta", ("karin_alt_sag",), "one"),
        ("abdomen", "mide çukurumda", ("karin_mide_ustu",), None),
        ("abdomen", "sağ üstte, kaburgaların altında", ("karin_ust_sag",), "one"),
        ("chest", "tam ortada", ("gogus_orta",), None),
        ("lower_back", "sol böğrümde", ("yan_sol",), "one"),
        ("ear", "ikisinde de", ("kulak_sag", "kulak_sol"), "both"),
        ("leg", "sol dizimde", ("diz_sol",), "one"),
        ("hand", "sağ başparmağımda", ("basparmak_sag",), "one"),
        ("foot", "sol topuğumda", ("topuk_sol",), "one"),
    ],
)
def test_spoken_answers_are_read(doc, area, text, codes, laterality) -> None:
    r = read(doc, text, area)
    assert r.codes == codes
    assert r.laterality == laterality


def test_a_zone_without_its_side_waits_and_a_known_side_completes_it(doc) -> None:
    assert read(doc, "dizimde", "leg").unsided == ("diz",)
    assert read(doc, "dirseğimde", "arm", known_side="sag").codes == ("dirsek_sag",)


def test_short_words_never_match_inside_other_words(doc) -> None:
    assert read(doc, "elbette bilmiyorum", "arm").codes == ()
    assert read(doc, "elbette bilmiyorum", "arm").not_sure


def test_one_side_without_which_is_kept_as_laterality(doc) -> None:
    r = read(doc, "tek taraflı", "head")
    assert r.codes == () and r.laterality == "one"


def test_the_story_marks_areas_only_with_a_symptom_word(doc) -> None:
    assert set(story_note(doc, "Başım ağrıyor")) == {"head"}
    assert story_note(doc, "Başım dönüyor") == {}
    s = story_note(doc, "Sağ şakağımda zonklayan bir ağrı var, bir de dizim ağrıyor")
    assert s["head"]["codes"] == ["bas_sakak_sag"]
    assert s["leg"]["unsided"] == ["diz"]


def test_a_told_pain_asks_its_place_once(doc) -> None:
    ask = due(doc, "noroloji", {"headache_present": "yes"}, Note())
    assert ask is not None and ask.kind == "place" and ask.area == "head" and ask.view == "head"
    assert "bas_sakak_sag" in ask.regions
    assert due(doc, "noroloji", {"headache_present": "yes"}, Note(asked=("head",))) is None


def test_every_department_gets_the_question_for_a_told_pain(doc, registry) -> None:
    """All departments: a pain site told in the story (pain_sites, the common pack) asks its place."""
    for dept in [d.code for d in registry.departments()]:
        pack = registry.pack(dept)
        if "pain_sites" not in pack.items:
            continue
        ask = due(doc, dept, {"pain_sites": ["karin"]}, Note(), pack.items)
        assert ask is not None and ask.area == "abdomen", dept


def test_a_story_that_told_the_whole_place_is_checked_not_asked(doc) -> None:
    note = Note(story=story_note(doc, "sağ şakağım ağrıyor"))
    ask = due(doc, "dahiliye", {"headache_present": "yes"}, note)
    assert ask is not None and ask.kind == "check" and ask.preset == ("bas_sakak_sag",)


def test_a_zone_told_without_side_asks_the_side_only(doc) -> None:
    note = Note(story=story_note(doc, "dizim çok ağrıyor"))
    ask = due(doc, "ortopedi", {}, note)
    assert ask is not None and ask.kind == "side" and ask.regions == ("diz_sag", "diz_sol")


def test_a_side_the_trigger_said_narrows_the_regions(doc) -> None:
    ask = due(doc, "ortopedi", {"pain_sites": ["sag_kol"]}, Note())
    assert ask is not None and ask.area == "arm" and ask.side == "sag"
    assert all(doc.region(c).side in {"sag", "orta"} for c in ask.regions)


def test_an_area_its_structured_item_already_settles_is_not_asked(doc) -> None:
    assert due(doc, "dahiliye", {"abdominal_pain": "yes", "abd_location": ["sag_alt"]}, Note()) is None


def test_fills_only_open_items_of_the_pack(doc) -> None:
    open_items = {"pain_sites": "multi_choice", "headache_side": "yes_no"}
    assert fills(doc, "head", ["bas_sakak_sag"], "one", open_items) == {
        "pain_sites": ["bas"],
        "headache_side": "yes",
    }
    assert fills(doc, "head", ["bas_yan_sag", "bas_yan_sol"], "both", open_items)["headache_side"] == "no"
    assert fills(doc, "head", ["bas_sakak_sag"], "one", {}) == {}
    ab = fills(doc, "abdomen", ["karin_gobek", "karin_alt_sag"], None, {"abd_location": "multi_choice"})
    assert ab == {"abd_location": ["gobek_cevresi", "sag_alt"]}
    ortho = {"pain_sites": "multi_choice", "pain_location": "single_choice"}
    assert fills(doc, "leg", ["diz_sag"], "one", ortho) == {
        "pain_sites": ["sag_diz"],
        "pain_location": "knee",
    }
    assert "pain_location" not in fills(doc, "leg", ["diz_sag", "kalca_sag"], "one", ortho)
    assert fills(doc, "ear", ["kulak_sag", "kulak_sol"], "both", {"ear_side": "single_choice"}) == {
        "ear_side": "iki"
    }


def test_the_record_text_is_anatomical(doc) -> None:
    """Owner decision 122: the doctor's record in anatomical terms, the patient's labels plain."""
    head = {"codes": ["bas_sakak_sag"], "laterality": "one", "source": "map"}
    assert place_tr(doc, "head", head) == "sağ temporal bölge, tek taraflı"
    note = Note(
        places={"head": head, "abdomen": {"codes": ["karin_gobek", "karin_alt_sag"], "source": "words"}}
    )
    assert record_lines(doc, note) == [
        ("head", "Ağrı lokalizasyonu: sağ temporal bölge, tek taraflı."),
        ("abdomen", "Ağrı lokalizasyonu: umbilikal bölge ve sağ iliak bölge (sağ alt kadran)."),
    ]
    assert complaint_suffix(doc, note) == (
        " (sağ temporal bölge, tek taraflı; umbilikal bölge ve sağ iliak bölge (sağ alt kadran))"
    )
    assert complaint_suffix(doc, Note()) == ""
    unsure = Note(places={"head": {"codes": [], "source": "not_sure"}})
    assert record_lines(doc, unsure) == [("head", "Ağrı lokalizasyonu: hasta yeri tam gösteremedi.")]
    both = {"codes": ["bas_yan_sag", "bas_yan_sol"], "laterality": "both", "source": "map"}
    assert place_tr(doc, "head", both) == "sağ parietal bölge ve sol parietal bölge, bilateral"


def test_the_nine_abdominal_regions_and_the_head_regions_are_anatomical(doc) -> None:
    anat = {r.code: r.anat_tr for r in doc.regions}
    nine = ["karin_ust_sag", "karin_mide_ustu", "karin_ust_sol", "karin_yan_sag", "karin_gobek",
            "karin_yan_sol", "karin_alt_sag", "karin_kasik_ortasi", "karin_alt_sol"]  # fmt: skip
    assert [anat[c].split(" (")[0] for c in nine] == [
        "Sağ hipokondriyak bölge", "Epigastrik bölge", "Sol hipokondriyak bölge", "Sağ lomber bölge",
        "Umbilikal bölge", "Sol lomber bölge", "Sağ iliak bölge", "Hipogastrik", "Sol iliak bölge",
    ]  # fmt: skip
    assert anat["bas_alin"] == "Frontal bölge" and anat["bas_ense"] == "Oksipital bölge"
    assert anat["bas_tepe"] == "Verteks" and anat["goz_sag"] == "Sağ periorbital bölge"
    # The patient's words stay plain.
    assert doc.region("karin_gobek").label["tr"] == "Göbeğin çevresi"
    assert doc.region("bas_sakak_sag").label["tr"] == "Sağ şakak"


def test_read_back_names_in_every_language(doc) -> None:
    assert place_label(doc, ["bas_sakak_sag"], "tr") == "Sağ şakak"
    assert place_label(doc, ["bas_sakak_sag"], "en") == "Right temple"
    assert place_label(doc, ["bas_sakak_sag"], "ar") == "الصدغ الأيمن"
    assert place_label(doc, ["bas_sakak_sag"], "ru") == "Правый висок"
