"""DDx scorer (``onvizit_protocols.ddx``), signed and on (pack revision 11, content/packs/SIGNOFF.md), and
the signed ddx-depth content (content/ddx/weights.yaml, content/packs/ddx_*.yaml). The scorer only picks
the next question: nothing derived from the differential is shown, returned, logged or measured (owner
decision of 2026-12-12)."""

from __future__ import annotations

import copy
import dataclasses
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_content_packs import FORBIDDEN, INFORMAL

from onvizit_protocols import PackRegistry, ddx
from onvizit_protocols.compiler import CompiledPack, load_pack_file
from onvizit_protocols.ddx import (
    ENV_FLAG,
    DdxError,
    DdxModel,
    choose,
    complaint_active,
    discrimination,
    enabled,
    fired_features,
    load_model,
    parse_model,
    pick,
    rank,
    scores,
    validate_model,
)
from onvizit_protocols.frontier import FrontierInput, compute_frontier

REPO = REPO_PACKS.parent.parent
WEIGHTS = REPO / "content" / "ddx" / "weights.yaml"
DDX_PACKS = ("ddx_chest_pain", "ddx_headache", "ddx_abdominal_pain", "ddx_obgyn")
#: The complaint sets every adult department includes (owner decision 2026-12-12, "follow the complaint").
COMPLAINT_PACKS = ["ddx_chest_pain", "ddx_headache", "ddx_abdominal_pain"]
#: Department → the ddx packs it includes (revision 11).
INCLUDES = {
    "kardiyoloji": COMPLAINT_PACKS,
    "noroloji": COMPLAINT_PACKS,
    "dahiliye": COMPLAINT_PACKS,
    "gastroenteroloji": COMPLAINT_PACKS,
    "genel_cerrahi": COMPLAINT_PACKS,
    "beyin_cerrahisi": COMPLAINT_PACKS,
    "kadin_dogum": [*COMPLAINT_PACKS, "ddx_obgyn"],
}
#: Where each complaint item is asked always (tier_overrides ask_always); elsewhere only recorded.
HOME = {
    "chest_pain_present": {"kardiyoloji"},
    "headache_present": {"noroloji"},
    "abdominal_pain": {"dahiliye", "gastroenteroloji", "genel_cerrahi"},
}
SET_DEPTS = {
    "chest_pain": ("kardiyoloji",),
    "headache": ("noroloji", "beyin_cerrahisi"),
    "abdominal_pain": ("dahiliye", "gastroenteroloji", "genel_cerrahi"),
}


@pytest.fixture(scope="module")
def model() -> DdxModel:
    return load_model(WEIGHTS)


@pytest.fixture(scope="module")
def registry() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def composed(registry: PackRegistry) -> dict[str, CompiledPack]:
    return {dept: registry.pack(dept) for dept in INCLUDES}


def _raw() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(WEIGHTS.read_text(encoding="utf-8"))
    return copy.deepcopy(data)


# --------------------------------------------------------------------------- flag and sign-off


def test_flag_is_on_by_default_and_only_off_disables() -> None:
    assert enabled({}) is True
    assert enabled({ENV_FLAG: ""}) is True
    for value in ("1", "true", "on", "yes", "On please"):
        assert enabled({ENV_FLAG: value}) is True
    assert enabled({ENV_FLAG: "off"}) is False
    assert enabled({ENV_FLAG: " OFF "}) is False


def test_the_weights_are_signed_with_a_record_and_a_hash(model: DdxModel) -> None:
    assert model.status == "signed"
    # Revision 12; signed again in revision 23 (extra O-3).
    assert model.signoff is not None and model.signoff["at"] == "2026-12-19"
    assert model.signoff["by"] == "Vivax Teknoloji" and model.signoff["role"] == "clinician"
    assert len(model.sha256) == 64
    assert load_model(WEIGHTS).sha256 == model.sha256  # P15: the same file, the same hash


