"""The completion status of a pre-visit (owner decision 221, 2026-12-26, as amended).

An unanswered or unreached item is empty in the answers and the form; the visit's incompleteness is one
status, always filled, shown as one row on the staff card and one field of the hospital's query answer:
``complete``, ``ended_early`` (the patient asked to finish) or ``abandoned`` (the page was closed, or the
visit timed out). The per-item ids of ``_onvizit.completion`` (``presented_unanswered``, ``not_reached``,
``skipped_by_patient``, ``not_asked_by_design``, ``covered_by``) are machine data only and never rendered.

The producer (``previsit_flow``) writes ``_onvizit.completion`` on every visit. Content written before it
has either no block (a whole pre-visit) or RB-63's ``{"status": "incomplete", "reason": …}``; both are read
here, so the status is never blank. Pure: no I/O.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

STATUSES = ("complete", "ended_early", "abandoned")

#: RB-63's stop reasons, as the status they mean.
_REASONS = {"finish_early": "ended_early", "abandoned": "abandoned", "timeout": "abandoned"}

#: The staff card's and the query answer's words. Drafted by C-RESUME for decision 221; NOT SIGNED until
#: the owner signs them (they replace the signed "Tamamlanmadı" of decision 126).
LABEL_TR = "Tamamlanma durumu"
LABEL_EN = "Completion"
STATUS_TR = {"complete": "Tamamlandı", "ended_early": "Erken bitirildi", "abandoned": "Yarıda kaldı"}
STATUS_EN = {"complete": "Complete", "ended_early": "Ended early", "abandoned": "Not finished"}


def status_of(extras: Mapping[str, Any] | None, row_completion: str | None = None) -> str:
    """The visit's status from its ``_onvizit`` block and, when known, the row's ``completion`` column.

    A block with one of :data:`STATUSES` is taken as it is. RB-63's ``incomplete`` is read by its reason
    (no reason: ``abandoned``). A block that is there but says anything else (an unknown status, not a
    mapping) is ``abandoned``: never a false ``complete`` (C-MED, decision 221). No block at all:
    ``complete`` only on a row marked ``complete``, else ``abandoned``. A row written before RB-63
    (migration 0022, ``completion`` NULL) may be a patient's own early finish, which wrote a row then,
    so NULL cannot be read as whole; a caller with no row reads ``abandoned`` too.
    """
    if not isinstance(extras, Mapping) or "completion" not in extras:
        return "complete" if row_completion == "complete" else "abandoned"
    block = extras.get("completion")
    status = block.get("status") if isinstance(block, Mapping) else None
    if status in STATUSES:
        return str(status)
    if status == "incomplete" and isinstance(block, Mapping):
        return _REASONS.get(str(block.get("reason")), "abandoned")
    return "abandoned"
