"""Does a text mention an item, and positively? Clause-level helpers over ``item_vocab``.

The vocabulary (label words and the synonym table) has one source, ``onvizit_protocols.item_vocab``.
This module adds clause splitting and ``told_positive``: used by the API's reply facts (an item the
narrative already told positively is never filled "no"/"unknown" from a later reply, sim review round
2, R2-M2) and by the end-check edit reader (an item term in a yes/no edit).

``reply_fact_drop`` is the answer-turn scope (sim review round 3, M1): a fact taken from the reply to
one question ("tansiyon hapı. adını bilmeyrum" to the medicines question; "bir yetmiş beş" to the
height question) may fill only the item asked, an item related to it (the same module), or an item
the reply names by one of its terms. An "unknown" (or an option that means it, "Bilmiyorum") needs
the item named, and a number the current number item reads is never a second item's. A "no" from a
denial that names a body site the item does not ("karın ağrı yok" for "Şu anda ağrı") is no general
"no" (sim review round 6, R6-M5): dropped (``site_denial``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from . import answer_support as _support
from . import item_vocab as _vocab
from .answer_support import ItemTerms, fold

__all__ = [
    "CLAUSE",
    "UNKNOWN_CODES",
    "clauses",
    "is_unknown_value",
    "reply_fact_drop",
    "term_score",
    "told_own",
    "told_positive",
    "tokens",
]

# Clause boundaries: sentence punctuation, commas and adversative conjunctions (tr/en/ru/ar).
CLAUSE = re.compile(r"[.;!?,\n:]+|\b(?:ama|fakat|ancak|lakin|yalniz|but|however|но|однако)\b|لكن")


def tokens(text: str) -> list[str]:
    """Folded word tokens (``answer_support`` tokenisation)."""
    return _support._tokens(text)


def term_score(item: ItemTerms, words: Sequence[str]) -> int:
    """How well ``words`` name the item: 0 when no term of it occurs (``item_vocab.term_score``)."""
    return _vocab.term_score(item.item_id, item.labels, words)


def clauses(text: str) -> list[str]:
    """Folded clauses: split at sentence punctuation, commas and adversative conjunctions."""
    return [c for c in CLAUSE.split(fold(text)) if c and c.strip()]


def told_positive(item: ItemTerms, text: str) -> bool:
    """Does some clause of ``text`` name the item with neither a negation nor an uncertainty cue
    ("bir de tuvalet çok gitmek" for urination_change)? Turkish-first token cues
    (``answer_support``); precision first: a hedged or negated clause never counts."""
    for clause in clauses(text):
        words = tokens(clause)
        if term_score(item, words) == 0:
            continue
        if any(_support._NEGATION.match(w) or _support._UNCERTAIN.match(w) for w in words):
            continue
        return True
    return False


def told_own(item: ItemTerms, text: str, others: Sequence[ItemTerms] = ()) -> bool:
    """Sim review r10 M7: ``told_positive``, with a word that names this item and none of ``others``
    (the department's other yes/no items): "göğsüm sıkışıyor" names chest pain, never the cold sweat
    whose label also says "göğüs"; "soğuk soğuk terliyorum" names the cold sweat."""
    if not told_positive(item, text):
        return False
    words = tokens(text)
    if any(
        _vocab.term_word(item.item_id, item.labels, w)
        and not any(_vocab.term_word(o.item_id, o.labels, w) for o in others)
        for w in words
    ):
        return True
    return _pair_named(item, words, others)


#: One limb named ("tek bacağım", "sağ bacağım"): not the item of both legs (sim review r24 R1).
_ONE_SIDE = frozenset({"tek", "sag", "sol"})


def _pair_named(item: ItemTerms, words: Sequence[str], others: Sequence[ItemTerms]) -> bool:
    """Sim review r24 R1: a two-word cue of the item (``item_vocab.ITEM_SYNONYMS``: "bacaklarım şişti",
    a limb with "şiş") names it, though each word alone is shared with another item ("Tek bacakta yeni
    şişlik"), unless another item's terms fit the words better or one limb is named ("tek bacağım
    şişti"), or the words are someone else's."""
    from .understand import has_kin  # local: understand imports this module

    pairs = [e for e in _vocab.ITEM_SYNONYMS.get(item.item_id, ()) if len(e) > 1]
    if (
        has_kin(words)
        or any(w in _ONE_SIDE for w in words)
        or not any(all(any(w.startswith(stem) for w in words) for stem in e) for e in pairs)
    ):
        return False
    own = _vocab.term_score(item.item_id, item.labels, words)
    for o in others:
        if _vocab.term_score(o.item_id, o.labels, words) > own:
            return False
        # a word only the other item's terms have ("tek": "Tek bacakta yeni şişlik")
        if any(
            _vocab.term_word(o.item_id, o.labels, w) and not _vocab.term_word(item.item_id, item.labels, w)
            for w in words
        ):
            return False
    return True


#: Option codes that mean "I do not know" (``content/packs``: ``blood_group`` has ``bilmiyorum``).
UNKNOWN_CODES = frozenset({"unknown", "bilmiyorum", "bilinmiyor", "emin_degilim"})
_UNKNOWN_TEXTS = frozenset(
    {"bilmiyorum", "bilinmiyor", "emin degilim", "i don't know", "don't know", "unknown"}
)


def is_unknown_value(item: ItemTerms, value: object) -> bool:
    """``unknown``, or a choice option that only says "I do not know" ("Bilmiyorum")."""
    if value == "unknown":
        return True
    codes = value if isinstance(value, list) else [value]
    for code in codes:
        if not isinstance(code, str):
            continue
        if code in UNKNOWN_CODES or any(fold(t) in _UNKNOWN_TEXTS for t in item.options.get(code, ())):
            return True
    return False


# Body sites (folded, bare or with a possessive/case ending): "karın", "karnım", "başım", "belimde".
_SITE = re.compile(
    r"^(?:bas|kafa|boyun|boyn|ense|sirt|gogus|gogs|bel|karin|karn|mide|bogaz|dis|goz|kulak|diz|omuz|kol|"
    r"bacak|bacag|ayak|ayag|kalca|bagr|bogr)"
    r"(?:i|u|im|um|in|un|imiz|umuz|da|de|ta|te|ida|ide|uda|imda|imde|umda|umde|nda|nde|e|a|ime|uma|imin|umun)?$"
)


def _site_denial(item: ItemTerms, text: str) -> bool:
    """A clause that names the item, a negation and a body site the item's own labels do not name."""
    own = {w for label in item.labels for w in tokens(label) if _SITE.match(w)}
    for clause in clauses(text):
        words = tokens(clause)
        if term_score(item, words) == 0 or not any(_support._NEGATION.match(w) for w in words):
            continue
        if any(_SITE.match(w) and w not in own for w in words):
            return True
    return False


def _number_in_named_clause(item: ItemTerms, value: object, text: str) -> bool:
    if isinstance(value, bool) or not isinstance(value, int | float) or value != int(value):
        return False
    for clause in clauses(text):
        words = tokens(clause)
        if term_score(item, words) and int(value) in {n for _, _, n in _support._numbers_in(words)}:
            return True
    return False


def reply_fact_drop(
    item: ItemTerms, value: object, text: str, current: ItemTerms | None = None, related: bool = False
) -> str | None:
    """Why a fact for ``item`` taken from the reply ``text`` to the question on ``current`` must be
    dropped, or None to keep it (module docstring). ``related``: the item shares the current item's
    module."""
    named = term_score(item, tokens(text)) > 0
    if is_unknown_value(item, value) and not named:
        return "unknown_not_named"
    if not (named or related):
        return "not_named"
    if value == "no" and _site_denial(item, text):
        return "site_denial"
    if (
        current is not None
        and current.kind in {"number", "scale"}
        and item.kind == "number"
        and item.unit
        and not _number_in_named_clause(item, value, text)
    ):
        return "number_used"
    return None
