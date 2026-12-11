"""The complaint item is never asked again after the patient told their story.

When the opening narrative has a non-empty patient turn but extraction produced no fact for the
complaint item (the model was cold or down, or did not match ASCII Turkish such as "basim catliyo"),
the API fills it deterministically with the patient's own words of that turn. The fill is a pending
narrative fact written into the same ``facts_extracted`` event, so it goes through the single batched
check (P2) and the log replays the same (P15). A rejected fact puts the item back in the questions.
"""

from __future__ import annotations

from .engine import _FREE_TEXT_MAX

__all__ = ["COMPLAINT_ITEM", "FREE_TEXT_MAX", "complaint_from_narrative"]

#: The free-text complaint item of ``common.yaml`` and ``common_cocuk.yaml`` (same id in both).
COMPLAINT_ITEM = "chief_complaint"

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
