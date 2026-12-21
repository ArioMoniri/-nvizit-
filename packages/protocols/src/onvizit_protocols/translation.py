"""The check of a machine translation of a patient's question for the doctor (owner decision 118).

A session that did not run in Turkish keeps the patient's questions for the doctor
(``_onvizit.patient_questions``, decision 106) in the patient's own words; the model lane adds a
Turkish translation beside them (``text_tr``, ``machine_translated: true``). It is doctor-facing only:
the model never writes a text a patient sees. A translation is a translation and nothing else, so
:func:`check` refuses one that is empty, longer than :func:`limit` (the extraction lane's 200-character
rule for a free-text value, scaled to the question's length), carries markup or an address, is the
question itself untranslated, adds sentences (an answer, an explanation) or names one of the patient's
identifiers. The lane runs it and the API runs it again; a refused translation is no translation and
the record keeps the patient's words alone (``machine_translated: false``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from .dialogue import fold

__all__ = ["MAX_LENGTH", "REASONS", "VERSION", "check", "clean", "limit"]

VERSION = "question-translation-guard.v1"
REASONS = frozenset({"empty", "too_long", "markup", "untranslated", "added_sentences", "identifier"})
#: The extraction lane's bound for a free-text value (``lanes.extract.machine_translated``).
BASE_LENGTH = 200
MAX_LENGTH = 4000
#: Tags, entities, emphasis, code, headings, links, addresses and JSON: a translation carries none.
_MARKUP = re.compile(r"<[^>]*>|&#?[a-z0-9]+;|\*\*|__|`|(?m:^\s*#)|\]\(|https?:|www\.|[{}]", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?؟…]+")


def clean(text: str) -> str:
    """The translation as stored: each line's spaces collapsed, empty lines dropped."""
    if not isinstance(text, str):
        return ""
    return "\n".join(" ".join(line.split()) for line in text.splitlines() if line.strip())


def limit(original: str) -> int:
    """The longest translation of ``original``: 200 characters, or twice the question's length when
    that is more, never above :data:`MAX_LENGTH`."""
    return min(MAX_LENGTH, max(BASE_LENGTH, 2 * len(original)))


def _sentences(text: str) -> int:
    return len(_SENTENCE_END.findall(text))


def check(original: str, text: str, *, identifiers: Iterable[str] = ()) -> list[str]:
    """Why ``text`` is not a usable Turkish translation of ``original`` (codes of :data:`REASONS`);
    an empty list means it is."""
    text = clean(text)
    if not text:
        return ["empty"]
    reasons = []
    if len(text) > limit(original):
        reasons.append("too_long")
    if _MARKUP.search(text):
        reasons.append("markup")
    folded = fold(" ".join(text.split()))
    if folded == fold(" ".join(original.split())):
        reasons.append("untranslated")
    if _sentences(text) > _sentences(original) + 1:
        reasons.append("added_sentences")
    if any(len(i.strip()) >= 2 and fold(i.strip()) in folded for i in identifiers):
        reasons.append("identifier")
    return reasons