def test_draft_weights_are_refused_without_allow_draft() -> None:
    data = _raw()
    data["status"], data["signoff"] = "draft", None
    with pytest.raises(DdxError, match="draft"):
        parse_model(data)
    assert parse_model(data, allow_draft=True).status == "draft"


def test_signed_weights_need_a_signoff_record_and_signed_numbers() -> None:
    data = _raw()
    data["signoff"] = {"by": "x", "role": "clinician"}
    with pytest.raises(DdxError, match="signoff"):
        parse_model(data)
    data = _raw()
    age = data["complaint_sets"][0]["features"][-2]
    assert age["id"] == "cp_f_age_under_40"
    age["when"]["lt"]["signoff"] = "draft, not signed off: requires clinical sign-off"
    with pytest.raises(DdxError, match="unsigned"):
        parse_model(data)


def test_no_staff_label_path_exists(model: DdxModel) -> None:
    """Owner decision 2026-12-12: no "features relevant to the differential" list anywhere."""
    assert not hasattr(ddx, "relevant_features")
    assert not hasattr(ddx.Ranking, "trace")
    assert all("staff_label_tr" not in f.__dataclass_fields__ for f in [ddx.Feature])
    assert "staff_label" not in WEIGHTS.read_text(encoding="utf-8")
    for key in ("staff_label_tr", "label_tr"):
        data = _raw()
        data["complaint_sets"][0]["features"][0][key] = "Ağrı eforla geliyor"
        with pytest.raises(DdxError, match="not allowed"):
            parse_model(data)


def test_the_booth_wires_the_scorer_and_records_only_model_and_hash() -> None:
    service = (REPO / "services" / "api" / "src" / "onvizit_api" / "booth_service.py").read_text("utf-8")
    assert "ddx.choose(" in service
    assert '"weights_sha256": self.s.ddx.model.sha256' in service
    for leak in ("ddx.scores(", "fired_features(", "discrimination(", "ddx.rank("):
        assert leak not in service, leak


# --------------------------------------------------------------------------- signed content


def test_no_draft_is_left_and_nothing_says_draft() -> None:
    assert not (REPO / "content" / "proposals" / "ddx-depth").exists()
    for path in [WEIGHTS, REPO / "content" / "ddx" / "ehr_map.yaml"] + [
        REPO_PACKS / f"{name}.yaml" for name in DDX_PACKS
    ]:
        text = path.read_text(encoding="utf-8")
        assert "DRAFT" not in text and "requires clinical sign-off" not in text, path.name
        assert "TODO" not in text


def test_departments_include_the_signed_ddx_packs(composed: dict[str, CompiledPack]) -> None:
    for dept, pack in composed.items():
        for name in INCLUDES[dept]:
            assert name in pack.source_pack_ids, dept
        assert pack.unsigned_values() == [], dept


def test_ddx_patient_copy_follows_the_authoring_rules(composed: dict[str, CompiledPack]) -> None:
    drafted = {i.id for name in DDX_PACKS for i in load_pack_file(REPO_PACKS / f"{name}.yaml").items}
    for pack in composed.values():
        for key, clip in pack.clips.items():
            item = key.split(":")[1] if key.startswith("item:") else None
            if item not in drafted:
                continue
            text = clip.text_tr
            assert not FORBIDDEN.search(text), (key, text)
            assert not INFORMAL.search(text), (key, text)
            assert text.count("?") <= 1, (key, text)


def test_new_red_flags_have_rules_scripts_and_unknown_yellows(composed: dict[str, CompiledPack]) -> None:
    for dept, pack in composed.items():
        drafted = {i.id for name in INCLUDES[dept] for i in load_pack_file(REPO_PACKS / f"{name}.yaml").items}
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
            assert "Görevliye haber verildi." in script  # pack revision 13 (sim review r12 M10)
    assert {"cp_abrupt_tearing", "ha_thunderclap", "ha_fever_stiff_neck", "abd_faint"} <= {
        i for p in composed.values() for i, it in p.items.items() if it.red_flag
    }


