"""Owner decision 177: who asks each signed question. Viva the main questions; Vida, after the hand-over
line, the department's prepared follow-up questions (an item of the department pack itself, in its
``details`` section, tier T2 or T3, not a red flag); Vela only the questions the model writes."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from onvizit_protocols import PackRegistry, voices

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


def item(section="details", tier="T2", red_flag=False):
    return SimpleNamespace(section=section, tier=tier, red_flag=red_flag)


def test_the_rule_by_kind():
    assert voices.asker(item(), own=True) == "vida"  # a department's prepared follow-up
    assert voices.asker(item(tier="T3"), own=True) == "vida"
    assert voices.asker(item(), own=False) == "viva"  # a common or differential pack's item
    assert voices.asker(item(red_flag=True), own=True) == "viva"  # a red flag: always the host
    assert voices.asker(item(tier="T0"), own=True) == "viva"  # the main questions
    assert voices.asker(item(tier="T1"), own=True) == "viva"
    assert voices.asker(item(section="complaint"), own=True) == "viva"
    assert voices.asker(item(section="warning_signs"), own=True) == "viva"


def test_on_the_signed_packs():
    reg = PackRegistry.load(PACKS)
    cardio = reg.pack("kardiyoloji")
    # The department's own items only (the included common and differential packs are not its own).
    assert "cp_duration" in cardio.own_items and "onset" not in cardio.own_items
    assert voices.asker(cardio.items["cp_duration"], "cp_duration" in cardio.own_items) == "vida"
    assert voices.asker(cardio.items["cp_rest_20min"], True) == "viva"  # T0 red flag
    assert voices.asker(cardio.items["onset"], "onset" in cardio.own_items) == "viva"
    vida = [
        (d.code, i.id)
        for d in reg.departments()
        for i in reg.pack(d.code).items.values()
        if voices.asker(i, i.id in reg.pack(d.code).own_items) == "vida"
    ]
    assert vida and all(not reg.pack(code).items[i].red_flag for code, i in vida)
