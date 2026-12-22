"""The draft general map ``muayene-2`` (docs/review/signoff-r31-forms.md): the history topics, "Diğer" with a
pain-site description and the body-map regions, the fall-risk negative and the follow-up answers in the story.

The signed ``muayene-1`` stays the map in use; every rule here is read only by a map that has it, so a row
built with ``muayene-1`` is unchanged."""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from onvizit_protocols import form_map, form_schema
from onvizit_protocols.form_map import FieldMapError
from onvizit_protocols.form_maps import FormMapRegistry

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "content" / "packs").is_dir())
SIGNED_PATH = ROOT / "content" / "forms" / "muayene.yaml"
DRAFT_PATH = ROOT / "content" / "forms-draft" / "muayene.yaml"
SIGNED = form_map.load(SIGNED_PATH)
DRAFT = form_map.load(DRAFT_PATH)
VISIT = date(2026, 12, 22)
EXAM = "ExaminationNoteForm"
#: Region codes of the body map (RB-59, PR #254: content/overlays/localisation_tr.yaml `regions`).
REGION_CODES = (
    "bas_sakak_sag bas_sakak_sol bas_yan_sag bas_yan_sol goz_sag goz_sol kulak_sag kulak_sol yanak_sag "
    "yanak_sol cene_sag cene_sol boyun_yan_sag boyun_yan_sol gogus_sag gogus_sol sirt_sag sirt_sol bel_sag "
    "bel_sol yan_sag yan_sol karin_ust_sag karin_ust_sol karin_yan_sag karin_yan_sol karin_alt_sag "
    "karin_alt_sol kasik_sag kasik_sol omuz_sag omuz_sol kol_ust_sag kol_ust_sol dirsek_sag dirsek_sol "
    "onkol_sag onkol_sol el_bilegi_sag el_bilegi_sol el_sag el_sol el_avuc_sag el_avuc_sol el_ustu_sag "
    "el_ustu_sol basparmak_sag basparmak_sol parmaklar_sag parmaklar_sol kalca_sag kalca_sol uyluk_sag "
    "uyluk_sol diz_sag diz_sol baldir_sag baldir_sol ayak_bilegi_sag ayak_bilegi_sol ayak_sag ayak_sol "
    "ayak_ustu_sag ayak_ustu_sol ayak_parmak_sag ayak_parmak_sol taban_sag taban_sol topuk_sag topuk_sol "
    "bas_alin bas_tepe bas_ense bas_tum burun agiz boyun_on boyun_arka gogus_orta sirt_orta bel_orta "
    "karin_mide_ustu karin_gobek karin_kasik_ortasi karin_tum cinsel_bolge tum_vucut"
).split()
SENTENCES: list[tuple[tuple[str, ...], str]] = [
    (("chief_complaint",), "Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: başım ağrıyor."),
    (("previous_surgery", "surgery_list"), "Daha önce şu ameliyatları geçirdiğini belirtiyor: apandisit."),
    (("hypertension",), "Yüksek tansiyon olduğunu belirtiyor."),
    (("current_medicines", "medicine_list"), "Düzenli olarak şu ilaçları kullanıyor: ramipril."),
    (("allergies", "allergy_list"), "Şunlara alerjisi olduğunu söylüyor: penisilin."),
    (("smoking",), "Sigara içtiğini belirtiyor."),
    (("alcohol_use",), "Alkol kullanımı: Ara sıra."),
]
STORY = (
    "Şikâyet ve seyir: Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: başım ağrıyor.\n"
    "Özgeçmiş: Daha önce şu ameliyatları geçirdiğini belirtiyor: apandisit. "
    "Yüksek tansiyon olduğunu belirtiyor.\n"
    "İlaçlar: Düzenli olarak şu ilaçları kullanıyor: ramipril.\n"
    "Alerjiler: Şunlara alerjisi olduğunu söylüyor: penisilin.\n"
    "Alışkanlıklar: Sigara içtiğini belirtiyor. Alkol kullanımı: Ara sıra."
)


