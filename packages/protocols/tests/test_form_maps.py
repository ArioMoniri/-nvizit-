"""One examination-form map per department: extension files, the registry and the coverage report."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_form_map import GUARD

from onvizit_protocols import PackRegistry, form_map, form_maps
from onvizit_protocols.form_map import FieldMapError
from onvizit_protocols.form_maps import Extension, FormMapRegistry

FIXTURES = Path(__file__).parent / "fixtures"
GENERAL = FIXTURES / "muayene_map.draft.yaml"
CHEST = FIXTURES / "muayene_map.gogus_hastaliklari.draft.yaml"
VISIT = date(2026, 12, 19)


def registry() -> FormMapRegistry:
    return FormMapRegistry.load(FIXTURES, pattern="muayene_map*.yaml", allow_draft=True)


def chest(**changes: Any) -> str:
    return yaml.safe_dump(yaml.safe_load(CHEST.read_text(encoding="utf-8")) | changes, allow_unicode=True)


def write(tmp_path: Path, **files: str) -> Path:
    for name, text in files.items():
        (tmp_path / f"{name}.yaml").write_text(text, encoding="utf-8")
    return tmp_path


def test_a_file_with_extends_is_read_as_a_department_extension() -> None:
    extension = form_maps.read(CHEST.read_text(encoding="utf-8"))
    assert isinstance(extension, Extension)
    assert (extension.extends, extension.departments) == ("muayene-draft-1", ["gogus_hastaliklari"])
    assert isinstance(form_maps.read(GENERAL.read_text(encoding="utf-8")), form_map.FieldMap)


def test_the_department_map_is_the_general_map_plus_the_departments_parts() -> None:
    maps = registry()
    general, composed = maps.general, maps.select("gogus_hastaliklari")
    assert general.version == "muayene-draft-1" and general.departments == []
    assert composed.version == "muayene-gogus-ornek-1" and composed.base == general.version
    assert [p.id for p in composed.parts] == [*(p.id for p in general.parts), "ornekGogusFormu"]
    assert (composed.onset, composed.diagnosis, composed.declared) == (
        general.onset,
        general.diagnosis,
        general.declared,
    )
    assert maps.by_version("muayene-gogus-ornek-1") is composed
    assert maps.versions() == ["muayene-draft-1", "muayene-gogus-ornek-1"]
    assert maps.departments() == {"gogus_hastaliklari": "muayene-gogus-ornek-1"}


def test_every_department_resolves_to_a_map_and_the_rest_use_the_general_one() -> None:
    maps = registry()
    for info in PackRegistry.load(REPO_PACKS).departments():
        wanted = "muayene-gogus-ornek-1" if info.code == "gogus_hastaliklari" else "muayene-draft-1"
        assert maps.select(info.code).version == wanted
    for other in ("", None, "yok_boyle_bolum", "KARDIYOLOJI"):
        assert maps.select(other) is maps.general


def test_the_builder_fills_the_departments_own_fields_from_its_own_items() -> None:
    composed = registry().select("gogus_hastaliklari")
    built = form_map.build_form(
        {
            "cough_weeks": 3,
            "sputum": "coloured",
            "wheeze": "yes",
            "chest_tightness": "no",
            "night_sweats": "yes",
            "exposure": ["animals", "dust"],
            "pain_present": "no",
        },
        visit_date=VISIT,
        field_map=composed,
    )
    assert built.content["form_map_version"] == "muayene-gogus-ornek-1"
    assert built.content["ornekGogusFormu"] == {
        "ornek_oksuruk_hafta": "3",
        "ornek_balgam": "Sarı ya da yeşil",
        "ornek_belirtiler": ["1", "3"],
        "ornek_maruziyet": ["1", "3"],
        "ornek_sft": "",
        "ornek_oskultasyon": "",
    }
    assert built.content["ExaminationNoteForm"]["633_LS"] == "2"
    assert form_map.validate(built.content, composed, visit_date=VISIT) == []
    nothing = form_map.build_form({"exposure": ["none"]}, visit_date=VISIT, field_map=composed)
    assert nothing.content["ornekGogusFormu"]["ornek_maruziyet"] == [] and nothing.unmapped == ()
    # the general map knows nothing of the department's part
    assert "unknown_part" in {
        p.code
        for p in form_map.validate(
            built.content | {"form_map_version": "muayene-draft-1"}, registry().general
        )
    }


def test_a_never_fill_department_field_is_refused_when_filled() -> None:
    composed = registry().select("gogus_hastaliklari")
    content = form_map.build_form({}, visit_date=VISIT, field_map=composed).content
    content["ornekGogusFormu"]["ornek_sft"] = "FEV1 %80"
    assert form_map.Problem("never_fill", "ornekGogusFormu.ornek_sft") in form_map.validate(content, composed)


@pytest.mark.parametrize(
    ("files", "needle"),
    [
        ({"a": chest(extends="muayene-9")}, "extends a map that is not here"),
        ({"a": chest(), "b": chest(version="muayene-gogus-2")}, "more than one map"),
        ({"a": chest(), "b": chest(departments=["hematoloji"])}, "version .* twice"),
        ({"a": chest(departments=[])}, "names no department"),
        ({"a": chest(parts=[{"id": "frmnewcomplaint", "label": "x", "fields": []}])}, "duplicate id"),
        ({"a": chest(surprise=1)}, "neutral shape"),
        ({"a": "- a list\n"}, "neutral shape"),
        ({"a": "extends: [unclosed"}, "not YAML"),
    ],
)
def test_a_department_file_that_does_not_fit_is_refused(
    tmp_path: Path, files: dict[str, str], needle: str
) -> None:
    directory = write(tmp_path, general=GENERAL.read_text(encoding="utf-8"), **files)
    with pytest.raises(FieldMapError, match=needle):
        FormMapRegistry.load(directory, allow_draft=True)


def test_a_directory_needs_exactly_one_general_map(tmp_path: Path) -> None:
    with pytest.raises(FieldMapError, match="exactly one general map"):
        FormMapRegistry.load(tmp_path, allow_draft=True)
    general = GENERAL.read_text(encoding="utf-8")
    write(tmp_path, a=general, b=general.replace("muayene-draft-1", "muayene-draft-2"))
    with pytest.raises(FieldMapError, match="exactly one general map"):
        FormMapRegistry.load(tmp_path, allow_draft=True)


def test_a_draft_is_not_loaded_for_use(tmp_path: Path) -> None:
    # The fixture's general map is signed (owner decision 68); this test needs it as a draft first.
    signed = GENERAL.read_text(encoding="utf-8")
    general = signed.replace("\nstatus: signed\n", "\nstatus: draft\n", 1)
    assert "\nstatus: draft\n" in general
    write(tmp_path, general=general, chest=chest())
    with pytest.raises(FieldMapError, match="chest.yaml: .*signed"):
        FormMapRegistry.load(tmp_path)
    write(tmp_path, chest=chest(status="signed"))
    with pytest.raises(FieldMapError, match="general.yaml: .*signed"):
        FormMapRegistry.load(tmp_path)
    assert FormMapRegistry.load(tmp_path, allow_draft=True).select("gogus_hastaliklari").status == "draft"
    write(tmp_path, general=general.replace("status: draft", "status: signed"))
    assert FormMapRegistry.load(tmp_path).select("gogus_hastaliklari").status == "signed"


def test_a_whole_map_may_serve_departments_of_its_own(tmp_path: Path) -> None:
    general = GENERAL.read_text(encoding="utf-8")
    own = yaml.safe_load(general) | {"version": "muayene-cocuk-1", "departments": ["pediatri"]}
    write(tmp_path, general=general, cocuk=yaml.safe_dump(own, allow_unicode=True))
    maps = FormMapRegistry.load(tmp_path, allow_draft=True)
    assert maps.select("pediatri").version == "muayene-cocuk-1" and maps.select("pediatri").base == ""
    assert maps.select("genel") is maps.general


def test_a_file_that_is_not_a_map_names_the_file(tmp_path: Path) -> None:
    write(tmp_path, general=GENERAL.read_text(encoding="utf-8"), broken="version: x\n")
    with pytest.raises(FieldMapError, match="^broken.yaml: "):
        FormMapRegistry.load(tmp_path, allow_draft=True)


def test_coverage_says_where_each_pack_item_goes() -> None:
    packs = PackRegistry.load(REPO_PACKS)
    maps = registry()
    chest_pack = packs.pack("gogus_hastaliklari")
    report = form_maps.coverage(maps.select("gogus_hastaliklari"), chest_pack.items)
    assert report.placed["sputum"] == ("ornek_balgam",)
    assert report.placed["wheeze"] == ("ornek_belirtiler",)
    assert report.placed["pain_sites"] == ("4231_LM", "4231_LM_D")
    assert report.placed["onset_amount"] == ("calcDate", "dtStartTime")
    assert report.placed["onset_unit"] == ("chkTime",)
    assert report.placed["height_cm"] == ("9900_TC",)
    assert "reliever_per_week" in report.text_only and "sputum" not in report.text_only
    assert set(report.placed) | set(report.text_only) == set(chest_pack.items)
    assert not set(report.placed) & set(report.text_only)
    # the child pack has almost none of the items the general form reads: its required fields are owed
    child = form_maps.coverage(maps.general, packs.pack("pediatri").items)
    assert {"pain_present", "diabetes", "fall_risk"} <= set(child.absent)
    assert {"633_LS", "6000110_LS", "281008_LS"} <= set(child.unreachable)
    assert "complaintdefination" not in child.unreachable and "calcDate" not in child.unreachable
    adult = form_maps.coverage(maps.general, packs.pack("genel").items)
    assert adult.absent == () and adult.unreachable == ()


def test_the_guard_checks_department_files_with_the_map_they_extend(tmp_path: Path) -> None:
    forms = tmp_path / "content" / "forms"
    forms.mkdir(parents=True)
    general = GENERAL.read_text(encoding="utf-8").replace("status: draft", "status: signed")
    (forms / "muayene.yaml").write_text(general, encoding="utf-8")
    (forms / "gogus_hastaliklari.yaml").write_text(chest(status="signed"), encoding="utf-8")
    (forms / "README.md").write_text("maps", encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == []
    (forms / "gogus_hastaliklari.yaml").write_text(chest(), encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == [
        "content/forms/gogus_hastaliklari.yaml: a map under content/forms must be signed"
    ]
    (forms / "gogus_hastaliklari.yaml").write_text(
        chest(status="signed", extends="muayene-9"), encoding="utf-8"
    )
    assert GUARD.check_maps(tmp_path) == [
        "content/forms/gogus_hastaliklari.yaml: the department map does not fit the map it extends"
    ]
    clash = chest(status="signed", parts=[{"id": "other", "label": "x", "fields": []}])
    (forms / "gogus_hastaliklari.yaml").write_text(clash, encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == [
        "content/forms/gogus_hastaliklari.yaml: the department map does not fit the map it extends"
    ]
    (forms / "gogus_hastaliklari.yaml").write_text(chest(status="signed"), encoding="utf-8")
    (forms / "ikinci.yaml").write_text(chest(status="signed", version="muayene-gogus-2"), encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == [
        "content/forms: department gogus_hastaliklari has more than one map"
    ]
    (forms / "ikinci.yaml").unlink()
    (forms / "muayene.yaml").unlink()
    assert GUARD.check_maps(tmp_path) == [
        "content/forms/gogus_hastaliklari.yaml: the department map does not fit the map it extends"
    ]


def test_the_guard_refuses_anything_but_maps_under_content_forms(tmp_path: Path) -> None:
    forms = tmp_path / "content" / "forms"
    forms.mkdir(parents=True)
    general = GENERAL.read_text(encoding="utf-8").replace("status: draft", "status: signed")
    (forms / "muayene.yaml").write_text(general, encoding="utf-8")
    (forms / "bolum_formu.json").write_text("{}", encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == [
        "content/forms/bolum_formu.json: only neutral field maps (.yaml) and a README belong here"
    ]


def test_coverage_names_the_fields_whose_items_the_booth_never_asks() -> None:
    pack = PackRegistry.load(REPO_PACKS).pack("genel")
    never = {item_id for item_id, item in pack.items.items() if item.doctor_completes}
    report = form_maps.coverage(registry().general, pack.items, never)
    # the general pack leaves the blood groups and three obstetric counts to the doctor; fall risk is asked
    # of every adult since pack revision 32 (decision 140, P3)
    assert set(report.unasked) == {"5432_LS", "8319_LS", "4552_LS", "momBlood", "dadBlood"}
    assert form_maps.coverage(registry().general, pack.items).unasked == ()
