"""Pack revision 18 (sign-off item 4, sim review r21 C12): the staff-only "Doktor dikkatine" lines of a pack.

Each :class:`~onvizit_protocols.dsl.StaffLine` holds over confirmed answers (never a told value that is not
yet checked, P2). Pack revision 22 (sign-off item SC6): a line marked ``told_in_red`` may, in a RED session
only, also hold with the told, unconfirmed values of items that have no confirmed answer; it then names those
items, "(doğrulanmadı: <signed labels>)". The lines are signed Turkish staff text, shown only in the staff
handoff: never shown or spoken to the patient, never translated, never triage, never advice. Pure and
deterministic.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .red_core import predicate_items
from .triage import evaluate_predicate

__all__ = ["STAFF_LINE_PREFIX_TR", "TOLD_MARK_TR", "staff_line_entries", "staff_lines_tr", "told_for_lines"]

#: The signed prefix of the staff-only lines (the medicine checks' "Doktor dikkatine", revision 11).
STAFF_LINE_PREFIX_TR = "Doktor dikkatine"
#: Pack revision 22 (sign-off item SC6): the signed mark of a line that holds only with told values.
TOLD_MARK_TR = "doğrulanmadı"
#: Told values never used to complete a line: a "no" or an "unknown" can only take a line away.
_NOT_USED = frozenset({"no", "unknown"})


def told_for_lines(pending: Iterable[Any]) -> dict[str, Any]:
    """Pack revision 22 (sign-off item SC6): ``{item_id: value}`` of the told, unconfirmed facts a
    ``told_in_red`` line may read (the engine's ``pending_confirmations``): never a fact in conflict, an
    item told two different values, a "no" or an "unknown"."""
    seen: dict[str, Any] = {}
    clash: set[str] = set()
    for f in pending:
        if not isinstance(f, Mapping) or not isinstance(f.get("item_id"), str) or "value" not in f:
            continue
        item, value = f["item_id"], f["value"]
        if f.get("conflict") or (item in seen and seen[item] != value):
            clash.add(item)
        seen.setdefault(item, value)
    return {
        k: v
        for k, v in seen.items()
        if k not in clash and v is not None and not (isinstance(v, str) and v in _NOT_USED)
    }


def staff_lines_tr(
    pack: Any,
    answers: Mapping[str, Any],
    told: Mapping[str, Any] | None = None,
    red: bool = False,
) -> list[str]:
    """The texts of :func:`staff_line_entries`, in pack order (the cloud staff view's prompts)."""
    return [e["text_tr"] for e in staff_line_entries(pack, answers, told, red)]


def staff_line_entries(
    pack: Any,
    answers: Mapping[str, Any],
    told: Mapping[str, Any] | None = None,
    red: bool = False,
) -> list[dict[str, Any]]:
    """The pack's staff lines that hold on ``answers`` (item → value, or → ``{"value": …}``), in pack
    order: "Doktor dikkatine: <text>", with ", <qualifier label>: a, b" for the qualifiers that hold.
    Pack revision 22 (sign-off item SC6): with ``red`` (the session's level is RED), a line marked
    ``told_in_red`` that does not hold on ``answers`` alone may hold with ``told`` (:func:`told_for_lines`;
    a confirmed answer always wins over a told value): it then ends "(doğrulanmadı: <labels>)", the signed
    labels of the told items its ``when`` reads.

    Each entry is ``{"rule_id", "item_ids", "text_tr"}``: the line's signed id, the items its ``when``
    reads that have an answer (or the told value it used), in the pack's item order, and the
    text. Never a level."""
    values = {k: (v.get("value") if isinstance(v, Mapping) else v) for k, v in answers.items()}
    values = {k: v for k, v in values.items() if v is not None}
    extra = {
        k: v
        for k, v in (told or {}).items()
        if k not in values and v is not None and not (isinstance(v, str) and v in _NOT_USED)
    }
    items = getattr(pack, "items", {}) or {}
    out: list[dict[str, Any]] = []
    for line in getattr(pack, "staff_lines", ()) or ():
        unconfirmed: list[str] = []
        used = values
        if not evaluate_predicate(line.when, values):
            if not (red and getattr(line, "told_in_red", False) and extra):
                continue
            if not evaluate_predicate(line.when, {**values, **extra}):
                continue
            read = [k for k in extra if k in predicate_items(line.when)]
            both = used = {**values, **extra}
            # The told items the line needs (without one of them it does not hold); all of them read
            # when no single one is needed.
            needed = [
                k
                for k in read
                if not evaluate_predicate(line.when, {i: v for i, v in both.items() if i != k})
            ]
            unconfirmed = [str(getattr(items.get(k), "label_tr", None) or k) for k in needed or read]
        text = f"{STAFF_LINE_PREFIX_TR}: {line.line_tr}"
        held = [q.word_tr for q in line.qualifiers or () if evaluate_predicate(q.when, values)]
        if held and line.qualifier_label_tr:
            text += f", {line.qualifier_label_tr}: {', '.join(dict.fromkeys(held))}"
        if unconfirmed:
            text += f" ({TOLD_MARK_TR}: {', '.join(dict.fromkeys(unconfirmed))})"
        reads = predicate_items(line.when)
        read_items = [k for k in items if k in reads] + sorted(k for k in reads if k not in items)
        item_ids = [k for k in read_items if k in used] or read_items
        out.append({"rule_id": str(line.id), "item_ids": item_ids, "text_tr": text})
    return out
