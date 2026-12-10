"""Deterministic pick from a rank plan (the asynchronous ranker.v2-style differential).

A rank plan is computed off the deadline path (services/inference ``POST /internal/rank/plan``): up
to five hidden working hypotheses and, for every eligible item, ``{item_id, value 0..1,
discriminates}``. At question time services/api picks from it with these functions only, no model
call: the highest-scored item inside the frontier slice wins (an item that splits no hypothesis counts
half), ties go to the slice's own follow-up order. The pick is then recorded in the
``question_presented`` event, so replay never recomputes it (P15), and the engine still accepts it
only inside its candidate slice (P3).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

# An item that splits none of the hypotheses is worth half as much (as in ranker.v2).
NON_DISCRIMINATING_WEIGHT = 0.5


def plan_score(entry: Any) -> float | None:
    """The weighted score of one plan entry, or None when the entry is malformed."""
    if not isinstance(entry, Mapping) or not isinstance(entry.get("item_id"), str):
        return None
    value = entry.get("value")
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        return None
    splits = entry.get("discriminates")
    useful = isinstance(splits, list) and any(
        isinstance(h, int) and not isinstance(h, bool) and h >= 0 for h in splits
    )
    return round(float(value) * (1.0 if useful else NON_DISCRIMINATING_WEIGHT), 6)


def _scores(entries: Iterable[Any]) -> dict[str, float]:
    out: dict[str, float] = {}
    for e in entries:
        score = plan_score(e)
        if score is not None and e["item_id"] not in out:
            out[e["item_id"]] = score
    return out


def plan_pick(entries: Iterable[Any], slice_ids: Sequence[str]) -> str | None:
    """The highest-scored item of ``slice_ids`` (ties in slice order); None when no slice item has a
    positive score, so the caller falls back to the live ranker, then static order."""
    scores = _scores(entries)
    best: str | None = None
    for item_id in slice_ids:
        score = scores.get(item_id, 0.0)
        if score > 0 and (best is None or score > scores[best]):
            best = item_id
    return best


def plan_still_applies(entries: Iterable[Any], eligible: Sequence[str]) -> bool:
    """A plan made one step earlier still applies while every item it scored is still eligible (an
    answer that gated items out changed the picture)."""
    items = {e["item_id"] for e in entries if isinstance(e, Mapping) and isinstance(e.get("item_id"), str)}
    return bool(items) and items <= set(eligible)
