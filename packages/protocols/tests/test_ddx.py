"""DDx scorer prototype (``onvizit_protocols.ddx``, flag ``ONVIZIT_DDX_SCORER``, default off) and the
draft items of content/proposals/ddx-depth (docs/proposals/ddx-depth.md). Nothing here is live: the
drafts are compiled against the signed packs only inside these tests."""

from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_content_packs import FORBIDDEN, INFORMAL

from onvizit_protocols import PackRegistry
from onvizit_protocols.compiler import CompiledPack, compile_pack, load_pack_file
from onvizit_protocols.ddx import (
    ENV_FLAG,
    DdxError,
    DdxModel,
    discrimination,
    enabled,
    fired_features,
    load_model,
    parse_model,
    pick,
    rank,
    relevant_features,
    scores,
    validate_model,
)
from onvizit_protocols.frontier import FrontierInput, compute_frontier

REPO = REPO_PACKS.parent.parent
DRAFTS = REPO / "content" / "proposals" / "ddx-depth"
WEIGHTS = DRAFTS / "ddx_weights.yaml"
DRAFT_PACKS = ("ddx_ehr_core", "ddx_chest_pain", "ddx_headache", "ddx_abdominal_pain", "ddx_obgyn")
#: Department → the draft packs it would include (the tests compose them; content/packs is unchanged).
COMPOSE = {
    "kardiyoloji": ["ddx_ehr_core", "ddx_chest_pain"],
    "noroloji": ["ddx_ehr_core", "ddx_headache"],
    "dahiliye": ["ddx_ehr_core", "ddx_abdominal_pain"],
    "kadin_dogum": ["ddx_ehr_core", "ddx_obgyn"],
}
SET_DEPT = {"chest_pain": "kardiyoloji", "headache": "noroloji", "abdominal_pain": "dahiliye"}
DRAFT_BANNER = "DRAFT, NOT SIGNED OFF"


def _compose(dept: str) -> CompiledPack:
    specs = {p.stem: load_pack_file(p) for p in sorted(REPO_PACKS.glob("*.yaml"))}
    specs.update({name: load_pack_file(DRAFTS / f"{name}.yaml") for name in DRAFT_PACKS})
    commons = {k: v for k, v in specs.items() if v.kind == "common"}
    base = specs[dept]
    spec = base.model_copy(update={"includes": [*base.includes, *COMPOSE[dept]]})
    return compile_pack(spec, commons)


@pytest.fixture(scope="module")
def model() -> DdxModel:
    return load_model(WEIGHTS, allow_draft=True)


@pytest.fixture(scope="module")
def composed() -> dict[str, CompiledPack]:
    return {dept: _compose(dept) for dept in COMPOSE}


def _raw() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(WEIGHTS.read_text(encoding="utf-8"))
    return copy.deepcopy(data)


# --------------------------------------------------------------------------- flag and sign-off


def test_flag_is_off_by_default_and_only_on_enables() -> None:
    assert enabled({}) is False
    assert enabled({ENV_FLAG: ""}) is False
    for value in ("1", "true", "yes", "off", "On please"):
        assert enabled({ENV_FLAG: value}) is False
    assert enabled({ENV_FLAG: "on"}) is True
    assert enabled({ENV_FLAG: " ON "}) is True


def test_draft_weights_are_refused_without_allow_draft() -> None:
    with pytest.raises(DdxError, match="draft"):
        load_model(WEIGHTS)
    data = _raw()
    assert data["status"] == "draft" and data["signoff"] is None


def test_signed_weights_need_a_signoff_record() -> None:
    data = _raw()
    data["status"] = "signed"
    with pytest.raises(DdxError, match="signoff"):
        parse_model(data)
    data["signoff"] = {"by": "x", "role": "clinician"}
    with pytest.raises(DdxError, match="signoff"):
        parse_model(data)
    data["signoff"] = {"by": "reviewer id", "role": "clinician", "at": "2027-01-01"}
    assert parse_model(data).status == "signed"


def test_nothing_in_the_services_imports_the_prototype() -> None:
    for path in (REPO / "services").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "onvizit_protocols.ddx" not in text and "from onvizit_protocols import ddx" not in text, path


# --------------------------------------------------------------------------- drafts are drafts


