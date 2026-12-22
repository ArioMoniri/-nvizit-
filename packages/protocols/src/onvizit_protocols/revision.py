"""Structure revisions from the admin panel: a question or a follow-up switched off, a follow-up's trigger
changed, for one department, and only once a clinician has signed exactly that change.

The signed packs stay the source of truth and are never written. A revision is a small change set on top
of the signed pack of one department (``base_pack_hash``):

* ``deactivate_items``: the question is no longer asked in this department. It becomes ``doctor_completes``
  for this department only (a ``tier_overrides`` row), so the handoff lists it as "Doktor tamamlar": the
  doctor sees it was not asked. The compiler refuses this for a red flag and for an item a RED or YELLOW
  rule reads;
* ``deactivate_triggers``: the follow-up rule no longer opens its questions in this department;
* ``trigger_edits``: a follow-up rule's condition (``when``) or what it opens, in this department.

:func:`revision_problems` runs the protocol checks on a draft before it may be signed: the ids exist, no red
flag or RED-rule input is switched off (the red-flag lock), no follow-up that opens a red-flag question is
switched off or changed, no core (T0) question is switched off, the revised department compiles under every
rule of the compiler, and every red flag and RED-rule input the signed pack can ask can still be asked (P10
reachability). A draft with a problem can never be signed.

:func:`revision_sha256` is the hash a sign-off records (the ``approved_sha256`` scheme of the signed
overlays): the department, the signed pack hash and the canonical change set. The registry applies a
signed revision only while the recorded hash is exactly that of its change set and the signed pack is the
one it was made on (:meth:`~onvizit_protocols.registry.PackRegistry.set_revisions`).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .compiler import CompiledPack, PackCompileError, compile_pack
from .dsl import PackSpec, Predicate, TierOverride, Trigger
from .red_core import RED_CORE_ONLY_ITEMS

__all__ = [
    "SignedRevision",
    "StructureChanges",
    "TriggerEdit",
    "askable_items",
    "lock_reason",
    "revised_pack",
    "revision_problems",
    "revision_sha256",
    "safety_items",
    "trigger_opens",
    "trigger_lock_reason",
]

Ident = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TriggerEdit(_Model):
    """A follow-up rule as changed for one department. A field left out keeps the signed value. ``when`` is a
    predicate as the pack writes it (``{"item": "cough", "eq": "yes"}``, ``all``/``any``/``not``)."""

    when: dict[str, Any] | None = None
    activate_items: list[Ident] | None = None
    activate_modules: list[Ident] | None = None


class StructureChanges(_Model):
    deactivate_items: list[Ident] = Field(default_factory=list, max_length=200)
    deactivate_triggers: list[Ident] = Field(default_factory=list, max_length=200)
    trigger_edits: dict[Ident, TriggerEdit] = Field(default_factory=dict, max_length=200)

    def canonical(self) -> dict[str, Any]:
        """The change set with every list sorted and de-duplicated: the form that is hashed and stored."""
        return {
            "deactivate_items": sorted(set(self.deactivate_items)),
            "deactivate_triggers": sorted(set(self.deactivate_triggers)),
            "trigger_edits": {
                k: v.model_dump(exclude_none=True, by_alias=True)
                for k, v in sorted(self.trigger_edits.items())
            },
        }

    @property
    def empty(self) -> bool:
        return not (self.deactivate_items or self.deactivate_triggers or self.trigger_edits)


@dataclass(frozen=True)
class SignedRevision:
    """A signed revision as the service hands it to the registry (``set_revisions``)."""

    department: str
    base_pack_hash: str
    changes: StructureChanges
    approved_sha256: str


def revision_sha256(department: str, base_pack_hash: str, changes: StructureChanges) -> str:
    payload = {"department": department, "base_pack_hash": base_pack_hash, "changes": changes.canonical()}
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# --- what the pack can ask ------------------------------------------------------------------------------


def _items_of(pred: Predicate | None) -> set[str]:
    if pred is None:
        return set()
    found = {pred.item} if pred.item is not None else set()
    for child in [*(pred.all_ or ()), *(pred.any_ or ())]:
        found |= _items_of(child)
    return found | _items_of(pred.not_)


def trigger_opens(pack: CompiledPack, trigger: Trigger) -> set[str]:
    """The questions a follow-up rule opens: those it names and those of the modules it opens."""
    return {
        i
        for i, item in pack.items.items()
        if i in trigger.activate_items
        or (item.module is not None and item.module in trigger.activate_modules)
    }


def askable_items(pack: CompiledPack) -> frozenset[str]:
    """Every question the department can ask in some session: one outside a module, or one a follow-up
    rule opens when that rule reads a question the patient can still answer or tell in the story (a
    question switched off, or one the doctor completes, never fires a rule). Never a derived item or one
    the doctor completes."""

    def asked(i: str) -> bool:
        item = pack.items[i]
        return item.derived_from is None and not item.doctor_completes

    told = {i for i in pack.items if asked(i)}
    told |= {i for i, it in pack.items.items() if it.derived_from in told}
    found = {i for i, item in pack.items.items() if item.module is None and asked(i)}
    for t in pack.triggers:
        if _items_of(t.when) & told:
            found |= {i for i in trigger_opens(pack, t) if asked(i)}
    return frozenset(found)


def safety_items(pack: CompiledPack) -> frozenset[str]:
    """Red flags and the items a RED rule reads: what P10 needs asked."""
    red_inputs = {i for r in pack.red_rules for i in _items_of(r.when)}
    return frozenset({i for i, it in pack.items.items() if it.red_flag} | red_inputs)


def lock_reason(pack: CompiledPack, item_id: str) -> str | None:
    """Why a question can never be switched off in the panel (a closed code), or None."""
    item = pack.items.get(item_id)
    if item is None:
        return "unknown_item"
    if item.red_flag:
        return "red_flag_locked"
    if any(item_id in _items_of(r.when) for r in pack.red_rules):
        return "red_rule_input_locked"
    if any(item_id in _items_of(r.when) for r in pack.yellow_rules):
        return "rule_input_locked"
    if item_id in RED_CORE_ONLY_ITEMS:
        return "red_core_locked"
    if item.tier == "T0":
        return "core_item_locked"  # the core every session asks (chief complaint, onset, …)
    if item.derived_from is not None:
        return "derived_item"
    if item.doctor_completes:
        return "not_asked"
    return None


def trigger_lock_reason(pack: CompiledPack, trigger_id: str) -> str | None:
    """Why a follow-up rule can never be switched off or changed in the panel, or None: it opens a red-flag
    question or an item a RED rule reads."""
    trigger = next((t for t in pack.triggers if t.id == trigger_id), None)
    if trigger is None:
        return "unknown_trigger"
    if trigger_opens(pack, trigger) & safety_items(pack):
        return "red_flag_trigger_locked"
    return None


# --- applying a revision --------------------------------------------------------------------------------


def _edited(trigger: Trigger, edit: TriggerEdit) -> Trigger:
    data = trigger.model_dump(by_alias=True, exclude_none=True)
    if edit.when is not None:
        data["when"] = edit.when
    if edit.activate_items is not None:
        data["activate_items"] = list(edit.activate_items)
    if edit.activate_modules is not None:
        data["activate_modules"] = list(edit.activate_modules)
    return Trigger.model_validate(data)


def _revise_part(part: PackSpec, changes: StructureChanges) -> PackSpec:
    off = set(changes.deactivate_triggers)
    triggers = [
        _edited(t, changes.trigger_edits[t.id]) if t.id in changes.trigger_edits else t
        for t in part.triggers
        if t.id not in off
    ]
    return part if triggers == list(part.triggers) else part.model_copy(update={"triggers": triggers})


def revised_pack(
    specs: Mapping[str, PackSpec], signed: CompiledPack, changes: StructureChanges
) -> CompiledPack:
    """The department of ``signed`` compiled again with ``changes`` (the other departments are not
    touched). Raises :class:`PackCompileError` when the result breaks a rule of the compiler, and
    ``ValueError`` when a changed condition is not a valid predicate."""
    dept = specs[signed.pack_id]
    commons = {k: _revise_part(v, changes) for k, v in specs.items() if v.kind == "common"}
    dept = _revise_part(dept, changes)
    overrides = {o.item: o for o in dept.tier_overrides or ()}
    for item_id in sorted(set(changes.deactivate_items)):
        item = signed.items.get(item_id)
        if item is None:
            raise PackCompileError(f"{signed.pack_id}: revision names unknown item '{item_id}'")
        old = overrides.get(item_id)
        overrides[item_id] = (
            old.model_copy(update={"doctor_completes": True})
            if old is not None
            else TierOverride(item=item_id, tier=item.tier, doctor_completes=True)
        )
    if changes.deactivate_items:
        dept = dept.model_copy(update={"tier_overrides": list(overrides.values())})
    return compile_pack(dept, commons)


def revision_problems(
    specs: Mapping[str, PackSpec], signed: CompiledPack, changes: StructureChanges
) -> list[str]:
    """Every protocol check ``changes`` fails on the signed department (closed codes with ids), in a fixed
    order; empty when the revision may be signed."""
    problems: list[str] = []
    trigger_ids = {t.id for t in signed.triggers}
    for item_id in sorted(set(changes.deactivate_items)):
        reason = lock_reason(signed, item_id)
        if reason is not None:
            problems.append(f"{reason}:{item_id}")
    for trigger_id in sorted(set(changes.deactivate_triggers) | set(changes.trigger_edits)):
        reason = (
            "unknown_trigger" if trigger_id not in trigger_ids else trigger_lock_reason(signed, trigger_id)
        )
        if reason is not None:
            problems.append(f"{reason}:{trigger_id}")
    for trigger_id in sorted(set(changes.deactivate_triggers) & set(changes.trigger_edits)):
        problems.append(f"trigger_both_off_and_changed:{trigger_id}")
    if problems:
        return problems
    try:
        revised = revised_pack(specs, signed, changes)
    except PackCompileError as exc:
        return [f"compile_error:{str(exc)[:200]}"]
    except (ValidationError, ValueError) as exc:
        return [f"invalid_condition:{type(exc).__name__}"]
    before, after = askable_items(signed), askable_items(revised)
    for item_id in sorted(safety_items(signed) & before - after):
        problems.append(f"red_flag_unreachable:{item_id}")  # P10: every red flag still reachable
    return problems


def applicable(
    revisions: Iterable[SignedRevision], signed_packs: Mapping[str, CompiledPack]
) -> dict[str, SignedRevision]:
    """The revisions the registry may use: signed for exactly their change set, on the signed pack that is
    loaded now. The last one per department wins."""
    out: dict[str, SignedRevision] = {}
    for rev in revisions:
        signed = signed_packs.get(rev.department)
        if signed is None or signed.hash != rev.base_pack_hash:
            continue
        if rev.approved_sha256 != revision_sha256(rev.department, rev.base_pack_hash, rev.changes):
            continue
        out[rev.department] = rev
    return out
