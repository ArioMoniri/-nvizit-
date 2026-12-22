"""The on-prem contracts document and its JSON Schemas must agree (RB-02).

Every ```json block in docs/contracts/onprem-v1.md is preceded by a marker line
``<!-- example: <schema file> -->`` and must validate against that schema in docs/contracts/schemas/.
The document is the single place where these shapes are defined, so a drifting example fails here.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[3]
DOC = ROOT / "docs" / "contracts" / "onprem-v1.md"
SCHEMA_DIR = DOC.parent / "schemas"
CONTENT = "previsit-content.schema.json"

_TAGGED = re.compile(
    r"<!-- example: (?P<schema>[a-z0-9.-]+\.schema\.json) -->\n```json\n(?P<body>.*?)\n```", re.S
)
_ANY_JSON_BLOCK = re.compile(r"^```json$", re.M)
_SETTINGS_ROW = re.compile(r"^\| `(?P<key>[a-z0-9_.]+)` \|(?P<rest>.*)\|$", re.M)


def _doc() -> str:
    return DOC.read_text(encoding="utf-8")


def _schemas() -> dict[str, dict[str, Any]]:
    return {
        p.name: json.loads(p.read_text(encoding="utf-8")) for p in sorted(SCHEMA_DIR.glob("*.schema.json"))
    }


def _examples() -> list[tuple[str, str]]:
    return [(m["schema"], m["body"]) for m in _TAGGED.finditer(_doc())]


def _validator(name: str) -> Draft202012Validator:
    schemas = _schemas()
    registry = Registry().with_resources((s["$id"], Resource.from_contents(s)) for s in schemas.values())
    return Draft202012Validator(schemas[name], registry=registry, format_checker=FormatChecker())


def _example(name: str) -> Any:
    bodies = [json.loads(body) for schema, body in _examples() if schema == name]
    assert bodies, f"no example for {name}"
    return bodies[0]


def _section(title: str) -> str:
    """Text of the level-2 section whose heading contains `title`."""
    parts = re.split(r"^## ", _doc(), flags=re.M)
    found = [p for p in parts if p.split("\n", 1)[0].find(title) >= 0]
    assert len(found) == 1, f"expected one section titled {title!r}, found {len(found)}"
    return found[0]


def test_document_and_schemas_exist() -> None:
    assert DOC.is_file()
    assert _schemas(), "no schema files"


def test_every_json_block_is_tagged_with_a_schema() -> None:
    assert len(_examples()) == len(_ANY_JSON_BLOCK.findall(_doc()))
    assert len(_examples()) >= 12


def test_schemas_are_valid_and_self_identified() -> None:
    for name, schema in _schemas().items():
        Draft202012Validator.check_schema(schema)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["$id"] == f"https://onvizit.invalid/contracts/onprem-v1/{name}"
        assert schema.get("title"), name


def test_every_schema_has_an_example_in_the_document() -> None:
    used = {schema for schema, _ in _examples()}
    assert used == set(_schemas())


def test_examples_validate_against_their_schemas() -> None:
    for schema, body in _examples():
        errors = sorted(_validator(schema).iter_errors(json.loads(body)), key=lambda e: list(e.path))
        # Paths only: an example value never goes into test output.
        assert not errors, f"{schema}: " + "; ".join(
            "/".join(map(str, e.path)) + " " + e.validator for e in errors
        )


# --- the schemas reject what the contract forbids ---------------------------------------------------


def _invalid(name: str, mutate: Any) -> bool:
    doc = copy.deepcopy(_example(name))
    mutate(doc)
    return not _validator(name).is_valid(doc)


def test_content_rejects_unknown_field_id() -> None:
    assert _invalid(CONTENT, lambda d: d["ExaminationNoteForm"].update({"1_XX": "1"}))


def test_content_rejects_option_value_outside_the_list() -> None:
    assert _invalid(CONTENT, lambda d: d["ExaminationNoteForm"].update({"633_LS": "3"}))
    assert _invalid(CONTENT, lambda d: d["frmnewcomplaint"].update({"chkTime": "D"}))
    assert _invalid(CONTENT, lambda d: d["ExaminationNoteForm"].update({"4231_LM": ["13"]}))


def test_content_rejects_a_value_in_a_never_fill_field() -> None:
    assert _invalid(CONTENT, lambda d: d["ExaminationNoteForm"].update({"337_TC": "x"}))
    assert _invalid(CONTENT, lambda d: d["ExaminationNoteForm"].update({"174_TC": "80"}))


def test_content_rejects_a_filled_diagnosis_row() -> None:
    row = {"icd10": {"code": "R07.4", "title": "t"}}
    assert _invalid(CONTENT, lambda d: d["diagnosisPopup_TaniEkle"]["rows"].append(row))


def test_content_rejects_a_bad_date_format() -> None:
    assert _invalid(CONTENT, lambda d: d["frmnewcomplaint"].update({"dtStartTime": "2026-12-16"}))


def test_red_has_no_levels() -> None:
    assert _invalid(CONTENT, lambda d: d["_onvizit"]["red"].update({"value": "RED"}))
    assert _invalid(CONTENT, lambda d: d["_onvizit"]["red"].update({"level": "yellow"}))


def test_icd_item_needs_a_code_and_carries_no_confidence() -> None:
    name = "icd-suggestions.schema.json"
    assert _invalid(name, lambda d: d["items"][0].update({"icd10": None, "icd11": None}))
    assert _invalid(name, lambda d: d["items"][0].update({"confidence": 0.8}))
    assert _invalid(name, lambda d: d.update({"kind": "diagnosis"}))
    assert _invalid(name, lambda d: d["items"].extend([d["items"][0]] * 6))


def test_an_icd11_code_travels_with_its_who_uri_and_icd10_may_be_absent() -> None:
    name = "icd-suggestions.schema.json"
    assert _invalid(name, lambda d: d["items"][0]["icd11"].pop("uri"))
    assert _invalid(name, lambda d: d["items"][0]["icd11"].update({"uri": "http://127.0.0.1/icd/1"}))
    assert _invalid(name, lambda d: d["tables"].pop("icd11"))
    # ICD-11 only (no ICD-10 list imported yet): one code per item, never paired.
    doc = copy.deepcopy(_example(name))
    doc["tables"].pop("icd10")
    doc["items"] = [doc["items"][0] | {"icd10": None, "mapped": False}]
    assert _validator(name).is_valid(doc)


def test_lookup_response_needs_an_appointment_id() -> None:
    name = "appointment-lookup-response.schema.json"
    assert _invalid(name, lambda d: d["appointments"][0].pop("appointment_id"))


def test_booth_lookup_response_never_carries_the_tc_or_a_row_id() -> None:
    name = "booth-lookup-response.schema.json"
    assert _invalid(name, lambda d: d.update({"tc": "00000000000"}))
    assert _invalid(name, lambda d: d["appointments"][0].update({"previsit_id": "x"}))


def test_model_request_has_no_extra_required_fields() -> None:
    v = _validator("model-request.schema.json")
    assert v.is_valid({"model": "m", "instructions": "i", "input": "q"})
    assert not v.is_valid({"model": "m", "instructions": "i"})


def test_tts_request_has_no_rate() -> None:
    assert _invalid("tts-request.schema.json", lambda d: d.update({"rate": 1.2}))


# --- runtime settings ---------------------------------------------------------------------------------


def _settings_rows() -> dict[str, list[str]]:
    rows: dict[str, list[str]] = {}
    for m in _SETTINGS_ROW.finditer(_section("Runtime settings")):
        assert m["key"] not in rows, f"duplicate settings key {m['key']}"
        rows[m["key"]] = [c.strip() for c in m["rest"].split("|")]
    return rows


def test_settings_table_schema_and_example_list_the_same_keys() -> None:
    rows = _settings_rows()
    schema = _schemas()["runtime-settings.schema.json"]
    example = _example("runtime-settings.schema.json")
    assert set(rows) == set(schema["properties"]) == set(example)
    assert schema["additionalProperties"] is False
    assert len(rows) >= 40


def test_every_settings_key_names_type_bounds_default_and_page() -> None:
    for key, cells in _settings_rows().items():
        assert len(cells) == 5, key
        assert all(cells), f"{key}: empty cell"


def test_settings_defaults_in_the_table_match_the_example() -> None:
    example = _example("runtime-settings.schema.json")
    for key, cells in _settings_rows().items():
        assert json.loads(cells[2].strip("`")) == example[key], key


def test_speaking_rate_default_and_parallel_ceiling() -> None:
    example = _example("runtime-settings.schema.json")
    schema = _schemas()["runtime-settings.schema.json"]["properties"]
    assert example["voice.rate_default"] == 1.2
    assert example["voice.rate_min"] < 1.2 < example["voice.rate_max"]
    assert schema["model.max_parallel"]["maximum"] == 256
    assert schema["model.max_parallel"]["minimum"] == 1


def test_no_secret_is_a_setting() -> None:
    assert not [k for k in _settings_rows() if re.search(r"password|api_key|secret|token", k)]


# --- nothing pod-specific or personal is committed --------------------------------------------------------


def _committed_text() -> str:
    return _doc() + "".join(p.read_text(encoding="utf-8") for p in sorted(SCHEMA_DIR.glob("*.json")))


def test_only_loopback_addresses() -> None:
    text = _committed_text()
    ips = set(re.findall(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text))
    assert ips <= {"127.0.0.1", "0.0.0.0"}, "an address other than loopback is committed"  # noqa: S104
    hosts = set(re.findall(r"https?://([^/:\s\"`]+)", text))
    # WHO's own addresses: the URI every ICD-11 code carries and the citation shown with it (section 11).
    who = {"id.who.int", "icd.who.int", r"id\\.who\\.int"}
    # "localhost" is loopback too: the kiosk tunnel opens the booth at http://localhost:8080 (kiosk-access.md).
    assert hosts <= {"127.0.0.1", "localhost", "<pod-ip>", "json-schema.org", "onvizit.invalid"} | who
    assert "http://127.0.0.1:8790/v1/responses" in text


def test_no_identity_number_and_no_raw_form_strings() -> None:
    text = _committed_text()
    assert set(re.findall(r"(?<!\d)\d{11}(?!\d)", text)) <= {"00000000000"}
    for needle in (".com.tr", "/CM/", "iCheck", "bootstrapSwitch", "getElementById", "selector"):
        assert needle not in text, "raw form extract text is committed"
