from __future__ import annotations

import hashlib
from typing import Any

import pytest
from conftest import FIXTURE_PACKS, load_raw
from pydantic import ValidationError

from onvizit_protocols.compiler import (
    PackCompileError,
    clip_sha256,
    compile_pack,
    load_pack_file,
    normalise_clip_text,
)
from onvizit_protocols.dsl import UNSIGNED_MARKER, PackSpec


def build(raw: dict[str, Any], common: dict[str, Any] | None = None) -> Any:
    spec = PackSpec.model_validate(raw)
    commons = {"common_test": PackSpec.model_validate(common or load_raw("common_test"))}
    return compile_pack(spec, commons)


def item(raw: dict[str, Any], item_id: str) -> dict[str, Any]:
    return next(i for i in raw["items"] if i["id"] == item_id)


def test_fixture_compiles_and_merges_common() -> None:
    pack = build(load_raw("test_kardiyo"))
    assert pack.pack_id == "test_kardiyo"
    assert pack.department_code == "test_kardiyo"
    assert "chief_complaint" in pack.items and "cp_rest_20" in pack.items
    # Common items come first in catalogue order.
    assert pack.item_order[0] == "chief_complaint"
    assert [s.id for s in pack.sections] == ["complaint", "history", "medications", "details"]
    assert pack.red_scripts["s_red_cardiac"].startswith("Lütfen hemen görevliye")


def test_load_pack_file_reads_yaml() -> None:
    spec = load_pack_file(FIXTURE_PACKS / "test_kardiyo.yaml")
    assert spec.pack_id == "test_kardiyo"


def test_hash_is_stable_and_content_sensitive() -> None:
    a = build(load_raw("test_kardiyo"))
    b = build(load_raw("test_kardiyo"))
    assert a.hash == b.hash and len(a.hash) == 64
    raw = load_raw("test_kardiyo")
    item(raw, "palpitations")["text_tr"] = "Kalbiniz hızlı atıyor mu?"
    assert build(raw).hash != a.hash


def test_hash_covers_included_common_pack() -> None:
    common = load_raw("common_test")
    item(common, "allergies")["text_tr"] = "Alerjiniz var mı?"
    assert build(load_raw("test_kardiyo"), common).hash != build(load_raw("test_kardiyo")).hash


def test_clip_hashes_use_normalised_spoken_text() -> None:
    pack = build(load_raw("test_kardiyo"))
    clip = pack.clips["item:cp_rest_20:text"]
    assert clip.text_tr == "Ağrınız dinlenirken 20 dakikadan uzun sürdü mü?"
    assert clip.spoken_tr == "Ağrınız dinlenirken yirmi dakikadan uzun sürdü mü?"
    assert clip.sha256 == hashlib.sha256(clip.spoken_tr.encode("utf-8")).hexdigest()
    assert "red:s_red_cardiac" in pack.clips
    assert "clarify:severe_bleeding" in pack.clips
    assert "item:cp_radiation:option:kol" in pack.clips
    assert "item:cp_rest_20:help" in pack.clips


def test_normalise_clip_text() -> None:
    assert (
        normalise_clip_text("  Ateşiniz   38,5 °C mi?\n")
        == "Ateşiniz otuz sekiz virgül beş derece santigrat mi?"
    )
    assert clip_sha256("a") == hashlib.sha256(b"a").hexdigest()


def test_unsigned_values_lists_every_unsigned_number() -> None:
    pack = build(load_raw("test_kardiyo"))
    paths = {u.path for u in pack.unsigned_values()}
    assert "budget.time_cap_s" in paths
    assert "budget.tier_costs.T2" in paths
    assert "items.exercise_tolerance.cost_s" in paths
    assert "yellow_rules.y_severe_pain.when.all[1].gte" in paths
    assert all(u.pack_id == "test_kardiyo" for u in pack.unsigned_values())


def test_signed_value_is_not_listed() -> None:
    raw = load_raw("test_kardiyo")
    raw["budget"]["time_cap_s"]["signoff"] = {
        "by": "physician-0001",
        "role": "kardiyoloji uzmanı",
        "at": "2026-11-01",
    }
    pack = build(raw)
    assert "budget.time_cap_s" not in {u.path for u in pack.unsigned_values()}


def test_signoff_string_must_be_the_marker() -> None:
    raw = load_raw("test_kardiyo")
    raw["budget"]["time_cap_s"]["signoff"] = "ok by me"
    with pytest.raises(ValidationError):
        PackSpec.model_validate(raw)
    assert "requires clinical sign-off" in UNSIGNED_MARKER


def test_numeric_threshold_requires_signoff_field() -> None:
    raw = load_raw("test_kardiyo")
    raw["yellow_rules"][0]["when"]["all"][1]["gte"] = 7
    with pytest.raises(ValidationError):
        PackSpec.model_validate(raw)


