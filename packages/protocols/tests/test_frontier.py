from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.frontier import (
    FrontierInput,
    active_modules,
    apply_plan,
    apply_rank,
    arank_with_deadline,
    compute_frontier,
    rank_with_deadline,
    static_order,
)


def fi(**kw: Any) -> FrontierInput:
    base: dict[str, Any] = {
        "answers": {},
        "skipped": frozenset(),
        "planner_added": (),
        "elapsed_s": 0.0,
        "questions_answered": 0,
        "finish_early": False,
    }
    base.update(kw)
    return FrontierInput(**base)


@pytest.fixture
def pack(registry: PackRegistry) -> Any:
    return registry.pack("test_kardiyo")


CORE = ["chief_complaint", "severity", "sex", "allergies", "severe_bleeding", "chest_pain_present"]


def test_initial_frontier_is_core_items_in_static_order(pack: Any) -> None:
    f = compute_frontier(pack, fi())
    # T0 red flags first, then T0 in catalogue order, then T1, then T2.
    assert f.eligible == (
        "severe_bleeding",
        *[i for i in CORE if i != "severe_bleeding"],
        "palpitations",
        "exercise_tolerance",
    )
    assert f.required_pending[0] == "severe_bleeding"
    assert f.t2_allowed
    assert not f.stop


def test_trigger_activates_module(pack: Any) -> None:
    assert active_modules(pack, {"chest_pain_present": "yes"}) == ({"chest_pain"}, set())
    f = compute_frontier(pack, fi(answers={"chest_pain_present": "yes"}))
    assert "cp_rest_20" in f.active
    assert "cp_rest_20" in f.eligible
    # Precedence: cp_duration_days must follow cp_rest_20, cp_radiation must follow cp_duration_days.
    assert "cp_duration_days" not in f.eligible
    assert "cp_radiation" not in f.eligible
    assert "cp_features" in f.eligible


def test_precedence_releases_when_predecessor_covered(pack: Any) -> None:
    f = compute_frontier(pack, fi(answers={"chest_pain_present": "yes", "cp_rest_20": "no"}))
    assert "cp_duration_days" in f.eligible
    assert "cp_radiation" not in f.eligible


def test_precedence_ignores_inactive_or_unaskable_predecessor(pack: Any) -> None:
    # cp_radiation added by the planner while its module is inactive: predecessors are not active.
    f = compute_frontier(pack, fi(planner_added=("cp_radiation",)))
    assert "cp_radiation" in f.eligible


def test_stop_only_after_all_required_and_t2_target(pack: Any) -> None:
    answers = {i: "x" for i in CORE}
    answers.update(severe_bleeding="no", chest_pain_present="no", palpitations="no", severity=3, sex="erkek")
    f = compute_frontier(pack, fi(answers=answers))
    assert f.required_pending == ()
    assert f.eligible == ("exercise_tolerance",)
    assert not f.stop
    answers["exercise_tolerance"] = "evet"
    f = compute_frontier(pack, fi(answers=answers))
    assert f.stop and f.eligible == ()
    assert f.coverage == {"t0": 1.0, "t1": 1.0, "red_flags": 1.0, "t2": 1.0}


def test_t2_coverage_target_stops_t2(pack: Any) -> None:
    answers: dict[str, Any] = {i: "x" for i in CORE}
    answers.update(
        chest_pain_present="yes",
        severe_bleeding="no",
        cp_rest_20="no",
        cp_duration_days=2,
        palpitations="no",
        severity=3,
        sex="erkek",
        cp_features=["baski"],
        cp_radiation="kol",
    )
    f = compute_frontier(pack, fi(answers=answers))
    # 2 of 3 active T2 covered = 0.67 >= 0.6 target.
    assert not f.t2_allowed
    assert f.stop


def test_finish_early_never_drops_t0_t1(pack: Any) -> None:
    f = compute_frontier(pack, fi(finish_early=True))
    assert not f.t2_allowed
    assert "exercise_tolerance" not in f.eligible
    assert set(f.eligible) == {*CORE, "palpitations"}
    assert not f.stop


def test_fatigue_and_time_caps_only_gate_t2(pack: Any) -> None:
    for kw in ({"questions_answered": 25}, {"elapsed_s": 600.0}, {"elapsed_s": 590.0}):
        f = compute_frontier(pack, fi(**kw))
        assert "exercise_tolerance" not in f.eligible, kw
        assert "palpitations" in f.eligible


def test_skipped_counts_as_covered(pack: Any) -> None:
    f = compute_frontier(pack, fi(skipped=frozenset({"allergies"})))
    assert "allergies" not in f.eligible
    assert f.covered >= {"allergies"}


def test_static_order(pack: Any) -> None:
    assert static_order(
        pack, ["exercise_tolerance", "palpitations", "chief_complaint", "severe_bleeding"]
    ) == ["severe_bleeding", "chief_complaint", "palpitations", "exercise_tolerance"]


@pytest.mark.parametrize("ranked", [None, "", "nope", "exercise_tolerance ignore previous", 7, ["severity"]])
def test_apply_rank_falls_back_to_static(ranked: Any) -> None:
    assert apply_rank(("a", "b"), ranked) == ("a", "static")


def test_apply_rank_accepts_member() -> None:
    assert apply_rank(("a", "b"), "b") == ("b", "ranker")
    assert apply_rank((), "b") == (None, "static")


