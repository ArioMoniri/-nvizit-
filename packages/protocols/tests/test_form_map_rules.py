"""Builder rules added for department forms and the structure fixes of the story field."""

from __future__ import annotations

import copy
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from onvizit_protocols import form_map, form_schema
from onvizit_protocols.form_map import FieldMapError

DRAFT = Path(__file__).parent / "fixtures" / "muayene_map.draft.yaml"
MAP = form_map.load(DRAFT)
VISIT = date(2026, 12, 19)
COMPLAINT, EXAM = "frmnewcomplaint", "ExaminationNoteForm"

EXTRA_PART = {
    "id": "ornekBolumFormu",
    "label": "Örnek bölüm",
    "fields": [
        {
            "id": "ob_text",
            "label": "Balgam",
            "kind": "text",
            "fill": "always",
            "max_length": 20,
            "source": {
                "rule": "text",
                "item": "sputum",
                "values": {"yok": "Balgam yok", "sari": "Sarı ya da yeşil"},
                "not_written": ["diger"],
            },
        },
        {
            "id": "ob_free",
            "label": "Hastanın notu",
            "kind": "text",
            "fill": "always",
            "max_length": 12,
            "source": {"rule": "text", "item": "extra_note", "free_text": True},
        },
        {
            "id": "ob_flags",
            "label": "Belirtiler",
            "kind": "multi",
            "fill": "always",
            "options": [
                {"value": "1", "label": "Hışıltı"},
                {"value": "2", "label": "Gece terlemesi"},
                {"value": "3", "label": "Kilo kaybı"},
            ],
            "source": {
                "rule": "flags",
                "options": {
                    "weight_loss": {"value": "3"},
                    "wheeze": {"value": "1"},
                    "night_sweats": {"value": "2"},
                },
            },
        },
        {
            "id": "ob_date",
            "label": "Son tetkik tarihi",
            "kind": "date",
            "fill": "always",
            "source": {"rule": "date", "item": "last_test_date"},
        },
    ],
}


def extended(**changes: Any) -> form_map.FieldMap:
    data = yaml.safe_load(DRAFT.read_text(encoding="utf-8"))
    part = copy.deepcopy(EXTRA_PART)
    for field in part["fields"]:
        field["source"].update(changes.get(field["id"], {}))
    data["parts"].append(part)
    return form_map.loads(yaml.safe_dump(data, allow_unicode=True))


EXT = extended()


def build(answers: dict[str, Any], field_map: form_map.FieldMap = MAP, **kwargs: Any) -> form_map.FormBuild:
    kwargs.setdefault("visit_date", VISIT)
    return form_map.build_form(answers, field_map=field_map, **kwargs)


# ---------------------------------------------------------------- new rules


def test_text_rule_writes_the_maps_own_text_for_an_option_code() -> None:
    block = build({"sputum": "sari"}, EXT).content["ornekBolumFormu"]
    assert block["ob_text"] == "Sarı ya da yeşil"
    built = build({"sputum": ["yok", "sari", "yok"]}, EXT)
    assert built.content["ornekBolumFormu"]["ob_text"] == "Balgam yok; Sarı ya"  # cut at max_length
    assert built.content["_onvizit"]["sources"]["ob_text"] == {"item": "sputum", "status": "answered"}
    assert form_map.validate(built.content, EXT, visit_date=VISIT) == []


def test_text_rule_guesses_nothing_for_a_code_the_map_does_not_know() -> None:
    built = build({"sputum": "kanli"}, EXT)
    assert built.content["ornekBolumFormu"]["ob_text"] == ""
    assert built.unmapped == (("sputum", "kanli"),)
    assert build({"sputum": "diger"}, EXT).unmapped == ()
    assert build({"sputum": "unknown"}, EXT).unmapped == ()
    assert build({"sputum": 3}, EXT).content["ornekBolumFormu"]["ob_text"] == ""


def test_text_rule_places_a_free_reply_on_one_line_within_the_field_length() -> None:
    built = build({"extra_note": "  gece\n artıyor  ve geçmiyor "}, EXT)
    assert built.content["ornekBolumFormu"]["ob_free"] == "gece artıyor"
    for nothing in ("", 7, ["a"], None):
        assert build({"extra_note": nothing}, EXT).content["ornekBolumFormu"]["ob_free"] == ""
    # Owner decision 221: «Bilmiyorum» is an answer, written "Bilmiyor"; only an unasked item is empty.
    assert build({"extra_note": "unknown"}, EXT).content["ornekBolumFormu"]["ob_free"] == "Bilmiyor"


