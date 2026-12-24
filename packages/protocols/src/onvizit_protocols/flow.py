"""Flow coherence for the model lanes (issue #424): the model can't scramble the question order.

On the pod, with the model wired, the booth's questions jumped between unrelated topics. The engine's
candidate slice is a whole follow-up group (every red flag and T0 question of every module, or every
optional question of the department when nothing related is left, or every eligible item when the story
told nothing), so a model ranking (the live ranker, a background rank plan) could pull any of them next.
And a model step cut at the interactive budget fell back to the rules' order, so on alternate steps the
order flipped between the model's plan and the rules'. The planner, told only the department, added
questions of unrelated complaints.

These pure functions keep the flow coherent; they only narrow what the model may choose (never what is
asked: P3, P6, P8 are the engine's, and the rules' order is unchanged):

* :func:`block_key`: an item's block, its follow-up group, its tier and its module (or, without one, its
  section).
* :func:`model_slice`: what a model lane may pick now: the engine's slice, inside the block the rules'
  order is in (the block of the slice's head), up to the block's first gate (an item whose answer opens
  questions keeps its place), and only while every earlier question of this block came
  from a model lane. Once a step of a block fell back to the rules' order, the rest of that block keeps
  it; a cut never hands the block back to the model mid-way.
* :func:`plan_scope`: the items the planner may add: those of the modules the told complaint belongs to
  or a trigger on a told item would open. Nothing told: nothing to plan around.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .compiler import CompiledPack
from .frontier import follow_up_group, order_phase
from .red_core import predicate_items

__all__ = [
    "keep_in_scope",
    "MODEL_CHOOSERS",
    "block_key",
    "block_run",
    "current_block",
    "gate_items",
    "model_slice",
    "plan_scope",
    "told_items",
]

#: The ``chosen_by`` of a question a model lane chose (``question_presented``).
MODEL_CHOOSERS = frozenset({"ranker", "ranker_plan"})

#: Answer sources that are the patient's story (a told fact confirmed at the check), not an answer.
_TOLD_SOURCES = frozenset({"narrative", "narrative_edit"})


def _get(state: Any, key: str) -> Any:
    return state.get(key) if isinstance(state, Mapping) else getattr(state, key, None)


def block_key(pack: CompiledPack, item_id: str, group: int | None = None) -> tuple[int, str, str]:
    """An item's block: its follow-up group (``group``, else 0 for what the rules' order puts first: a red
    flag, an "Önemli belirtiler" question, the complaint's own T0 question or an item that opens a red flag,
    and 1 for the rest), its phase in the rules' order
    (:func:`~onvizit_protocols.frontier.order_phase`: red flags, complaint, its character, history,
    medicines; C-FLOW kit 3f.2, it was the tier while the rules' order was tier first) and its module, or
    its section when it has none."""
    item = pack.items[item_id]
    if group is None:
        group = 0 if follow_up_group(pack, frozenset(), item_id) == 0 else 1
    return group, str(order_phase(pack, item_id)), str(item.module or item.section)


def _plain_key(pack: CompiledPack, item_id: str) -> tuple[bool, str, str] | None:
    """The block without its follow-up group (asked items have no precedence any more)."""
    item = pack.items.get(item_id)
    if item is None:
        return None
    first = follow_up_group(pack, frozenset(), item_id) == 0
    return first, str(order_phase(pack, item_id)), str(item.module or item.section)


def current_block(pack: CompiledPack, state: Any) -> tuple[int, str, str] | None:
    """The block the rules' order is in: that of the head of the engine's slice."""
    slice_ids = [i for i in _get(state, "candidates") or _get(state, "eligible") or [] if i in pack.items]
    if not slice_ids:
        return None
    head = slice_ids[0]
    return block_key(pack, head, (_get(state, "precedence") or {}).get(head))


def block_run(pack: CompiledPack, state: Any) -> list[Mapping[str, Any]]:
    """The questions presented last, back to the first one of another block: the current block's run so
    far (empty when the block starts now)."""
    slice_ids = [i for i in _get(state, "candidates") or _get(state, "eligible") or [] if i in pack.items]
    if not slice_ids:
        return []
    key = _plain_key(pack, slice_ids[0])
    run: list[Mapping[str, Any]] = []
    for entry in reversed(_get(state, "presented") or []):
        if not isinstance(entry, Mapping) or _plain_key(pack, str(entry.get("item_id"))) != key:
            break
        run.append(entry)
    run.reverse()
    return run


def model_slice(pack: CompiledPack, state: Any) -> list[str]:
    """The items a model lane may pick now, in the rules' order: the engine's slice inside the current
    block, while the block's run so far is the model's only. Empty: the rules' order decides (a block
    that fell back to it once keeps it to its end)."""
    slice_ids = [i for i in _get(state, "candidates") or _get(state, "eligible") or [] if i in pack.items]
    if not slice_ids:
        return []
    precedence = _get(state, "precedence") or {}
    key = block_key(pack, slice_ids[0], precedence.get(slice_ids[0]))
    if any(e.get("chosen_by") not in MODEL_CHOOSERS for e in block_run(pack, state)):
        return []
    block = [i for i in slice_ids if block_key(pack, i, precedence.get(i)) == key]
    # A gate (an item a trigger reads: the child's sex opens the testis question) keeps its place in the
    # rules' order: what its answer opens is asked at once, so a gate moved ahead of its block's other
    # items would split the block (kit 3f, pediatri: sex before age, the testis question between them).
    gates = gate_items(pack)
    if block and block[0] in gates:
        return block[:1]
    cut = next((n for n, i in enumerate(block) if i in gates), len(block))
    return block[:cut]


_GATES: dict[str, frozenset[str]] = {}


def gate_items(pack: CompiledPack) -> frozenset[str]:
    """The items a trigger reads (their answer opens questions)."""
    cached = _GATES.get(pack.hash)
    if cached is None:
        cached = frozenset(i for t in pack.triggers for i in predicate_items(t.when))
        _GATES[pack.hash] = cached
    return cached


def told_items(state: Any) -> frozenset[str]:
    """Items the patient told: pending story facts (never the booth's own implied ones) and told facts
    confirmed at the check."""
    told = {
        str(f.get("item_id"))
        for f in _get(state, "pending_confirmations") or []
        if isinstance(f, Mapping) and f.get("origin") not in ("implied", "answer_check")
    }
    for item_id, answer in (_get(state, "answers") or {}).items():
        if isinstance(answer, Mapping) and answer.get("source") in _TOLD_SOURCES:
            told.add(str(item_id))
    return frozenset(told)


def plan_scope(pack: CompiledPack, told: Iterable[str]) -> frozenset[str]:
    """The items of the told complaint's modules: the modules of the told items and those a trigger
    reading a told item opens (with its own items). Empty when nothing told has a module or a trigger."""
    ids = {i for i in told if i in pack.items}
    if not ids:
        return frozenset()
    modules = {pack.items[i].module for i in ids} - {None}
    extra: set[str] = set()
    for trigger in pack.triggers:
        if set(predicate_items(trigger.when)) & ids:
            modules.update(trigger.activate_modules)
            extra.update(trigger.activate_items)
    return frozenset(
        i
        for i, item in pack.items.items()
        if (item.module is not None and item.module in modules) or i in extra
    )


def keep_in_scope(add_items: Sequence[Any], scope: frozenset[str]) -> list[str]:
    """The planner's additions inside ``scope``, in their order."""
    return [i for i in add_items if isinstance(i, str) and i in scope]
