"""Does a text mention an item, and positively? Clause-level helpers over ``item_vocab``.

The vocabulary (label words and the synonym table) has one source, ``onvizit_protocols.item_vocab``.
This module adds clause splitting and ``told_positive``: used by the API's reply facts (an item the
narrative already told positively is never filled "no"/"unknown" from a later reply, sim review round
2, R2-M2) and by the end-check edit reader (an item term in a yes/no edit).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from . import answer_support as _support
from . import item_vocab as _vocab
from .answer_support import ItemTerms, fold

__all__ = ["CLAUSE", "clauses", "term_score", "told_positive", "tokens"]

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
