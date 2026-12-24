"""Shared Hypothesis state machine that drives a whole booth session through the engine.

Property-specific subclasses (``test_pNN_*.py``) add invariants. The machine keeps its own oracle
of confirmed answers so triage can be checked independently of the engine's bookkeeping.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from conftest import REPO_PACKS
from doubles.adversarial import TRIAGE_STRINGS, extractor_facts, item_values, planner_outputs, ranker_outputs
from hypothesis import event
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, precondition, rule

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.compiler import CompiledPack
from onvizit_protocols.engine import restated_by
from onvizit_protocols.red_core import RED_CORE_END_REASONS, RED_CORE_MAX_QUESTIONS, red_core_plan
from onvizit_protocols.told_derivations import triage_inputs
from onvizit_protocols.triage import evaluate

REGISTRY = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REGISTRY)
DEPARTMENTS = [d.code for d in REGISTRY.departments()]
T0 = dt.datetime(2026, 12, 10, 9, 0, tzinfo=dt.UTC)


class SessionMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.events: list[dict[str, Any]] = []
        self.clock = T0
        self.oracle: dict[str, Any] = {}
        self.pending: dict[str, dict[str, Any]] = {}
        self.history: list[EngineState] = []
        self.state = ENGINE.replay([])
        self.pack: CompiledPack | None = None
        self.department = ""
        self.end_check_facts: set[str] | None = None

    # -------------------------------------------------------------- plumbing
    def emit(self, type_: str, advance_s: float = 4.0, **fields: Any) -> EngineState:
        self.clock += dt.timedelta(seconds=advance_s)
        self.events.append(
            {
                "type": type_,
                "seq": len(self.events) + 1,
                "at": self.clock.isoformat().replace("+00:00", "Z"),
                **fields,
            }
        )
        self.history.append(self.state)
        self.state = ENGINE.replay(self.events)
        self._learn_restated()
        return self.state

    def _learn_restated(self) -> None:
        """Owner decision 203: a told fact the patient's own confirmed or answered fact already states is
        confirmed through it (``confirmed_facts`` path ``restated``), never put to them again. The oracle
        learns it only when its own answers name the stating fact, and never a red flag or an item a RED
        or YELLOW rule reads (so triage over the oracle is unchanged by it)."""
        if self.pack is None:
            return
        for f in self.state.confirmed_facts:
            item_id = f["item_id"]
            if f["path"] != "restated" or item_id in self.oracle:
                continue
            assert not self.p.items[item_id].red_flag, f
            assert item_id not in triage_inputs(self.p), f
            assert restated_by(item_id, f["value"], self.oracle) is not None, (f, self.oracle)
            self.oracle[item_id] = f["value"]

    @property
    def p(self) -> CompiledPack:
        assert self.pack is not None
        return self.pack

    def confirmed_triage_level(self) -> str:
        return evaluate(self.p, self.oracle).level

    def _record_oracle(self, item_id: str, value: Any) -> None:
        if value != "not_understood" and ENGINE.validate_answer(self.state, item_id, value):
            self.oracle[item_id] = value

    # -------------------------------------------------------------- rules
    @initialize(
        department=st.sampled_from(DEPARTMENTS),
        research=st.booleans(),
        max_turns=st.sampled_from([None, 1, 2, 3]),
        time_cap_s=st.sampled_from([None, 20, 120]),
    )
    def start(self, department: str, research: bool, max_turns: int | None, time_cap_s: int | None) -> None:
        self.department = department
        self.pack = REGISTRY.pack(department)
        self.emit("session_started", department_booked=department, language="tr")
        self.emit("consent_given", scopes=["care", "research"] if research else ["care"], terms_version="v1")
        self.emit("department_set", code=department)
        limits = {k: v for k, v in (("max_turns", max_turns), ("time_cap_s", time_cap_s)) if v is not None}
        self.emit("narrative_submitted", text_ref="narr-1", source="typed", **limits)

    def _track_pending(self, facts: list[dict[str, Any]]) -> None:
        """Remember the facts the engine kept pending (the oracle learns them only on confirm)."""
        kept = {f["fact_id"] for f in self.state.pending_confirmations}
        for f in facts:
            if f["fact_id"] in kept:
                self.pending[f["fact_id"]] = f

    @precondition(lambda self: self.state.screen == "narrative")
    @rule(source=st.sampled_from(["typed", "voice"]))
    def narrative_turn(self, source: str) -> None:
        """Another patient turn of the opening narrative."""
        self.emit("narrative_submitted", text_ref=f"narr-{len(self.events)}", source=source)

    @precondition(lambda self: self.state.screen == "narrative")
    @rule()
    def narrative_done(self) -> None:
        self.emit("narrative_finished", reason="patient_done")

    @precondition(lambda self: self.state.screen == "question")
    @rule(data=st.data())
    def reply_mentions_other_items(self, data: st.DataObject) -> None:
        """A free-text or voice reply that mentions other items: pending facts, not answers (P2)."""
        facts = data.draw(extractor_facts(self.p, len(self.events)))
        review = data.draw(st.lists(st.sampled_from(TRIAGE_STRINGS), max_size=2))
        self.emit("facts_extracted", facts=facts, yellow_review=review, origin="reply", text_ref="reply")
        self._track_pending(facts)
        for f in self.state.pending_confirmations:
            assert not self.p.items[f["item_id"]].red_flag or f["origin"] == "narrative"
        for item_id in self.state.deferred:
            assert item_id not in self.state.eligible and item_id not in self.state.answers

    @precondition(lambda self: self.state.screen == "narrative")
    @rule(data=st.data())
    def extract(self, data: st.DataObject) -> None:
        facts = data.draw(extractor_facts(self.p, len(self.events)))
        review = data.draw(st.lists(st.sampled_from(TRIAGE_STRINGS), max_size=3))
        self.emit("facts_extracted", facts=facts, yellow_review=review)
        self._track_pending(facts)

    @precondition(lambda self: self.state.screen == "confirm")
    @rule(data=st.data())
    def decide(self, data: st.DataObject) -> None:
        fact_id = data.draw(st.sampled_from([f["fact_id"] for f in self.state.pending_confirmations]))
        # Pack revision 11: a history list now comes before the yes/no it implies, so the engine's own
        # implied facts (origin "implied", never the extractor's) reach the end check too.
        implied = fact_id not in self.pending
        fact = self.pending.pop(fact_id, None) or next(
            f for f in self.state.pending_confirmations if f["fact_id"] == fact_id
        )
        decision = data.draw(st.sampled_from(["confirm", "reject", "edit"]))
        value = data.draw(item_values(self.p.items[fact["item_id"]])) if decision == "edit" else None
        if decision == "confirm":
            self.oracle[fact["item_id"]] = fact["value"]
        elif (
            decision == "edit"
            and ENGINE.validate_answer(self.state, fact["item_id"], value)
            and value != "not_understood"
        ):
            self.oracle[fact["item_id"]] = value
        elif decision == "edit":
            self.pending[fact_id] = fact  # invalid edit leaves the fact pending
        self.emit("fact_decided", fact_id=fact_id, decision=decision, value=value)
        if implied and decision == "reject":
            # A rejected implied fact takes its condition out of the history answer (R4-C1, P7) and
            # the follow-up answers it opened (revision 11).
            for key, old in list(self.oracle.items()):
                now = self.state.answers.get(key)
                if now is None:
                    self.oracle.pop(key)
                elif isinstance(old, list):
                    self.oracle[key] = now["value"]

    @precondition(lambda self: self.state.screen == "question")
    @rule(data=st.data())
    def answer(self, data: st.DataObject) -> None:
        ranked = data.draw(ranker_outputs(self.state.eligible, list(self.p.items)))
        chosen = ENGINE.choose_next(self.state, ranked)
        assert chosen is not None
        self.on_ranked(ranked, chosen)
        self.emit("question_presented", item_id=chosen, chosen_by="ranker" if chosen == ranked else "static")
        item = self.p.items[chosen]
        skipped = (
            data.draw(st.booleans()) if item.allow_skip else data.draw(st.sampled_from([False] * 9 + [True]))
        )
        value = None if skipped else data.draw(item_values(item))
        if not skipped:
            self._record_oracle(chosen, value)
        self.emit("answer_recorded", item_id=chosen, value=value, skipped=skipped)

    @precondition(lambda self: self.state.screen == "question")
    @rule(data=st.data(), n=st.integers(1, 25))
    def answer_run(self, data: st.DataObject, n: int) -> None:
        """Answer up to ``n`` questions in static order with valid values; red flags mostly "no"."""
        for _ in range(n):
            if self.state.screen != "question":
                return
            chosen = ENGINE.static_next(self.state)
            assert chosen is not None
            item = self.p.items[chosen]
            if item.red_flag:
                value = data.draw(st.sampled_from(["no"] * 8 + ["unknown", "yes"]))
            else:
                value = data.draw(item_values(item, valid_only=True))
            self.emit("question_presented", item_id=chosen, chosen_by="static", advance_s=1.0)
            self._record_oracle(chosen, value)
            self.emit("answer_recorded", item_id=chosen, value=value, skipped=False, advance_s=1.0)

    @precondition(lambda self: self.state.screen in {"narrative", "confirm", "question"})
    @rule(data=st.data())
    def plan(self, data: st.DataObject) -> None:
        proposal = data.draw(planner_outputs(list(self.p.items)))
        accepted = ENGINE.merge_plan(self.state, proposal)
        before = self.state
        raw = data.draw(st.booleans())
        # Sometimes the API would (wrongly) log the raw proposal: replay must still guard it.
        added = (
            [a for a in proposal if isinstance(a, str)] if raw and isinstance(proposal, list) else accepted
        )
        self.emit("plan_merged", added=added)
        self.on_plan(before, proposal, accepted)

    @precondition(lambda self: self.state.screen in {"question", "confirm"} and not self.state.finish_early)
    @rule()
    def finish_early(self) -> None:
        before = self.state
        self.emit("finish_early_requested", reason="tired")
        self.on_finish_early(before)

    @rule(seconds=st.integers(0, 400))
    def wait(self, seconds: int) -> None:
        self.emit("mode_set", advance_s=float(seconds), mode="voice")

    @precondition(lambda self: self.state.screen == "summary")
    @rule(data=st.data())
    def edit_summary(self, data: st.DataObject) -> None:
        item_id = data.draw(st.sampled_from(list(self.state.active_items)))
        value = data.draw(item_values(self.p.items[item_id]))
        valid = value != "not_understood" and ENGINE.validate_answer(self.state, item_id, value)
        self.emit("summary_edited", item_id=item_id, value=value)
        if valid:
            self.oracle[item_id] = value

    @precondition(lambda self: self.state.screen == "summary")
    @rule()
    def approve(self) -> None:
        self.emit("summary_approved", section_ids="all", document_hash="h")

    @precondition(lambda self: self.state.screen == "readback")
    @rule()
    def sign(self) -> None:
        self.emit("readback_recorded", recording_id="rec-1")
        self.emit("signed", signed_document_id="doc-1")

    @precondition(lambda self: self.state.red is not None and self.state.red_core is None)
    @rule(data=st.data())
    def start_red_core(self, data: st.DataObject) -> None:
        """The API starts the RED core after the event that decided RED (owner instruction 2026-12-12).
        Sometimes with an adversarial plan (red flags, unknown or derived ids): the engine must guard it."""
        plan = red_core_plan(self.p)
        if data.draw(st.booleans()):
            extra = data.draw(st.lists(st.sampled_from([*self.p.items, "nope"]), max_size=4))
            plan = [*plan, *[[i] for i in extra]]
        cap = data.draw(st.sampled_from([0, 1, RED_CORE_MAX_QUESTIONS, 12]))
        self.emit("red_core_started", slots=plan, max_questions=cap, advance_s=0.0)

    @precondition(lambda self: self.state.screen == "red_core")
    @rule(data=st.data())
    def answer_red_core(self, data: st.DataObject) -> None:
        assert self.state.question is not None
        item_id = self.state.question["item_id"]
        item = self.p.items[item_id]
        skipped = item.allow_skip and data.draw(st.booleans())
        value = None if skipped else data.draw(item_values(item))
        self.emit("question_presented", item_id=item_id, chosen_by="red_core", advance_s=1.0)
        if not skipped:
            self._record_oracle(item_id, value)
        self.emit("answer_recorded", item_id=item_id, value=value, skipped=skipped, advance_s=2.0)

    @precondition(lambda self: self.state.screen == "red_core")
    @rule(reason=st.sampled_from(RED_CORE_END_REASONS))
    def end_red_core(self, reason: str) -> None:
        self.emit("red_core_ended", reason=reason, advance_s=1.0)

    @precondition(lambda self: self.state.screen in {"research", "red", "red_core"})
    @rule()
    def close(self) -> None:
        self.emit("session_closed")

    # -------------------------------------------------------------- hooks for subclasses
    def on_ranked(self, ranked: Any, chosen: str) -> None:
        """Called after the engine resolved a ranker output."""

    def on_plan(self, before: EngineState, proposal: Any, accepted: list[str]) -> None:
        """Called after a planner proposal was merged."""

    def on_finish_early(self, before: EngineState) -> None:
        """Called after the patient asked to finish early."""

    @invariant()
    def one_end_check_and_at_most_one_extra_pass(self) -> None:
        """No confirm screen between the narrative and the questions; once the end check begins no
        new fact joins it, so rejected items are asked once more and the flow then ends."""
        s = self.state
        pending = {f["fact_id"] for f in s.pending_confirmations}
        if s.screen == "confirm" and not s.final_check:
            assert not s.eligible  # only once the questions are done
        if s.final_check:
            if self.end_check_facts is None:
                self.end_check_facts = pending
            assert pending <= self.end_check_facts

    @invariant()
    def never_crashes_and_screen_is_known(self) -> None:
        event(f"screen:{self.state.screen}")
        assert self.state.screen in {
            "consent",
            "department",
            "narrative",
            "confirm",
            "question",
            "red_core",
            "red",
            "summary",
            "readback",
            "research",
            "done",
        }
