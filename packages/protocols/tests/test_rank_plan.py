"""Deterministic pick from a rank plan (P3: always inside the frontier slice; ties in slice order)."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from onvizit_protocols.rank_plan import plan_pick, plan_score, plan_still_applies


def entry(item_id: str, value: float, discriminates: list[int] | None = None) -> dict:
    return {"item_id": item_id, "value": value, "discriminates": discriminates or []}


def test_highest_score_in_the_slice_wins():
    scores = [entry("a", 0.4, [0]), entry("b", 0.9, [0, 1]), entry("c", 1.0, [1])]
    assert plan_pick(scores, ["a", "b"]) == "b"  # c scores higher but is outside the slice


def test_a_candidate_that_splits_nothing_counts_half():
    scores = [entry("a", 0.9), entry("b", 0.5, [0])]
    assert plan_score(scores[0]) == 0.45
    assert plan_pick(scores, ["a", "b"]) == "b"


def test_ties_go_to_the_slice_order_not_the_plan_order():
    scores = [entry("b", 0.6, [0]), entry("a", 0.6, [1])]
    assert plan_pick(scores, ["a", "b"]) == "a"
    assert plan_pick(scores, ["b", "a"]) == "b"


def test_no_positive_score_in_the_slice_means_no_pick():
    scores = [entry("a", 0.0, [0]), entry("z", 0.9, [0])]
    assert plan_pick(scores, ["a", "b"]) is None
    assert plan_pick([], ["a"]) is None
    assert plan_pick(scores, []) is None


def test_malformed_entries_are_ignored():
    scores = [
        {"item_id": "a", "value": True, "discriminates": [0]},
        {"item_id": "b", "value": 1.5, "discriminates": [0]},
        {"item_id": "c", "value": "0.9"},
        "junk",
        {"item_id": 7, "value": 0.9},
        entry("d", 0.2, [0]),
    ]
    assert plan_pick(scores, ["a", "b", "c", "d"]) == "d"


def test_first_entry_for_an_item_counts():
    assert plan_pick([entry("a", 0.1, [0]), entry("a", 0.9, [0]), entry("b", 0.5, [0])], ["a", "b"]) == "b"


def test_a_previous_plan_applies_only_while_all_its_candidates_stay_eligible():
    plan = [entry("a", 0.5, [0]), entry("b", 0.2)]
    assert plan_still_applies(plan, ["b", "a", "c"])
    assert not plan_still_applies(plan, ["a", "c"])  # b dropped out: the answer changed the picture
    assert not plan_still_applies([], ["a"])


@given(
    st.lists(
        st.fixed_dictionaries(
            {
                "item_id": st.sampled_from("abcdefgh"),
                "value": st.one_of(st.floats(min_value=-1, max_value=2), st.just(float("nan"))),
                "discriminates": st.lists(st.integers(-2, 6), max_size=6),
            }
        ),
        max_size=12,
    ),
    st.lists(st.sampled_from("abcdefgh"), unique=True, max_size=8),
)
def test_pick_is_always_in_the_slice_and_deterministic(scores, slice_ids):
    pick = plan_pick(scores, slice_ids)
    assert pick is None or pick in slice_ids
    assert pick == plan_pick(list(scores), list(slice_ids))
