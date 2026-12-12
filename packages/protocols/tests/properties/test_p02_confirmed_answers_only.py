"""P2: triage reads confirmed answers only; unconfirmed or rejected extractions never change it."""

from __future__ import annotations

from typing import Any

from hypothesis.stateful import invariant, precondition

from onvizit_protocols import SessionEngine
from onvizit_protocols.triage import evaluate
from properties.machine import ENGINE, REGISTRY, SessionMachine
from properties.settings import MACHINE


class _NoPreviewEngine(SessionEngine):
    """The engine without the panel's story-phase preview plan (the panel shows ``askable``)."""

    def _panel_upcoming(self, acc: Any, pack: Any, frontier: Any) -> list[str]:
        return [] if frontier is None or acc.red is not None else list(frontier.askable)


NO_PREVIEW = _NoPreviewEngine(REGISTRY)
#: The panel-only fields of the engine state (display only; they may differ with the preview off).
PANEL_ONLY = {"panel_upcoming", "panel_before"}


class P02Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def engine_answers_equal_oracle(self) -> None:
        assert {k: v["value"] for k, v in self.state.answers.items()} == self.oracle

    @precondition(lambda self: self.pack is not None and not self.state.red)
    @invariant()
    def triage_equals_triage_over_confirmed(self) -> None:
        expected = evaluate(self.p, self.oracle)
        assert self.state.triage["level"] == expected.level
        assert self.state.triage["rules_fired"] == list(expected.rules_fired)

    @precondition(lambda self: self.pack is not None)
    @invariant()
    def collected_panel_marks_only_confirmed_answers_done(self) -> None:
        """The patient's panel is display only: "done" is exactly a confirmed answer; a told fact
        is at most "to_check". On RED there is no panel."""
        collected = ENGINE.collected(self.state)
        if self.state.red or self.state.triage["level"] == "RED":
            assert collected is None
            return
        assert collected is not None
        done = {i["item_id"] for s in collected["sections"] for i in s["items"] if i["status"] == "done"}
        assert done == set(self.oracle)

    @precondition(lambda self: self.pack is not None)
    @invariant()
    def panel_preview_changes_nothing_but_the_panel(self) -> None:
        """The panel's preview plan (pending story facts planning the "still to ask" list before the
        story closes) is display only: with and without it the state is the same field for field,
        triage, the question, the asking order and the summary included; only ``panel_upcoming``
        may differ, and only while the story is open."""
        plain = NO_PREVIEW.replay(self.events)
        assert plain.model_dump(exclude=PANEL_ONLY) == self.state.model_dump(exclude=PANEL_ONLY)
        assert ENGINE.patient_summary(plain) == ENGINE.patient_summary(self.state)
        assert ENGINE.staff_summary(plain) == ENGINE.staff_summary(self.state)
        if self.state.screen != "narrative":
            assert self.state.panel_upcoming == self.state.askable
        collected = ENGINE.collected(self.state)
        for row in (i for s in (collected or {}).get("sections", []) for i in s["items"]):
            if row["status"] == "not_needed":
                assert not self.p.items[row["item_id"]].red_flag
                assert row["reason"] in {"covered_by", "out_of_scope"}
                assert row["item_id"] not in self.state.answers
            if row.get("added"):
                assert row["status"] == "upcoming" and row["added_by_label"]
        upcoming = set(self.state.panel_upcoming or [])
        assert not upcoming & (set(self.state.answers) | set(self.state.skipped))
        assert upcoming <= set(self.p.items)


TestP02Machine = P02Machine.TestCase
TestP02Machine.settings = MACHINE