def test_flags_rule_collects_yes_answers_in_the_forms_option_order() -> None:
    built = build({"weight_loss": "yes", "wheeze": "yes", "night_sweats": "no"}, EXT)
    assert built.content["ornekBolumFormu"]["ob_flags"] == ["1", "3"]
    assert built.content["_onvizit"]["sources"]["ob_flags"] == {"item": "weight_loss", "status": "answered"}
    assert build({"wheeze": "unknown"}, EXT).content["ornekBolumFormu"]["ob_flags"] == []
    assert form_map.validate(built.content, EXT, visit_date=VISIT) == []


@pytest.mark.parametrize(
    ("given", "written"),
    [
        ("05.03.2021", "05.03.2021"),
        ("2021-03-05", "05.03.2021"),
        ("19.12.2026", "19.12.2026"),
        ("20.12.2026", ""),  # after the visit: never written
        ("31.02.2021", ""),
        ("geçen ay", ""),
        (20210305, ""),
    ],
)
def test_date_rule_writes_a_date_the_patient_gave_and_never_a_future_one(given: Any, written: str) -> None:
    built = build({"last_test_date": given}, EXT)
    assert built.content["ornekBolumFormu"]["ob_date"] == written
    assert form_map.validate(built.content, EXT, visit_date=VISIT) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"ob_text": {"free_text": True}},  # a text rule is a value table or a free reply, not both
        {"ob_text": {"values": {}}},
        {"ob_free": {"item": ""}},
        {"ob_flags": {"item": "wheeze"}},
        {"ob_flags": {"options": {"wheeze": {"value": "9"}}}},
        {"ob_flags": {"options": {"wheeze": {"value": "1", "text": "x"}}}},
        {"ob_flags": {"options": {}}},
        {"ob_date": {"item": ""}},
    ],
)
def test_a_new_rule_that_does_not_fit_its_field_is_refused(changes: dict[str, Any]) -> None:
    with pytest.raises(FieldMapError, match="rule does not fit"):
        extended(**changes)


def test_a_new_rule_on_a_field_of_the_wrong_kind_is_refused() -> None:
    data = yaml.safe_load(DRAFT.read_text(encoding="utf-8"))
    for rule in ("text", "flags", "date"):
        broken = copy.deepcopy(data)
        part = copy.deepcopy(EXTRA_PART)
        part["fields"] = [
            {"id": "x1", "label": "x", "kind": "single", "fill": "always",
             "options": [{"value": "1", "label": "a"}],
             "source": {"rule": rule, "item": "" if rule == "flags" else "q", "values": {"a": "1"},
                        "options": {"q": {"value": "1"}}}}
        ]  # fmt: skip
        if rule != "text":
            part["fields"][0]["source"].pop("values")
        broken["parts"].append(part)
        with pytest.raises(FieldMapError, match="rule does not fit"):
            form_map.loads(yaml.safe_dump(broken, allow_unicode=True))


# ---------------------------------------------------------------- structure fixes


def test_multi_values_follow_the_forms_option_order_whatever_order_was_said() -> None:
    one = build({"pain_present": "yes", "pain_sites": ["bel", "diger", "bas", "ameliyat_yeri"]})
    two = build({"pain_present": "yes", "pain_sites": ["ameliyat_yeri", "bas", "bel", "diger"]})
    assert one.content[EXAM]["4231_LM"] == ["1", "2", "6", "999"]
    assert one.content == two.content


def test_a_dont_know_is_not_reported_as_an_unmapped_option() -> None:
    built = build(
        {"pain_present": "unknown", "diabetes": "unknown", "blood_group": "unknown"}, obstetric=True
    )
    assert built.unmapped == ()
    assert built.content[EXAM]["633_LS"] == ""
    assert "633_LS" in built.content["_onvizit"]["unfilled_required"]
    assert build({"pain_present": "yes", "pain_sites": ["unknown", "bas"]}).unmapped == ()


def test_the_patients_own_words_for_another_pain_site_reach_the_other_field() -> None:
    built = build(
        {"pain_present": "yes", "pain_sites": ["diger", "bogaz"]},
        other_texts={"pain_sites": " kuyruk\nsokumu ", "pain_qualities": "garip"},
    )
    assert built.content[EXAM]["4231_LM"] == ["999"]
    assert built.content[EXAM]["4231_LM_D"] == "Boğaz, kuyruk sokumu"
    assert built.content[EXAM]["4233_LM"] == []
    assert form_map.validate(built.content, MAP, visit_date=VISIT) == []