def test_unknown_fields_rejected() -> None:
    raw = load_raw("test_kardiyo")
    item(raw, "palpitations")["colour"] = "red"
    with pytest.raises(ValidationError):
        PackSpec.model_validate(raw)


def test_wrong_dsl_version_rejected() -> None:
    raw = load_raw("test_kardiyo")
    raw["dsl_version"] = 1
    with pytest.raises(ValidationError):
        PackSpec.model_validate(raw)


def test_department_pack_needs_department_budget_and_triage_texts() -> None:
    for key in ("department", "budget", "triage_texts"):
        raw = load_raw("test_kardiyo")
        del raw[key]
        with pytest.raises(ValidationError):
            PackSpec.model_validate(raw)


def test_common_pack_cannot_be_compiled_alone() -> None:
    with pytest.raises(PackCompileError, match="common"):
        compile_pack(PackSpec.model_validate(load_raw("common_test")), {})


def test_missing_include_rejected() -> None:
    raw = load_raw("test_kardiyo")
    raw["includes"] = ["nope"]
    with pytest.raises(PackCompileError, match="include"):
        build(raw)


def test_p14_red_flag_in_multi_select_group_rejected() -> None:
    raw = load_raw("test_kardiyo")
    item(raw, "cp_rest_20")["group_id"] = "g_pain_features"
    with pytest.raises(PackCompileError, match="P14"):
        build(raw)


def test_p14_red_flag_multi_choice_kind_rejected() -> None:
    raw = load_raw("test_kardiyo")
    feat = item(raw, "cp_features")
    feat["red_flag"] = True
    feat["tier"] = "T0"
    feat["group_id"] = None
    with pytest.raises(PackCompileError, match="P14"):
        build(raw)


def test_red_flag_must_be_t0_or_t1_and_not_skippable() -> None:
    raw = load_raw("test_kardiyo")
    item(raw, "cp_rest_20")["tier"] = "T2"
    with pytest.raises(PackCompileError, match="tier"):
        build(raw)
    raw = load_raw("test_kardiyo")
    item(raw, "cp_rest_20")["allow_skip"] = True
    with pytest.raises(PackCompileError, match="skip"):
        build(raw)


def test_precedence_cycle_rejected() -> None:
    raw = load_raw("test_kardiyo")
    raw["precedence"].append({"before": "cp_radiation", "after": "cp_rest_20"})
    with pytest.raises(PackCompileError, match="cycle"):
        build(raw)


def test_precedence_self_loop_rejected() -> None:
    raw = load_raw("test_kardiyo")
    raw["precedence"].append({"before": "palpitations", "after": "palpitations"})
    with pytest.raises(PackCompileError, match="cycle"):
        build(raw)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda r: r["items"].append(dict(item(r, "palpitations"))), "duplicate"),
        (lambda r: item(r, "palpitations").update(section="nowhere"), "section"),
        (lambda r: item(r, "palpitations").update(module="nowhere"), "module"),
        (lambda r: item(r, "palpitations").update(group_id="nowhere"), "group"),
        (lambda r: item(r, "cp_radiation").update(options=[]), "options"),
        (lambda r: item(r, "palpitations").update(options=[{"code": "a", "text_tr": "A"}]), "options"),
        (lambda r: item(r, "cp_radiation")["options"].append({"code": "kol", "text_tr": "Kol"}), "option"),
        (lambda r: item(r, "palpitations").update(unit={"code": "mg", "text_tr": "miligram"}), "unit"),
        (lambda r: r["precedence"].append({"before": "x", "after": "palpitations"}), "precedence"),
        (
            lambda r: r["triggers"].append(
                {"id": "t2", "when": {"item": "palpitations", "eq": "yes"}, "activate_modules": ["nowhere"]}
            ),
            "module",
        ),
        (
            lambda r: r["triggers"].append(
                {"id": "t3", "when": {"item": "palpitations", "eq": "yes"}, "activate_items": ["nowhere"]}
            ),
            "item",
        ),
        (
            lambda r: r["red_rules"].append(
                {"id": "r2", "when": {"item": "palpitations", "eq": "yes"}, "script_id": "nowhere"}
            ),
            "script",
        ),
        (
            lambda r: r["red_rules"].append(
                {"id": "r3", "when": {"item": "nowhere", "eq": "yes"}, "script_id": "s_red_cardiac"}
            ),
            "unknown item",
        ),
        (
            lambda r: r["red_rules"].append(
                {"id": "r4", "when": {"item": "palpitations", "eq": "yess"}, "script_id": "s_red_cardiac"}
            ),
            "value",
        ),
        (
            lambda r: r["red_rules"].append(
                {
                    "id": "r5",
                    "when": {"item": "cp_radiation", "in": ["kol", "bacak"]},
                    "script_id": "s_red_cardiac",
                }
            ),
            "value",
        ),
        (
            lambda r: r["red_rules"].append(
                {
                    "id": "r6",
                    "when": {"item": "cp_features", "contains": "bacak"},
                    "script_id": "s_red_cardiac",
                }
            ),
            "value",
        ),
        (
            lambda r: r["red_rules"].append(
                {
                    "id": "r7",
                    "when": {"item": "palpitations", "contains": "yes"},
                    "script_id": "s_red_cardiac",
                }
            ),
            "contains",
        ),
        (
            lambda r: r["red_rules"].append(
                {
                    "id": "r8",
                    "when": {
                        "item": "palpitations",
                        "gte": {"value": 1, "signoff": "TODO: requires clinical sign-off"},
                    },
                    "script_id": "s_red_cardiac",
                }
            ),
            "numeric",
        ),
        (lambda r: r["clarify_templates"].append({"item_id": "nowhere", "text_tr": "x"}), "clarify"),
        (
            lambda r: r["red_rules"].append(
                {
                    "id": "r_cp_rest",
                    "when": {"item": "palpitations", "eq": "yes"},
                    "script_id": "s_red_cardiac",
                }
            ),
            "duplicate",
        ),
        (lambda r: item(r, "cp_duration_days").update(min=10, max=1), "min"),
        (lambda r: item(r, "cp_duration_days").update(kind="scale", min=None), "scale"),
    ],
)
def test_structural_errors_rejected(mutate: Any, message: str) -> None:
    raw = load_raw("test_kardiyo")
    if "clarify_templates" not in raw:
        raw["clarify_templates"] = []
    mutate(raw)
    with pytest.raises((PackCompileError, ValidationError), match=message):
        build(raw)


