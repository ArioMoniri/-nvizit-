"""The owner's department-forms export (schema 1.2) to department maps, content and page (decisions 89, 91).

The export here is made up in the owner's exact shape (fixtures/ehr/departments_export.sample.json):
three departments, a few fields of each kind, a diagnosis list and an ICD catalogue. No real form."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import ehr_forms, form_map, form_schema, icd_import, previsit, previsit_html
from onvizit_protocols.form_map import FieldMap

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "content" / "forms").is_dir())
FIXTURES = Path(__file__).parent / "fixtures" / "ehr"
EXPORT = json.loads((FIXTURES / "departments_export.sample.json").read_text(encoding="utf-8"))
BASE = form_map.load(REPO_ROOT / "content" / "forms" / "muayene.yaml")
VISIT = date(2099, 1, 10)
PACKS = {
    "kardiyoloji": "Kardiyoloji",
    "uroloji": "Üroloji",
    "dahiliye": "Dahiliye (İç Hastalıkları)",
    "hematoloji": "Hematoloji",
    "pediatri": "Çocuk Sağlığı ve Hastalıkları (Pediatri)",
    "genel": "Genel",
}
SOURCE_MARKERS = ("his.example.invalid", "/ornek/tani/ekle", "patientId", "ornekGizli1", "ornekNot", "Adsız")


def forms() -> dict[str, ehr_forms.DepartmentForm]:
    return {f.service_code: f for f in ehr_forms.parse(EXPORT)}


def mapped(code: str) -> FieldMap:
    return ehr_forms.field_map(forms()[code], BASE, version=ehr_forms.map_version(code, 1))


def test_the_export_is_read_and_nothing_of_the_source_system_is_kept() -> None:
    found = forms()
    assert sorted(found) == ["33", "35", "A5"]
    cardio = found["33"]
    assert (cardio.service_name, cardio.medical_service_id) == ("Kardiyoloji", "910")
    assert cardio.skipped == {"field without a plain id or name, or without a question": 1}
    kept = json.dumps(
        [
            [f.__dict__ for f in cardio.fields],
            mapped("33").model_dump(),
            ehr_forms.selector_map(cardio, mapped("33")),
            ehr_forms.general_selectors(found.values(), BASE),
        ],
        ensure_ascii=False,
    )
    assert not [marker for marker in SOURCE_MARKERS if marker in kept]


@pytest.mark.parametrize(
    "broken",
    [
        {"schemaVersion": "1.1"},
        {"schemaVersion": "1.2", "departments": {}},
        {"schemaVersion": "1.2", "departments": {"x/y": {}}},
    ],
)
def test_what_is_not_an_export_is_refused(broken: dict[str, Any]) -> None:
    with pytest.raises(ehr_forms.FormsError):
        ehr_forms.parse(broken)


def test_a_department_map_has_the_forms_fields_with_the_general_rules_and_its_own_fields() -> None:
    cardio = mapped("33")
    assert cardio.version == "form-33-1" and cardio.status == "signed" and cardio.departments == ["33"]
    by_id = {f.id: f for f in cardio.fields()}
    # The general fields the form has keep their signed rules; general fields it lacks are not there.
    assert by_id["complaintdefination"].source.rule == "complaint"  # type: ignore[union-attr]
    assert by_id["chkTime"].source.slot == "unit"  # type: ignore[union-attr]
    assert "4231_LM" not in by_id and "47_TC" not in by_id
    own = next(p for p in cardio.parts if p.id == ehr_forms.DEPARTMENT_PART)
    assert [f.id for f in own.fields] == [
        "ornekRitim", "ornekBulgu_LM", "ornekKontrol", "ornekKontrolTarihi",
        "ornekSoygecmis", "ornekOzgecmis", "ornekServis",
    ]  # fmt: skip
    kinds = {f.id: (f.kind, f.fill) for f in own.fields}
    assert kinds == {
        "ornekRitim": ("single", "never"),
        "ornekBulgu_LM": ("multi", "never"),
        "ornekKontrol": ("single", "never"),
        "ornekKontrolTarihi": ("date", "never"),
        "ornekSoygecmis": ("text", "always"),
        "ornekOzgecmis": ("text", "always"),
        "ornekServis": ("text", "never"),
    }
    assert [o.value for o in by_id["ornekKontrol"].options] == [ehr_forms.CHECKED]
    assert [o.value for o in by_id["momBlood"].options] != []  # the general field's own options
    assert (by_id["ornekSoygecmis"].source.rule, by_id["ornekSoygecmis"].source.heading) == (
        "section",
        "family",
    )  # type: ignore[union-attr]
    assert by_id["ornekOzgecmis"].source.heading == "past"  # type: ignore[union-attr]
    assert cardio.diagnosis.kind == "list" and cardio.diagnosis.part == "AddDiagnosis"
    assert cardio.diagnosis.versions == ["ICD-10", "ICD-11"]
    # A form without a diagnosis list keeps the general popup block.
    assert mapped("A5").diagnosis == BASE.diagnosis


def test_a_form_without_the_complaint_field_cannot_be_a_department_map() -> None:
    export = json.loads(json.dumps(EXPORT))
    del export["departments"]["35"]["muayeneFormu"]["fields"]["complaintdefination"]
    form = next(f for f in ehr_forms.parse(export) if f.service_code == "35")
    with pytest.raises(ehr_forms.FormsError, match="complaintdefination"):
        ehr_forms.field_map(form, BASE, version="form-35-1")


def test_the_selector_map_tells_the_filler_where_each_key_goes() -> None:
    cardio = mapped("33")
    selectors = ehr_forms.selector_map(forms()["33"], cardio)
    assert set(selectors) == {f.id for f in cardio.fields()} | {"AddDiagnosis"}
    assert selectors["chkTime"]["options"]["W"] == 'input[name="chkTime"][value="W"]'
    assert selectors["dtStartTime"] == {
        "type": "calendar", "css": "#dtStartTime", "id": "dtStartTime", "name": "dtStartTime",
        "dateFormat": "dd.mm.yyyy",
    }  # fmt: skip
    assert selectors["AddDiagnosis"]["systems"] == ["ICD-10", "ICD-11"]
    assert "options" not in selectors["momBlood"]  # a select is set by its value


def _content(field_map: FieldMap, story: str, icd: dict[str, Any] | None = None) -> dict[str, Any]:
    built = form_map.build_form(
        {"onset_amount": 3, "onset_unit": "gun"},
        visit_date=VISIT,
        field_map=field_map,
        complaint="Göğüs ağrısı",
        story=story,
    )
    return built.content


def test_history_lines_fill_a_forms_structured_history_fields_and_leave_the_story() -> None:
    story = (
        "Şikâyet ve seyir: Üç gündür göğüs ağrısı.\nÖzgeçmiş: Hipertansiyon.\nSoygeçmiş: Babada kalp krizi."
    )
    content = _content(mapped("33"), story)
    own = content[ehr_forms.DEPARTMENT_PART]
    assert own["ornekSoygecmis"] == "Babada kalp krizi." and own["ornekOzgecmis"] == "Hipertansiyon."
    assert content["frmnewcomplaint"]["9900_TC"] == "Şikâyet ve seyir: Üç gündür göğüs ağrısı."
    assert form_map.validate(content, mapped("33"), visit_date=VISIT) == []
    # Without such fields (the general map) the history stays under its headings in the story.
    general = _content(BASE, story)
    assert "Soygeçmiş: Babada kalp krizi." in general["frmnewcomplaint"]["9900_TC"]


def test_the_content_is_keyed_and_valued_as_the_form_takes_it() -> None:
    cardio = mapped("33")
    content = _content(cardio, "Şikâyet ve seyir: Üç gündür göğüs ağrısı.")
    keys = {k for part in cardio.parts for k in content[part.id]}
    assert keys == {f.key for f in forms()["33"].fields if f.type != ehr_forms.DIAGNOSIS_TYPE}
    assert content["frmnewcomplaint"]["chkTime"] == "G" and content["frmnewcomplaint"]["calcDate"] == "3"
    assert content["frmnewcomplaint"]["dtStartTime"] == "07.01.2099"  # the calendar's dd.mm.yyyy
    assert content["AddDiagnosis"] == {"activeSystem": "ICD-10", "entries": []}


ICD = {
    "status": "ok",
    "kind": "suggestion",
    "tables": {"icd10": "Uydurma ICD-10", "icd11": "ICD-11 MMS"},
    "items": [
        {
            "icd10": {"code": "R07.4", "title": "Uydurma göğüs ağrısı"},
            "icd11": {
                "code": "MD30.Z",
                "title": "Made-up chest pain",
                "uri": "http://id.who.int/icd/entity/900001",
            },
            "mapped": True,
            "group": "symptom",
            "level": "leaf",
            "side": "",
            "fact_ids": ["chief_complaint"],
        }
    ],
}


def test_the_diagnosis_list_holds_the_icd_suggestions_with_both_codes_and_the_mapping() -> None:
    entries = previsit.diagnosis_entries(ICD)
    uri = "http://id.who.int/icd/entity/900001"
    mapping = {
        "sourceSystem": "ICD-10",
        "sourceCode": "R07.4",
        "targetSystem": "ICD-11",
        "targetCode": "MD30.Z",
    }
    assert entries == [
        {
            "status": "suggestion",
            "icd10": {"code": "R07.4", "title": "Uydurma göğüs ağrısı"},
            "icd11": {"code": "MD30.Z", "title": "Made-up chest pain", "foundationUri": uri},
            "mapping": {**mapping, "equivalence": "relatedto"},
            "side": "",
        }
    ]
    assert all(form_map.diagnosis_entry_ok(e) for e in entries)
    assert previsit.diagnosis_entries({"status": "unavailable", "items": []}) == []
    bad = [dict(entries[0], status="diagnosis"), dict(entries[0], mapping=None)]
    assert not any(form_map.diagnosis_entry_ok(e) for e in bad)


def test_the_generated_schema_takes_a_department_content() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    cardio = mapped("33")
    content = _content(cardio, "Şikâyet ve seyir: Üç gündür göğüs ağrısı.\nSoygeçmiş: Yok.")
    content["AddDiagnosis"]["entries"] = previsit.diagnosis_entries(ICD)
    schema = form_schema.content_schema(cardio)
    part = {k: v for k, v in schema["properties"].items() if k != "_onvizit"}
    checked = {**schema, "properties": part, "required": [k for k in schema["required"] if k != "_onvizit"]}
    content.pop("_onvizit")
    assert sorted(e.message for e in jsonschema.Draft202012Validator(checked).iter_errors(content)) == []
    content["AddDiagnosis"]["entries"][0]["status"] = "diagnosis"
    assert list(jsonschema.Draft202012Validator(checked).iter_errors(content))


@pytest.mark.parametrize(
    ("name", "pack"),
    [
        ("Kardiyoloji", "kardiyoloji"),
        ("ÜROLOJİ", "uroloji"),
        ("İç Hastalıkları", "dahiliye"),
        ("Çocuk Hematolojisi", "pediatri"),
        ("Uydurma Nakil Merkezi", "genel"),
    ],
)
def test_a_service_starts_routed_to_a_pack_by_its_name(name: str, pack: str) -> None:
    assert ehr_forms.default_department(name, PACKS, "genel") == pack


# ---- the page


def _fact(item: str, polarity: str, kind: str) -> dict[str, Any]:
    return {"id": item, "label_tr": item, "value_tr": polarity, "polarity": polarity, "classes": [kind]}


def test_the_card_has_the_reason_the_red_alert_then_the_chips_and_leaves_the_form_to_the_json() -> None:
    """Owner decisions 115, 118 and 119: the hover card shows the reason for the visit, the red alert and
    one chip per must-know kind, no identity line; the form's parts, the ICD suggestions, the story and
    the red-flag answers (the red alert names them) stay in the JSON."""
    cardio = mapped("33")
    content = _content(
        cardio, "Şikâyet ve seyir: Göğüs ağrısı.\nAlerjiler: Penisilin.\nSoygeçmiş: Babada kalp hastalığı."
    )
    at = "2099-01-10T09:00:00+00:00"
    facts = [
        _fact("chest_pain_rest", "yes", "red_flag"),
        _fact("on_blood_thinner", "yes", "medicine_dose"),
        {**_fact("allergy_list", "value", "allergy"), "reported_by": "child"},
        _fact("fever", "no", "red_flag"),
    ]
    content["_onvizit"].update(
        red={"value": True, "at": at, "sources": [{"kind": "rule", "rule_id": "r_x", "at": at}]},
        icd_suggestions=ICD,
        important=previsit.important(facts),
    )
    before = copy.deepcopy(content)
    html = previsit_html.render(content, cardio, content_sha256="a" * 64)
    assert content == before  # the JSON is not changed by its page
    markers = ('data-block="reason"', 'data-red="true"', 'data-block="important"', "<footer>")
    order = [html.index(marker) for marker in markers]
    assert order == sorted(order)
    start = html.index('data-block="important"')
    important = html[start : html.index("</section>", start)]
    kinds = [f"k-{k}" for k in previsit_html.CHIP_KINDS if f"k-{k}" in important]
    assert kinds[:1] == ["k-blood_thinner"] and "k-child_reported" in kinds
    assert sorted(kinds, key=important.index) == kinds
    assert "k-red_flag" not in important and 'data-item="chest_pain_rest"' not in important
    assert 'data-item="fever"' not in important  # a red-flag question answered no is not important
    for gone in ("data-part", "data-field", 'data-block="icd"', 'data-block="story"', "Penisilin."):
        assert gone not in html, gone
    assert icd_import.WHO_CITATION not in html and "<script" not in html and "http-equiv" not in html
    lowered = html.lower()
    assert not [w for w in ("triage", "seviye", "yeşil", "sarı", "turuncu", "esi ") if w in lowered]


def test_without_red_there_is_no_banner() -> None:
    cardio = mapped("33")
    html = previsit_html.render(_content(cardio, "Şikâyet ve seyir: Ağrı."), cardio, content_sha256="a" * 64)
    assert "data-red" not in html and "<header" not in html
    assert '<body><section class="why" data-block="reason">' in html and "</section><main>" in html


def test_a_diagnosis_list_refuses_unknown_keys_and_rows_that_are_not_entries() -> None:
    cardio = mapped("33")
    diagnosis = cardio.diagnosis
    good_row = previsit.diagnosis_entries(ICD)[0]
    good = {diagnosis.version_field: diagnosis.versions[0], diagnosis.rows_field: [good_row]}
    assert form_map._diagnosis_problems(good, diagnosis) == []
    bad = {
        diagnosis.version_field: "ICD-9",
        diagnosis.rows_field: [dict(good_row, status="diagnosis")],
        "extra": 1,
    }
    assert sorted(p.code for p in form_map._diagnosis_problems(bad, diagnosis)) == [
        "bad_icd_version",
        "diagnosis_row",
        "unknown_field",
    ]
    assert [p.code for p in form_map._diagnosis_problems({**good, diagnosis.rows_field: "x"}, diagnosis)] == [
        "diagnosis_row"
    ]


def test_a_list_diagnosis_with_a_code_field_or_a_popup_without_one_is_not_a_map() -> None:
    cardio = mapped("33")
    with pytest.raises(form_map.FieldMapError, match="a popup block has a code field"):
        form_map.check(
            cardio.model_copy(update={"diagnosis": cardio.diagnosis.model_copy(update={"code_field": "x"})})
        )
    with pytest.raises(form_map.FieldMapError, match="a popup block has a code field"):
        form_map.check(
            BASE.model_copy(update={"diagnosis": BASE.diagnosis.model_copy(update={"code_field": ""})})
        )
