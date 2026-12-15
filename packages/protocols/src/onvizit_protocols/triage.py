"""Deterministic triage rules engine.

Reads confirmed answers only and returns GREEN, YELLOW or RED with the ids of the rules that fired
(P1, P2). Candidates proposed by any LLM lane are reduced to sanitised review codes: they can raise
``yellow_review`` but never the level.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal

from .compiler import CompiledPack
from .dsl import Predicate

__all__ = [
    "LEVELS",
    "Level",
    "TriageResult",
    "evaluate",
    "evaluate_predicate",
    "matched_items",
    "sanitize_review_code",
]

Level = Literal["GREEN", "YELLOW", "RED"]
LEVELS: tuple[Level, ...] = ("GREEN", "YELLOW", "RED")
_CODE_CHARS = re.compile(r"[^a-z0-9_.-]")
_CODE_KEYS = ("code", "reason_code", "item_id")


@dataclass(frozen=True)
class TriageResult:
    level: Level
    rules_fired: tuple[str, ...]
    red_rule: str | None
    red_script_id: str | None
    yellow_review: tuple[str, ...]


def _is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def evaluate_predicate(p: Predicate, answers: Mapping[str, Any]) -> bool:
    if p.all_ is not None:
        return all(evaluate_predicate(c, answers) for c in p.all_)
    if p.any_ is not None:
        return any(evaluate_predicate(c, answers) for c in p.any_)
    if p.not_ is not None:
        return not evaluate_predicate(p.not_, answers)
    assert p.item is not None
    if p.answered is not None:
        return (p.item in answers) is p.answered
    if p.item not in answers:
        return False
    v = answers[p.item]
    if p.eq is not None:
        return isinstance(v, str) and v == p.eq
    if p.ne is not None:
        return isinstance(v, str) and v != p.ne
    if p.in_ is not None:
        return isinstance(v, str) and v in p.in_
    if p.contains is not None:
        return isinstance(v, list) and p.contains in v
    if not _is_number(v):
        return False
    if p.gte is not None:
        return bool(v >= p.gte.value)
    if p.gt is not None:
        return bool(v > p.gt.value)
    if p.lte is not None:
        return bool(v <= p.lte.value)
    assert p.lt is not None
    return bool(v < p.lt.value)


def matched_items(p: Predicate, answers: Mapping[str, Any]) -> list[tuple[str, Any]]:
    """Pack revision 16 (sign-off item 2): the ``(item, answer)`` leaves of ``p`` that hold on ``answers``,
    in rule order, each item once: which answers made a rule fire, for a staff note that names them
    ("{yanitlar}"). A leaf under ``not`` never counts. Never triage (the level is :func:`evaluate`'s)."""
    out: dict[str, Any] = {}

    def walk(q: Predicate) -> None:
        for child in q.all_ or q.any_ or ():
            walk(child)
        if q.item is not None and q.item not in out and evaluate_predicate(q, answers):
            out[q.item] = answers[q.item] if q.item in answers else None

    walk(p)
    return list(out.items())


def sanitize_review_code(candidate: Any) -> str:
    """Reduce an LLM review candidate to a short opaque code; it carries no level."""
    raw: Any = candidate
    if isinstance(candidate, Mapping):
        raw = next((candidate[k] for k in _CODE_KEYS if isinstance(candidate.get(k), str)), "")
    if not isinstance(raw, str):
        return "unspecified"
    code = _CODE_CHARS.sub("", raw.lower())[:64]
    return code or "unspecified"


def evaluate(
    pack: CompiledPack,
    confirmed: Mapping[str, Any],
    review_candidates: Iterable[Any] = (),
) -> TriageResult:
    """Triage over confirmed answers. ``review_candidates`` only ever add review codes."""
    red = [r for r in pack.red_rules if evaluate_predicate(r.when, confirmed)]
    yellow = [r.id for r in pack.yellow_rules if evaluate_predicate(r.when, confirmed)]
    review = tuple(dict.fromkeys(sanitize_review_code(c) for c in review_candidates))
    fired = tuple(r.id for r in red) + tuple(yellow)
    if red:
        return TriageResult("RED", fired, red[0].id, red[0].script_id, review)
    return TriageResult("YELLOW" if yellow else "GREEN", fired, None, None, review)
