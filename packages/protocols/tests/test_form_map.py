"""Neutral field map of the Muayene Formu: loader, form JSON builder, validator and the raw-form guard.

The map under test is the fixture the owner approved on 2026-12-19 in the clinician and pharmacist roles
(docs/review/onprem-signoff-2026-12-19.md); it keeps its place until the maps move under content/forms/.
Every answer here is invented.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from onvizit_protocols import form_map
from onvizit_protocols.form_map import FieldMapError, Problem

DRAFT = Path(__file__).parent / "fixtures" / "muayene_map.draft.yaml"
REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs" / "contracts").is_dir())
CONTRACT = REPO_ROOT / "docs" / "contracts" / "schemas" / "previsit-content.schema.json"
MAP = form_map.load(DRAFT)
VISIT = date(2026, 12, 19)
COMPLAINT, EXAM, OTHER, DIAGNOSIS = (
    "frmnewcomplaint",
    "ExaminationNoteForm",
    "other",
    "diagnosisPopup_TaniEkle",
)


def raw_map() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(DRAFT.read_text(encoding="utf-8"))
    return data


def build(answers: dict[str, Any], **kwargs: Any) -> form_map.FormBuild:
    kwargs.setdefault("visit_date", VISIT)
    return form_map.build_form(answers, field_map=MAP, **kwargs)


def codes(problems: list[Problem]) -> set[str]:
    return {p.code for p in problems}


def raw_field(data: dict[str, Any], field_id: str) -> dict[str, Any]:
    for part in data["parts"]:
        for field in part["fields"]:
            if field["id"] == field_id:
                found: dict[str, Any] = field
                return found
    raise KeyError(field_id)


# ---------------------------------------------------------------- the map itself


def test_the_map_loads_and_says_it_is_signed() -> None:
    # Approved in the clinician and pharmacist roles on 2026-12-19 (docs/review/onprem-signoff-2026-12-19.md).
    assert MAP.version == "muayene-draft-1"
    assert MAP.status == "signed"
    assert [part.id for part in MAP.parts] == [COMPLAINT, EXAM, OTHER]
    assert form_map.loads(DRAFT.read_text(encoding="utf-8")) == MAP


def test_map_field_ids_and_option_values_match_the_contract_schema() -> None:
    schema = json.loads(CONTRACT.read_text(encoding="utf-8"))["properties"]
    # The contract publishes the signed general map in use (muayene-2, decision 140); MAP keeps muayene-1's
    # rules, which differ only in the fall-risk negative.
    signed = form_map.load(REPO_ROOT / "content" / "forms" / "muayene.yaml")
    for part in signed.parts:
        properties = schema[part.id]["properties"]
        assert {f.id for f in part.fields} == set(properties)
        for field in part.fields:
            spec = properties[field.id]
            if field.fill == "never":
                assert spec == {"const": ""}, field.id
            elif field.kind == "single":
                assert set(spec["enum"]) == {""} | set(field.writable or [o.value for o in field.options])
            elif field.kind == "multi":
                assert spec["items"]["enum"] == [o.value for o in field.options]
    assert set(schema[DIAGNOSIS]["properties"]) == {
        MAP.diagnosis.version_field,
        MAP.diagnosis.rows_field,
        MAP.diagnosis.code_field,
    }
    assert schema[DIAGNOSIS]["properties"][MAP.diagnosis.version_field]["enum"] == MAP.diagnosis.versions


def _pack_items() -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("id"), str) and "kind" in node:
                found.setdefault(node["id"], node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(yaml.safe_load((REPO_PACKS / "common.yaml").read_text(encoding="utf-8")))
    return found


def test_every_source_item_and_option_code_exists_in_the_signed_pack() -> None:
    items = _pack_items()
    for field in MAP.fields():
        source = field.source
        if source is None or source.rule in ("story", "onset"):
            continue
        assert source.item in items, source.item
        pack_codes = {o["code"] for o in items[source.item].get("options", [])}
        if source.rule == "multi":
            assert set(source.options) == pack_codes, field.id
        elif source.rule == "choice" and pack_codes:
            assert set(source.values) | set(source.not_written) == pack_codes, field.id
        elif source.rule == "choice":
            assert items[source.item]["kind"] == "yes_no"
            assert set(source.values) == {"yes", "no"}
    onset = MAP.onset
    for item in (onset.amount_item, onset.unit_item, onset.category_item, *onset.count_items):
        assert item in items, item
    assert set(onset.units) == {o["code"] for o in items[onset.unit_item]["options"]}
    assert set(onset.categories) == {o["code"] for o in items[onset.category_item]["options"]}
    for declared in MAP.declared.items:
        assert declared.item in items


def test_text_carried_for_an_option_is_the_packs_own_label() -> None:
    items = _pack_items()
    for field in MAP.fields():
        if field.source is not None and field.source.rule == "multi":
            labels = {o["code"]: o["text_tr"] for o in items[field.source.item]["options"]}
            for code, translation in field.source.options.items():
                if translation.text:
                    assert translation.text == labels[code]
    labels = {o["code"]: o["text_tr"] for o in items[MAP.onset.category_item]["options"]}
    for code, category in MAP.onset.categories.items():
        if category.text:
            assert category.text == labels[code]


def _mutations() -> list[tuple[str, Any]]:
    def set_field(field_id: str, **changes: Any) -> Any:
        def apply(data: dict[str, Any]) -> None:
            raw_field(data, field_id).update(changes)

        return apply

    def set_source(field_id: str, **changes: Any) -> Any:
        def apply(data: dict[str, Any]) -> None:
            raw_field(data, field_id)["source"] = {**raw_field(data, field_id)["source"], **changes}

        return apply

    def drop(field_id: str, key: str) -> Any:
        def apply(data: dict[str, Any]) -> None:
            del raw_field(data, field_id)[key]

        return apply

    def top(section: str, **changes: Any) -> Any:
        def apply(data: dict[str, Any]) -> None:
            data[section].update(changes)

        return apply

    def duplicate_field(data: dict[str, Any]) -> None:
        data["parts"][2]["fields"].append(copy.deepcopy(raw_field(data, "47_TC")))

    def part_named_like_the_diagnosis_block(data: dict[str, Any]) -> None:
        data["parts"][2]["id"] = DIAGNOSIS

    def duplicate_option(data: dict[str, Any]) -> None:
        raw_field(data, "633_LS")["options"].append({"value": "1", "label": "Evet"})

    return [
        ("not neutral", set_field("47_TC", label="bkz. https://ornek.invalid/form")),
        ("not neutral", set_field("47_TC", label="$('#x').val()")),
        ("not neutral", set_field("47_TC", label="sunucu.ornek.com.tr")),
        ("duplicate id", duplicate_field),
        ("duplicate id", part_named_like_the_diagnosis_block),
        ("options", set_field("47_TC", options=[{"value": "1", "label": "Bir"}])),
        ("options", drop("633_LS", "options")),
        ("options", duplicate_option),
        (
            "never-fill field has a source",
            set_field("47_TC", source={"rule": "number", "item": "x", "max": 1}),
        ),
        ("only_if", set_field("4229_LS", only_if={"field": "633_LS", "value": "7"})),
        ("only_if", set_field("281008_LS", only_if={"field": "633_LS", "value": "1"})),
        ("only_if", set_field("4229_LS", only_if={"field": "nope", "value": "1"})),
        ("writable", set_field("281008_LS", writable=["3"])),
        ("no source", drop("6000110_LS", "source")),
        ("choice", set_source("6000110_LS", values={"yes": "5"})),
        ("choice", set_source("281008_LS", values={"hicbiri": "2"})),
        ("choice", set_field("201870_TC", source={"rule": "choice", "item": "x", "values": {}})),
        ("number", set_source("4229_LS", max=11)),
        ("number", set_field("2663_TC", source={"rule": "number", "item": "x", "max": 3})),
        ("multi", set_source("4233_LM", options={"kunt": {"value": "77"}})),
        ("multi", set_field("633_LS", source={"rule": "multi", "item": "x", "options": {}})),
        ("other_field", set_source("4231_LM", other_field="nope")),
        ("other_field", set_source("4231_LM", other_field="633_LS")),
        ("days_ago", set_field("201870_TC", source={"rule": "days_ago", "item": "x"})),
        ("complaint", set_field("chkTime", source={"rule": "complaint", "item": "x"})),
        ("onset", set_field("chkTime", source={"rule": "onset", "slot": "count"})),
        ("onset", set_field("calcDate", source={"rule": "onset", "slot": "date"})),
        ("exactly one", set_field("201870_TC", source={"rule": "story"})),
        ("exactly one", set_field("calcDate", source={"rule": "complaint", "item": "x"})),
        ("needs an item", set_source("6000110_LS", item="")),
        ("onset units", top("onset", units={"gun": "Q"})),
        ("onset units", top("onset", count_items={"onset_days_count": "Q"})),
        ("onset limits", top("onset", limits={"G": 1})),
        ("onset limits", top("onset", steps={"G": "day"})),
        ("onset categories", top("onset", categories={"today": {"count": 0, "text": "Bugün"}})),
        ("onset categories", top("onset", categories={"today": {}})),
        ("onset categories", top("onset", categories={"yesterday": {"count": 1, "unit": "Q"}})),
        ("onset categories", top("onset", categories={"yesterday": {"count": 0, "unit": "G"}})),
        ("onset categories", top("onset", categories={"yesterday": {"count": 1}})),
        ("onset categories", top("onset", categories={"yesterday": {"text": "Dün", "unit": "G"}})),
        ("days_ago", set_source("2663_TC", max=0)),
        ("diagnosis", top("diagnosis", versions=[])),
    ]


@pytest.mark.parametrize(("needle", "mutate"), _mutations())
def test_a_map_that_breaks_a_rule_is_refused(needle: str, mutate: Any) -> None:
    data = raw_map()
    mutate(data)
    with pytest.raises(FieldMapError, match=needle):
        form_map.loads(yaml.safe_dump(data, allow_unicode=True))


@pytest.mark.parametrize(
    "text",
    [
        "- just\n- a list\n",
        "version: x\nstatus: draft\nparts: []\nextra_key: 1\n",
        "version: x\nstatus: draft\nparts: []\nonset: 3\n",
        "version: [unclosed",
    ],
)
def test_a_map_of_the_wrong_shape_is_refused(text: str) -> None:
    with pytest.raises(FieldMapError):
        form_map.loads(text)


def test_a_field_key_that_is_not_in_the_neutral_schema_is_refused() -> None:
    data = raw_map()
    raw_field(data, "47_TC")["selector"] = "x"
    with pytest.raises(FieldMapError):
        form_map.loads(yaml.safe_dump(data, allow_unicode=True))


# ---------------------------------------------------------------- builder: every mapping row


def test_an_empty_interview_gives_every_field_empty_and_valid() -> None:
    built = build({})
    content = built.content
    assert content["schema"] == "onvizit.previsit/1"
    assert content["form_map_version"] == MAP.version
    for part in MAP.parts:
        assert list(content[part.id]) == [f.id for f in part.fields]
        for field in part.fields:
            assert content[part.id][field.id] == ([] if field.kind == "multi" else "")
    assert content[DIAGNOSIS] == {"icdVersion": "11", "rows": [], "hdnPatientDiagnosisCode": ""}
    assert content["_onvizit"] == {
        "unfilled_required": [
            "complaintdefination",
            "dtStartTime",
            "281008_LS",
            "633_LS",
            "6000110_LS",
            "337_TC",
        ],
        "sources": {},
    }
    assert built.notes == ()
    assert built.unmapped == ()
    assert form_map.validate(content, MAP, visit_date=VISIT) == []


CHOICE_ROWS = [
    ({"pain_present": "yes"}, EXAM, "633_LS", "1"),
    ({"pain_present": "no"}, EXAM, "633_LS", "2"),
    ({"pain_present": "maybe"}, EXAM, "633_LS", ""),
    ({"pain_present": True}, EXAM, "633_LS", ""),
    # Inverted on the form: Evet is 2, Hayır is 1.
    ({"diabetes": "yes"}, EXAM, "6000110_LS", "2"),
    ({"diabetes": "no"}, EXAM, "6000110_LS", "1"),
    ({"pain_present": "yes", "pain_frequency": "aralikli"}, EXAM, "4232_LS", "1"),
    ({"pain_present": "yes", "pain_frequency": "surekli"}, EXAM, "4232_LS", "2"),
    ({"pain_present": "no", "pain_frequency": "surekli"}, EXAM, "4232_LS", ""),
    ({"pain_frequency": "surekli"}, EXAM, "4232_LS", ""),
    # Fall risk: positive only.
    ({"fall_risk": ["yurume_guclugu"]}, EXAM, "281008_LS", "1"),
    ({"fall_risk": ["gorme_guclugu"]}, EXAM, "281008_LS", "1"),
    ({"fall_risk": ["yardimci_cihaz"]}, EXAM, "281008_LS", "1"),
    ({"fall_risk": ["dusme_oykusu"]}, EXAM, "281008_LS", "1"),
    ({"fall_risk": ["gorme_guclugu", "dusme_oykusu"]}, EXAM, "281008_LS", "1"),
    ({"fall_risk": ["hicbiri", "dusme_oykusu"]}, EXAM, "281008_LS", "1"),
    ({"fall_risk": ["hicbiri"]}, EXAM, "281008_LS", ""),
    ({"fall_risk": []}, EXAM, "281008_LS", ""),
    ({"fall_risk": "dusme_oykusu"}, EXAM, "281008_LS", "1"),
    ({"fall_risk": [3, None]}, EXAM, "281008_LS", ""),
]


@pytest.mark.parametrize(("answers", "part", "field", "expected"), CHOICE_ROWS)
def test_choice_rows(answers: dict[str, Any], part: str, field: str, expected: str) -> None:
    built = build(answers)
    assert built.content[part][field] == expected
    assert form_map.validate(built.content, MAP, visit_date=VISIT) == []


def test_a_fall_risk_negative_is_never_written_and_stays_owed_to_the_doctor() -> None:
    content = build({"fall_risk": ["hicbiri"]}).content
    assert content[EXAM]["281008_LS"] == ""
    assert "281008_LS" in content["_onvizit"]["unfilled_required"]
    assert "281008_LS" not in content["_onvizit"]["sources"]
    assert build({"fall_risk": ["hicbiri"]}).unmapped == ()


BLOOD = {
    "ab_rh_pozitif": "1",
    "ab_rh_negatif": "2",
    "a_rh_pozitif": "3",
    "a_rh_negatif": "4",
    "b_rh_pozitif": "5",
    "b_rh_negatif": "6",
    "sifir_rh_pozitif": "7",
    "sifir_rh_negatif": "8",
    "bilmiyorum": "9",
}


@pytest.mark.parametrize(("code", "value"), sorted(BLOOD.items()))
def test_blood_group_rows_are_filled_on_obstetric_visits_only(code: str, value: str) -> None:
    answers = {"blood_group": code, "father_blood_group": code}
    assert build(answers, obstetric=True).content[OTHER] == {"momBlood": value, "dadBlood": value}
    assert build(answers).content[OTHER] == {"momBlood": "", "dadBlood": ""}


SITE_ROWS = [
    ("ameliyat_yeri", "1", ""),
    ("bas", "2", ""),
    ("boyun", "3", ""),
    ("sirt", "4", ""),
    ("gogus", "5", ""),
    ("bel", "6", ""),
    ("karin", "7", ""),
    ("sag_kol", "8", ""),
    ("sol_kol", "9", ""),
    ("sag_bacak", "10", ""),
    ("sol_bacak", "11", ""),
    ("tum_vucut", "12", ""),
    ("diger", "999", ""),
    ("alt_karin", "7", "Alt karın"),
    ("sag_el", "8", "Sağ el ya da el bileği"),
    ("sol_el", "9", "Sol el ya da el bileği"),
    ("sag_diz", "10", "Sağ diz"),
    ("sag_ayak", "10", "Sağ ayak"),
    ("sol_diz", "11", "Sol diz"),
    ("sol_ayak", "11", "Sol ayak"),
    ("bogaz", "999", "Boğaz"),
    ("sag_yan", "999", "Sağ yan (böğür)"),
    ("sol_yan", "999", "Sol yan (böğür)"),
    ("kasik_sag", "999", "Sağ kasık"),
    ("kasik_sol", "999", "Sol kasık"),
    ("sag_omuz", "999", "Sağ omuz"),
    ("sol_omuz", "999", "Sol omuz"),
    ("sag_kalca", "999", "Sağ kalça"),
    ("sol_kalca", "999", "Sol kalça"),
]


@pytest.mark.parametrize(("code", "value", "text"), SITE_ROWS)
def test_pain_site_rows(code: str, value: str, text: str) -> None:
    built = build({"pain_present": "yes", "pain_sites": [code]})
    assert built.content[EXAM]["4231_LM"] == [value]
    assert built.content[EXAM]["4231_LM_D"] == text
    assert built.content["_onvizit"]["sources"]["4231_LM"] == {"item": "pain_sites", "status": "answered"}
    assert form_map.validate(built.content, MAP, visit_date=VISIT) == []


def test_pain_sites_follow_the_forms_order_merge_parents_and_join_the_texts() -> None:
    built = build(
        {"pain_present": "yes", "pain_sites": ["sag_diz", "sag_bacak", "bogaz", "sag_ayak", "bas", "bogaz"]}
    )
    assert built.content[EXAM]["4231_LM"] == ["2", "10", "999"]
    assert built.content[EXAM]["4231_LM_D"] == "Sağ diz, Boğaz, Sağ ayak"
    assert built.content["_onvizit"]["sources"]["4231_LM_D"] == {"item": "pain_sites", "status": "answered"}


def test_pain_details_are_written_only_when_pain_is_yes() -> None:
    answers = {
        "pain_score": 6,
        "pain_sites": ["bogaz"],
        "pain_qualities": ["sizlayici"],
        "pain_frequency": "surekli",
    }
    for pain in ({}, {"pain_present": "no"}):
        built = build({**answers, **pain})
        exam = built.content[EXAM]
        assert (exam["4229_LS"], exam["4232_LS"], exam["4231_LM"], exam["4231_LM_D"], exam["4233_LM"]) == (
            "",
            "",
            [],
            "",
            [],
        )
        assert built.notes == ()
        assert "4229_LS" not in built.content["_onvizit"]["unfilled_required"]


QUALITY_ROWS = [
    ("kunt", "1"),
    ("yanici", "2"),
    ("batici", "3"),
    ("derin", "4"),
    ("keskin", "5"),
    ("yayilan", "6"),
    ("hassasiyet", "7"),
    ("dolgunluk", "8"),
    ("zonklayici", "9"),
    ("saplanici", "10"),
    ("sikistirici", "11"),
    ("diger", "999"),
]


@pytest.mark.parametrize(("code", "value"), QUALITY_ROWS)
def test_pain_quality_rows(code: str, value: str) -> None:
    built = build({"pain_present": "yes", "pain_qualities": [code]})
    assert built.content[EXAM]["4233_LM"] == [value]
    assert built.notes == ()


def test_a_pain_quality_with_no_option_survives_as_text_in_the_story() -> None:
    built = build(
        {"pain_present": "yes", "pain_qualities": ["sikistirici", "sizlayici"]}, story="Ağrı tarif ediyor."
    )
    assert built.content[EXAM]["4233_LM"] == ["11", "999"]
    assert built.notes == ("Ağrı karakteri: Sızlayıcı.",)
    assert built.content[COMPLAINT]["9900_TC"] == (
        "Ağrı tarif ediyor.\nŞikâyet ve seyir: Ağrı karakteri: Sızlayıcı."
    )


def test_a_note_line_the_story_already_carries_is_not_repeated() -> None:
    story = "Ağrı tarif ediyor.\n  AĞRI KARAKTERİ: SIZLAYICI "
    built = build({"pain_present": "yes", "pain_qualities": ["sizlayici"]}, story=story)
    assert built.notes == ()
    assert built.content[COMPLAINT]["9900_TC"] == story.strip()


@pytest.mark.parametrize(
    "story",
    [
        "SIZLAYICI bir ağrı tarif ediyor.",
        "Sızlayıcı olmayan bir ağrı tarif ediyor.",
        "Ağrı karakteri: Sızlayıcı değil",
    ],
)
def test_a_note_is_kept_when_the_story_only_uses_the_same_word(story: str) -> None:
    built = build({"pain_present": "yes", "pain_qualities": ["sizlayici"]}, story=story)
    assert built.notes == ("Ağrı karakteri: Sızlayıcı.",)
    assert built.content[COMPLAINT]["9900_TC"] == f"{story}\nŞikâyet ve seyir: Ağrı karakteri: Sızlayıcı."


@pytest.mark.parametrize(
    "story",
    [
        "Şikâyet ve seyir: 16.12.2026 tarihinde başlayan ağrı.",
        "Boy 160 cm, 16 yaşından beri ağrı.",
        "Parite: 160",
    ],
)
def test_a_count_above_the_forms_list_is_not_swallowed_by_digits_in_the_story(story: str) -> None:
    built = build({"parite": 16}, obstetric=True, story=story)
    assert built.content[EXAM]["201871_LS"] == ""
    assert built.notes == ("Parite: 16.",)
    assert built.content[COMPLAINT]["9900_TC"].splitlines() == [*story.splitlines(), "Özgeçmiş: Parite: 16."]
    assert form_map.validate(built.content, MAP, visit_date=VISIT) == []


def test_an_over_limit_onset_is_not_swallowed_by_digits_in_the_story() -> None:
    story = "Şikâyet ve seyir: 101 yıl önce doğmuş, uzun süredir ağrı."
    built = build({"onset_amount": 101, "onset_unit": "yil"}, story=story)
    assert built.notes == ("Yakınma başlangıcı: 101 Yıl.",)
    assert built.content[COMPLAINT]["9900_TC"] == f"{story} Yakınma başlangıcı: 101 Yıl."


def test_an_option_code_the_map_does_not_know_is_reported_not_guessed() -> None:
    built = build({"pain_present": "yes", "pain_sites": ["bas", "yeni_bolge"], "pain_frequency": "ara_sira"})
    assert built.content[EXAM]["4231_LM"] == ["2"]
    assert built.content[EXAM]["4232_LS"] == ""
    assert built.unmapped == (("pain_frequency", "ara_sira"), ("pain_sites", "yeni_bolge"))


@pytest.mark.parametrize("score", range(11))
def test_pain_score_rows(score: int) -> None:
    content = build({"pain_present": "yes", "pain_score": score}).content
    assert content[EXAM]["4229_LS"] == str(score)
    assert "4229_LS" not in content["_onvizit"]["unfilled_required"]


def test_pain_score_is_owed_when_pain_is_yes_and_no_score_was_given() -> None:
    content = build({"pain_present": "yes"}).content
    assert content[EXAM]["4229_LS"] == ""
    assert "4229_LS" in content["_onvizit"]["unfilled_required"]


NUMBER_ROWS = [
    ("gravida", "201870_TC", 0, "0"),
    ("gravida", "201870_TC", 3, "3"),
    ("gravida", "201870_TC", "4", "4"),
    ("gravida", "201870_TC", 99, "99"),
    ("parite", "201871_LS", 0, "0"),
    ("parite", "201871_LS", 15, "15"),
    ("abortus", "8317_LS", 2, "2"),
    ("dc_count", "5432_LS", 1, "1"),
    ("ectopic_count", "8319_LS", 1, "1"),
    ("living_children", "4552_LS", 4, "4"),
    ("parite", "201871_LS", -1, ""),
    ("parite", "201871_LS", True, ""),
    ("parite", "201871_LS", 2.5, ""),
    ("parite", "201871_LS", "iki", ""),
    ("parite", "201871_LS", None, ""),
]


@pytest.mark.parametrize(("item", "field", "answer", "expected"), NUMBER_ROWS)
def test_obstetric_count_rows(item: str, field: str, answer: Any, expected: str) -> None:
    built = build({item: answer}, obstetric=True)
    assert built.content[EXAM][field] == expected
    assert built.notes == ()
    assert build({item: answer}).content[EXAM][field] == ""
    assert form_map.validate(built.content, MAP, visit_date=VISIT) == []


@pytest.mark.parametrize(
    ("item", "field", "label"),
    [
        ("parite", "201871_LS", "Parite"),
        ("abortus", "8317_LS", "Abortus"),
        ("dc_count", "5432_LS", "D/C (Küretaj)"),
        ("ectopic_count", "8319_LS", "Ektopik"),
        ("living_children", "4552_LS", "Yaşayan Sayısı"),
    ],
)
def test_a_count_above_the_forms_list_stays_empty_and_goes_into_the_text(
    item: str, field: str, label: str
) -> None:
    built = build({item: 16}, obstetric=True)
    assert built.content[EXAM][field] == ""
    assert built.notes == (f"{label}: 16.",)
    assert built.content[COMPLAINT]["9900_TC"] == f"Özgeçmiş: {label}: 16."
    assert build({item: 16}).notes == ()


def test_last_period_is_the_visit_date_minus_the_days_and_obstetric_only() -> None:
    assert build({"lmp_days_ago": 30}, obstetric=True).content[EXAM]["2663_TC"] == "19.11.2026"
    assert build({"lmp_days_ago": 0}, obstetric=True).content[EXAM]["2663_TC"] == "19.12.2026"
    assert build({"lmp_days_ago": 20}, obstetric=True, visit_date=date(2027, 1, 10)).content[EXAM][
        "2663_TC"
    ] == ("21.12.2026")
    assert build({"lmp_days_ago": 30}).content[EXAM]["2663_TC"] == ""
    assert build({"lmp_days_ago": "bilmiyorum"}, obstetric=True).content[EXAM]["2663_TC"] == ""
    late = build({"lmp_days_ago": 321}, obstetric=True)
    assert late.content[EXAM]["2663_TC"] == ""
    assert late.notes == ()
    assert build({"lmp_days_ago": 320}, obstetric=True).content[EXAM]["2663_TC"] == "02.02.2026"


ONSET_ROWS = [
    # answers, visit date, calcDate, chkTime, dtStartTime, source item
    ({"onset_days_count": 3}, VISIT, "3", "G", "16.12.2026", "onset_days_count"),
    ({"onset_weeks_count": 2}, VISIT, "2", "W", "05.12.2026", "onset_weeks_count"),
    ({"onset_months_count": 3}, VISIT, "3", "M", "19.09.2026", "onset_months_count"),
    ({"onset_amount": 5, "onset_unit": "gun"}, VISIT, "5", "G", "14.12.2026", "onset_amount"),
    ({"onset_amount": 1, "onset_unit": "hafta"}, VISIT, "1", "W", "12.12.2026", "onset_amount"),
    ({"onset_amount": 2, "onset_unit": "ay"}, VISIT, "2", "M", "19.10.2026", "onset_amount"),
    ({"onset_amount": 2, "onset_unit": "yil"}, VISIT, "2", "Y", "19.12.2024", "onset_amount"),
    # Across a year end.
    ({"onset_amount": 3, "onset_unit": "ay"}, date(2027, 1, 15), "3", "M", "15.10.2026", "onset_amount"),
    ({"onset_months_count": 14}, date(2027, 2, 10), "14", "M", "10.12.2025", "onset_months_count"),
    ({"onset_days_count": 5}, date(2027, 1, 2), "5", "G", "28.12.2026", "onset_days_count"),
    ({"onset_weeks_count": 1}, date(2027, 1, 3), "1", "W", "27.12.2026", "onset_weeks_count"),
    # Month ends are clamped, as a calendar does.
    ({"onset_amount": 3, "onset_unit": "ay"}, date(2026, 5, 31), "3", "M", "28.02.2026", "onset_amount"),
    ({"onset_amount": 1, "onset_unit": "ay"}, date(2024, 3, 31), "1", "M", "29.02.2024", "onset_amount"),
    ({"onset_amount": 1, "onset_unit": "yil"}, date(2024, 2, 29), "1", "Y", "28.02.2023", "onset_amount"),
    ({"onset_amount": 12, "onset_unit": "ay"}, date(2026, 12, 31), "12", "M", "31.12.2025", "onset_amount"),
    # A given count wins over the coarse answer; amount and unit win over the single counts.
    ({"onset": "few_days", "onset_days_count": 4}, VISIT, "4", "G", "15.12.2026", "onset_days_count"),
    (
        {"onset_amount": 2, "onset_unit": "gun", "onset_days_count": 9},
        VISIT,
        "2",
        "G",
        "17.12.2026",
        "onset_amount",
    ),
    ({"onset_amount": 2, "onset_days_count": 9}, VISIT, "9", "G", "10.12.2026", "onset_days_count"),
    (
        {"onset_amount": 2, "onset_unit": "asir", "onset_weeks_count": 1},
        VISIT,
        "1",
        "W",
        "12.12.2026",
        "onset_weeks_count",
    ),
    ({"onset": "yesterday"}, VISIT, "1", "G", "18.12.2026", "onset"),
    ({"onset": "yesterday"}, date(2027, 1, 1), "1", "G", "31.12.2026", "onset"),
    # Limits of the form: at the limit is written.
    ({"onset_amount": 100, "onset_unit": "yil"}, VISIT, "100", "Y", "19.12.1926", "onset_amount"),
]


@pytest.mark.parametrize(("answers", "visit", "count", "unit", "start", "item"), ONSET_ROWS)
def test_onset_rows(
    answers: dict[str, Any], visit: date, count: str, unit: str, start: str, item: str
) -> None:
    content = build(answers, visit_date=visit).content
    block = content[COMPLAINT]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == (count, unit, start)
    sources = content["_onvizit"]["sources"]
    assert sources["calcDate"] == {"item": item, "status": "answered"}
    # the unit was read from the unit question when the count came from the amount question
    unit_item = "onset_unit" if item == "onset_amount" else item
    assert sources["chkTime"] == {"item": unit_item, "status": "answered"}
    assert sources["dtStartTime"] == {"item": item, "status": "derived"}
    assert "dtStartTime" not in content["_onvizit"]["unfilled_required"]
    assert form_map.validate(content, MAP, visit_date=visit) == []


def test_onset_today_gives_the_visit_date_and_no_count() -> None:
    content = build({"onset": "today"}).content
    block = content[COMPLAINT]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == ("", "", "19.12.2026")
    assert content["_onvizit"]["sources"] == {"dtStartTime": {"item": "onset", "status": "derived"}}
    assert form_map.validate(content, MAP, visit_date=VISIT) == []


@pytest.mark.parametrize(
    ("category", "phrase"),
    [
        ("few_days", "Birkaç gün önce"),
        ("weeks", "Birkaç hafta önce"),
        ("months", "Birkaç ay önce ya da daha da önce"),
    ],
)
def test_onset_without_a_count_leaves_the_date_empty_and_flags_it(category: str, phrase: str) -> None:
    built = build({"onset": category}, story="Şikâyet ve seyir: baş ağrısı.")
    block = built.content[COMPLAINT]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == ("", "", "")
    assert "dtStartTime" in built.content["_onvizit"]["unfilled_required"]
    assert built.notes == (f"Yakınma başlangıcı: {phrase}.",)
    assert block["9900_TC"] == f"Şikâyet ve seyir: baş ağrısı. Yakınma başlangıcı: {phrase}."
    assert not {"calcDate", "chkTime", "dtStartTime"} & set(built.content["_onvizit"]["sources"])
    assert form_map.validate(built.content, MAP, visit_date=VISIT) == []


@pytest.mark.parametrize(
    ("answers", "note"),
    [
        ({"onset_amount": 101, "onset_unit": "yil"}, "Yakınma başlangıcı: 101 Yıl."),
        ({"onset_amount": 36501, "onset_unit": "gun"}, "Yakınma başlangıcı: 36501 Gün."),
        ({"onset_amount": 5201, "onset_unit": "hafta"}, "Yakınma başlangıcı: 5201 Hafta."),
        ({"onset_months_count": 1201}, "Yakınma başlangıcı: 1201 Ay."),
    ],
)
def test_an_onset_count_over_the_forms_limit_is_not_written(answers: dict[str, Any], note: str) -> None:
    built = build(answers)
    block = built.content[COMPLAINT]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == ("", "", "")
    assert built.notes == (note,)
    assert "dtStartTime" in built.content["_onvizit"]["unfilled_required"]


@pytest.mark.parametrize(
    "answers",
    [
        {"onset": "bir_ara"},
        {"onset_amount": 0, "onset_unit": "gun"},
        {"onset_unit": "gun"},
        {"onset_days_count": 0},
    ],
)
def test_an_onset_that_cannot_be_read_gives_nothing(answers: dict[str, Any]) -> None:
    built = build(answers)
    block = built.content[COMPLAINT]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == ("", "", "")
    assert built.notes == ()


def test_complaint_and_story_are_placed_as_given() -> None:
    built = build({}, complaint="  Üç gündür göğüs ağrısı \n", story=" Şikâyet ve seyir: göğüs ağrısı. ")
    content = built.content
    assert content[COMPLAINT]["complaintdefination"] == "Üç gündür göğüs ağrısı"
    assert content[COMPLAINT]["9900_TC"] == "Şikâyet ve seyir: göğüs ağrısı."
    assert content["_onvizit"]["sources"] == {
        "complaintdefination": {"item": "chief_complaint", "status": "model"}
    }
    assert "complaintdefination" not in content["_onvizit"]["unfilled_required"]
    assert build({}, complaint="x", placed_status="answered").content["_onvizit"]["sources"][
        "complaintdefination"
    ] == {"item": "chief_complaint", "status": "answered"}


def test_a_complaint_longer_than_the_field_is_cut_to_its_length() -> None:
    content = build({}, complaint="a" * 250).content
    assert content[COMPLAINT]["complaintdefination"] == "a" * 200
    assert form_map.validate(content, MAP, visit_date=VISIT) == []


def test_declared_height_and_weight_go_into_the_text_and_never_into_the_measured_fields() -> None:
    built = build({"height_cm": 165, "weight_kg": 72}, story="Şikâyet ve seyir: baş ağrısı.")
    exam = built.content[EXAM]
    assert (exam["51_TC"], exam["209_TC"], exam["6000040_LS"], exam["201478_TC"]) == ("", "", "", "")
    line = "Beyan edilen ölçümler: Boy 165 cm, kilo 72 kg (beyan)."
    assert built.content[COMPLAINT]["9900_TC"] == f"Şikâyet ve seyir: baş ağrısı.\n{line}"
    assert built.notes == ("Boy 165 cm, kilo 72 kg (beyan).",)
    assert (
        build({"weight_kg": "72"}).content[COMPLAINT]["9900_TC"]
        == "Beyan edilen ölçümler: Kilo 72 kg (beyan)."
    )
    assert build({"height_cm": "uzun"}).notes == ()
    assert build({"weight_kg": 72.5, "height_cm": 165.0}).notes == ("Boy 165 cm, kilo 72,5 kg (beyan).",)
    for odd in (True, -3, float("inf"), 4000.0, [72]):
        assert build({"weight_kg": odd}).notes == ()


def test_a_declared_line_the_story_already_carries_is_not_added_twice() -> None:
    line = "Beyan edilen ölçümler: Boy 165 cm, kilo 72 kg (beyan)."
    built = build({"height_cm": 165, "weight_kg": 72}, story=f"Şikâyet ve seyir: baş ağrısı.\n{line}")
    assert built.notes == ()
    assert built.content[COMPLAINT]["9900_TC"].count("Beyan edilen ölçümler") == 1


def test_sources_carry_the_status_the_caller_gives() -> None:
    content = build(
        {"diabetes": "yes", "pain_present": "no"}, statuses={"diabetes": "told_confirmed"}
    ).content
    assert content["_onvizit"]["sources"] == {
        "633_LS": {"item": "pain_present", "status": "answered"},
        "6000110_LS": {"item": "diabetes", "status": "told_confirmed"},
    }


def test_the_icd_version_is_placed_and_the_diagnosis_rows_stay_empty() -> None:
    content = build({}, icd_version="10").content
    assert content[DIAGNOSIS] == {"icdVersion": "10", "rows": [], "hdnPatientDiagnosisCode": ""}
    with pytest.raises(ValueError, match="icd_version"):
        build({}, icd_version="9")


def test_the_builder_is_pure() -> None:
    answers = {"pain_present": "yes", "pain_sites": ["bas", "bogaz"], "onset_days_count": 3}
    snapshot = copy.deepcopy(answers)
    first = build(answers, story="x")
    second = build(answers, story="x")
    assert first == second
    assert answers == snapshot
    first.content[EXAM]["4231_LM"].append("zzz")
    assert build(answers, story="x") == second


def test_the_contract_example_round_trips() -> None:
    story = "Şikâyet ve seyir: göğüs ağrısı tarif ediyor."
    built = build(
        {
            "pain_present": "yes",
            "pain_score": 6,
            "pain_frequency": "aralikli",
            "pain_sites": ["gogus", "sol_kol"],
            "pain_qualities": ["sikistirici", "yayilan"],
            "diabetes": "no",
            "fall_risk": ["hicbiri"],
            "onset_days_count": 3,
        },
        complaint="3 gündür eforla gelen göğüs ağrısı",
        story=story,
    )
    example = json.loads(_contract_example())
    for part in (COMPLAINT, EXAM, OTHER, DIAGNOSIS):
        expected = dict(example[part])
        if part == COMPLAINT:
            expected["9900_TC"] = story
        assert built.content[part] == expected
    assert set(built.content["_onvizit"]["unfilled_required"]) == set(
        example["_onvizit"]["unfilled_required"]
    )
    for field, source in built.content["_onvizit"]["sources"].items():
        if field in example["_onvizit"]["sources"]:
            assert source == example["_onvizit"]["sources"][field]
    # The whole example of the contract is itself valid for the validator.
    example["form_map_version"] = MAP.version
    assert form_map.validate(example, MAP, visit_date=VISIT) == []


def _contract_example() -> str:
    text = (REPO_ROOT / "docs" / "contracts" / "onprem-v1.md").read_text(encoding="utf-8")
    start = text.index("<!-- example: previsit-content.schema.json -->")
    start = text.index("```json", start) + len("```json")
    return text[start : text.index("```", start)]


# ---------------------------------------------------------------- validator


def valid_content() -> dict[str, Any]:
    return build(
        {
            "pain_present": "yes",
            "pain_score": 4,
            "pain_sites": ["bas"],
            "diabetes": "no",
            "onset_days_count": 3,
            "gravida": 2,
            "lmp_days_ago": 10,
        },
        complaint="Baş ağrısı",
        story="Şikâyet ve seyir: baş ağrısı.",
        obstetric=True,
    ).content


def _set(part: str, field: str, value: Any) -> Any:
    def apply(content: dict[str, Any]) -> None:
        content[part][field] = value

    return apply


def _extras(**changes: Any) -> Any:
    def apply(content: dict[str, Any]) -> None:
        content["_onvizit"].update(changes)

    return apply


def _top(key: str, value: Any) -> Any:
    def apply(content: dict[str, Any]) -> None:
        content[key] = value

    return apply


def _drop(part: str, field: str) -> Any:
    def apply(content: dict[str, Any]) -> None:
        del content[part][field]

    return apply


def _no_pain(content: dict[str, Any]) -> None:
    content[EXAM]["633_LS"] = "2"


def _no_count(start: str) -> Any:
    """An onset with no count and no unit, and `start` in the start date."""

    def apply(content: dict[str, Any]) -> None:
        content[COMPLAINT].update(calcDate="", chkTime="", dtStartTime=start)
        owed = [f for f in _owed(content) if f != "dtStartTime"]
        content["_onvizit"]["unfilled_required"] = owed if start else [*owed, "dtStartTime"]
        for key in ("calcDate", "chkTime", "dtStartTime"):
            if not content[COMPLAINT][key]:
                content["_onvizit"]["sources"].pop(key, None)

    return apply


def _owed(content: dict[str, Any]) -> list[str]:
    owed: list[str] = content["_onvizit"]["unfilled_required"]
    return owed


NEVER_FILL = [
    (COMPLAINT, "checkIsSecretComplaint", "on"),
    (EXAM, "337_TC", "Batın rahat."),
    (EXAM, "47_TC", "36.5"),
    (EXAM, "4225_LS", "2"),
    (EXAM, "6533_TC", "80"),
    (EXAM, "5997_TC", "98"),
    (EXAM, "49_TC", "16"),
    (EXAM, "174_TC", "72"),
    (EXAM, "4328_LS", "1"),
    (EXAM, "173_TC", "120"),
    (EXAM, "354_TC", "80"),
    (EXAM, "51_TC", "165"),
    (EXAM, "209_TC", "72"),
    (EXAM, "6000040_LS", "1"),
    (EXAM, "201478_TC", "26"),
    (EXAM, "300188_LS", "2"),
]


@pytest.mark.parametrize(("part", "field", "value"), NEVER_FILL)
def test_any_value_in_a_never_fill_field_fails(part: str, field: str, value: str) -> None:
    content = valid_content()
    content[part][field] = value
    problems = form_map.validate(content, MAP, visit_date=VISIT)
    assert Problem("never_fill", f"{part}.{field}") in problems


def test_the_map_names_every_never_fill_field_of_the_contract() -> None:
    assert {f.id for f in MAP.fields() if f.fill == "never"} == {field for _, field, _ in NEVER_FILL}


@pytest.mark.parametrize(
    "rows",
    [
        [{"icd10": {"code": "R51", "name": "Baş ağrısı"}, "Tip": "F"}],
        [{}],
        "R51",
        None,
    ],
)
def test_a_non_empty_diagnosis_row_fails(rows: Any) -> None:
    content = valid_content()
    content[DIAGNOSIS]["rows"] = rows
    assert Problem("diagnosis_row", f"{DIAGNOSIS}.rows") in form_map.validate(content, MAP, visit_date=VISIT)


VALIDATOR_ROWS = [
    (
        "diagnosis_code",
        _set(DIAGNOSIS, "hdnPatientDiagnosisCode", "R51, "),
        f"{DIAGNOSIS}.hdnPatientDiagnosisCode",
    ),
    ("bad_icd_version", _set(DIAGNOSIS, "icdVersion", "9"), f"{DIAGNOSIS}.icdVersion"),
    ("unknown_field", _set(DIAGNOSIS, "Tip", "T"), f"{DIAGNOSIS}.Tip"),
    ("missing_part", _top(DIAGNOSIS, []), DIAGNOSIS),
    ("missing_part", _top(EXAM, None), EXAM),
    ("missing_part", _top("_onvizit", "x"), "_onvizit"),
    ("unknown_part", _top("SomeOtherForm", {}), "SomeOtherForm"),
    ("schema", _top("schema", "onvizit.previsit/2"), "schema"),
    ("map_version", _top("form_map_version", "muayene-0"), "form_map_version"),
    ("unknown_field", _set(EXAM, "349_TC", "x"), f"{EXAM}.349_TC"),
    ("unknown_field", _set(EXAM, "hdnSomething", "1"), f"{EXAM}.hdnSomething"),
    ("missing_field", _drop(EXAM, "47_TC"), f"{EXAM}.47_TC"),
    ("wrong_type", _set(EXAM, "633_LS", 1), f"{EXAM}.633_LS"),
    ("wrong_type", _set(EXAM, "633_LS", None), f"{EXAM}.633_LS"),
    ("wrong_type", _set(EXAM, "4231_LM", "2"), f"{EXAM}.4231_LM"),
    ("wrong_type", _set(EXAM, "4231_LM", [2]), f"{EXAM}.4231_LM"),
    ("unknown_option", _set(EXAM, "633_LS", "3"), f"{EXAM}.633_LS"),
    ("unknown_option", _set(EXAM, "4231_LM", ["2", "13"]), f"{EXAM}.4231_LM"),
    ("unknown_option", _set(COMPLAINT, "chkTime", "D"), f"{COMPLAINT}.chkTime"),
    ("duplicate_option", _set(EXAM, "4231_LM", ["2", "2"]), f"{EXAM}.4231_LM"),
    # A fall-risk negative lowers vigilance and may never be written.
    ("not_writable", _set(EXAM, "281008_LS", "2"), f"{EXAM}.281008_LS"),
    ("dependent_without_parent", _no_pain, f"{EXAM}.4229_LS"),
    ("dependent_without_parent", _no_pain, f"{EXAM}.4231_LM"),
    ("too_long", _set(COMPLAINT, "complaintdefination", "a" * 201), f"{COMPLAINT}.complaintdefination"),
    ("not_a_number", _set(EXAM, "201870_TC", "iki"), f"{EXAM}.201870_TC"),
    ("not_a_number", _set(EXAM, "201870_TC", "²"), f"{EXAM}.201870_TC"),
    ("too_long", _set(EXAM, "201870_TC", "123"), f"{EXAM}.201870_TC"),
    ("bad_date", _set(EXAM, "2663_TC", "2026-12-09"), f"{EXAM}.2663_TC"),
    ("bad_date", _set(EXAM, "2663_TC", "31.02.2026"), f"{EXAM}.2663_TC"),
    ("bad_date", _set(EXAM, "2663_TC", "9.12.2026"), f"{EXAM}.2663_TC"),
    ("future_date", _set(EXAM, "2663_TC", "20.12.2026"), f"{EXAM}.2663_TC"),
    ("future_date", _set(COMPLAINT, "dtStartTime", "01.01.2027"), f"{COMPLAINT}.dtStartTime"),
    ("count_without_unit", _set(COMPLAINT, "chkTime", ""), f"{COMPLAINT}.calcDate"),
    ("count_without_unit", _set(COMPLAINT, "calcDate", ""), f"{COMPLAINT}.calcDate"),
    ("bad_count", _set(COMPLAINT, "calcDate", "üç"), f"{COMPLAINT}.calcDate"),
    ("bad_count", _set(COMPLAINT, "calcDate", "0"), f"{COMPLAINT}.calcDate"),
    ("bad_count", _set(COMPLAINT, "calcDate", "03"), f"{COMPLAINT}.calcDate"),
    ("count_over_limit", _set(COMPLAINT, "calcDate", "36501"), f"{COMPLAINT}.calcDate"),
    ("count_without_date", _set(COMPLAINT, "dtStartTime", ""), f"{COMPLAINT}.dtStartTime"),
    ("date_mismatch", _set(COMPLAINT, "dtStartTime", "15.12.2026"), f"{COMPLAINT}.dtStartTime"),
    ("date_mismatch", _set(COMPLAINT, "calcDate", "4"), f"{COMPLAINT}.dtStartTime"),
    # No count was given: a start date other than the visit date itself would be invented.
    ("date_without_count", _no_count("01.01.2020"), f"{COMPLAINT}.dtStartTime"),
    ("date_without_count", _no_count("18.12.2026"), f"{COMPLAINT}.dtStartTime"),
    ("unfilled_required_mismatch", _extras(unfilled_required=[]), "_onvizit.unfilled_required"),
    ("unfilled_required_mismatch", _extras(unfilled_required="337_TC"), "_onvizit.unfilled_required"),
    ("unfilled_required_mismatch", lambda c: _owed(c).append("633_LS"), "_onvizit.unfilled_required"),
    (
        "unfilled_required_mismatch",
        lambda c: c["_onvizit"].pop("unfilled_required"),
        "_onvizit.unfilled_required",
    ),
    ("bad_source", _extras(sources=[]), "_onvizit.sources"),
    ("bad_source", _extras(sources={"nope": {"item": "x", "status": "answered"}}), "_onvizit.sources.nope"),
    ("bad_source", _extras(sources={"47_TC": {"item": "x", "status": "answered"}}), "_onvizit.sources.47_TC"),
    (
        "bad_source",
        _extras(sources={"633_LS": {"item": "x", "status": "guessed"}}),
        "_onvizit.sources.633_LS",
    ),
    (
        "bad_source",
        _extras(sources={"633_LS": {"item": "", "status": "answered"}}),
        "_onvizit.sources.633_LS",
    ),
    ("bad_source", _extras(sources={"633_LS": {"status": "answered"}}), "_onvizit.sources.633_LS"),
    ("bad_source", _extras(sources={"633_LS": "pain_present"}), "_onvizit.sources.633_LS"),
    (
        "bad_source",
        _extras(sources={"633_LS": {"item": "x", "status": "model", "more": 1}}),
        "_onvizit.sources.633_LS",
    ),
]


@pytest.mark.parametrize(("code", "mutate", "path"), VALIDATOR_ROWS)
def test_validator_rows(code: str, mutate: Any, path: str) -> None:
    content = valid_content()
    assert form_map.validate(content, MAP, visit_date=VISIT) == []
    mutate(content)
    assert Problem(code, path) in form_map.validate(content, MAP, visit_date=VISIT)


@pytest.mark.parametrize("start", ["", "19.12.2026"])
def test_an_onset_with_no_count_may_carry_no_date_or_the_visit_date(start: str) -> None:
    content = valid_content()
    _no_count(start)(content)
    assert form_map.validate(content, MAP, visit_date=VISIT) == []


def test_a_date_without_a_count_fails_when_the_map_has_no_same_day_category() -> None:
    data = raw_map()
    del data["onset"]["categories"]["today"]
    strict = form_map.loads(yaml.safe_dump(data, allow_unicode=True))
    content = valid_content()
    _no_count("19.12.2026")(content)
    path = f"{COMPLAINT}.dtStartTime"
    assert Problem("date_without_count", path) in form_map.validate(content, strict, visit_date=VISIT)
    assert Problem("date_without_count", path) in form_map.validate(content, strict)
    assert form_map.validate(content, MAP) == []


def test_content_that_is_not_an_object_is_one_problem() -> None:
    assert form_map.validate([], MAP) == [Problem("not_an_object", "")]  # type: ignore[arg-type]


def test_without_a_visit_date_the_date_arithmetic_is_not_checked_but_the_format_is() -> None:
    content = valid_content()
    content[COMPLAINT]["dtStartTime"] = "01.01.2030"
    assert form_map.validate(content, MAP) == []
    content[COMPLAINT]["dtStartTime"] = "2030-01-01"
    assert codes(form_map.validate(content, MAP)) == {"bad_date"}


def test_a_missing_sources_block_is_allowed() -> None:
    content = valid_content()
    del content["_onvizit"]["sources"]
    assert form_map.validate(content, MAP, visit_date=VISIT) == []


def test_keys_the_later_stage_adds_under_onvizit_are_left_alone() -> None:
    content = valid_content()
    content["_onvizit"]["red"] = {"value": False, "at": None, "sources": []}
    assert form_map.validate(content, MAP, visit_date=VISIT) == []


def test_a_problem_never_carries_the_value() -> None:
    content = valid_content()
    content[EXAM]["337_TC"] = "gizli-deger-123"
    content[COMPLAINT]["dtStartTime"] = "gizli-tarih"
    for problem in form_map.validate(content, MAP, visit_date=VISIT):
        assert "gizli" not in repr(problem)
        assert set(vars(problem)) == {"code", "path"}


# ---------------------------------------------------------------- property: output always validates

_VALUES: dict[str, list[Any]] = {
    "pain_present": ["yes", "no"],
    "diabetes": ["yes", "no"],
    "pain_frequency": ["aralikli", "surekli"],
    "blood_group": sorted(BLOOD),
    "father_blood_group": sorted(BLOOD),
    "onset": ["today", "yesterday", "few_days", "weeks", "months"],
    "onset_unit": ["gun", "hafta", "ay", "yil"],
}
_LISTS = {
    "pain_sites": [row[0] for row in SITE_ROWS],
    "pain_qualities": [row[0] for row in QUALITY_ROWS] + ["sizlayici"],
    "fall_risk": ["yurume_guclugu", "gorme_guclugu", "yardimci_cihaz", "dusme_oykusu", "hicbiri"],
}
_NUMBERS = [
    "pain_score",
    "gravida",
    "parite",
    "abortus",
    "dc_count",
    "ectopic_count",
    "living_children",
    "lmp_days_ago",
    "onset_amount",
    "onset_days_count",
    "onset_weeks_count",
    "onset_months_count",
    "height_cm",
    "weight_kg",
]
_GARBAGE = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-5, 40000),
    st.floats(allow_nan=False),
    st.text(max_size=8),
    st.lists(st.one_of(st.text(max_size=6), st.integers(), st.none()), max_size=3),
)


def _answers() -> st.SearchStrategy[dict[str, Any]]:
    strategies: dict[str, st.SearchStrategy[Any]] = {}
    for item, values in _VALUES.items():
        strategies[item] = st.one_of(st.sampled_from(values), _GARBAGE)
    for item, values in _LISTS.items():
        strategies[item] = st.one_of(st.lists(st.sampled_from(values), max_size=6), _GARBAGE)
    for item in _NUMBERS:
        strategies[item] = st.one_of(st.integers(0, 130), st.integers(0, 40000).map(str), _GARBAGE)
    return st.fixed_dictionaries({}, optional=strategies)


CONTRACT_PARTS: dict[str, Any] = json.loads(CONTRACT.read_text(encoding="utf-8"))["properties"]


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    answers=_answers(),
    visit=st.dates(date(2000, 1, 1), date(2099, 12, 31)),
    obstetric=st.booleans(),
    complaint=st.text(max_size=260),
    story=st.text(max_size=120),
    icd_version=st.sampled_from(["10", "11"]),
)
def test_property_the_builders_output_always_validates(
    answers: dict[str, Any], visit: date, obstetric: bool, complaint: str, story: str, icd_version: str
) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    built = build(
        answers,
        visit_date=visit,
        obstetric=obstetric,
        complaint=complaint,
        story=story,
        icd_version=icd_version,
    )
    content = built.content
    assert form_map.validate(content, MAP, visit_date=visit) == []
    # Never-fill fields and the diagnosis block stay empty whatever was answered.
    for field in MAP.fields():
        if field.fill == "never" or (field.fill == "obstetric" and not obstetric):
            part = next(p.id for p in MAP.parts if field in p.fields)
            assert content[part][field.id] == ""
    assert content[DIAGNOSIS]["rows"] == []
    assert content[DIAGNOSIS]["hdnPatientDiagnosisCode"] == ""
    assert content[EXAM]["281008_LS"] in ("", "1")
    # And it is valid for the published contract schema, part by part.
    parts = CONTRACT_PARTS
    for part_id in (COMPLAINT, EXAM, OTHER, DIAGNOSIS):
        jsonschema.validate(content[part_id], parts[part_id])
    extras = parts["_onvizit"]["properties"]
    jsonschema.validate(content["_onvizit"]["sources"], extras["sources"])
    jsonschema.validate(content["_onvizit"]["unfilled_required"], extras["unfilled_required"])
    assert json.loads(json.dumps(content, ensure_ascii=False)) == content


# ---------------------------------------------------------------- the raw-form guard (scripts/ci)


def _guard() -> Any:
    path = REPO_ROOT / "scripts" / "ci" / "check_field_map.py"
    spec = importlib.util.spec_from_file_location("check_field_map", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GUARD = _guard()
RAW_GUARD = GUARD.raw_guard()
GUARD_SCRIPTS = ("scripts/ci/check_field_map.py", "scripts/ci/check_no_raw_form.py")

# Made-up stand-ins, one for each shape a marker of the raw extract has: a quoted key name, a method
# call, a call with a quoted argument, a path fragment in two spellings and a bare action name. The
# guard holds the real ones only as digests, so no test can spell them either.
FAKE_MARKERS = (
    '"uydurmaAnahtar"',
    ".uydurCagri(",
    "uydurtakvim('uydurAyar'",
    "/zz/uydurmayol/",
    "/ZZ/uydurmayol/",
    "UydurmaFormunuKaydet",
)
FAKE = tuple(GUARD.marker(text) for text in FAKE_MARKERS)
FAKE_PATH = "/zz/uydurmayol"
FAKE_KEYS = ("uydurAlanTipi", "uydurGonderilen", "uydurGorunur", "uydurEklenti")


def test_guard_passes_plain_text_and_the_neutral_map() -> None:
    assert GUARD.scan_text("Muayene Formu: 337_TC Muayene Notu, 633_LS Ağrısı var mı?") == []
    assert GUARD.scan_text(DRAFT.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("index", range(len(FAKE)))
def test_guard_fails_on_a_marker_of_every_shape(index: int) -> None:
    text = FAKE_MARKERS[index]
    for planted in (text, f"x {text} y", f"ab{text}cd", text + text, f'"{text}"', f"/{text}/"):
        assert GUARD.scan_text(planted, markers=FAKE) == [f"raw-form marker #{index}"], planted
    # Matching is exact and case-sensitive: one changed letter, or another case, is another string.
    assert GUARD.scan_text(text.replace("uydur", "uydar").replace("Uydur", "Uydar"), markers=FAKE) == []
    assert GUARD.scan_text(text.swapcase(), markers=FAKE) == []
    # The shipped digests are not the made-up ones: this text is clean for the real guard.
    assert GUARD.scan_text(f"x {text} y") == []


def test_guard_reports_every_marker_of_a_text_by_its_index() -> None:
    text = " ".join(FAKE_MARKERS)
    assert GUARD.scan_text(text, markers=FAKE) == [f"raw-form marker #{i}" for i in range(len(FAKE))]
    assert GUARD.scan_text(text, markers=FAKE[2:3]) == ["raw-form marker #0"]
    assert GUARD.scan_text(text, markers=()) == []


def test_guard_carries_every_marker_only_as_a_shape_and_a_digest() -> None:
    assert len(GUARD.MARKERS) == 14
    assert len({wanted for _, wanted in GUARD.MARKERS}) == len(GUARD.MARKERS)
    for shape, wanted in GUARD.MARKERS:
        assert re.fullmatch(r"[0-9a-f]{64}", wanted)
        # A shape is letter counts and punctuation; it spells no word of the extract.
        assert not re.search(r"[A-Za-z]{2,}", re.sub(r"\[A-Za-z\]\{\d+\}", "", shape))
    for text, pair in zip(FAKE_MARKERS, FAKE, strict=True):
        assert pair == (pair[0], GUARD.digest(text))
        assert re.fullmatch(pair[0], text)
        assert text not in pair[0]


def test_guard_finds_a_hashed_name_in_any_spelling_without_echoing_it() -> None:
    name = "sinirhastane"
    digests = {len(name): frozenset({GUARD.digest(name)})}
    for text in (
        "env: sistem20.sinirhastane.example (UAT)",
        "SINIRHASTANE",
        "Sınırhastane",
        "xxsinirhastaneyy",
        "sistem_sinirhastane_uat",
    ):
        findings = GUARD.scan_text(text, digests)
        assert findings == ["hashed hospital-system name"], text
        assert name not in " ".join(findings)
    assert GUARD.scan_text("sinir hastane, sinirhastan", digests) == []


def test_guard_finds_a_hashed_host_label_but_leaves_the_word_alone_in_prose() -> None:
    labels = frozenset({GUARD.digest("ornekkurum")})
    for text in ("sistem.ornekkurum.example", "kisi@ORNEKKURUM.example", "https://uat-ornekkurum.example/x"):
        assert GUARD.scan_text(text, {}, (), labels) == ["hashed hospital host"], text
    assert GUARD.scan_text("Örnekkurum, ornekkurum ve Ornekkurum. Başka cümle.", {}, (), labels) == []


def test_guard_carries_the_names_only_as_digests() -> None:
    assert GUARD.FORBIDDEN_DIGESTS
    assert GUARD.FORBIDDEN_HOST_LABELS
    source = (REPO_ROOT / "scripts" / "ci" / "check_field_map.py").read_text(encoding="utf-8")
    assert GUARD.scan_text(source, GUARD.FORBIDDEN_DIGESTS, markers=()) == []


def test_the_guard_scripts_hold_no_forbidden_string_and_are_scanned_like_any_file(tmp_path: Path) -> None:
    # Every rule of this guard, markers included, on the source of both guards and of this test.
    for relative in (*GUARD_SCRIPTS, "packages/protocols/tests/test_form_map.py"):
        assert GUARD.scan_text((REPO_ROOT / relative).read_text(encoding="utf-8")) == [], relative
    assert GUARD.scan_files(REPO_ROOT, GUARD_SCRIPTS) == []
    # And the fingerprint scan of the other guard, on a copy of the two scripts alone.
    for relative in GUARD_SCRIPTS:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((REPO_ROOT / relative).read_bytes())
    assert GUARD.scan_fingerprints(tmp_path, use_git=False) == []
    # No file is exempt: a marker planted in a copy of the guard itself is reported.
    planted = tmp_path / GUARD_SCRIPTS[0]
    planted.write_text(planted.read_text(encoding="utf-8") + f"# {FAKE_MARKERS[0]}\n", encoding="utf-8")
    assert GUARD.scan_files(tmp_path, GUARD_SCRIPTS, markers=FAKE) == [
        f"{GUARD_SCRIPTS[0]}: raw-form marker #0"
    ]


def _fake_prints() -> Any:
    return RAW_GUARD.Fingerprints(
        file_sha256=frozenset({RAW_GUARD.file_fingerprint(b"uydurma ham dosya")}),
        stems=frozenset({(len("uydurmahbys"), RAW_GUARD.fingerprint("uydurmahbys"))}),
        hosts=frozenset({RAW_GUARD.fingerprint("uydurma-hastane.example")}),
        paths=frozenset({RAW_GUARD.fingerprint(FAKE_PATH)}),
        shape=frozenset(RAW_GUARD.fingerprint(key) for key in FAKE_KEYS),
    )


def test_guard_reuses_the_fingerprint_scan_for_raw_content(tmp_path: Path) -> None:
    prints = _fake_prints()
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ok.md").write_text("temiz\nhttp://127.0.0.1:8790/v1/responses\n", encoding="utf-8")
    (tmp_path / "map.yaml").write_text(DRAFT.read_text(encoding="utf-8"), encoding="utf-8")
    assert GUARD.scan_fingerprints(tmp_path, prints, use_git=False) == []
    assert GUARD.scan_fingerprints(tmp_path, use_git=False) == []

    (tmp_path / "docs" / "path.md").write_text(f"ilk\nPOST {FAKE_PATH}/kaydet\n", encoding="utf-8")
    (tmp_path / "docs" / "host.md").write_text("https://uat20.uydurma-hastane.example/x\n", encoding="utf-8")
    (tmp_path / "docs" / "name.md").write_text("a\nb\nUYDURMAHBYS20 ortamı\n", encoding="utf-8")
    (tmp_path / "extract.json").write_text(json.dumps(dict.fromkeys(FAKE_KEYS, 1)), encoding="utf-8")
    (tmp_path / "three.json").write_text(json.dumps(dict.fromkeys(FAKE_KEYS[:3], 1)), encoding="utf-8")
    (tmp_path / "copy.bin").write_bytes(b"uydurma ham dosya")
    (tmp_path / "muayene-form.json").write_text("{}", encoding="utf-8")
    findings = GUARD.scan_fingerprints(tmp_path, prints, use_git=False)
    assert findings == [
        "copy.bin: fingerprint raw-file",
        "docs/host.md:1: fingerprint host",
        "docs/name.md:3: fingerprint vendor-name",
        "docs/path.md:2: fingerprint endpoint",
        "extract.json: fingerprint raw-shape",
    ]
    # A finding names the file, the line and the rule, never the string.
    for forbidden in (FAKE_PATH, "uydurma-hastane", "uydurmahbys", *FAKE_KEYS):
        assert forbidden not in " ".join(findings).lower()
    # The raw file by its name is this guard's own finding (scan_files), reported once.
    assert GUARD.scan_files(tmp_path, ["muayene-form.json"]) == [
        "muayene-form.json: the raw form extract must not be in the repository"
    ]


def test_guard_loads_the_fingerprint_guard_once_and_from_its_file(monkeypatch: pytest.MonkeyPatch) -> None:
    assert GUARD.raw_guard() is RAW_GUARD
    assert Path(RAW_GUARD.__file__).as_posix().endswith(GUARD_SCRIPTS[1])
    monkeypatch.delitem(sys.modules, "check_no_raw_form", raising=False)
    fresh = GUARD.raw_guard()
    assert fresh is sys.modules["check_no_raw_form"]
    assert fresh is not RAW_GUARD
    assert fresh.SHIPPED.paths == RAW_GUARD.SHIPPED.paths
    monkeypatch.delitem(sys.modules, "check_no_raw_form")
    monkeypatch.setattr(GUARD, "_RAW_GUARD", "no_such_guard")
    with pytest.raises((ImportError, FileNotFoundError)):
        GUARD.raw_guard()
    assert "no_such_guard" not in sys.modules


def test_guard_main_fails_on_a_planted_marker_and_on_a_fingerprint_finding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)  # noqa: S603, S607
    fixtures = tmp_path / "packages" / "protocols" / "tests" / "fixtures"
    fixtures.mkdir(parents=True)
    (fixtures / "muayene_map.draft.yaml").write_text(DRAFT.read_text(encoding="utf-8"), encoding="utf-8")
    assert GUARD.main([str(tmp_path)]) == 0
    assert "check_field_map: OK (1 files scanned)" in capsys.readouterr().out

    (tmp_path / "note.md").write_text(f"POST {FAKE_PATH}/kaydet\n", encoding="utf-8")
    assert GUARD.main([str(tmp_path)]) == 0  # made-up strings are not the shipped ones
    capsys.readouterr()
    monkeypatch.setattr(RAW_GUARD, "SHIPPED", _fake_prints())
    assert GUARD.main([str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert out.splitlines() == ["note.md:1: fingerprint endpoint", "check_field_map: FAIL"]
    assert FAKE_PATH not in out


def test_guard_fails_on_the_raw_extract_itself_when_it_is_at_hand() -> None:
    raw = os.environ.get("ONVIZIT_RAW_FORM")
    if not raw:
        pytest.skip("the raw extract is not in the repository; set ONVIZIT_RAW_FORM to check against it")
    findings = GUARD.scan_text(Path(raw).read_text(encoding="utf-8"))
    assert "hashed hospital-system name" in findings
    assert "hashed hospital host" in findings
    assert any(f.startswith("raw-form marker") for f in findings)


def test_guard_scans_files_and_refuses_the_raw_file_by_name(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "ok.md").write_text("temiz", encoding="utf-8")
    (tmp_path / "docs" / "bad.md").write_text(f"a {FAKE_MARKERS[0]} b", encoding="utf-8")
    (tmp_path / "muayene-form.json").write_text("{}", encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\x00\x01" + FAKE_MARKERS[0].encode())
    (tmp_path / "scripts" / "ci").mkdir(parents=True)
    (tmp_path / "scripts" / "ci" / "check_field_map.py").write_text(FAKE_MARKERS[0], encoding="utf-8")
    paths = [
        "docs/ok.md",
        "docs/bad.md",
        "muayene-form.json",
        "blob.bin",
        "scripts/ci/check_field_map.py",
        "gone.txt",
    ]
    # The guard's own path is scanned like any other file: it holds no marker in clear any more.
    assert GUARD.scan_files(tmp_path, paths, markers=FAKE) == [
        "docs/bad.md: raw-form marker #0",
        "muayene-form.json: the raw form extract must not be in the repository",
        "scripts/ci/check_field_map.py: raw-form marker #0",
    ]
    # With the shipped digests the made-up marker is nothing; the file name still is.
    assert GUARD.scan_files(tmp_path, paths) == [
        "muayene-form.json: the raw form extract must not be in the repository"
    ]


def test_guard_checks_every_map_and_wants_content_forms_signed(tmp_path: Path) -> None:
    fixtures = tmp_path / "packages" / "protocols" / "tests" / "fixtures"
    fixtures.mkdir(parents=True)
    forms = tmp_path / "content" / "forms"
    forms.mkdir(parents=True)
    signed = DRAFT.read_text(encoding="utf-8")
    draft = signed.replace("status: signed", "status: draft")
    assert draft != signed
    (fixtures / "muayene_map.draft.yaml").write_text(draft, encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == []
    (forms / "muayene_map.yaml").write_text(draft, encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == [
        "content/forms/muayene_map.yaml: a map under content/forms must be signed"
    ]
    (forms / "muayene_map.yaml").write_text(signed, encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == []
    (fixtures / "muayene_map.draft.yaml").write_text(
        draft.replace("fill: never", "fill: sometimes"), encoding="utf-8"
    )
    fixture = "packages/protocols/tests/fixtures/muayene_map.draft.yaml"
    assert GUARD.check_maps(tmp_path) == [f"{fixture}: the map does not load as a neutral field map"]
    (fixtures / "muayene_map.draft.yaml").unlink()
    (forms / "muayene_map.yaml").unlink()
    assert GUARD.check_maps(tmp_path) == ["no field map found"]


def test_guard_is_clean_on_this_repository() -> None:
    assert GUARD.main([]) == 0