def test_every_draft_file_says_it_is_not_signed_off() -> None:
    files = sorted(DRAFTS.glob("*.yaml"))
    assert {p.stem for p in files} >= {*DRAFT_PACKS, "ddx_weights", "changes", "ehr_map"}
    for path in files:
        assert DRAFT_BANNER in path.read_text(encoding="utf-8").splitlines()[0], path.name
    assert "TODO" not in "".join(p.read_text(encoding="utf-8") for p in files)


def test_drafts_are_not_live() -> None:
    live = PackRegistry.load(REPO_PACKS)
    draft_items = {i.id for name in DRAFT_PACKS for i in load_pack_file(DRAFTS / f"{name}.yaml").items}
    for d in live.departments():
        assert not draft_items & set(live.pack(d.code).items), d.code


def test_draft_packs_compile_with_the_signed_packs(composed: dict[str, CompiledPack]) -> None:
    for dept, pack in composed.items():
        for name in COMPOSE[dept]:
            assert name in pack.source_pack_ids
        # Draft numbers carry the unsigned marker, never a sign-off record.
        for value in pack.unsigned_values():
            assert value.source_pack_id in DRAFT_PACKS, value


def test_draft_patient_copy_follows_the_authoring_rules(composed: dict[str, CompiledPack]) -> None:
    drafted = {i.id for name in DRAFT_PACKS for i in load_pack_file(DRAFTS / f"{name}.yaml").items}
    for pack in composed.values():
        for key, clip in pack.clips.items():
            item = key.split(":")[1] if key.startswith("item:") else None
            if item not in drafted:
                continue
            text = clip.text_tr
            assert not FORBIDDEN.search(text), (key, text)
            assert not INFORMAL.search(text), (key, text)
            assert text.count("?") <= 1, (key, text)


def test_draft_red_flags_have_rules_scripts_and_unknown_yellows(composed: dict[str, CompiledPack]) -> None:
    for dept, pack in composed.items():
        drafted = {i.id for name in COMPOSE[dept] for i in load_pack_file(DRAFTS / f"{name}.yaml").items}
        flags = {i for i in drafted if pack.items[i].red_flag}
        ruled = {r.when.item for r in pack.red_rules if r.when.item}
        assert flags <= ruled, (dept, flags - ruled)
        unknown_ruled = {
            p.item
            for y in pack.yellow_rules
            for p in ([y.when] + list(y.when.any_ or []))
            if p.item and p.eq == "unknown"
        }
        assert flags <= unknown_ruled, (dept, flags - unknown_ruled)
        for script in pack.red_scripts.values():
            assert "Lütfen hemen görevliye haber verin" in script


def test_draft_weights_reference_only_real_items(model: DdxModel, composed: dict[str, CompiledPack]) -> None:
    for cs in model.sets:
        dept = SET_DEPT[cs.id]
        assert cs.departments == (dept,)
        assert validate_model(model, composed[dept]) == []


def test_validate_model_reports_unknown_items_and_options(composed: dict[str, CompiledPack]) -> None:
    data = _raw()
    data["complaint_sets"][0]["features"][0]["when"] = {"item": "cp_trigger", "in": ["walking"]}
    data["complaint_sets"][0]["features"][1]["when"] = {"item": "no_such_item", "eq": "yes"}
    problems = validate_model(parse_model(data, allow_draft=True), composed["kardiyoloji"])
    assert len(problems) == 2
    assert any("walking" in p for p in problems) and any("no_such_item" in p for p in problems)


# --------------------------------------------------------------------------- parser safety


@pytest.mark.parametrize(
    "when, message",
    [
        ({"not": {"item": "cp_pleuritic", "eq": "yes"}}, "not"),
        ({"item": "cp_pleuritic", "ne": "yes"}, "ne"),
        ({"item": "cp_pleuritic", "answered": False}, "answered"),
        ({"item": "cp_pleuritic", "eq": "unknown"}, "unknown"),
        ({"item": "cp_trigger", "in": ["exertion", "unknown"]}, "unknown"),
        ({"any": [{"item": "cp_pleuritic", "eq": "yes"}, {"not": {"item": "cp_reflux", "eq": "no"}}]}, "not"),
    ],
)
def test_predicates_that_would_count_unasked_as_negative_are_rejected(when: Any, message: str) -> None:
    data = _raw()
    data["complaint_sets"][0]["features"][0]["when"] = when
    with pytest.raises(DdxError, match=message):
        parse_model(data, allow_draft=True)