def build(answers: dict[str, Any], field_map: form_map.FieldMap = DRAFT, **kw: Any) -> form_map.FormBuild:
    kw.setdefault("story", STORY)
    return form_map.build_form(
        {"onset_amount": 2, "onset_unit": "gun", **answers},
        visit_date=VISIT,
        field_map=field_map,
        complaint="Baş ağrısı",
        **kw,
    )


def exam(answers: dict[str, Any], field_map: form_map.FieldMap = DRAFT, **kw: Any) -> dict[str, Any]:
    return build(answers, field_map, **kw).content[EXAM]


def _raw(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _fields(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["id"]: f for part in data["parts"] for f in part["fields"]}


# ---------------------------------------------------------------- the draft is muayene-1 and r31 only


def test_the_draft_is_the_signed_map_with_exactly_the_r31_changes() -> None:
    signed, draft = _raw(SIGNED_PATH), _raw(DRAFT_PATH)
    assert (signed.pop("version"), signed.pop("status")) == ("muayene-1", "signed")
    assert (draft.pop("version"), draft.pop("status")) == ("muayene-2", "draft")
    assert draft.pop("history") == {
        "topics": [
            {
                "id": "allergies",
                "items": ["allergies", "allergy_list", "allergy_more", "allergy_drug_reaction"],
            },
            {"id": "medicines", "items": ["current_medicines", "medicine_list"]},
            {"id": "surgeries", "items": ["previous_surgery", "surgery_list"]},
            {"id": "smoking", "items": ["smoking", "smoking_years", "smoking_per_day"]},
            {"id": "alcohol", "items": ["alcohol_use"]},
        ]
    }
    assert draft.pop("followups") == {"label": "Ek soru", "heading": "symptoms"}
    old, new = _fields(signed), _fields(draft)
    # F3: the fall-risk negative is written.
    fall = new.pop("281008_LS")
    assert fall["writable"] == ["1", "2"] and fall["source"]["values"]["hicbiri"] == "2"
    assert "not_written" not in fall["source"]
    expected_fall = copy.deepcopy(old.pop("281008_LS"))
    expected_fall["writable"] = ["1", "2"]
    expected_fall["source"]["values"]["hicbiri"] = "2"
    del expected_fall["source"]["not_written"]
    assert fall == expected_fall
    # F2: "Diğer" with a description, and the region table.
    site = new.pop("4231_LM")
    assert site["source"].pop("other_value") == "999"
    regions = site["source"].pop("regions")
    assert sorted(regions) == sorted(REGION_CODES)
    assert site == old.pop("4231_LM")
    assert new == old
    for key in ("parts",):
        draft.pop(key), signed.pop(key)
    assert draft == signed


def test_the_draft_is_not_in_use_and_is_never_loaded_without_allow_draft() -> None:
    assert DRAFT.status == "draft" and SIGNED.status == "signed" and SIGNED.history is None
    with pytest.raises(FieldMapError, match="must be signed"):
        FormMapRegistry.load(DRAFT_PATH.parent)
    assert FormMapRegistry.load(DRAFT_PATH.parent, allow_draft=True).general.version == "muayene-2"


# ---------------------------------------------------------------- F3: fall risk


@pytest.mark.parametrize(
    ("said", "written"),
    [
        (["hicbiri"], "2"),
        (["dusme_oykusu"], "1"),
        (["yurume_guclugu", "yardimci_cihaz"], "1"),
        (["hicbiri", "gorme_guclugu"], ""),  # a contradiction: not established
        ("unknown", ""),
        (None, ""),
    ],
)
def test_the_fall_risk_field_is_filled_yes_or_no_and_empty_when_not_established(
    said: Any, written: str
) -> None:
    answers = {} if said is None else {"fall_risk": said}
    content = build(answers).content
    assert content[EXAM]["281008_LS"] == written
    assert ("281008_LS" in content["_onvizit"]["unfilled_required"]) is (written == "")
    assert form_map.validate(content, DRAFT, visit_date=VISIT) == []


def test_the_signed_map_still_never_writes_the_fall_risk_negative() -> None:
    assert exam({"fall_risk": ["hicbiri"]}, SIGNED)["281008_LS"] == ""
    content = build({"fall_risk": ["hicbiri"]}).content
    assert [p.code for p in form_map.validate(content, SIGNED)] == [
        "map_version",
        "not_writable",
        "bad_history",
    ]


# ---------------------------------------------------------------- F2: "Diğer" with a description


def test_a_described_other_site_ticks_diger() -> None:
    got = exam({"pain_present": "yes", "pain_sites": ["bas"]}, other_texts={"pain_sites": "kuyruk sokumu"})
    # The patient's words for the site are kept beside an option, and "Diğer" is ticked with them.
    assert (got["4231_LM"], got["4231_LM_D"]) == (["2", "999"], "kuyruk sokumu")
    old = exam(
        {"pain_present": "yes", "pain_sites": ["bas"]}, SIGNED, other_texts={"pain_sites": "kuyruk sokumu"}
    )
    assert (old["4231_LM"], old["4231_LM_D"]) == (["2"], "kuyruk sokumu")
    got = exam({"pain_present": "yes", "pain_sites": ["diger"]}, other_texts={"pain_sites": "kuyruk sokumu"})
    assert (got["4231_LM"], got["4231_LM_D"]) == (["999"], "kuyruk sokumu")


def test_a_site_named_more_exactly_ticks_its_option_and_diger_with_the_description() -> None:
    got = exam({"pain_present": "yes", "pain_sites": ["sag_diz", "bas"]})
    assert (got["4231_LM"], got["4231_LM_D"]) == (["2", "10", "999"], "Sağ diz")
    # The signed map keeps the option without "Diğer".
    old = exam({"pain_present": "yes", "pain_sites": ["sag_diz", "bas"]}, SIGNED)
    assert (old["4231_LM"], old["4231_LM_D"]) == (["2", "10"], "Sağ diz")


def test_a_site_with_its_own_option_and_no_words_does_not_tick_diger() -> None:
    assert exam({"pain_present": "yes", "pain_sites": ["bas", "bel"]})["4231_LM"] == ["2", "6"]


def test_a_description_without_diger_is_refused() -> None:
    content = build({"pain_present": "yes", "pain_sites": ["sag_diz"]}).content
    content[EXAM]["4231_LM"] = ["10"]
    assert [(p.code, p.path) for p in form_map.validate(content, DRAFT)] == [
        ("other_without_option", f"{EXAM}.4231_LM")
    ]


# ---------------------------------------------------------------- F2: the body-map regions (RB-59, PR #254)


def test_every_body_map_region_has_an_option_of_the_pain_site_field() -> None:
    site = next(f for f in DRAFT.fields() if f.id == "4231_LM")
    assert site.source is not None and set(site.source.regions) == set(REGION_CODES)
    values = {o.value for o in site.options}
    for code, translation in site.source.regions.items():
        assert translation.value in values, code
        assert (translation.value == "999") <= bool(translation.text), code


@pytest.mark.parametrize(
    ("tapped", "values", "text"),
    [
        (["bas_sakak_sag"], ["2"], ""),
        (["bas_sakak_sag", "bas_alin"], ["2"], ""),
        (["gogus_orta", "kol_ust_sol"], ["5", "9"], ""),
        (["karin_alt_sag"], ["7"], ""),
        (["karin_kasik_ortasi"], ["7", "999"], "Alt karın"),
        (["kulak_sag"], ["999"], "Sağ kulak"),
        (["diz_sol", "agiz"], ["11", "999"], "Sol diz, Ağız ve dişler"),
        (["tum_vucut"], ["12"], ""),
    ],
)
def test_tapped_regions_fill_the_pain_site_field(tapped: list[str], values: list[str], text: str) -> None:
    built = build({"pain_present": "yes"}, regions={"pain_sites": tapped})
    got = built.content[EXAM]
    assert (got["4231_LM"], got["4231_LM_D"]) == (values, text)
    assert built.content["_onvizit"]["sources"]["4231_LM"]["item"] == "pain_sites"
    assert form_map.validate(built.content, DRAFT, visit_date=VISIT) == []


def test_regions_join_the_answered_sites_and_an_unknown_region_is_reported_not_guessed() -> None:
    built = build(
        {"pain_present": "yes", "pain_sites": ["bel"]}, regions={"pain_sites": ["sirt_orta", "yeni_bolge"]}
    )
    assert built.content[EXAM]["4231_LM"] == ["4", "6"]
    assert ("pain_sites", "yeni_bolge") in built.unmapped


def test_without_localisation_data_or_with_the_signed_map_regions_change_nothing() -> None:
    plain = build({"pain_present": "yes", "pain_sites": ["bel"]})
    assert build({"pain_present": "yes", "pain_sites": ["bel"]}, regions={}).content == plain.content
    signed = build(
        {"pain_present": "yes", "pain_sites": ["bel"]}, SIGNED, regions={"pain_sites": ["kulak_sag"]}
    )
    assert signed.content[EXAM]["4231_LM"] == ["6"] and signed.unmapped == ()
    # Regions of a pain that is not there fill nothing (the field's only_if).
    assert exam({"pain_present": "no"}, regions={"pain_sites": ["kulak_sag"]})["4231_LM"] == []


# ---------------------------------------------------------------- F1: the history topics


def test_the_history_topics_are_values_of_their_own_and_the_story_keeps_them() -> None:
    built = build({}, sentences=SENTENCES)
    history = built.content["_onvizit"]["history"]
    assert history == {
        "allergies": "Şunlara alerjisi olduğunu söylüyor: penisilin.",
        "medicines": "Düzenli olarak şu ilaçları kullanıyor: ramipril.",
        "surgeries": "Daha önce şu ameliyatları geçirdiğini belirtiyor: apandisit.",
        "smoking": "Sigara içtiğini belirtiyor.",
        "alcohol": "Alkol kullanımı: Ara sıra.",
    }
    assert built.content["frmnewcomplaint"]["9900_TC"] == STORY
    assert form_map.validate(built.content, DRAFT, visit_date=VISIT) == []


def test_a_topic_with_nothing_said_is_an_empty_value_and_the_signed_map_has_no_history() -> None:
    history = build({}, sentences=SENTENCES[:2]).content["_onvizit"]["history"]
    assert history["surgeries"] and history["allergies"] == history["alcohol"] == ""
    assert "history" not in build({}, SIGNED, sentences=SENTENCES).content["_onvizit"]


@pytest.mark.parametrize(
    "history",
    [
        None,
        {"allergies": ""},
        {"allergies": "a\nb", "medicines": "", "surgeries": "", "smoking": "", "alcohol": ""},
    ],
)
def test_a_history_block_that_is_not_the_maps_is_refused(history: Any) -> None:
    content = build({}, sentences=SENTENCES).content
    if history is None:
        del content["_onvizit"]["history"]
    else:
        content["_onvizit"]["history"] = history
    assert [p.code for p in form_map.validate(content, DRAFT)] == ["bad_history"]


FACTS_PART = {
    "id": "ornekBolumFormu",
    "label": "Örnek bölüm",
    "fields": [
        {
            "id": "ob_ilac",
            "label": "Kullandığı ilaçlar",
            "kind": "text",
            "fill": "always",
            "max_length": 60,
            "source": {"rule": "facts", "items": ["current_medicines", "medicine_list"]},
        },
        {
            "id": "ob_ameliyat",
            "label": "Geçirilmiş ameliyat",
            "kind": "text",
            "fill": "always",
            "source": {"rule": "facts", "items": ["previous_surgery", "surgery_list"]},
        },
    ],
}


def with_part(part: dict[str, Any]) -> form_map.FieldMap:
    data = _raw(DRAFT_PATH)
    data["parts"].append(copy.deepcopy(part))
    return form_map.check(form_map.FieldMap.model_validate(data))


def test_a_facts_field_takes_its_items_sentences_whole_and_the_story_keeps_them() -> None:
    mapped = with_part(FACTS_PART)
    long = (("medicine_list",), "Ayrıca şunları da kullandığını söylüyor: aspirin, metformin, atorvastatin.")
    built = build({}, mapped, sentences=[*SENTENCES, long])
    own = built.content["ornekBolumFormu"]
    # A sentence past the field's bound stays out of the field (the story has it): nothing is cut.
    assert own["ob_ilac"] == "Düzenli olarak şu ilaçları kullanıyor: ramipril."
    assert own["ob_ameliyat"] == "Daha önce şu ameliyatları geçirdiğini belirtiyor: apandisit."
    assert built.content["_onvizit"]["sources"]["ob_ilac"] == {
        "item": "current_medicines",
        "status": "answered",
    }
    assert "ramipril" in built.content["frmnewcomplaint"]["9900_TC"]
    assert form_map.validate(built.content, mapped, visit_date=VISIT) == []
    empty = build({}, mapped, sentences=SENTENCES[:1]).content
    assert empty["ornekBolumFormu"] == {"ob_ilac": "", "ob_ameliyat": ""}
    assert "ob_ilac" not in empty["_onvizit"]["sources"]


@pytest.mark.parametrize(
    "change",
    [
        {"source": {"rule": "facts", "items": []}},
        {"source": {"rule": "facts", "item": "medicine_list", "items": ["medicine_list"]}},
        {"kind": "single", "options": [{"value": "1", "label": "Var"}]},
    ],
)
def test_a_facts_rule_needs_a_text_field_and_its_items(change: dict[str, Any]) -> None:
    part = copy.deepcopy(FACTS_PART)
    part["fields"][0].update(change)
    with pytest.raises(FieldMapError, match="facts rule does not fit"):
        with_part(part)


def test_history_topics_are_listed_once_each_with_their_items() -> None:
    for topics in (
        [],
        [{"id": "smoking", "items": ["smoking"]}, {"id": "smoking", "items": ["smoking"]}],
        [{"id": "alcohol", "items": []}],
    ):
        data = _raw(DRAFT_PATH)
        data["history"] = {"topics": topics}
        with pytest.raises(FieldMapError, match="history: each topic once"):
            form_map.check(form_map.FieldMap.model_validate(data))


@pytest.mark.parametrize(
    "change",
    [
        {"other_value": "998"},  # not an option
        {"other_value": "999", "other_field": ""},  # nothing to describe
        {"regions": {"kulak_sag": {"value": "998"}}},
    ],
)
def test_the_other_value_and_the_regions_must_be_options_of_the_field(change: dict[str, Any]) -> None:
    data = _raw(DRAFT_PATH)
    site = _fields(data)["4231_LM"]
    site["source"].update(change)
    if change.get("other_field") == "":
        site["source"].pop("other_field")
    with pytest.raises(FieldMapError, match="multi rule does not fit"):
        form_map.check(form_map.FieldMap.model_validate(data))


# ---------------------------------------------------------------- F4: the follow-up answers in the story

FOLLOWUP = (
    "medicines",
    "Kullandığınız tansiyon ilacının adını söyleyebilir misiniz?",
    "Ramipril kullanıyorum.",
)


def test_a_follow_up_answer_is_a_sentence_under_the_heading_of_its_fact() -> None:
    built = build({}, followups=[FOLLOWUP])
    story = built.content["frmnewcomplaint"]["9900_TC"]
    line = next(line for line in story.splitlines() if line.startswith("İlaçlar: "))
    assert line.endswith(
        "kullanıyor: ramipril. Ek soru: Kullandığınız tansiyon ilacının adını söyleyebilir misiniz? "
        "Ramipril kullanıyorum."
    )
    assert built.notes == (
        "Ek soru: Kullandığınız tansiyon ilacının adını söyleyebilir misiniz? Ramipril kullanıyorum.",
    )


def test_a_follow_up_of_no_known_fact_goes_under_the_maps_heading_on_one_line() -> None:
    built = build(
        {}, story="Şikâyet ve seyir: Başım ağrıyor.", followups=[("", "Ne zaman\nbaşladı?", "Dün\nakşam!")]
    )
    assert built.content["frmnewcomplaint"]["9900_TC"].splitlines() == [
        "Şikâyet ve seyir: Başım ağrıyor.",
        "Eşlik eden belirtiler: Ek soru: Ne zaman başladı? Dün akşam!.",
    ]


def test_an_unanswered_or_repeated_follow_up_adds_nothing_and_the_signed_map_files_none() -> None:
    once = build({}, followups=[FOLLOWUP]).content["frmnewcomplaint"]["9900_TC"]
    assert build({}, followups=[FOLLOWUP, FOLLOWUP]).content["frmnewcomplaint"]["9900_TC"] == once
    assert build({}, followups=[("medicines", "Adı?", "  ")]).content["frmnewcomplaint"]["9900_TC"] == STORY
    assert build({}, SIGNED, followups=[FOLLOWUP]).content["frmnewcomplaint"]["9900_TC"] == STORY


# ---------------------------------------------------------------- the schema of a muayene-2 row


def test_a_muayene_2_row_fits_its_schema_and_a_muayene_1_schema_is_unchanged() -> None:
    schema = form_schema.content_schema(DRAFT)
    assert schema["properties"]["_onvizit"]["required"][-1] == "history"
    assert schema["properties"][EXAM]["properties"]["281008_LS"] == {"enum": ["", "1", "2"]}
    assert "history" not in form_schema.content_schema(SIGNED)["properties"]["_onvizit"]["properties"]
    content = build({"fall_risk": ["hicbiri"]}, sentences=SENTENCES).content
    extras = schema["properties"]["_onvizit"]["properties"]
    jsonschema.validate(content["_onvizit"]["history"], extras["history"])
    jsonschema.validate(content[EXAM], schema["properties"][EXAM])


# ---------------------------------------------------------------- the owner's example record (made-up words)


def test_the_owners_example_fills_the_fall_risk_the_pain_site_and_the_history_on_muayene_2() -> None:
    """The owner's example row (muayene-1): "Düşme riski olmadığını belirtiyor" in the story with
    `281008_LS` empty, "Alt karın" without "Diğer", and the history only in the story. The same answers on
    muayene-2."""
    sentences = [
        (("previous_surgery", "surgery_list"), "Daha önce şu ameliyatları geçirdiğini belirtiyor: sezaryen."),
        (("fall_risk",), "Düşme riski olmadığını belirtiyor."),
        (("current_medicines", "medicine_list"), "Düzenli olarak şu ilaçları kullanıyor: folik asit."),
        (("allergies", "allergy_list"), "Şunlara alerjisi olduğunu söylüyor: penisilin."),
        (("alcohol_use",), "Alkol kullanımı: Hiç kullanmıyorum."),
        (("smoking",), "Hiç sigara içmediğini belirtiyor."),
    ]
    answers = {
        "pain_present": "yes",
        "pain_score": 4,
        "pain_sites": ["alt_karin"],
        "fall_risk": ["hicbiri"],
        "diabetes": "no",
    }
    old = build(answers, SIGNED, sentences=sentences).content
    assert old[EXAM]["281008_LS"] == "" and old[EXAM]["4231_LM"] == ["7"]
    assert "281008_LS" in old["_onvizit"]["unfilled_required"]
    new = build(answers, sentences=sentences).content
    assert (new[EXAM]["281008_LS"], new[EXAM]["4231_LM"], new[EXAM]["4231_LM_D"]) == (
        "2",
        ["7", "999"],
        "Alt karın",
    )
    assert new["_onvizit"]["unfilled_required"] == ["337_TC"]
    assert new["_onvizit"]["history"] == {
        "allergies": "Şunlara alerjisi olduğunu söylüyor: penisilin.",
        "medicines": "Düzenli olarak şu ilaçları kullanıyor: folik asit.",
        "surgeries": "Daha önce şu ameliyatları geçirdiğini belirtiyor: sezaryen.",
        "smoking": "Hiç sigara içmediğini belirtiyor.",
        "alcohol": "Alkol kullanımı: Hiç kullanmıyorum.",
    }
    assert form_map.validate(new, DRAFT, visit_date=VISIT) == []