def test_weights_fit_every_department_they_name(model: DdxModel, registry: PackRegistry) -> None:
    for cs in model.sets:
        assert cs.departments == SET_DEPTS[cs.id]
        for dept in cs.departments:
            pack = registry.pack(dept)
            assert validate_model(model, pack, [cs.id], strict=False) == [], dept
        # The department the set was written for asks every item it reads.
        assert validate_model(model, registry.pack(cs.departments[0]), [cs.id]) == []


def test_validate_model_reports_unknown_items_and_options(composed: dict[str, CompiledPack]) -> None:
    data = _raw()
    data["complaint_sets"][0]["features"][0]["when"] = {"item": "cp_trigger", "in": ["walking"]}
    data["complaint_sets"][0]["features"][1]["when"] = {"item": "no_such_item", "eq": "yes"}
    problems = validate_model(parse_model(data), composed["kardiyoloji"], ["chest_pain"])
    assert len(problems) == 2
    assert any("walking" in p for p in problems) and any("no_such_item" in p for p in problems)
    lenient = validate_model(parse_model(data), composed["kardiyoloji"], ["chest_pain"], strict=False)
    assert len(lenient) == 1 and "walking" in lenient[0]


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
        parse_model(data)


@pytest.mark.parametrize(
    "patch, message",
    [
        ({"weights": {"no_such_dx": 1.0}}, "unknown differential"),
        ({"weights": {"acs": 4.0}}, "exclusion"),
        ({"weights": {"acs": 7.0}, "basis": "exclusion"}, "max_abs_weight"),
        ({"basis": "guess"}, "basis"),
        ({"staff_label_tr": "Olası kalp krizi"}, "not allowed"),
        ({"source": ""}, "source"),
    ],
)
def test_feature_rows_are_validated(patch: dict[str, Any], message: str) -> None:
    data = _raw()
    data["complaint_sets"][0]["features"][0].update(patch)
    with pytest.raises(DdxError, match=message):
        parse_model(data)


def test_a_set_needs_a_cant_miss_diagnosis_and_citations() -> None:
    data = _raw()
    for d in data["complaint_sets"][0]["differentials"]:
        d["cant_miss"] = False
    with pytest.raises(DdxError, match="can't-miss"):
        parse_model(data)
    data = _raw()
    data["complaint_sets"][0]["sources"] = []
    with pytest.raises(DdxError, match="sources"):
        parse_model(data)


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


def test_pick_returns_none_when_nothing_discriminates(model: DdxModel) -> None:
    assert pick(model, [], CHEST) is None
    assert pick(model, ["allergies", "current_medicines"], CHEST) is None
    assert pick(model, ["cp_pleuritic"], {}) is None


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
    assert ddx.default_weights_path(REPO / "content") == WEIGHTS and WEIGHTS.is_file()
    assert (REPO / "docs" / "proposals" / "ddx-depth.md").is_file()


# --------------------------------------------------------------------------- the booth's lane


@dataclasses.dataclass
class _State:
    answers: dict[str, Any]
    eligible: list[str]
    candidates: list[str]
    pending_confirmations: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    screen: str = "question"


def _state(answers: dict[str, Any], slice_ids: list[str], pending: list[str] = ()) -> _State:  # type: ignore[assignment]
    return _State(
        answers={k: {"value": v} for k, v in answers.items()},
        eligible=list(slice_ids),
        candidates=list(slice_ids),
        pending_confirmations=[{"item_id": i, "value": "yes"} for i in pending],
    )


