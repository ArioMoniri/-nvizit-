"""RB-47: rules, red flags, thresholds, option values and question order are identical for every
answerer. The same log with a parent or a child answering (and with switches in the middle) yields the
same clinical state; only the words differ."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

from conftest import REPO_PACKS
from hypothesis import strategies as st
from hypothesis.stateful import initialize, invariant, precondition

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.answerer import OVERLAY_FILE, child_pack, load_overlay
from onvizit_protocols.dsl import SignOff
from properties.machine import DEPARTMENTS, ENGINE, REGISTRY, SessionMachine
from properties.settings import MACHINE

#: The drafts approved in memory: the strongest case, every parent and child wording in use.
_SIGNED = PackRegistry.load(REPO_PACKS)
_draft = load_overlay(REPO_PACKS.parent / "overlays" / OVERLAY_FILE)
assert _draft is not None
_SIGNED.use_answerer_overlay(
    _draft.model_copy(
        update={"approved": True, "signoff": SignOff(by="test", role="paediatrics", at=dt.date(2026, 12, 19))}
    )
)
SIGNED_ENGINE = SessionEngine(_SIGNED)

#: Everything the rules, the order and the record are made of. Words are compared apart.
CLINICAL = (
    "screen",
    "department",
    "triage",
    "eligible",
    "candidates",
    "precedence",
    "deferred",
    "active_items",
    "askable",
    "progress",
    "time_left_s",
    "stop",
    "coverage",
    "skipped",
    "waived",
    "red_core",
    "pending_confirmations",
    "presented",
    "questions_answered",
    "final_check",
)
#: Question fields that are never worded: what is asked and how it may be answered.
QUESTION = (
    "item_id",
    "kind",
    "unit",
    "allow_skip",
    "allow_unknown",
    "tier",
    "group_id",
    "min",
    "max",
    "told",
)


def with_answerers(events: list[dict[str, Any]], plan: list[tuple[int, str]]) -> list[dict[str, Any]]:
    """``events`` with an ``answerer_set`` put in after the event at each index of ``plan`` (same
    timestamps as the event before it, so no clock moves), renumbered."""
    out: list[dict[str, Any]] = []
    extra = dict(plan)
    for n, event in enumerate(json.loads(json.dumps(events))):
        out.append(event)
        if n in extra:
            out.append({"type": "answerer_set", "at": event["at"], "answerer": extra[n], "reason": "menu"})
    for seq, event in enumerate(out, start=1):
        event["seq"] = seq
    return out


def values(answers: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Answers without who gave them and without the event numbers in their evidence (the inserted
    events shift every later number)."""
    return {
        k: {"value": a["value"], "source": a["source"], "evidence": [e["kind"] for e in a["evidence"]]}
        for k, a in answers.items()
    }


class P16Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None and len(self.events) >= 3)
    @invariant()
    def clinical_state_is_answerer_blind(self) -> None:
        department_set = next(n for n, e in enumerate(self.events) if e["type"] == "department_set")
        middle = department_set + (len(self.events) - department_set) // 2
        plans = [
            [(department_set, "parent")],
            [(department_set, "child")],
            [(department_set, "child"), (middle, "parent")],
            [(department_set, "parent"), (middle, "child"), (len(self.events) - 1, "parent")],
        ]
        base = SIGNED_ENGINE.replay(json.loads(json.dumps(self.events)))
        assert base == self.state == ENGINE.replay(self.events)  # no answerer: the overlay changes nothing
        for plan in plans:
            other = SIGNED_ENGINE.replay(with_answerers(self.events, plan))
            if not child_pack(self.p):
                # Outside a child pack the choice is refused and nothing else moves.
                assert other.answerer is None
                assert len(other.rejected_events) == len(base.rejected_events) + len(dict(plan))
                assert other.question == base.question and other.triage == base.triage
                assert other.eligible == base.eligible and values(other.answers) == values(base.answers)
                assert all("by" not in a for a in other.answers.values())
                continue
            for name in CLINICAL:
                got, want = getattr(other, name), getattr(base, name)
                if name == "presented":
                    got = [{k: v for k, v in row.items() if k != "seq"} for row in got]
                    want = [{k: v for k, v in row.items() if k != "seq"} for row in want]
                if name == "red_core" and got and want:
                    got = {k: v for k, v in got.items() if k != "red_seq"}
                    want = {k: v for k, v in want.items() if k != "red_seq"}
                assert got == want, (plan, name)
            assert values(other.answers) == values(base.answers), plan
            assert (other.red or {}).get("script_id") == (base.red or {}).get("script_id")
            assert (other.red or {}).get("text_tr") == (base.red or {}).get("text_tr")  # RED script: signed
            assert SIGNED_ENGINE.static_next(other) == SIGNED_ENGINE.static_next(base), plan
            q_other, q_base = other.question or {}, base.question or {}
            for name in QUESTION:
                assert q_other.get(name) == q_base.get(name), (plan, name)
            # Option values and their order never change; only a label may.
            assert [o["code"] for o in q_other.get("options", [])] == [
                o["code"] for o in q_base.get("options", [])
            ], plan
            if other.screen == "red_core" and other.question:
                # The RED core is adult wording addressed to the parent, whoever answered until then.
                assert other.question["audience"] == "parent" and other.question["wording"] != "child"


CHILD_DEPARTMENTS = [d for d in DEPARTMENTS if child_pack(REGISTRY.pack(d))]


class P16ChildMachine(P16Machine):
    """The same property over the paediatric packs only (every department is one draw of the other)."""

    @initialize(
        department=st.sampled_from(CHILD_DEPARTMENTS),
        research=st.booleans(),
        max_turns=st.sampled_from([None, 1, 2, 3]),
        time_cap_s=st.sampled_from([None, 20, 120]),
    )
    def start(self, department: str, research: bool, max_turns: int | None, time_cap_s: int | None) -> None:
        super().start(department, research, max_turns, time_cap_s)


TestP16Machine = P16Machine.TestCase
TestP16Machine.settings = MACHINE
TestP16ChildMachine = P16ChildMachine.TestCase
TestP16ChildMachine.settings = MACHINE