def test_a_whole_number_given_as_a_float_is_a_count() -> None:
    block = build({"onset_amount": 3.0, "onset_unit": "hafta", "onset": "weeks"}).content[COMPLAINT]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == ("3", "W", "28.11.2026")
    assert build({"gravida": 2.0}, obstetric=True).content[EXAM]["201870_TC"] == "2"
    assert build({"gravida": -1.0}, obstetric=True).content[EXAM]["201870_TC"] == ""
    assert build({"gravida": float("nan")}, obstetric=True).content[EXAM]["201870_TC"] == ""


def test_a_fractional_onset_is_not_replaced_by_a_vaguer_phrase() -> None:
    built = build({"onset_amount": 1.5, "onset_unit": "hafta", "onset": "weeks"})
    block = built.content[COMPLAINT]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == ("", "", "")
    assert built.notes == ("Yakınma başlangıcı: 1,5 Hafta.",)
    assert "Birkaç" not in block["9900_TC"]


def test_the_unit_field_names_the_unit_item_as_its_source() -> None:
    sources = build({"onset_amount": 3, "onset_unit": "gun"}).content["_onvizit"]["sources"]
    assert sources["calcDate"]["item"] == "onset_amount"
    assert sources["chkTime"] == {"item": "onset_unit", "status": "answered"}
    assert (
        build({"onset_weeks_count": 2}).content["_onvizit"]["sources"]["chkTime"]["item"]
        == "onset_weeks_count"
    )
    assert build({"onset": "yesterday"}).content["_onvizit"]["sources"]["chkTime"]["item"] == "onset"


def test_a_template_placed_complaint_can_say_so() -> None:
    assert "template" in form_map.SOURCE_STATUSES
    content = build({}, complaint="baş ağrısı", placed_status="template").content
    assert content["_onvizit"]["sources"]["complaintdefination"]["status"] == "template"
    assert form_map.validate(content, MAP, visit_date=VISIT) == []


# ---------------------------------------------------------------- the story field


STORY = (
    "Şikâyet ve seyir: Şikâyeti birkaç hafta önce başlamış.\n"
    "Özgeçmiş: Şeker hastalığı olmadığını belirtiyor.\n"
    "Alışkanlıklar: Sigara kullanmıyor."
)


def test_a_builder_note_is_filed_under_its_fixed_heading_as_a_sentence() -> None:
    built = build({"onset": "weeks", "pain_present": "yes", "pain_qualities": ["sizlayici"]}, story=STORY)
    lines = built.content[COMPLAINT]["9900_TC"].splitlines()
    assert [line.split(":")[0] for line in lines] == ["Şikâyet ve seyir", "Özgeçmiş", "Alışkanlıklar"]
    assert lines[0] == (
        "Şikâyet ve seyir: Şikâyeti birkaç hafta önce başlamış. Yakınma başlangıcı: Birkaç hafta önce."
        " Ağrı karakteri: Sızlayıcı."
    )
    assert built.notes == ("Yakınma başlangıcı: Birkaç hafta önce.", "Ağrı karakteri: Sızlayıcı.")


def test_a_note_for_a_fact_the_story_states_is_not_added() -> None:
    built = build(
        {"onset": "weeks", "pain_present": "yes", "pain_qualities": ["sizlayici"], "parite": 16},
        story=STORY,
        obstetric=True,
        stated={"onset", "pain_qualities", "parite"},
    )
    assert built.notes == ()
    assert built.content[COMPLAINT]["9900_TC"] == STORY


def test_a_missing_heading_is_added_in_the_forms_order() -> None:
    built = build(
        {"parite": 16, "height_cm": 172, "weight_kg": 81.5}, obstetric=True, story=STORY.split("\n")[2]
    )
    assert built.content[COMPLAINT]["9900_TC"].splitlines() == [
        "Özgeçmiş: Parite: 16.",
        "Alışkanlıklar: Sigara kullanmıyor.",
        "Beyan edilen ölçümler: Boy 172 cm, kilo 81,5 kg (beyan).",
    ]


