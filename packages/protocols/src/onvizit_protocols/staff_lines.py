"""Pack revision 18 (sign-off item 4, sim review r21 C12): the staff-only "Doktor dikkatine" lines of a pack.

Each :class:`~onvizit_protocols.dsl.StaffLine` holds over confirmed answers (never a told value that is not
yet checked, P2). The lines are signed Turkish staff text, shown only in the staff handoff: never shown or
spoken to the patient, never translated, never triage, never advice. Pure and deterministic.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .triage import evaluate_predicate

__all__ = ["STAFF_LINE_PREFIX_TR", "staff_lines_tr"]

#: The signed prefix of the staff-only lines (the medicine checks' "Doktor dikkatine", revision 11).
STAFF_LINE_PREFIX_TR = "Doktor dikkatine"


def staff_lines_tr(pack: Any, answers: Mapping[str, Any]) -> list[str]:
    """The pack's staff lines that hold on ``answers`` (item → value, or → ``{"value": …}``), in pack
    order: "Doktor dikkatine: <text>", with ", <qualifier label>: a, b" for the qualifiers that hold."""
    values = {k: (v.get("value") if isinstance(v, Mapping) else v) for k, v in answers.items()}
    values = {k: v for k, v in values.items() if v is not None}
    out: list[str] = []
    for line in getattr(pack, "staff_lines", ()) or ():
        if not evaluate_predicate(line.when, values):
            continue
        text = f"{STAFF_LINE_PREFIX_TR}: {line.line_tr}"
        held = [q.word_tr for q in line.qualifiers or () if evaluate_predicate(q.when, values)]
        if held and line.qualifier_label_tr:
            text += f", {line.qualifier_label_tr}: {', '.join(dict.fromkeys(held))}"
        out.append(text)
    return out