def test_common_item_mutation_is_checked_too() -> None:
    common = load_raw("common_test")
    item(common, "severity")["max"] = None
    with pytest.raises((PackCompileError, ValidationError), match="scale"):
        build(load_raw("test_kardiyo"), common)


def test_include_collision_rejected() -> None:
    raw = load_raw("test_kardiyo")
    raw["items"].append(dict(item(load_raw("common_test"), "allergies")))
    with pytest.raises(PackCompileError, match="duplicate"):
        build(raw)


def test_predicate_needs_exactly_one_form() -> None:
    raw = load_raw("test_kardiyo")
    raw["red_rules"][0]["when"] = {"item": "cp_rest_20", "eq": "yes", "ne": "no"}
    with pytest.raises(ValidationError, match="exactly one"):
        PackSpec.model_validate(raw)
    raw["red_rules"][0]["when"] = {"item": "cp_rest_20"}
    with pytest.raises(ValidationError, match="exactly one"):
        PackSpec.model_validate(raw)
    raw["red_rules"][0]["when"] = {
        "all": [{"item": "cp_rest_20", "eq": "yes"}],
        "item": "cp_rest_20",
        "eq": "yes",
    }
    with pytest.raises(ValidationError, match="exactly one"):
        PackSpec.model_validate(raw)
    raw["red_rules"][0]["when"] = {"eq": "yes"}
    with pytest.raises(ValidationError, match="item"):
        PackSpec.model_validate(raw)


def test_unknown_comparison_allowed_on_any_kind() -> None:
    raw = load_raw("test_kardiyo")
    raw["yellow_rules"].append(
        {"id": "y_unknown_days", "when": {"item": "cp_duration_days", "eq": "unknown"}}
    )
    raw["yellow_rules"].append(
        {"id": "y_unknown_text", "when": {"item": "chief_complaint", "in": ["unknown"]}}
    )
    build(raw)
    raw["yellow_rules"].append({"id": "y_bad", "when": {"item": "chief_complaint", "eq": "ağrı"}})
    with pytest.raises(PackCompileError, match="by value"):
        build(raw)


def test_not_and_answered_predicates_compile_and_list_nested_thresholds() -> None:
    raw = load_raw("test_kardiyo")
    raw["yellow_rules"].append(
        {
            "id": "y_not",
            "when": {
                "not": {
                    "all": [
                        {"item": "palpitations", "answered": True},
                        {
                            "item": "severity",
                            "lt": {"value": 2, "signoff": "TODO: requires clinical sign-off"},
                        },
                    ]
                }
            },
        }
    )
    pack = build(raw)
    assert "yellow_rules.y_not.when.not.all[1].lt" in {u.path for u in pack.unsigned_values()}


def test_predicate_and_budget_shape_errors() -> None:
    raw = load_raw("test_kardiyo")
    raw["red_rules"][0]["when"] = {}
    with pytest.raises(ValidationError, match="exactly one form"):
        PackSpec.model_validate(raw)
    raw = load_raw("test_kardiyo")
    del raw["budget"]["tier_costs"]["T2"]
    with pytest.raises(ValidationError, match="tier_costs"):
        PackSpec.model_validate(raw)
