"""Owner bug of 2026-12-26 (relayed by the orchestrator): "should not ask it for men at all, now it asks
sometimes." When the sex is "erkek" (the appointment service's, or the patient's own answer), the pregnancy
question, its re-ask and every question that only a pregnancy opens are never asked, never checked at the
end and never answered; a man's words that state a pregnancy ("eşim hamile", a misread "hamileyim") reach
the staff line only (``pregnancy_stated_outside``) and open nothing.

Which items those are is read from the pack, not listed by hand: ``pregnancy`` itself, then every module
or item that only triggers reading a pregnancy item open (to a fixed point: ``gestation_weeks`` opens the
pre-eclampsia signs through ``ddx_pregnancy_detail``). A module some other trigger opens too (a complaint
that opens a gynaecological module) is not one of them. Derived staff-only items are never excluded: the
staff line is how a man's statement is kept."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

from .compiler import CompiledPack
from .dsl import Predicate

MALE = "erkek"
SEX_ITEM = "sex"
PREGNANCY_ITEM = "pregnancy"

_CACHE: dict[str, frozenset[str]] = {}


def _reads(p: Predicate | None) -> Iterator[str]:
    if p is None:
        return
    if p.item is not None:
        yield p.item
    for sub in (*(p.all_ or ()), *(p.any_ or ())):
        yield from _reads(sub)
    if p.not_ is not None:
        yield from _reads(p.not_)


def pregnancy_items(pack: CompiledPack) -> frozenset[str]:
    """The items never put to a man in ``pack`` (see the module docstring)."""
    cached = _CACHE.get(pack.hash)
    if cached is not None:
        return cached
    items = pack.items
    excluded = {PREGNANCY_ITEM} if PREGNANCY_ITEM in items else set()
    excluded |= {i for i, it in items.items() if it.derived_from == PREGNANCY_ITEM and not it.staff_only}
    while True:
        # Per module (and per activated item): the triggers that open it, and whether each reads an
        # excluded item. Opened only by such triggers → excluded too.
        openers: dict[str, list[bool]] = {}
        for t in pack.triggers:
            pregnant = any(r in excluded or _staff_pregnancy(items, r) for r in _reads(t.when))
            for target in (*(f"module:{m}" for m in t.activate_modules), *t.activate_items):
                openers.setdefault(target, []).append(pregnant)
        only = {k for k, v in openers.items() if v and all(v)}
        modules = {k.split(":", 1)[1] for k in only if k.startswith("module:")}
        grown = excluded | {k for k in only if not k.startswith("module:") and k in items}
        grown |= {i for i, it in items.items() if it.module in modules and not it.staff_only}
        if grown == excluded:
            break
        excluded = grown
    out = frozenset(excluded)
    _CACHE[pack.hash] = out
    return out


def _staff_pregnancy(items: Mapping[str, Any], item_id: str) -> bool:
    """A derived staff item of the pregnancy question (``pregnancy_stated_later``): read only for a woman."""
    item = items.get(item_id)
    return item is not None and item.derived_from == PREGNANCY_ITEM


def is_male(answers: Mapping[str, Any]) -> bool:
    """The sex answer is "erkek" (whatever recorded it: the appointment, the patient)."""
    entry = answers.get(SEX_ITEM)
    value = entry.get("value") if isinstance(entry, Mapping) else entry
    return value == MALE
