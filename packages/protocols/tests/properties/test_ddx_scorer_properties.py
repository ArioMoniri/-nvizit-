"""DDx scorer prototype (``onvizit_protocols.ddx``, off by default): deterministic replay (P15), red flags
never deprioritised (P6), picks inside the slice (P3), and unasked or unknown never counted as negative
(P2, P9). Runs over the draft weights of content/proposals/ddx-depth (docs/proposals/ddx-depth.md)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols.compiler import _walk_predicate
from onvizit_protocols.ddx import (
    confirmed_values,
    discrimination,
    fired_features,
    load_model,
    pick,
    rank,
    relevant_features,
    scores,
)


def _weights() -> Path:
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "content" / "proposals" / "ddx-depth" / "ddx_weights.yaml"
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("content/proposals/ddx-depth/ddx_weights.yaml not found")


MODEL = load_model(_weights(), allow_draft=True)
SPECIAL = ("unknown", "not_understood")


def _domains() -> dict[str, list[Any]]:
    """Every item the weights read, with the values its predicates name plus neighbours."""
    out: dict[str, list[Any]] = {}
    preds = [cs.applies_when for cs in MODEL.sets] + [f.when for cs in MODEL.sets for f in cs.features]
    for pred in preds:
        for p, _ in _walk_predicate(pred, "w"):
            if p.item is None:
                continue
            values = out.setdefault(p.item, ["yes", "no"])
            for v in [p.eq] + list(p.in_ or []):
                if v is not None and v not in values:
                    values.append(v)
            if p.contains is not None:
                values.append([p.contains])
            for op in (p.gte, p.gt, p.lte, p.lt):
                if op is not None:
                    n = op.value
                    values.extend([n - 1, n, n + 1])
    return out


DOMAINS = _domains()
ITEMS = sorted(DOMAINS)
SETTINGS = settings(max_examples=60, deadline=None)


@st.composite
def answers(draw: st.DrawFn) -> dict[str, Any]:
    chosen = draw(st.lists(st.sampled_from(ITEMS), unique=True, max_size=25))
    out: dict[str, Any] = {}
    for item in chosen:
        values = DOMAINS[item]
        out[item] = draw(st.sampled_from(values + list(SPECIAL)))
    # Open a complaint set most of the time, so the scorer has something to do.
    for trigger in draw(
        st.lists(st.sampled_from(["chest_pain_present", "headache_present", "abdominal_pain"]))
    ):
        out[trigger] = "yes"
    return out


@st.composite
def slices(draw: st.DrawFn) -> tuple[list[str], frozenset[str]]:
    pool = ITEMS + ["allergies", "current_medicines", "syncope", "severe_bleeding"]
    candidates = draw(st.lists(st.sampled_from(pool), min_size=0, max_size=15))
    priority = frozenset(draw(st.lists(st.sampled_from(pool), max_size=5)))
    return candidates, priority


def _reversed(d: dict[str, Any]) -> dict[str, Any]:
    return dict(reversed(list(d.items())))


@SETTINGS
@given(answers(), slices())
def test_p15_same_input_same_output_whatever_the_dict_order(a: dict[str, Any], s: Any) -> None:
    candidates, priority = s
    first = rank(MODEL, candidates, a, priority=priority)
    again = rank(MODEL, candidates, _reversed(a), priority=priority)
    assert first == again
    assert scores(MODEL, a) == scores(MODEL, _reversed(a))
    assert relevant_features(MODEL, a) == relevant_features(MODEL, _reversed(a))
    assert pick(MODEL, candidates, a, priority=priority) == pick(
        MODEL, candidates, _reversed(a), priority=priority
    )


@SETTINGS
@given(answers(), slices())
def test_p6_priority_items_are_never_moved_behind_anything(a: dict[str, Any], s: Any) -> None:
    candidates, priority = s
    r = rank(MODEL, candidates, a, priority=priority)
    expected = list(dict.fromkeys(c for c in candidates if c in priority))
    assert list(r.order[: len(expected)]) == expected
    assert set(r.order) == set(candidates)
    chosen = pick(MODEL, candidates, a, priority=priority)
    if expected:
        assert chosen == expected[0]


@SETTINGS
@given(answers(), slices())
def test_p3_the_pick_is_a_candidate_or_none(a: dict[str, Any], s: Any) -> None:
    candidates, priority = s
    chosen = pick(MODEL, candidates, a, priority=priority)
    assert chosen is None or chosen in candidates


@SETTINGS
@given(answers(), st.sampled_from(ITEMS), st.sampled_from(SPECIAL))
def test_p9_unknown_or_unasked_never_changes_anything(a: dict[str, Any], item: str, special: str) -> None:
    without = {k: v for k, v in a.items() if k != item}
    with_unknown = {**without, item: special}
    assert scores(MODEL, with_unknown) == scores(MODEL, without)
    assert relevant_features(MODEL, with_unknown) == relevant_features(MODEL, without)
    # An unknown item is still worth asking again exactly as much as an unasked one.
    assert discrimination(MODEL, with_unknown, item) == discrimination(MODEL, without, item)


@SETTINGS
@given(answers())
def test_p9_a_feature_fires_only_on_a_definite_confirmed_value(a: dict[str, Any]) -> None:
    values = confirmed_values(a)
    for _, feature in fired_features(MODEL, a):
        assert any(i in values for i in feature.items), feature.id
        # A pertinent negative fires only on an explicit confirmed "no".
        for p, _ in _walk_predicate(feature.when, feature.id):
            if p.item is not None and p.eq == "no" and len(feature.items) == 1:
                assert values.get(p.item) == "no"


@SETTINGS
@given(answers())
def test_p2_only_the_answers_passed_count(a: dict[str, Any]) -> None:
    # Restricting to the definite answers is the same model state: nothing else is read.
    assert scores(MODEL, a) == scores(MODEL, confirmed_values(a))
    assert fired_features(MODEL, a) == fired_features(MODEL, confirmed_values(a))


@SETTINGS
@given(answers())
def test_answered_items_are_never_worth_asking(a: dict[str, Any]) -> None:
    for item in confirmed_values(a):
        assert discrimination(MODEL, a, item) == 0.0
