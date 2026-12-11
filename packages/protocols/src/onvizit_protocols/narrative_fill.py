"""The complaint item is never asked again after the patient told their story.

When the opening narrative has a non-empty patient turn but extraction produced no fact for the
complaint item (the model was cold or down, or did not match ASCII Turkish such as "basim catliyo"),
the API fills it deterministically with the patient's own words of that turn. The fill is a pending
narrative fact written into the same ``facts_extracted`` event, so it goes through the single batched
check (P2) and the log replays the same (P15). A rejected fact puts the item back in the questions.

The onset item is filled the same way when the story says one unambiguous start ("birkaç aydır"), so
the booth never asks again what the patient already said. Two different starts in one story ("2
yıldır şekerim var, ağrı dün başladı") or a boundary reading are never guessed: the item is asked.
"""

from __future__ import annotations

import re
from typing import Any

from .engine import _FREE_TEXT_MAX
from .understand import Duration, onset_buckets, parse_duration

__all__ = [
    "COMPLAINT_ITEM",
    "FREE_TEXT_MAX",
    "ONSET_AMOUNT_ITEM",
    "ONSET_ITEM",
    "ONSET_UNIT_ITEM",
    "complaint_from_narrative",
    "onset_facts_from_narrative",
    "onset_from_narrative",
]

#: The free-text complaint item of ``common.yaml`` and ``common_cocuk.yaml`` (same id in both).
COMPLAINT_ITEM = "chief_complaint"

#: The single-choice onset item of ``common.yaml`` and ``common_cocuk.yaml`` (same id and codes).
ONSET_ITEM = "onset"
#: Its detail items (module ``onset_detail``): unit and amount, when the patient said a number.
ONSET_UNIT_ITEM = "onset_unit"
ONSET_AMOUNT_ITEM = "onset_amount"
ONSET_AMOUNT_MAX = 100
_UNIT_CODES = {"day": "gun", "week": "hafta", "month": "ay", "year": "yil"}

#: Clause breaks: sentence ends, commas, semicolons and line breaks.
_CLAUSE = re.compile(r"[^.,;:!?\n]+")

#: The engine's limit for a free-text value.
FREE_TEXT_MAX = _FREE_TEXT_MAX


def complaint_from_narrative(text: str, limit: int = FREE_TEXT_MAX) -> tuple[str, int, int] | None:
    """The patient's words of a narrative turn, trimmed to ``limit``, with their span in ``text``
    (``start``, ``end``); ``None`` for a blank turn."""
    words = text.strip()
    if not words:
        return None
    start = len(text) - len(text.lstrip())
    words = words[:limit].rstrip()
    return words, start, start + len(words)


def _one_start(text: str) -> tuple[Duration, str, int, int] | None:
    """The single start said in ``text`` (duration, onset code, clause span), or None."""
    found: list[tuple[Duration, str, int, int]] = []
    for clause in _CLAUSE.finditer(text):
        duration = parse_duration(clause.group())
        if duration is None:
            continue
        codes, boundary = onset_buckets(duration)
        if boundary or len(codes) != 1:
            return None
        start = clause.start() + len(clause.group()) - len(clause.group().lstrip())
        found.append((duration, codes[0], start, clause.start() + len(clause.group().rstrip())))
    return found[0] if len(found) == 1 else None


def onset_from_narrative(text: str) -> tuple[str, int, int] | None:
    """The onset option code said in a narrative turn, with the span of the clause that says it;
    ``None`` unless exactly one clause states a start and its reading is one bucket, not a boundary."""
    one = _one_start(text)
    return None if one is None else one[1:]


def onset_facts_from_narrative(text: str) -> list[tuple[str, Any, int, int]]:
    """(item, value, start, end) for the onset and, when the start was said with a whole number of
    days, weeks, months or years ("iki gündür", "3 aydır"), its unit and amount too."""
    one = _one_start(text)
    if one is None:
        return []
    duration, code, start, end = one
    out: list[tuple[str, Any, int, int]] = [(ONSET_ITEM, code, start, end)]
    unit = _UNIT_CODES.get(duration.unit)
    amount = duration.amount
    if (
        unit is not None
        and amount is not None
        and not duration.is_range
        and not duration.relative
        and float(amount).is_integer()
        and 1 <= amount <= ONSET_AMOUNT_MAX
    ):
        out += [(ONSET_UNIT_ITEM, unit, start, end), (ONSET_AMOUNT_ITEM, int(amount), start, end)]
    return out
