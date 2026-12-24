"""C-MED rule 8030730655 (#271, v1.0.1): «Bitir», the patient's own "finish now".

The first «Bitir» (``finish_early_requested`` reason :data:`REASON`) asks the red flags still due
(``_red_flags_due``) once, in pack order, as one short batch; every question there stays skippable and an
«evet» gives RED as usual. A second «Bitir» inside the batch, or :data:`REASON_NOW`, ends at once. Ordering
and cutting only (P2, P6): triage reads answers alone, so a red flag that was not asked stays unknown, never
a "no", and no rule reads it as answered.

The visit is then saved incomplete (``completion.reason`` ``finish_early``) with what was told; staff see
:func:`staff_line` (not RED: RED or not-red only) and, when the read-back was not approved,
:data:`STORY_UNAPPROVED_TR`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

__all__ = [
    "MARK_TR",
    "REASON",
    "REASON_NOW",
    "REASONS",
    "STORY_UNAPPROVED_TR",
    "record",
    "staff_line",
]

#: The first «Bitir»: the outstanding red flags are asked once, then the visit ends.
REASON = "bitir"
#: End at once (a second «Bitir» inside the batch is read as this).
REASON_NOW = "bitir_now"
REASONS = frozenset({REASON, REASON_NOW})
#: Staff only, Turkish (C-MED rule 8030730655, items 4 and 5).
MARK_TR = "Erken bitirildi"
STORY_UNAPPROVED_TR = "Hasta öyküyü onaylamadı"


def staff_line(unasked: int) -> str | None:
    """The staff line at the top when red flags went unasked (C-MED item 4); None when none did."""
    if unasked <= 0:
        return None
    return f"{MARK_TR}: {unasked} güvenlik sorusu sorulmadı — yüz yüze sorun."


def record(labels: Mapping[str, str], unasked: Sequence[str]) -> dict[str, Any]:
    """The row's ``_onvizit.finished_early`` block of a «Bitir» visit (the «Erken bitirildi» mark): the
    red flags left without an answer, with their staff labels, and the staff line (None when none)."""
    return {
        "unasked": [{"item_id": i, "label_tr": labels.get(i, i)} for i in unasked],
        "line_tr": staff_line(len(unasked)),
    }