@pytest.mark.parametrize(
    "patch, message",
    [
        ({"weights": {"no_such_dx": 1.0}}, "unknown differential"),
        ({"weights": {"acs": 4.0}}, "exclusion"),
        ({"weights": {"acs": 7.0}, "basis": "exclusion"}, "max_abs_weight"),
        ({"basis": "guess"}, "basis"),
        ({"staff_label_tr": "Olası kalp krizi"}, "diagnosis"),
        ({"staff_label_tr": "Pericarditis düşündüren ağrı"}, "names the differential"),
        ({"staff_label_tr": "GERD ile uyumlu"}, "names the differential"),
        ({"source": ""}, "source"),
    ],
)
def test_feature_rows_are_validated(patch: dict[str, Any], message: str) -> None:
    data = _raw()
    data["complaint_sets"][0]["features"][0].update(patch)
    with pytest.raises(DdxError, match=message):
        parse_model(data, allow_draft=True)


def test_a_set_needs_a_cant_miss_diagnosis_and_citations() -> None:
    data = _raw()
    for d in data["complaint_sets"][0]["differentials"]:
        d["cant_miss"] = False
    with pytest.raises(DdxError, match="can't-miss"):
        parse_model(data, allow_draft=True)
    data = _raw()
    data["complaint_sets"][0]["sources"] = []
    with pytest.raises(DdxError, match="sources"):
        parse_model(data, allow_draft=True)


def test_staff_label_check_matches_whole_words_only(model: DdxModel) -> None:
    # "pe" (pulmonary embolism id) inside "pembe" is not a diagnosis name.
    labels = [f.staff_label_tr for cs in model.sets for f in cs.features]
    assert any("pembe" in label for label in labels)


# --------------------------------------------------------------------------- scoring


CHEST = {"chest_pain_present": "yes", "age_years": 58, "sex": "erkek"}


def test_no_set_is_active_without_a_confirmed_complaint(model: DdxModel) -> None:
    assert scores(model, {}) == {}
    assert scores(model, {"chest_pain_present": "no", "cp_pleuritic": "yes"}) == {}
    assert scores(model, {"chest_pain_present": "unknown", "cp_pleuritic": "yes"}) == {}
    assert discrimination(model, {}, "cp_pleuritic") == 0.0
    assert set(scores(model, CHEST)) == {"chest_pain"}


def test_features_move_the_differential_in_the_cited_direction(model: DdxModel) -> None:
    base = scores(model, CHEST)["chest_pain"]
    pleuritic = scores(model, {**CHEST, "cp_pleuritic": "yes"})["chest_pain"]
    assert pleuritic["acs"] == pytest.approx(base["acs"] - 1.61)
    assert pleuritic["pericarditis"] > base["pericarditis"]
    exertion = scores(model, {**CHEST, "cp_trigger": "exertion", "cp_relief_rest": "yes"})["chest_pain"]
    assert exertion["stable_angina"] > base["stable_angina"] + 2
    head = scores(model, {"headache_present": "yes", "ha_eye_autonomic": "yes", "ha_duration": "dakikalar"})
    assert head["headache"]["cluster"] > scores(model, {"headache_present": "yes"})["headache"]["cluster"] + 3
    abd = scores(model, {"abdominal_pain": "yes", "abd_location": ["sag_alt"], "abd_migration": "yes"})
    assert abd["abdominal_pain"]["appendicitis"] == pytest.approx(-2.5 + 2.0 + 1.16)


def test_unknown_and_engine_answer_shapes(model: DdxModel) -> None:
    plain = scores(model, {**CHEST, "cp_pleuritic": "yes"})
    engine = scores(
        model,
        {k: {"value": v, "evidence": []} for k, v in {**CHEST, "cp_pleuritic": "yes"}.items()},
    )
    assert plain == engine
    assert scores(model, {**CHEST, "cp_pleuritic": "unknown"}) == scores(model, CHEST)
    assert scores(model, {**CHEST, "cp_pleuritic": "not_understood"}) == scores(model, CHEST)
    assert scores(model, {**CHEST, "cp_character": []}) == scores(model, CHEST)
    assert scores(model, {**CHEST, "cp_pleuritic": None}) == scores(model, CHEST)


