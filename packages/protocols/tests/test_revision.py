"""Structure revisions from the admin panel (question management): the overlay merge, the locks and the
protocol checks a draft must pass before it can be signed."""

from __future__ import annotations

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.revision import (
    SignedRevision,
    StructureChanges,
    TriggerEdit,
    askable_items,
    lock_reason,
    revised_pack,
    revision_problems,
    revision_sha256,
    safety_items,
    trigger_lock_reason,
)

DEPT = "kardiyoloji"


@pytest.fixture
def registry() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _signed(registry: PackRegistry, department: str, changes: StructureChanges) -> SignedRevision:
    base = registry.signed_pack_hash(department)
    return SignedRevision(department, base, changes, revision_sha256(department, base, changes))


def _problems(registry: PackRegistry, changes: StructureChanges, department: str = DEPT) -> list[str]:
    return revision_problems(registry.specs(), registry.signed_pack(department), changes)


def test_a_signed_deactivation_reaches_the_engine_and_changes_the_pack_hash(registry: PackRegistry) -> None:
    before = SessionEngine(registry).replay(Log().start(DEPT).events)
    assert "smoking" in before.active_items
    changes = StructureChanges(deactivate_items=["smoking"])
    assert _problems(registry, changes) == []
    signed_hash = registry.pack_hash(DEPT)
    clips = registry.localized(DEPT, "tr").clips
    registry.set_revisions([_signed(registry, DEPT, changes)])
    assert registry.pack(DEPT).items["smoking"].doctor_completes
    assert registry.pack_hash(DEPT) != signed_hash
    assert registry.signed_pack_hash(DEPT) == signed_hash
    assert registry.revision(DEPT) is not None
    after = SessionEngine(registry).replay(Log().start(DEPT).events)
    assert "smoking" not in after.active_items and "smoking" not in after.eligible
    # Only that department: the others that ask it still do.
    others = [d.code for d in registry.departments() if d.code != DEPT]
    asked = [
        d
        for d in others
        if "smoking" in registry.pack(d).items and not registry.pack(d).items["smoking"].doctor_completes
    ]
    assert asked and all(not registry.pack(d).items["smoking"].doctor_completes for d in asked)
    # Wording is untouched: the signed texts and their clip keys are the same.
    assert registry.localized(DEPT, "tr").clips == clips


def test_a_revision_is_used_only_for_exactly_what_was_signed(registry: PackRegistry) -> None:
    changes = StructureChanges(deactivate_items=["smoking"])
    good = _signed(registry, DEPT, changes)
    other = StructureChanges(deactivate_items=["alcohol_use"])
    tampered = SignedRevision(DEPT, good.base_pack_hash, other, good.approved_sha256)
    stale = SignedRevision(DEPT, "0" * 64, changes, revision_sha256(DEPT, "0" * 64, changes))
    signed_hash = registry.pack_hash(DEPT)
    for rev in (tampered, stale):
        registry.set_revisions([rev])
        assert registry.pack_hash(DEPT) == signed_hash and registry.revision(DEPT) is None
    registry.set_revisions([good])
    assert registry.revision(DEPT) == good
    registry.set_revisions([])  # rollback to the signed pack
    assert registry.pack_hash(DEPT) == signed_hash


def test_the_hash_is_canonical() -> None:
    a = StructureChanges(deactivate_items=["b", "a", "a"])
    b = StructureChanges(deactivate_items=["a", "b"])
    assert revision_sha256(DEPT, "x" * 64, a) == revision_sha256(DEPT, "x" * 64, b)
    assert revision_sha256(DEPT, "x" * 64, a) != revision_sha256("noroloji", "x" * 64, a)


def test_red_flag_lock(registry: PackRegistry) -> None:
    """Red flags, RED-rule inputs and the core can never be switched off from the panel."""
    pack = registry.signed_pack(DEPT)
    red = [i for i in pack.item_order if pack.items[i].red_flag]
    assert red
    for item_id in red:
        assert lock_reason(pack, item_id) == "red_flag_locked"
        assert _problems(registry, StructureChanges(deactivate_items=[item_id])) == [
            f"red_flag_locked:{item_id}"
        ]
    red_inputs = sorted(safety_items(pack) - set(red))
    assert red_inputs, "kardiyoloji's RED rules read items that are not red flags"
    assert all(lock_reason(pack, i) in ("red_rule_input_locked", "derived_item") for i in red_inputs)
    assert lock_reason(pack, "chief_complaint") == "core_item_locked"
    assert lock_reason(pack, "red_core_anything_else") == "red_core_locked"
    assert lock_reason(pack, "nope") == "unknown_item"


