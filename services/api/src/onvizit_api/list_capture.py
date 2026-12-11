"""Medicine, allergy and condition capture for the list items (``medicine_list``, ``allergy_list``,
``chronic_illness_list``): the parsed entries on the interpret response, and the patient-confirmed
entries kept with the answer for staff.

The signed item is unchanged: the confirmed answer is still its free text (the value the patient
confirmed, vaulted as before). The structured entries ride along: names in the vault
(``entries_ref``), the lexicon version and each entry's match result and decision in the event
itself (P15: a replay reads them back, never re-matches against a newer lexicon). They never reach
triage (P2) and never the signed document. Nothing here logs; metrics carry counts and reasons only.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any

from onvizit_protocols.medicines import (
    UNITS,
    Entry,
    LexiconError,
    Lexicons,
    apply_stt,
    entry_line_tr,
    frequency_tr,
    list_kind,
    load_lexicons,
    low_words,
    numbers_unsure,
    parse_list,
)

from onvizit_api.metrics import LIST_ENTRIES, LIST_ENTRY_DECISIONS, STT_UNSURE

__all__ = [
    "DECISION_TR",
    "MAX_ENTRIES",
    "confirmed_entries",
    "event_meta",
    "interpret_entries",
    "lexicons_for",
    "staff_lines",
    "unconfirmed_entries",
    "unsure_numbers",
]

logger = logging.getLogger("onvizit.lists")
MAX_ENTRIES = 30
#: Static staff labels (Turkish, staff only, not patient-facing): how each entry came to be.
DECISION_TR = {
    "confirmed": "hasta onayladı",
    "corrected": "hasta düzeltti",
    "typed": "hasta yazdı",
    "dont_know": "hasta adını bilmiyor",
    "unconfirmed": "doğrulanmadı",
}
_DECISIONS = tuple(DECISION_TR)
#: Item kinds whose low-confidence numbers are checked with the patient.
NUMBER_KINDS = frozenset({"number", "scale", "duration"})


@cache
def lexicons_for(lexicon_dir: str, packs_dir: str) -> Lexicons | None:
    """The signed lexicons (``ONVIZIT_LEXICON_DIR``, else ``content/lexicon`` beside the packs), or
    None when they are missing or invalid: the booth then works as before, without entries."""
    root = Path(lexicon_dir) if lexicon_dir else Path(packs_dir).parent / "lexicon"
    try:
        return load_lexicons(root)
    except (OSError, LexiconError) as exc:
        logger.warning("lexicon_unavailable", extra={"reason": type(exc).__name__})
        return None


def _wire(e: Entry) -> dict[str, Any]:
    d = e.as_dict()
    d.pop("start", None)
    d.pop("end", None)
    return d


def interpret_entries(
    lex: Lexicons | None, item_id: str, language: str, text: str, stt_words: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]] | None:
    """The entries of a list answer with status ``ok`` / ``check`` / ``unknown`` (a name heard with
    low speech-to-text confidence is ``check``), or None for any other item. Conditions are read
    in Turkish sessions only (the conditions lexicon is Turkish); drug names are international."""
    kind = list_kind(item_id)
    if lex is None or kind is None or (kind == "conditions" and language != "tr"):
        return None
    entries = apply_stt(parse_list(kind, text, lex), low_words(stt_words))[:MAX_ENTRIES]
    for e in entries:
        LIST_ENTRIES.labels(kind=kind, status=e.status, reason=e.reason or "none").inc()
    return [_wire(e) for e in entries]


def unsure_numbers(kind: str | None, text: str, stt_words: Sequence[Mapping[str, Any]]) -> bool:
    """A number item whose number was heard with low speech-to-text confidence (only when the relay
    sent word probabilities)."""
    if kind not in NUMBER_KINDS or not stt_words:
        return False
    unsure = numbers_unsure(text, low_words(stt_words))
    if unsure:
        STT_UNSURE.labels(kind=kind).inc()
    return unsure


def _number(v: Any) -> int | float | None:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) or v < 0:
        return None
    return v


def confirmed_entries(
    lex: Lexicons | None, item_id: str, raw: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The patient-confirmed entries sent with ``POST /answers``, checked against the lexicon: an
    ingredient or condition code the lexicon does not know is dropped (the name the patient typed
    stays). Raises ``ValueError`` for a malformed entry."""
    kind = list_kind(item_id)
    out: list[dict[str, Any]] = []
    for e in list(raw)[:MAX_ENTRIES]:
        decision = e.get("decision")
        if decision not in _DECISIONS or decision == "unconfirmed":
            raise ValueError("decision")
        name = e.get("name")
        said = e.get("said")
        if name is not None and not isinstance(name, str) or said is not None and not isinstance(said, str):
            raise ValueError("text")
        ingredient = e.get("ingredient") if kind != "conditions" else None
        code = e.get("code") if kind == "conditions" else None
        if lex is not None and isinstance(ingredient, str) and ingredient not in lex.medicines.ingredients:
            ingredient = None
        if (
            lex is not None
            and isinstance(code, str)
            and code not in {c.code for c in lex.conditions.conditions}
        ):
            code = None
        if lex is not None and kind != "conditions" and ingredient is None and isinstance(name, str):
            ingredient = lex.medicines.ingredient_of(name)
        if lex is not None and kind == "conditions" and code is None and isinstance(name, str):
            code = lex.conditions.code_of(name)
        unit = e.get("unit") if e.get("unit") in UNITS else None
        freq = e.get("frequency") if isinstance(e.get("frequency"), Mapping) else None
        match = e.get("match") if e.get("match") in ("exact", "fuzzy", "unknown") else "unknown"
        score = _number(e.get("score"))
        out.append(
            {
                "said": (said or "").strip()[:200],
                "name": (name or "").strip()[:120] or None,
                "ingredient": ingredient if isinstance(ingredient, str) else None,
                "code": code if isinstance(code, str) else None,
                "dose": _number(e.get("dose")),
                "unit": unit,
                "frequency": dict(freq) if freq else None,
                "match": match,
                "score": round(float(score), 3) if score is not None else 0.0,
                "decision": decision,
            }
        )
        LIST_ENTRY_DECISIONS.labels(kind=kind or "none", outcome=decision).inc()
    return out


def unconfirmed_entries(lex: Lexicons | None, item_id: str, language: str, text: str) -> list[dict[str, Any]]:
    """An older booth sent no entries: the server's own reading, every entry marked
    ``unconfirmed`` for staff (never a silent guess)."""
    found = interpret_entries(lex, item_id, language, text, ())
    return [
        {
            **{
                k: e.get(k)
                for k in ("said", "name", "ingredient", "code", "dose", "unit", "frequency", "match", "score")
            },
            "decision": "unconfirmed",
        }
        for e in found or []
    ]


def event_meta(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """What the event itself records per entry (no names): the match, its score and the decision."""
    return [
        {"match": e.get("match"), "score": e.get("score"), "decision": e.get("decision")} for e in entries
    ]


def staff_lines(entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Staff view of the entries (Turkish): the line, the fields and how it came to be."""
    out = []
    for e in entries:
        decision = str(e.get("decision") or "unconfirmed")
        out.append(
            {
                "line_tr": entry_line_tr(e),
                "said": e.get("said"),
                "name": e.get("name"),
                "ingredient": e.get("ingredient"),
                "code": e.get("code"),
                "dose": e.get("dose"),
                "unit": e.get("unit"),
                "frequency_tr": frequency_tr(e.get("frequency")),
                "decision": decision,
                "decision_tr": DECISION_TR.get(decision, DECISION_TR["unconfirmed"]),
            }
        )
    return out
