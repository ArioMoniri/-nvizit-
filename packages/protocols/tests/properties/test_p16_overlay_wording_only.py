"""P16: an approved wording overlay changes wording and clip keys only.

Every session the machine drives is replayed through a second engine whose registry has an overlay on
every editable wording of every department. Item ids, option codes, the question order, triage, red
flags, thresholds and every other part of the state are identical; only the texts and their clip keys
differ, and they are exactly the overlay texts."""

from __future__ import annotations

from typing import Any

from conftest import REPO_PACKS
from hypothesis.stateful import invariant

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.open_prompts import OPENING_ITEM
from onvizit_protocols.overlay import Overlay, editable_keys, text_sha256
from properties.machine import REGISTRY, SessionMachine
from properties.settings import MACHINE

MARK = " (onaylı)"
#: Where wording, or a key derived from wording, sits in a state.
TEXT_KEYS = frozenset(
    {"text_tr", "help_tr", "why_tr", "value_tr", "confirm_tr", "clip_sha256", "readback_text_tr", "lines"}
)


def _overlaid() -> PackRegistry:
    registry = PackRegistry.load(REPO_PACKS)
    overlays = []
    for dept in registry.departments():
        signed = registry.signed_localized(dept.code, "tr")
        for key in editable_keys(registry.pack(dept.code)):
            text = signed.clips[key].text
            overlays.append(Overlay(dept.code, "tr", key, text_sha256(text), text[:580] + MARK))
    registry.set_overlays(overlays)
    return registry


OVERLAID = _overlaid()
OVERLAID_ENGINE = SessionEngine(OVERLAID)


def structure(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: structure(v) for k, v in node.items() if k not in TEXT_KEYS}
    if isinstance(node, list):
        return [structure(v) for v in node]
    return node


class P16Machine(SessionMachine):
    @invariant()
    def overlay_changes_wording_only(self) -> None:
        other = OVERLAID_ENGINE.replay(self.events)
        assert structure(other.model_dump(mode="json")) == structure(self.state.model_dump(mode="json"))
        q, signed = other.question, self.state.question
        if q is not None and signed is not None:
            base = signed["text_tr"]
            if signed["item_id"] == OPENING_ITEM and signed["text_tr"] == REGISTRY.open_prompts.prompts.get(
                self.p.department_code
            ):
                # RB-22: an approved panel overlay of the opening wins over the open prompt.
                base = self.p.items[OPENING_ITEM].text_tr
            assert q["text_tr"] == base[:580] + MARK
            assert q["clip_sha256"] == clip_sha256(normalise_clip_text(q["text_tr"]))
            assert q["clip_sha256"] != signed["clip_sha256"]
            assert [o["code"] for o in q["options"]] == [o["code"] for o in signed["options"]]
            assert all(o["text_tr"].endswith(MARK) for o in q["options"])
        # RED scripts are not editable: the same text and clip key with and without overlays.
        assert other.red == self.state.red
        assert other.triage == self.state.triage


TestP16Machine = P16Machine.TestCase
TestP16Machine.settings = MACHINE


def test_p16_packs_rules_and_hashes_are_the_signed_ones() -> None:
    for dept in REGISTRY.departments():
        signed, overlaid = REGISTRY.pack(dept.code), OVERLAID.pack(dept.code)
        assert overlaid.hash == signed.hash
        assert overlaid.items == signed.items  # ids, kinds, tiers, red-flag marks, option codes, bounds
        assert overlaid.red_rules == signed.red_rules and overlaid.yellow_rules == signed.yellow_rules
        assert overlaid.triggers == signed.triggers and overlaid.protections == signed.protections
        assert overlaid.red_scripts == signed.red_scripts and overlaid.budget == signed.budget
        loc = OVERLAID.localized(dept.code, "tr")
        assert loc.red_scripts == REGISTRY.localized(dept.code, "tr").red_scripts
        assert loc.triage_texts == REGISTRY.localized(dept.code, "tr").triage_texts
        assert loc.labels == REGISTRY.localized(dept.code, "tr").labels
        assert {i: list(o) for i, o in loc.options.items()} == {
            i: [o.code for o in item.options] for i, item in signed.items.items()
        }