def test_choose_needs_a_confirmed_complaint_of_this_department(
    model: DdxModel, composed: dict[str, CompiledPack]
) -> None:
    pack = composed["kardiyoloji"]
    slice_ids = ["cp_pleuritic", "cp_onset_speed", "cp_haemoptysis"]
    assert choose(model, pack, _state({}, slice_ids)) is None
    assert choose(model, pack, _state({"chest_pain_present": "unknown"}, slice_ids)) is None
    # A told chest pain still waiting for its check does not open the set (P2).
    told = _state({}, slice_ids, pending=["chest_pain_present"])
    assert choose(model, pack, told) is None and not complaint_active(model, pack, told)
    assert choose(model, pack, _state(CHEST, slice_ids)) in slice_ids
    # The headache set does not act in kardiyoloji.
    assert choose(model, composed["noroloji"], _state(CHEST, ["headache_side"])) is None
    off = _state(CHEST, slice_ids)
    off.screen = "confirm"
    assert choose(model, pack, off) is None


def test_choose_yields_to_red_flags_rule_inputs_and_unchecked_facts(
    model: DdxModel, composed: dict[str, CompiledPack]
) -> None:
    pack = composed["kardiyoloji"]
    for blocker in ("cp_abrupt_tearing", "syncope", "cp_breathless"):
        assert choose(model, pack, _state(CHEST, ["cp_pleuritic", blocker])) is None, blocker
    # A T1 input of a RED rule waits for the targeted question until the rule is half armed: once
    # cp_breathless is "yes", pain_present (r_cp_breathless) comes first (P6, P10).
    assert choose(model, pack, _state(CHEST, ["cp_pleuritic", "pain_present"])) == "cp_pleuritic"
    armed = _state({**CHEST, "cp_breathless": "yes"}, ["cp_pleuritic", "pain_present"])
    assert choose(model, pack, armed) is None
    assert choose(model, pack, _state(CHEST, ["cp_pleuritic", "cp_reflux"], pending=["cp_reflux"])) is None


def test_choose_crosses_tiers(model: DdxModel, composed: dict[str, CompiledPack]) -> None:
    """Owner decision 2026-12-12: the signed items are a question bank; tiers set the budget (P8), not
    the order. cp_positional (T2) splits the differential more than previous_surgery (T1) reads it."""
    pack = composed["kardiyoloji"]
    assert pack.items["cp_positional"].tier == "T2" and pack.items["previous_surgery"].tier == "T1"
    assert choose(model, pack, _state(CHEST, ["previous_surgery", "cp_positional"])) == "cp_positional"


def test_sets_follow_the_complaint_into_every_adult_department(
    model: DdxModel, registry: PackRegistry
) -> None:
    for d in registry.departments():
        pack = registry.pack(d.code)
        if d.code == "pediatri":
            assert "headache_present" not in pack.items  # the child core has no adult complaint sets
            continue
        for name in COMPLAINT_PACKS:
            assert name in pack.source_pack_ids, d.code
        for item, home in HOME.items():
            assert (pack.items[item].module is None) == (d.code in home), (d.code, item)
        assert {cs.id for cs in ddx.sets_for(model, pack).sets} == {
            "chest_pain",
            "headache",
            "abdominal_pain",
        }
        assert validate_model(model, pack, strict=False) == [], d.code
    head = registry.pack("beyin_cerrahisi")
    assert choose(model, head, _state({"headache_present": "yes"}, ["ha_duration", "previous_surgery"])) == (
        "ha_duration"
    )


def test_choose_moves_with_each_confirmed_answer(model: DdxModel, composed: dict[str, CompiledPack]) -> None:
    pack = composed["kardiyoloji"]
    slice_ids = ["cp_pleuritic", "cp_onset_speed", "cp_one_leg_swelling", "cp_haemoptysis"]
    first = choose(model, pack, _state(CHEST, slice_ids))
    assert first in slice_ids
    after = choose(model, pack, _state({**CHEST, first: "yes"}, [i for i in slice_ids if i != first]))
    assert after in slice_ids and after != first
    # The same answers give the same pick (P15).
    assert choose(model, pack, _state(CHEST, slice_ids)) == first