def test_a_follow_up_that_opens_a_red_flag_is_locked(registry: PackRegistry) -> None:
    pack = registry.signed_pack(DEPT)
    assert trigger_lock_reason(pack, "t_chest_pain") == "red_flag_trigger_locked"
    off = StructureChanges(deactivate_triggers=["t_chest_pain"])
    assert _problems(registry, off) == ["red_flag_trigger_locked:t_chest_pain"]
    edit = StructureChanges(trigger_edits={"t_chest_pain": TriggerEdit(activate_items=[])})
    assert _problems(registry, edit) == ["red_flag_trigger_locked:t_chest_pain"]


def test_p10_every_red_flag_stays_reachable(registry: PackRegistry) -> None:
    """Switching off the question a red-flag follow-up reads would hide the red flags it opens: in dahiliye a
    told cough opens the coughing-blood red flag (revision 30), in beyin_cerrahisi a back or leg pain the
    bladder/bowel one. Each draft fails P10 and can never be signed."""
    for department, opener, hidden in (
        ("dahiliye", "cough_present", "coughing_blood"),
        ("beyin_cerrahisi", "pain_sites", "bladder_bowel_change"),
    ):
        pack = registry.signed_pack(department)
        assert lock_reason(pack, opener) is None
        assert hidden in askable_items(pack) and pack.items[hidden].red_flag
        problems = _problems(registry, StructureChanges(deactivate_items=[opener]), department)
        assert f"red_flag_unreachable:{hidden}" in problems
        assert all(p.startswith("red_flag_unreachable:") for p in problems)


def test_a_normal_follow_up_can_be_switched_off_or_changed(registry: PackRegistry) -> None:
    off = StructureChanges(deactivate_triggers=["t_smoking_detail"])
    assert _problems(registry, off) == []
    revised = revised_pack(registry.specs(), registry.signed_pack(DEPT), off)
    assert "t_smoking_detail" not in {t.id for t in revised.triggers}
    edit = StructureChanges(
        trigger_edits={
            "t_smoking_detail": TriggerEdit(activate_modules=[], activate_items=["smoking_per_day"])
        }
    )
    assert _problems(registry, edit) == []
    revised = revised_pack(registry.specs(), registry.signed_pack(DEPT), edit)
    trigger = {t.id: t for t in revised.triggers}["t_smoking_detail"]
    assert trigger.activate_items == ["smoking_per_day"] and trigger.activate_modules == []
    # The common pack itself is not changed for the other departments.
    other = {t.id: t for t in registry.pack("noroloji").triggers}["t_smoking_detail"]
    assert other.activate_modules == ["smoking_detail"]


def test_broken_changes_fail_the_checks(registry: PackRegistry) -> None:
    unknown = StructureChanges(deactivate_triggers=["t_nope"], deactivate_items=["nope"])
    assert _problems(registry, unknown) == ["unknown_item:nope", "unknown_trigger:t_nope"]
    bad_when = StructureChanges(
        trigger_edits={"t_smoking_detail": TriggerEdit(when={"item": "nope", "eq": "yes"})}
    )
    assert _problems(registry, bad_when)[0].startswith("compile_error:")
    not_a_predicate = StructureChanges(trigger_edits={"t_smoking_detail": TriggerEdit(when={"eq": "yes"})})
    assert _problems(registry, not_a_predicate)[0].startswith("invalid_condition:")
    both = StructureChanges(
        deactivate_triggers=["t_smoking_detail"],
        trigger_edits={"t_smoking_detail": TriggerEdit(activate_items=[])},
    )
    assert _problems(registry, both) == ["trigger_both_off_and_changed:t_smoking_detail"]


def test_every_department_signed_pack_passes_its_own_checks(registry: PackRegistry) -> None:
    """The empty revision of every department is clean, and every red flag P10 reaches is askable."""
    for dept in registry.departments():
        assert _problems(registry, StructureChanges(), dept.code) == []
        pack = registry.signed_pack(dept.code)
        unreachable = {i for i in safety_items(pack) if pack.items[i].red_flag} - askable_items(pack)
        assert unreachable <= {"coughing_blood"}, (dept.code, sorted(unreachable))