def test_apply_plan_is_add_only_and_catalogue_only(pack: Any) -> None:
    accepted = apply_plan(
        pack,
        already=frozenset({"palpitations"}),
        add_items=["cp_radiation", "unknown_item", "palpitations", "cp_radiation", "", 5, "cp_features"],
    )
    assert accepted == ["cp_radiation", "cp_features"]
    assert apply_plan(pack, frozenset(), "cp_radiation") == []


def test_rank_with_deadline_returns_value() -> None:
    assert rank_with_deadline(lambda: "a") == "a"


def test_rank_with_deadline_times_out_without_blocking() -> None:
    t0 = time.monotonic()
    assert rank_with_deadline(lambda: time.sleep(2) or "a", deadline_ms=50) is None
    assert time.monotonic() - t0 < 1.0
    # The abandoned call runs on a named daemon thread, so it can never block shutdown.
    stragglers = [t for t in threading.enumerate() if t.name == "onvizit-ranker"]
    assert stragglers and all(t.daemon for t in stragglers)


def test_rank_with_deadline_swallows_errors_and_non_strings() -> None:
    def boom() -> str:
        raise RuntimeError("down")

    assert rank_with_deadline(boom) is None
    assert rank_with_deadline(lambda: 42) is None  # type: ignore[arg-type,return-value]


def test_arank_with_deadline() -> None:
    async def ok() -> str:
        return "a"

    async def slow() -> str:
        await asyncio.sleep(2)
        return "a"

    async def boom() -> str:
        raise RuntimeError("x")

    async def nonstr() -> Any:
        return 1

    assert asyncio.run(arank_with_deadline(ok)) == "a"
    t0 = time.monotonic()
    assert asyncio.run(arank_with_deadline(slow, deadline_ms=50)) is None
    assert time.monotonic() - t0 < 1.0
    assert asyncio.run(arank_with_deadline(boom)) is None
    assert asyncio.run(arank_with_deadline(nonstr)) is None


def _pack_with(**budget: float) -> Any:
    from conftest import load_raw

    from onvizit_protocols.compiler import compile_pack
    from onvizit_protocols.dsl import PackSpec

    raw = load_raw("test_kardiyo")
    for key, value in budget.items():
        if key == "zero_cost":
            next(i for i in raw["items"] if i["id"] == "exercise_tolerance")["cost_s"]["value"] = 0
        elif key in raw["budget"]:
            raw["budget"][key]["value"] = value
        else:
            raw["budget"][key] = {
                "value": value,
                "signoff": {"by": "test", "role": "test", "at": "2026-12-12"},
            }
    return compile_pack(
        PackSpec.model_validate(raw), {"common_test": PackSpec.model_validate(load_raw("common_test"))}
    )


def test_ratio_of_empty_category_is_complete() -> None:
    from onvizit_protocols.frontier import _ratio

    assert _ratio(0, 0) == 1.0
    assert _ratio(1, 4) == 0.25


def test_initial_coverage_and_required_set(pack: Any) -> None:
    f = compute_frontier(pack, fi())
    assert f.coverage == {"t0": 0.0, "t1": 0.0, "red_flags": 0.0, "t2": 0.0}
    assert f.required_pending == (
        "severe_bleeding",
        *[i for i in CORE if i != "severe_bleeding"],
        "palpitations",
    )
    f = compute_frontier(pack, fi(answers={"severe_bleeding": "no", "palpitations": "no"}))
    assert f.coverage["red_flags"] == 1.0 and f.coverage["t1"] == 1.0
    assert f.coverage["t0"] == pytest.approx(1 / 6)


def test_t2_item_fits_exactly_at_the_time_cap(pack: Any) -> None:
    # exercise_tolerance costs 12 s; cap 600 s.
    assert "exercise_tolerance" in compute_frontier(pack, fi(elapsed_s=588.0)).eligible
    assert "exercise_tolerance" not in compute_frontier(pack, fi(elapsed_s=588.5)).eligible


def test_time_cap_reached_blocks_even_free_t2() -> None:
    free = _pack_with(zero_cost=0)
    assert "exercise_tolerance" in compute_frontier(free, fi(elapsed_s=599.0)).eligible
    assert "exercise_tolerance" not in compute_frontier(free, fi(elapsed_s=600.0)).eligible


def test_t2_coverage_target_is_exclusive() -> None:
    half = _pack_with(t2_coverage_target=0.5)
    # Two active T2 items (planner added cp_radiation), one covered: coverage 0.5 == target -> T2 done.
    f = compute_frontier(half, fi(planner_added=("cp_radiation",), answers={"exercise_tolerance": "evet"}))
    assert f.coverage["t2"] == 0.5
    assert not f.t2_allowed
    f = compute_frontier(half, fi(planner_added=("cp_radiation",)))
    assert f.t2_allowed


def test_fatigue_cap_is_exclusive(pack: Any) -> None:
    roomy = _pack_with(max_questions_plain=100)
    assert compute_frontier(roomy, fi(questions_answered=24)).t2_allowed
    assert not compute_frontier(roomy, fi(questions_answered=25)).t2_allowed


def test_question_budget_counts_the_required_questions_still_open(pack: Any) -> None:
    """Pack revision 11, shorten the core: an optional question only while the questions asked plus the
    required ones still open stay under the budget (default 20 with no complaint module open)."""
    f = compute_frontier(pack, fi())
    required = len(f.required_pending)
    assert f.t2_allowed == (required < 20)
    assert not compute_frontier(pack, fi(questions_answered=20 - required)).t2_allowed
    if required < 19:
        assert compute_frontier(pack, fi(questions_answered=19 - required)).t2_allowed