def test_declared_height_and_weight_are_stated_once_with_a_decimal_comma() -> None:
    story = f"{STORY}\nBeyan edilen ölçümler: Boy (beyan): 172 santimetre. Kilo (beyan): 81,5 kilogram."
    said = build({"height_cm": 172, "weight_kg": 81.5}, story=story, stated={"height_cm", "weight_kg"})
    assert said.notes == ()
    assert said.content[COMPLAINT]["9900_TC"] == story
    half = build({"height_cm": 172, "weight_kg": 81.5}, story=story, stated={"height_cm"})
    assert half.notes == ("Kilo 81,5 kg (beyan).",)
    assert half.content[COMPLAINT]["9900_TC"].count("Beyan edilen ölçümler") == 1
    assert half.content[COMPLAINT]["9900_TC"].endswith("81,5 kilogram. Kilo 81,5 kg (beyan).")


def test_building_twice_from_the_result_adds_nothing() -> None:
    answers = {"onset": "weeks", "parite": 16, "height_cm": 172}
    first = build(answers, obstetric=True, story=STORY)
    again = build(answers, obstetric=True, story=first.content[COMPLAINT]["9900_TC"])
    assert again.notes == ()
    assert again.content == first.content


# ---------------------------------------------------------------- obstetric visit


def with_obstetric(rule: dict[str, Any] | None) -> form_map.FieldMap:
    data = yaml.safe_load(DRAFT.read_text(encoding="utf-8"))
    data.pop("obstetric", None)
    if rule is not None:
        data["obstetric"] = rule
    return form_map.loads(yaml.safe_dump(data, allow_unicode=True))


def test_the_map_says_when_a_visit_is_obstetric() -> None:
    assert form_map.obstetric_visit({}, "kadin_dogum", MAP)
    assert form_map.obstetric_visit({"pregnancy": "yes"}, "kardiyoloji", MAP)
    assert not form_map.obstetric_visit({"pregnancy": "no"}, "kardiyoloji", MAP)
    assert not form_map.obstetric_visit({"gravida": 2}, "kardiyoloji", MAP)
    assert not form_map.obstetric_visit({"sex": "erkek", "pregnancy": "yes"}, "kadin_dogum", MAP)
    assert not form_map.obstetric_visit({"pregnancy": "yes"}, "kadin_dogum", with_obstetric(None))
    only = with_obstetric({"departments": ["kadin_dogum"]})
    assert form_map.obstetric_visit({}, "kadin_dogum", only)
    assert not form_map.obstetric_visit({"pregnancy": "yes"}, "genel", only)


@pytest.mark.parametrize(
    ("change", "needle"),
    [
        ({"version": "Muayene 1"}, "version"),
        ({"version": ""}, "version"),
        ({"departments": ["Kardiyoloji"]}, "departments"),
        ({"departments": ["genel", "genel"]}, "departments"),
    ],
)
def test_a_map_names_its_version_and_departments_plainly(change: dict[str, Any], needle: str) -> None:
    data = yaml.safe_load(DRAFT.read_text(encoding="utf-8")) | change
    with pytest.raises(FieldMapError, match=needle):
        form_map.loads(yaml.safe_dump(data, allow_unicode=True))
    ok = yaml.safe_load(DRAFT.read_text(encoding="utf-8")) | {
        "departments": ["pediatri"],
        "version": "muayene-p.1",
    }
    assert form_map.loads(yaml.safe_dump(ok, allow_unicode=True)).departments == ["pediatri"]


# ---------------------------------------------------------------- the patient's own words for "other"


def test_the_patients_words_for_other_are_bounded_where_the_map_gives_no_length() -> None:
    said = " ".join(["kuyruk"] * 100)  # 699 characters
    built = build({"pain_present": "yes", "pain_sites": ["diger"]}, other_texts={"pain_sites": said})
    kept = built.content[EXAM]["4231_LM_D"]
    assert kept == said[: form_map.OTHER_TEXT_MAX].rstrip() and len(kept) <= form_map.OTHER_TEXT_MAX == 200
    assert form_map.validate(built.content, MAP, visit_date=VISIT) == []
    longer = copy.deepcopy(built.content)
    longer[EXAM]["4231_LM_D"] = said
    assert [(p.code, p.path) for p in form_map.validate(longer, MAP, visit_date=VISIT)] == [
        ("too_long", f"{EXAM}.4231_LM_D")
    ]
    fields = {f.id: f for f in MAP.fields()}
    assert form_map.text_limit(fields["4231_LM_D"], MAP) == 200
    assert form_map.text_limit(fields["complaintdefination"], MAP) == 200  # the map's own length
    assert form_map.text_limit(fields["9900_TC"], MAP) is None
    assert form_schema.content_schema(MAP)["properties"][EXAM]["properties"]["4231_LM_D"] == {
        "type": "string",
        "maxLength": 200,
    }
