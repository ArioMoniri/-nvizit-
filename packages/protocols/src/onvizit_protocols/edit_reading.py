"""End-check edits in the patient's own words → the item's value (deterministic, no model).

Live simulation round 2 (2026-12-11, R2-M1): edits were silently narrowed or replaced. "bel, sag
bacak, sag ayak" became ``[bel, sag_bacak]`` (the earlier sites gone, "sağ ayak" lost), a migraine's
``[throbbing, nausea]`` became ``[nausea]``, and "su an yok, merdiven cikinca oluyi" became "no".

* **Multi choice.** The edit adds to the fact's previous options, clause by clause. A clause with a
  removal word ("değil", "yok", "çıkar", "hariç") takes its options out instead. "Hiçbiri" alone
  replaces the list; a real option drops "Hiçbiri". Words of a clause that no option explains are
  reported (``unmatched``), never silently dropped. Nothing mapped, or nothing left: unreadable.
* **Yes/no.** Read by ``understand`` only, never the keyword reading's "no". When it abstains, the
  item's own term in the words ("ağrıyo" for Ağrı) is a "yes" with the words kept as a note
  (``noted``); otherwise unreadable (the booth asks again about that fact only).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from . import answer_support as _support
from .answer_support import ItemTerms, interpret_answer
from .item_mentions import term_score, tokens
from .understand import understand

__all__ = ["ChoiceEdit", "YesNoEdit", "read_choice_edit", "read_yes_no_edit"]

_NONE_CODES = frozenset({"none", "hicbiri"})
# Folded word starts that take the clause's options out of the list.
_REMOVAL = ("degil", "yok", "cikar", "haric")
# Clause boundaries in the original text (lists are said with commas, "ve", "ile", "bir de").
_CLAUSE = re.compile(r"[.;!?,\n:/]+|\b(?:ama|fakat|ancak|ve|ile|veya|ya da)\b", re.IGNORECASE)
# Words that carry no content of their own in an edit (folded).
_FILLER = frozenset(
    (
        "bazen biraz cok az da de ki mi mu ya yani hem sadece ayrica simdi suan an su bu artik hep "
        "hepsi falan filan gibi diye dedim ben bende benim bana var evet hayir tamam oluyor oluyo "
        "taraf tarafta tarafim yer yerde yerim agri agrisi agriyor agriyo"
    ).split()
)


@dataclass(frozen=True)
class ChoiceEdit:
    #: The new list of codes, or None when the words give no readable list.
    codes: list[str] | None
    #: Clauses (the patient's words) with content no option explains.
    unmatched: tuple[str, ...] = ()


@dataclass(frozen=True)
class YesNoEdit:
    value: str | None
    #: Read from the item's own term, not a yes/no word: keep the words as a note.
    noted: bool = False


def _is_removal(word: str) -> bool:
    return word.startswith(_REMOVAL)


def _clause_codes(item: ItemTerms, words: Sequence[str]) -> list[str]:
    text = " ".join(words)
    if not text:
        return []
    found = [c.value for c in understand(item, text).candidates]
    found += [c.value for c in interpret_answer(item, text)]
    return list(dict.fromkeys(v for v in found if isinstance(v, str) and v in item.options))


def _explained(word: str, item: ItemTerms, codes: Sequence[str]) -> bool:
    for code in codes:
        for text in item.options.get(code, ()):
            if any(_support._token_match(t, word) for t in _support._tokens(text)):
                return True
    return False


def read_choice_edit(item: ItemTerms, previous: object, text: str) -> ChoiceEdit:
    """The edit's words → the new option list (see the module docstring)."""
    add: list[str] = []
    remove: set[str] = set()
    unmatched: list[str] = []
    for clause in _CLAUSE.split(text):
        if not clause or not clause.strip():
            continue
        words = _support._tokens(clause)
        removal = any(_is_removal(w) for w in words)
        kept = [w for w in words if not _is_removal(w)]
        codes = _clause_codes(item, kept)
        if removal:
            remove.update(codes)
        else:
            add += [c for c in codes if c not in add]
        left = [
            w
            for w in kept
            if len(w) >= 3
            and not w.isdigit()
            and w not in _FILLER
            and w not in _support._STOP
            and not _explained(w, item, codes)
        ]
        if left:
            unmatched.append(clause.strip())
    if not add and not remove:
        return ChoiceEdit(None, tuple(unmatched))
    before = [c for c in previous if isinstance(c, str)] if isinstance(previous, list) else []
    real_added = [c for c in add if c not in _NONE_CODES]
    if real_added or not add:
        merged = [c for c in dict.fromkeys([*before, *real_added]) if c not in _NONE_CODES]
    else:
        merged = [c for c in add if c in _NONE_CODES][:1]
    merged = [c for c in merged if c not in remove]
    return ChoiceEdit(merged or None, tuple(unmatched))


def read_yes_no_edit(item: ItemTerms, text: str) -> YesNoEdit:
    """``understand``'s single reading; a typed abstention (``Understanding.abstain``) is None; no
    reading at all with an item term is "yes" (noted), else None."""
    reading = understand(item, text)
    if reading.abstain is not None:
        return YesNoEdit(None)  # a typed abstention ("şimdi yok" to a past event): ask again
    values = {c.value for c in reading.candidates}
    if len(values) == 1 and values <= {"yes", "no", "unknown"}:
        return YesNoEdit(next(iter(values)))
    if not values and term_score(item, tokens(text)) > 0:
        return YesNoEdit("yes", noted=True)
    return YesNoEdit(None)