def test_a_pertinent_negative_needs_a_confirmed_no(model: DdxModel) -> None:
    ids = {f.id for _, f in fired_features(model, CHEST)}
    assert "cp_f_not_pleuritic" not in ids
    ids = {f.id for _, f in fired_features(model, {**CHEST, "cp_pleuritic": "no"})}
    assert "cp_f_not_pleuritic" in ids


def test_rank_puts_priority_items_first_in_incoming_order(model: DdxModel) -> None:
    candidates = ["allergies", "cp_reflux", "cp_abrupt_tearing", "cp_pleuritic", "syncope", "cp_pleuritic"]
    r = rank(model, candidates, CHEST, priority=frozenset({"syncope", "cp_abrupt_tearing"}))
    assert r.order[:2] == ("cp_abrupt_tearing", "syncope")
    assert r.order[2] == "cp_pleuritic"  # best splitter of the remaining items
    assert r.order[-1] == "allergies"  # reads no feature
    assert len(r.order) == 5
    assert pick(model, candidates, CHEST, priority=frozenset({"syncope", "cp_abrupt_tearing"})) == (
        "cp_abrupt_tearing"
    )
    assert pick(model, candidates, CHEST) == "cp_pleuritic"
    assert set(r.trace()) == {"model", "order", "priority", "scores"}


def test_pick_returns_none_when_nothing_discriminates(model: DdxModel) -> None:
    assert pick(model, [], CHEST) is None
    assert pick(model, ["allergies", "current_medicines"], CHEST) is None
    assert pick(model, ["cp_pleuritic"], {}) is None


def test_relevant_features_never_name_a_diagnosis(model: DdxModel) -> None:
    answers = {
        **CHEST,
        "cp_pleuritic": "yes",
        "cp_positional": "yes",
        "cp_recent_viral": "yes",
        "cp_reflux": "no",
        "cp_radiation": "both_arms",
    }
    rows = relevant_features(model, answers)
    assert {r["feature_id"] for r in rows} >= {"cp_f_pleuritic", "cp_f_positional", "cp_f_rad_both_arms"}
    cs = next(c for c in model.sets if c.id == "chest_pain")
    names = [d.name for d in cs.differentials] + list(cs.ids)
    for row in rows:
        assert set(row) == {"complaint_set", "feature_id", "label_tr", "item_ids", "pertinent_negative"}
        for name in names:
            assert not re.search(rf"\b{re.escape(name)}\b", row["label_tr"], re.I), row
    rows = relevant_features(model, {**CHEST, "cp_pleuritic": "no"})
    assert [r["pertinent_negative"] for r in rows if r["feature_id"] == "cp_f_not_pleuritic"] == [True]


def test_pick_stays_inside_the_real_candidate_slice(
    model: DdxModel, composed: dict[str, CompiledPack]
) -> None:
    pack = composed["kardiyoloji"]
    answers: dict[str, Any] = {
        "chief_complaint": "x",
        "onset": "few_days",
        "severity": 5,
        "age_years": 58,
        "sex": "erkek",
        "allergies": "no",
        "current_medicines": "no",
        "chest_pain_present": "yes",
        "syncope": "no",
        "severe_bleeding": "no",
    }
    red = frozenset(i for i, it in pack.items.items() if it.red_flag)
    for _ in range(12):
        frontier = compute_frontier(
            pack,
            FrontierInput(
                answers=answers,
                skipped=frozenset(),
                planner_added=(),
                elapsed_s=0.0,
                questions_answered=len(answers),
                finish_early=False,
            ),
        )
        slice_ids = list(frontier.candidates or frontier.eligible)
        if not slice_ids:
            break
        chosen = pick(model, slice_ids, answers, priority=red) or slice_ids[0]
        assert chosen in slice_ids
        if red & set(slice_ids):
            assert chosen in red
        item = pack.items[chosen]
        answers[chosen] = (
            "no" if item.kind == "yes_no" else item.options[0].code if item.options else (item.min or 1)
        )
        if item.kind == "multi_choice":
            answers[chosen] = [item.options[0].code]


def test_weights_file_paths_are_the_documented_ones() -> None:
    assert Path(WEIGHTS).is_file()
    assert (REPO / "docs" / "proposals" / "ddx-depth.md").is_file()
