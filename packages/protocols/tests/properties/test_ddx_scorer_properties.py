"""DDx scorer (``onvizit_protocols.ddx``, signed, on; pack revision 11): deterministic replay (P15), red
flags never deprioritised (P6), picks inside the slice and its head tier (P3, P8), and unasked, unknown or
unchecked told facts never counted (P2, P9). Runs over the signed weights of content/ddx/weights.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols import PackRegistry
from onvizit_protocols.compiler import _walk_predicate
from onvizit_protocols.ddx import (
    choose,
    confirmed_values,
    discrimination,
    fired_features,
    load_model,
    pick,
    rank,
    scores,
)
from onvizit_protocols.frontier import FrontierInput, compute_frontier


def _content() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "content" / "ddx" / "weights.yaml").is_file():
            return parent / "content"
    raise FileNotFoundError("content/ddx/weights.yaml not found")


MODEL = load_model(_content() / "ddx" / "weights.yaml")
REGISTRY = PackRegistry.load(_content() / "packs")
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


class _State:
    """The engine-state fields :func:`choose` reads."""

    def __init__(self, answers: dict[str, Any], eligible: list[str], pending: list[str]) -> None:
        self.screen = "question"
        self.answers = {k: {"value": v} for k, v in answers.items()}
        self.eligible = eligible
        self.candidates = eligible
        self.pending_confirmations = [{"item_id": i, "value": "yes"} for i in pending]


DEPTS = ("kardiyoloji", "noroloji", "dahiliye", "gastroenteroloji", "genel_cerrahi")


@SETTINGS
@given(st.sampled_from(DEPTS), answers(), st.lists(st.sampled_from(ITEMS), max_size=3))
def test_choose_is_a_head_tier_candidate_after_red_flags(
    dept: str, a: dict[str, Any], told: list[str]
) -> None:
    pack = REGISTRY.pack(dept)
    known = {k: v for k, v in a.items() if k in pack.items}
    frontier = compute_frontier(
        pack,
        FrontierInput(
            answers=known,
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=len(known),
            finish_early=False,
        ),
    )
    eligible = list(frontier.candidates or frontier.eligible)
    pending = [i for i in told if i in pack.items and i not in known]
    state = _State(known, eligible, pending)
    chosen = choose(MODEL, pack, state)
    if chosen is None:
        return
    assert chosen in eligible  # P3
    tiers = {"T0": 0, "T1": 1, "T2": 2}
    assert tiers[pack.items[chosen].tier] == min(tiers[pack.items[i].tier] for i in eligible)  # P8
    red_inputs = {p.item for r in pack.red_rules for p, _ in _walk_predicate(r.when, r.id) if p.item}
    assert not any(pack.items[i].red_flag or i in red_inputs for i in eligible)  # P6
    assert not set(pending) & set(eligible)  # an unchecked told fact in the slice makes it yield
    # P2: a told fact still waiting for its check never moves the pick.
    assert choose(MODEL, pack, _State(known, eligible, [])) == chosen or set(pending) & set(eligible)
    # P15: same input, same pick, whatever the dict order.
    assert choose(MODEL, pack, _State(_reversed(known), eligible, pending)) == chosen
