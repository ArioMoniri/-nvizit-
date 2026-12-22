"""A department form imported on the general map ``muayene-2`` (signoff-r31-forms.md F1, F5).

The export is the made-up sample (fixtures/ehr/departments_export.sample.json) with made-up history fields
added here: an allergy, a medicines, an operations, a smoking and an alcohol field. No real form."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from typing import Any

from onvizit_protocols import ehr_forms, form_map
from onvizit_protocols.form_map import FieldMap

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "content" / "forms").is_dir())
EXPORT = json.loads(
    (Path(__file__).parent / "fixtures" / "ehr" / "departments_export.sample.json").read_text(
        encoding="utf-8"
    )
)
#: The muayene-1 rules (the draft muayene-1 was signed from) and the signed muayene-2.
SIGNED = form_map.load(Path(__file__).parent / "fixtures" / "muayene_map.draft.yaml")
DRAFT = form_map.load(ROOT / "content" / "forms" / "muayene.yaml")
VISIT = date(2099, 1, 10)
OWN = ehr_forms.DEPARTMENT_PART
HISTORY_FIELDS = {
    "ornekAlerji": "Alerji öyküsü",
    "ornekIlac": "Kullandığı İlaçlar",
    "ornekAmeliyat": "Geçirilmiş Ameliyatlar",
    "ornekSigara": "Sigara Kullanımı",
    "ornekAlkol": "Alkol",
    "ornekAliskanlik": "Alışkanlıklar",
}
SENTENCES = [
    (("chief_complaint",), "Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: göğsüm ağrıyor."),
    (("hypertension",), "Yüksek tansiyon olduğunu belirtiyor."),
    (("previous_surgery", "surgery_list"), "Daha önce şu ameliyatları geçirdiğini belirtiyor: safra kesesi."),
    (("current_medicines", "medicine_list"), "Düzenli olarak şu ilaçları kullanıyor: ramipril."),
    (("allergies", "allergy_list"), "Şunlara alerjisi olduğunu söylüyor: penisilin."),
    (("family_history",), "Ailesinde şunlar olduğunu belirtiyor: kalp krizi."),
    (("smoking",), "Sigara içtiğini belirtiyor."),
    (("alcohol_use",), "Alkol kullanımı: Hiç kullanmıyorum."),
]
STORY = (
    "Şikâyet ve seyir: Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: göğsüm ağrıyor.\n"
    "Özgeçmiş: Yüksek tansiyon olduğunu belirtiyor. "
    "Daha önce şu ameliyatları geçirdiğini belirtiyor: safra kesesi.\n"
    "İlaçlar: Düzenli olarak şu ilaçları kullanıyor: ramipril.\n"
    "Alerjiler: Şunlara alerjisi olduğunu söylüyor: penisilin.\n"
    "Soygeçmiş: Ailesinde şunlar olduğunu belirtiyor: kalp krizi.\n"
    "Alışkanlıklar: Sigara içtiğini belirtiyor. Alkol kullanımı: Hiç kullanmıyorum."
)


def export() -> dict[str, Any]:
    data = copy.deepcopy(EXPORT)
    fields = data["departments"]["33"]["muayeneFormu"]["fields"]
    for key, label in HISTORY_FIELDS.items():
        fields[key] = {"question": label, "type": "textarea", "id": key, "name": key, "selector": f"#{key}"}
    return data


def cardio(base: FieldMap) -> FieldMap:
    form = next(f for f in ehr_forms.parse(export()) if f.service_code == "33")
    return ehr_forms.field_map(form, base, version="form-33-1")


def by_id(mapped: FieldMap) -> dict[str, Any]:
    return {f.id: f for f in mapped.fields()}


def build(mapped: FieldMap, answers: dict[str, Any]) -> dict[str, Any]:
    return form_map.build_form(
        {"onset_amount": 3, "onset_unit": "gun", **answers},
        visit_date=VISIT,
        field_map=mapped,
        complaint="Göğüs ağrısı",
        story=STORY,
        sentences=SENTENCES,
    ).content


def test_on_muayene_2_each_history_topic_field_is_imported_filled_from_its_items() -> None:
    fields = by_id(cardio(DRAFT))
    expected = {
        "ornekAlerji": ["allergies", "allergy_list", "allergy_more", "allergy_drug_reaction"],
        "ornekIlac": ["current_medicines", "medicine_list"],
        "ornekAmeliyat": ["previous_surgery", "surgery_list"],
        "ornekSigara": ["smoking", "smoking_years", "smoking_per_day"],
        "ornekAlkol": ["alcohol_use"],
    }
    for key, items in expected.items():
        field = fields[key]
        assert field.fill == "always" and field.source is not None, key
        assert (field.source.rule, field.source.items) == ("facts", items), key
    # A field of a whole sub-heading still takes its line.
    assert fields["ornekAliskanlik"].source.rule == "section"  # type: ignore[union-attr]
    assert fields["ornekOzgecmis"].source.heading == "past"  # type: ignore[union-attr]
    assert fields["ornekRitim"].fill == "never" and fields["ornekRitim"].source is None


def test_the_topic_fields_are_filled_and_the_story_keeps_their_sentences() -> None:
    mapped = cardio(DRAFT)
    content = build(mapped, {})
    own = content[OWN]
    assert own["ornekAlerji"] == "Şunlara alerjisi olduğunu söylüyor: penisilin."
    assert own["ornekIlac"] == "Düzenli olarak şu ilaçları kullanıyor: ramipril."
    assert own["ornekAmeliyat"] == "Daha önce şu ameliyatları geçirdiğini belirtiyor: safra kesesi."
    assert own["ornekSigara"] == "Sigara içtiğini belirtiyor."
    assert own["ornekAlkol"] == "Alkol kullanımı: Hiç kullanmıyorum."
    story = content["frmnewcomplaint"]["9900_TC"]
    assert "İlaçlar: Düzenli olarak" in story and "Alerjiler: Şunlara" in story
    # The whole-heading fields take their line as before (it moves).
    assert own["ornekOzgecmis"].startswith("Yüksek tansiyon") and "Özgeçmiş:" not in story
    assert own["ornekAliskanlik"] == "Sigara içtiğini belirtiyor. Alkol kullanımı: Hiç kullanmıyorum."
    assert form_map.validate(content, mapped, visit_date=VISIT) == []


def test_on_muayene_1_the_import_is_unchanged() -> None:
    fields = by_id(cardio(SIGNED))
    assert fields["ornekAlerji"].source.rule == "section"  # type: ignore[union-attr]
    assert fields["ornekAlerji"].source.heading == "allergies"  # type: ignore[union-attr]
    assert fields["ornekAmeliyat"].fill == "never"
    assert [o.value for o in fields["281008_LS"].options] == ["1", "2"]


def test_on_muayene_2_a_general_field_takes_the_pages_own_option_values() -> None:
    mapped = cardio(DRAFT)
    fields = by_id(mapped)
    # The made-up page lists "Hayır" as 0 where the general form has 2.
    fall, pain = fields["281008_LS"], fields["633_LS"]
    assert [(o.value, o.label) for o in fall.options] == [("1", "Evet"), ("0", "Hayır")]
    assert fall.writable == ["1", "0"] and fall.source.values["hicbiri"] == "0"  # type: ignore[union-attr]
    assert pain.source.values == {"yes": "1", "no": "0"}  # type: ignore[union-attr]
    content = build(mapped, {"fall_risk": ["hicbiri"], "pain_present": "no"})
    exam = content["ExaminationNoteForm"]
    assert (exam["281008_LS"], exam["633_LS"]) == ("0", "0")
    selectors = ehr_forms.selector_map(
        next(f for f in ehr_forms.parse(export()) if f.service_code == "33"), mapped
    )
    assert "0" in selectors["281008_LS"]["options"]
    assert form_map.validate(content, mapped, visit_date=VISIT) == []


def test_a_page_whose_labels_do_not_match_keeps_the_general_values_and_conditions_follow_their_field() -> (
    None
):
    data = export()
    fields = data["departments"]["33"]["muayeneFormu"]["fields"]
    fields["281008_LS"]["options"][1]["label"] = "Yok"
    fields["4229_LS"] = {
        "question": "Ağrı skoru", "type": "select", "id": "4229_LS", "name": "4229_LS", "selector": "#s",
        "options": {str(n): str(n) for n in range(11)},
    }  # fmt: skip
    fields["633_LS"]["options"] = [
        {"value": "7", "label": "Evet", "selector": "#e"},
        {"value": "0", "label": "Hayır", "selector": "#h"},
    ]
    form = next(f for f in ehr_forms.parse(data) if f.service_code == "33")
    mapped = by_id(ehr_forms.field_map(form, DRAFT, version="form-33-1"))
    assert [o.value for o in mapped["281008_LS"].options] == ["1", "2"]
    assert mapped["4229_LS"].only_if == form_map.Condition(field="633_LS", value="7")
