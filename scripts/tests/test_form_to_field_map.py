"""The converter from a raw department form to a neutral field map (scripts/form_to_field_map.py).

The raw form here is made up (fixtures/ornek_bolum_formu.raw.json). The path under test is the documented
one: raw form outside the repository -> converter -> neutral extension -> guard -> builder.

Run: uv run pytest -q -o addopts="" scripts/tests/test_form_to_field_map.py
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from onvizit_protocols import form_map, form_maps

ROOT = Path(__file__).resolve().parents[2]
RAW = Path(__file__).parent / "fixtures" / "ornek_bolum_formu.raw.json"
BASE = ROOT / "packages" / "protocols" / "tests" / "fixtures" / "muayene_map.draft.yaml"
KEYS = [
    "--id-key", "alanKodu", "--label-key", "alanAdi", "--type-key", "tur", "--options-key", "secenekler",
    "--value-key", "deger", "--option-label-key", "etiket", "--children-key", "altAlanlar",
    "--hidden-key", "gizli", "--max-length-key", "enFazla", "--multi-type", "coklu", "--date-type", "tarih",
]  # fmt: skip


def _load(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


TOOL = _load("form_to_field_map", ROOT / "scripts" / "form_to_field_map.py")
GUARD = _load("check_field_map_for_converter", ROOT / "scripts" / "ci" / "check_field_map.py")


def run(
    tmp_path: Path, *extra: str, raw: Path | None = None, out: str = "ornek_bolum.yaml"
) -> tuple[int, Path]:
    outside = tmp_path / "handed-over.json"
    shutil.copy(raw or RAW, outside)
    target = tmp_path / out
    argv = [
        str(outside), "--department", "gogus_hastaliklari", "--version", "muayene-ornek-bolum-1",
        "--base", str(BASE), "--out", str(target), *KEYS, *extra,
    ]  # fmt: skip
    return TOOL.main(argv), target


def test_the_made_up_form_becomes_a_neutral_department_extension(tmp_path: Path, capsys: Any) -> None:
    code, target = run(tmp_path)
    assert code == 0
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    assert {k: data[k] for k in ("version", "status", "extends", "departments")} == {
        "version": "muayene-ornek-bolum-1",
        "status": "draft",
        "extends": "muayene-draft-1",
        "departments": ["gogus_hastaliklari"],
    }
    first, second = data["parts"]
    assert (first["id"], first["label"]) == ("ornekBolumFormu", "Örnek bölüm bulguları")
    assert first["fields"] == [
        {
            "id": "ob_001_TC",
            "label": "Öksürük süresi (hafta)",
            "kind": "text",
            "max_length": 3,
            "fill": "never",
        },
        {
            "id": "ob_002_LS",
            "label": "Balgam",
            "kind": "single",
            "fill": "never",
            "options": [
                {"value": "1", "label": "Yok"},
                {"value": "2", "label": "Renksiz"},
                {"value": "3", "label": "Sarı ya da yeşil"},
            ],
        },
        {
            "id": "ob_003_LM",
            "label": "Solunum belirtileri",
            "kind": "multi",
            "fill": "never",
            "options": [{"value": "1", "label": "Hışıltı"}, {"value": "2", "label": "Gece terlemesi"}],
        },
        {"id": "ob_004_TC", "label": "Son tetkik tarihi", "kind": "date", "fill": "never"},
        {
            "id": "ob_007_LS",
            "label": "Oskültasyon",
            "kind": "single",
            "fill": "never",
            "options": [{"value": "1", "label": "Doğal"}, {"value": "2", "label": "Ral"}],
        },
    ]
    assert second == {
        "id": "ornekEkFormu",
        "label": "Ek bilgiler",
        "fields": [{"id": "oe_001_TC", "label": "Sigara (paket/yıl)", "kind": "text", "fill": "never"}],
    }
    printed = capsys.readouterr().out
    assert "wrote 2 parts, 6 fields, all fill: never (draft)" in printed
    assert "1 x hidden field" in printed and "1 x field the general map already has" in printed
    assert "1 x field without a plain id or a label" in printed
    # counts only: nothing of the form is printed
    assert "Balgam" not in printed and "ornek" not in printed


def test_only_ids_labels_and_option_values_reach_the_file(tmp_path: Path) -> None:
    _, target = run(tmp_path)
    text = target.read_text(encoding="utf-8")
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    for forbidden in (
        "alanKodu",
        "secenekler",
        "olaylar",
        "ornekIslev",
        "ornek-sunucu",
        "Gizli",
        "<b>",
        "formAdi",
    ):
        assert forbidden not in text
    assert raw["olaylar"]["adres"] not in text
    allowed = {"version", "status", "extends", "departments", "parts", "id", "label", "fields", "kind",
               "max_length", "fill", "options", "value"}  # fmt: skip
    keys: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            keys.update(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(yaml.safe_load(text))
    assert keys <= allowed


def test_the_guard_accepts_the_result_and_the_builder_uses_it(tmp_path: Path) -> None:
    """The documented path end to end: the converted file beside the general map, checked by the guard,
    loaded by the registry, selected for its department and used by the builder; a person then gives a
    field its source and it is filled."""
    forms = tmp_path / "content" / "forms"
    forms.mkdir(parents=True)
    general = BASE.read_text(encoding="utf-8").replace("status: draft", "status: signed")
    (forms / "muayene.yaml").write_text(general, encoding="utf-8")
    code, made = run(tmp_path, out="content/forms/gogus_hastaliklari.yaml")
    assert code == 0
    assert GUARD.check_maps(tmp_path) == [
        "content/forms/gogus_hastaliklari.yaml: a map under content/forms must be signed"
    ]
    assert GUARD.scan_files(tmp_path, ["content/forms/gogus_hastaliklari.yaml"]) == []
    # sign-off: a person names the booth item of a field the booth may fill, and the status
    data = yaml.safe_load(made.read_text(encoding="utf-8")) | {"status": "signed"}
    sputum = data["parts"][0]["fields"][1]
    sputum["fill"] = "always"
    sputum["source"] = {
        "rule": "choice",
        "item": "sputum",
        "values": {"none": "1", "clear": "2", "coloured": "3"},
    }
    made.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert GUARD.check_maps(tmp_path) == []
    maps = form_maps.FormMapRegistry.load(forms)
    chest = maps.select("gogus_hastaliklari")
    assert chest.version == "muayene-ornek-bolum-1" and maps.select("kardiyoloji") is maps.general
    built = form_map.build_form({"sputum": "coloured"}, visit_date=date(2026, 12, 19), field_map=chest)
    assert built.content["ornekBolumFormu"] == {
        "ob_001_TC": "",
        "ob_002_LS": "3",
        "ob_003_LM": [],
        "ob_004_TC": "",
        "ob_007_LS": "",
    }
    assert form_map.validate(built.content, chest) == []
    untouched = form_map.build_form(
        {"sputum": "coloured"}, visit_date=date(2026, 12, 19), field_map=maps.general
    )
    assert "ornekBolumFormu" not in untouched.content


def test_the_raw_form_is_not_read_from_inside_the_repository(tmp_path: Path, capsys: Any) -> None:
    argv = [
        str(RAW),
        "--department",
        "x",
        "--version",
        "v-1",
        "--base",
        str(BASE),
        "--out",
        str(tmp_path / "x.yaml"),
    ]
    assert TOOL.main([*argv, *KEYS]) == 2
    assert "outside the repository" in capsys.readouterr().err
    assert not (tmp_path / "x.yaml").exists()


@pytest.mark.parametrize(
    ("raw", "extra", "out", "needle"),
    [
        ({"bolumler": []}, [], "x.yaml", "no part with fields"),
        ("not json {", [], "x.yaml", "cannot be read"),
        (None, [], "x.json", "is a .yaml field map"),
        (None, ["--department", "Göğüs"], "x.yaml", "not a neutral map"),
        (
            {
                "b": [
                    {
                        "alanKodu": "p1",
                        "altAlanlar": [{"alanKodu": "f1", "alanAdi": "bkz. www.ornek.invalid"}],
                    }
                ]
            },
            [],
            "x.yaml",
            "not a neutral map",
        ),
    ],
)
def test_a_form_that_cannot_become_a_neutral_map_writes_nothing(
    tmp_path: Path, capsys: Any, raw: Any, extra: list[str], out: str, needle: str
) -> None:
    source = None
    if raw is not None:
        source = tmp_path / "given.json"
        source.write_text(raw if isinstance(raw, str) else json.dumps(raw), encoding="utf-8")
    code, target = run(tmp_path, *extra, raw=source, out=out)
    assert code == 2 and not target.exists()
    err = capsys.readouterr().err
    assert needle in err and "ornek.invalid" not in err


def test_the_result_is_refused_when_a_raw_form_marker_survives(tmp_path: Path, monkeypatch: Any) -> None:
    base = form_map.load(BASE)
    data = {"version": "v-1", "status": "draft", "extends": base.version, "departments": ["x"], "parts": []}
    assert TOOL.render(data, base).startswith("# DRAFT department map")
    monkeypatch.setattr(
        TOOL, "_guard", lambda name: type("G", (), {"scan_text": staticmethod(lambda t: ["m"])})
    )
    with pytest.raises(TOOL.ConversionError, match="marker of the raw form"):
        TOOL.render(data, base)
    with pytest.raises(TOOL.ConversionError, match="names no department"):
        TOOL.render(
            {k: v for k, v in data.items() if k not in ("extends", "departments")}
            | yaml.safe_load(BASE.read_text("utf-8")),
            base,
        )


def test_the_made_up_fixture_is_not_taken_for_a_raw_form_by_the_guards() -> None:
    relative = RAW.relative_to(ROOT).as_posix()
    assert GUARD.scan_files(ROOT, [relative]) == []
    raw_guard = GUARD.raw_guard()
    assert [f for f in raw_guard.scan(ROOT, raw_guard.SHIPPED) if f.path == relative] == []


def test_the_report_says_which_map_a_department_uses_and_what_it_cannot_reach(capsys: Any) -> None:
    tool = _load("form_map_report", ROOT / "scripts" / "form_map_report.py")
    fixtures = ["--forms", str(BASE.parent), "--pattern", "muayene_map*.yaml"]
    assert tool.main(fixtures) == 2  # drafts are not loaded unless asked
    assert "signed" in capsys.readouterr().err
    assert tool.main([*fixtures, "--drafts"]) == 0
    out = capsys.readouterr().out
    assert "gogus_hastaliklari: muayene-gogus-ornek-1 (own map);" in out
    assert "kardiyoloji: muayene-draft-1 (general map);" in out
    child = next(line for line in out.splitlines() if line.startswith("pediatri:"))
    assert "0 fields out of reach" not in child
    assert tool.main([*fixtures, "--drafts", "--department", "pediatri", "--items"]) == 0
    listed = capsys.readouterr().out
    assert "  fields out of reach: " in listed and "633_LS" in listed and "  text only: " in listed
    assert tool.main([*fixtures, "--drafts", "--department", "yok"]) == 2
    capsys.readouterr()
    assert tool.main([*fixtures, "--drafts", "--schema", "gogus_hastaliklari"]) == 0
    schema = json.loads(capsys.readouterr().out)
    assert "ornekGogusFormu" in schema["properties"]


def test_the_owners_department_forms_export_converts_one_service_to_a_whole_draft_map(tmp_path: Path) -> None:
    export = ROOT / "packages" / "protocols" / "tests" / "fixtures" / "ehr" / "departments_export.sample.json"
    outside = tmp_path / "export.json"
    shutil.copy(export, outside)
    target = tmp_path / "kardiyoloji.yaml"
    base = ROOT / "content" / "forms" / "muayene.yaml"
    argv = [
        str(outside),
        "--service",
        "33",
        "--department",
        "kardiyoloji",
        "--version",
        "muayene-kardiyoloji-1",
    ]
    assert TOOL.main([*argv, "--base", str(base), "--out", str(target)]) == 0
    found = form_maps.read(target.read_text(encoding="utf-8"))
    assert (
        isinstance(found, form_map.FieldMap)
        and found.status == "draft"
        and found.departments == ["kardiyoloji"]
    )
    assert found.diagnosis.kind == "list" and "ornekSoygecmis" in {f.id for f in found.fields()}
    assert "his.example.invalid" not in target.read_text(encoding="utf-8")
    assert TOOL.main([*argv[:2], "99", *argv[3:], "--base", str(base), "--out", str(target)]) == 2
