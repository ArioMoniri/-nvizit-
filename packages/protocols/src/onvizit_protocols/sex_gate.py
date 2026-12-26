"""Owner bug of 2026-12-26 (relayed by the orchestrator): "should not ask it for men at all, now it asks
sometimes." When the sex is "erkek" (the appointment service's, or the patient's own answer), the pregnancy
question, its re-ask and every question that only a pregnancy opens are never asked, never checked at the
end and never answered; a man's words that state a pregnancy ("eşim hamile", a misread "hamileyim") reach
the staff line only (``pregnancy_stated_outside``) and open nothing.

Which items those are is read from the pack, not listed by hand: ``pregnancy`` itself, then every module
or item whose every opener can never hold for a man (to a fixed point): a trigger that needs an answer to an
excluded item (``gestation_weeks`` opens the pre-eclampsia signs through ``ddx_pregnancy_detail``; never
answered for a man) or a sex other than "erkek" (kadin_dogum's obstetric history, ``sex in [kadin, …]``). A
module some other trigger opens too (a complaint that opens the bleeding screen) is not one of them, and a
trigger that holds when such an item is unanswered (``not``, ``ne``) never excludes. Derived staff-only items
are never excluded: the staff line is how a man's statement is kept.

While the sex is not known yet (the booth, flow 1, asks it) and one of these items would come next (a
pregnancy told in the story, its red flags), the sex is asked first (:func:`sex_pending`; the engine's
frontier)."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

from .compiler import CompiledPack
from .dsl import Predicate

MALE = "erkek"
SEX_ITEM = "sex"
PREGNANCY_ITEM = "pregnancy"
#: Decision 222: the men's staff note; it opens the one check of his own statement (never a woman's item).
MALE_NOTE_ITEM = "pregnancy_stated_outside"
VERIFY_ITEM = "pregnancy_stated_verify"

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


def _never_for_men(p: Predicate | None, excluded: set[str], items: Mapping[str, Any]) -> bool:
    """True when ``p`` can never hold for a man: it needs a sex other than "erkek", or an answer to an item a
    man is never asked (unanswered, such a leaf is false). Conservative: ``not`` and the operators that hold
    on an unanswered item (``ne``, ``answered: false``) are never counted."""
    if p is None:
        return False
    if p.all_ is not None:
        return any(_never_for_men(s, excluded, items) for s in p.all_)
    if p.any_ is not None:
        return all(_never_for_men(s, excluded, items) for s in p.any_)
    if p.not_ is not None or p.item is None:
        return False
    if p.item == SEX_ITEM:
        if p.eq is not None:
            return p.eq != MALE
        if p.in_ is not None:
            return MALE not in p.in_
        return p.ne == MALE
    if p.item in excluded or _staff_pregnancy(items, p.item):
        return p.ne is None and p.answered is not False
    return False


def pregnancy_items(pack: CompiledPack) -> frozenset[str]:
    """The items never put to a man in ``pack`` (see the module docstring)."""
    cached = _CACHE.get(pack.hash)
    if cached is not None:
        return cached
    items = pack.items
    excluded = {PREGNANCY_ITEM} if PREGNANCY_ITEM in items else set()
    excluded |= {i for i, it in items.items() if it.derived_from == PREGNANCY_ITEM and not it.staff_only}
    while True:
        # Per module (and per activated item): the triggers that open it, and whether each can never hold
        # for a man. Opened only by such triggers → excluded too.
        openers: dict[str, list[bool]] = {}
        for t in pack.triggers:
            pregnant = _never_for_men(t.when, excluded, items)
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
    return item is not None and item.derived_from == PREGNANCY_ITEM and item_id != MALE_NOTE_ITEM


def sex_pending(pack: CompiledPack, answers: Mapping[str, Any], skipped: Iterable[str]) -> bool:
    """The pack asks the sex and it is not answered (nor passed over) yet."""
    return SEX_ITEM in pack.items and SEX_ITEM not in answers and SEX_ITEM not in set(skipped)


def is_male(answers: Mapping[str, Any]) -> bool:
    """The sex answer is "erkek" (whatever recorded it: the appointment, the patient)."""
    entry = answers.get(SEX_ITEM)
    value = entry.get("value") if isinstance(entry, Mapping) else entry
    return value == MALE
