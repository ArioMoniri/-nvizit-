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
    (no reason: ``abandoned``). No block: ``abandoned`` on a row marked ``incomplete``, else ``complete``.
    """
    block = extras.get("completion") if isinstance(extras, Mapping) else None
    if isinstance(block, Mapping):
        status = block.get("status")
        if status in STATUSES:
            return str(status)
        if status == "incomplete":
            return _REASONS.get(str(block.get("reason")), "abandoned")
    return "abandoned" if row_completion == "incomplete" else "complete"
