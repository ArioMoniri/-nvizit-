"""SessionEngine: the facade ``services/api`` codes against.

``replay`` folds an event list into an immutable :class:`EngineState`. It never reads the wall
clock: time budget uses event ``at`` values, so the same log always yields the same state (P7, P15).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from . import events as ev
from .compiler import CompiledPack
from .frontier import Frontier, FrontierInput, apply_plan, apply_rank, compute_frontier
from .i18n import LocalizedPack
from .registry import PackRegistry
from .summary import build_patient_summary, render_value
from .triage import TriageResult, evaluate

__all__ = ["EngineState", "Screen", "SessionEngine"]

Screen = Literal[
    "consent",
    "department",
    "narrative",
    "confirm",
    "question",
    "red",
    "summary",
    "readback",
    "research",
    "done",
]
_MODES = {"voice", "typed"}
_SPECIAL = {"unknown", "not_understood"}
_FREE_TEXT_MAX = 2000


class EngineState(BaseModel):
    """Projection of one session's event log. Immutable; equal logs give equal states."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    screen: Screen
    department: str | None
    department_name_tr: str | None
    booked_department: dict[str, str] | None
    language: str
    mode: str
    pack_hash: str | None
    question: dict[str, Any] | None
    eligible: list[str]
    active_items: list[str]
    progress: dict[str, Any]
    time_left_s: int | None
    triage: dict[str, Any]
    red: dict[str, str] | None
    pending_confirmations: list[dict[str, Any]]
    stop: bool
    coverage: dict[str, float]
    can_finish_early: bool
    finish_early: bool
    consent_scopes: list[str]
    answers: dict[str, dict[str, Any]]
    skipped: list[str]
    planner_added: list[str]
    presented: list[dict[str, str]]
    questions_answered: int
    approved_sections: list[str]
    readback_recording_id: str | None
    signed_document_id: str | None
    started_at: str | None
    last_event_at: str | None
    stopped_at: str | None
    last_seq: int
    rejected_events: list[dict[str, Any]]


@dataclass
class _Fact:
    item_id: str
    value: Any
    spans: list[dict[str, int]]
    text_ref: str
    voice: bool
    status: str = "pending"


@dataclass
class _Acc:
    language: str = "tr"
    booked: str | None = None
    consent: bool = False
    scopes: list[str] = field(default_factory=list)
    department: str | None = None
    mode: str = "typed"
    narrative_ref: str | None = None
    narrative_voice: bool = False
    narrative_done: bool = False
    extraction_done: bool = False
    facts: dict[str, _Fact] = field(default_factory=dict)
    review: list[Any] = field(default_factory=list)
    answers: dict[str, dict[str, Any]] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    not_understood: dict[str, int] = field(default_factory=dict)
    planner_added: list[str] = field(default_factory=list)
    presented: list[dict[str, str]] = field(default_factory=list)
    questions_answered: int = 0
    finish_early: bool = False
    red: tuple[str, str] | None = None
    progress_max: float = 0.0
    approved: set[str] = field(default_factory=set)
    readback_id: str | None = None
    signed_id: str | None = None
    research_done: bool = False
    closed: bool = False
    first_at: datetime | None = None
    last_at: datetime | None = None
    stop_at: datetime | None = None
    last_seq: int = 0
    rejected: list[dict[str, Any]] = field(default_factory=list)


def _iso(t: datetime | None) -> str | None:
    return None if t is None else t.isoformat().replace("+00:00", "Z")


def _is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


class SessionEngine:
    """Stateless engine over a :class:`PackRegistry`; all state lives in the event log."""

    def __init__(self, registry: PackRegistry) -> None:
        self.registry = registry

    # ----------------------------------------------------------------- validation helpers
    def _localized(self, department: str, language: str) -> LocalizedPack:
        """Patient texts in the session language; Turkish if that language is not (or no longer)
        complete. Only text changes: rules and triage never read it."""
        try:
            return self.registry.localized(department, language)
        except KeyError:
            return self.registry.localized(department, "tr")

    def _pack(self, state: EngineState) -> CompiledPack:
        if state.department is None:
            raise ValueError("session has no department yet")
        return self.registry.pack(state.department)

    @staticmethod
    def _value_ok(pack: CompiledPack, item_id: str, value: Any) -> bool:
        item = pack.items.get(item_id)
        if item is None or value == "not_understood":
            return False
        if value == "unknown":
            return item.allow_unknown
        if item.kind == "yes_no":
            return isinstance(value, str) and value in {"yes", "no"}
        codes = {o.code for o in item.options}
        if item.kind == "single_choice":
            return isinstance(value, str) and value in codes
        if item.kind == "multi_choice":
            return (
                isinstance(value, list)
                and bool(value)
                and len(set(value)) == len(value)
                and all(isinstance(v, str) and v in codes for v in value)
            )
        if item.kind == "free_text":
            return isinstance(value, str) and 0 < len(value.strip()) and len(value) <= _FREE_TEXT_MAX
        if not _is_number(value) or (item.kind == "scale" and not isinstance(value, int)):
            return False
        return (item.min is None or value >= item.min) and (item.max is None or value <= item.max)

    def validate_answer(self, state: EngineState, item_id: str, value: Any) -> bool:
        """Whether ``value`` is a valid answer for ``item_id`` (``not_understood`` is always valid)."""
        if state.department is None:
            return False
        pack = self.registry.pack(state.department)
        return item_id in pack.items and (value == "not_understood" or self._value_ok(pack, item_id, value))

    # ----------------------------------------------------------------- replay
    def replay(self, events: Sequence[Mapping[str, Any]]) -> EngineState:
        parsed = sorted((ev.parse_event(e) for e in events), key=lambda e: e.seq)
        acc = _Acc()
        frontier: Frontier | None = None
        for e in parsed:
            acc.first_at = acc.first_at or e.at
            acc.last_at = e.at
            acc.last_seq = e.seq
            self._apply(acc, e)
            frontier = self._derive(acc)
        return self._project(acc, frontier)

    def _reject(self, acc: _Acc, e: Any, reason: str) -> None:
        acc.rejected.append({"seq": e.seq, "reason": reason})

    def _record(
        self, acc: _Acc, item_id: str, value: Any, evidence: list[dict[str, str]], source: str
    ) -> None:
        acc.answers[item_id] = {"value": value, "source": source, "evidence": evidence}
        if item_id in acc.skipped:
            acc.skipped.remove(item_id)
        acc.not_understood.pop(item_id, None)

    def _span_evidence(self, fact: _Fact) -> list[dict[str, str]]:
        kind = "audio_segment" if fact.voice else "narrative_span"
        return [{"kind": kind, "ref": f"{fact.text_ref}#{s['start']}-{s['end']}"} for s in fact.spans]

    def _apply(self, acc: _Acc, e: Any) -> None:  # noqa: C901 - one branch per event type
        pack = self.registry.pack(acc.department) if acc.department else None
        needs_pack = isinstance(
            e,
            ev.FactsExtracted
            | ev.FactDecided
            | ev.QuestionPresented
            | ev.AnswerRecorded
            | ev.PlanMerged
            | ev.SummaryEdited,
        )
        if needs_pack and pack is None:
            self._reject(acc, e, "no_department")
            return
        match e:
            case ev.SessionStarted():
                acc.booked, acc.language = e.department_booked, e.language
            case ev.ConsentGiven():
                if "care" in e.scopes:
                    acc.consent, acc.scopes = True, list(e.scopes)
                else:
                    self._reject(acc, e, "care_scope_missing")
            case ev.DepartmentSet():
                code = self.registry.resolve(e.code)
                if acc.narrative_done:
                    self._reject(acc, e, "department_locked")
                elif code is None:
                    self._reject(acc, e, "unknown_department")
                else:
                    acc.department = code
            case ev.ModeSet():
                if e.mode in _MODES:
                    acc.mode = e.mode
                else:
                    self._reject(acc, e, "invalid_mode")
            case ev.NarrativeSubmitted():
                acc.narrative_done = True
                acc.narrative_ref, acc.narrative_voice = e.text_ref, e.source == "voice"
            case ev.FactsExtracted():
                assert pack is not None
                acc.extraction_done = True
                acc.review.extend(e.yellow_review)
                for f in e.facts:
                    if f.item_id in pack.items and self._value_ok(pack, f.item_id, f.value):
                        acc.facts[f.fact_id] = _Fact(
                            f.item_id,
                            f.value,
                            [{"start": s.start, "end": s.end} for s in f.spans],
                            acc.narrative_ref or "narrative",
                            acc.narrative_voice,
                        )
                    else:
                        self._reject(acc, e, "fact_dropped")
            case ev.FactDecided():
                assert pack is not None
                fact = acc.facts.get(e.fact_id)
                if fact is None or fact.status != "pending":
                    self._reject(acc, e, "unknown_fact")
                elif e.decision == "reject":
                    fact.status = "rejected"
                elif e.decision == "confirm":
                    fact.status = "confirmed"
                    self._record(acc, fact.item_id, fact.value, self._span_evidence(fact), "narrative")
                elif self._value_ok(pack, fact.item_id, e.value):
                    fact.status = "edited"
                    evidence = [*self._span_evidence(fact), {"kind": "answer", "ref": f"event:{e.seq}"}]
                    self._record(acc, fact.item_id, e.value, evidence, "narrative_edit")
                else:
                    self._reject(acc, e, "invalid_value")
            case ev.QuestionPresented():
                assert pack is not None
                if e.item_id in pack.items:
                    acc.presented.append({"item_id": e.item_id, "chosen_by": e.chosen_by})
                else:
                    self._reject(acc, e, "unknown_item")
            case ev.AnswerRecorded():
                assert pack is not None
                self._answer(acc, pack, e)
            case ev.PlanMerged():
                assert pack is not None
                already = frozenset(acc.planner_added) | frozenset(acc.answers) | frozenset(acc.skipped)
                acc.planner_added += apply_plan(pack, already, e.added)
            case ev.FinishEarlyRequested():
                acc.finish_early = True
            case ev.SummaryEdited():
                assert pack is not None
                if self._value_ok(pack, e.item_id, e.value):
                    self._record(
                        acc, e.item_id, e.value, [{"kind": "answer", "ref": f"event:{e.seq}"}], "edit"
                    )
                    acc.approved.discard(pack.items[e.item_id].section)
                else:
                    self._reject(acc, e, "invalid_value")
            case ev.SummaryApproved():
                acc.approved |= (
                    {s.id for s in pack.sections}
                    if pack and e.section_ids == "all"
                    else set(e.section_ids)
                    if isinstance(e.section_ids, list)
                    else set()
                )
            case ev.ReadbackRecorded():
                acc.readback_id = e.recording_id
            case ev.Signed():
                acc.signed_id = e.signed_document_id
            case ev.ResearchConsented():
                acc.research_done = True
            case ev.SessionClosed():
                acc.closed = True

    def _answer(self, acc: _Acc, pack: CompiledPack, e: ev.AnswerRecorded) -> None:
        item = pack.items.get(e.item_id)
        if item is None:
            self._reject(acc, e, "unknown_item")
            return
        acc.questions_answered += 1
        if e.skipped:
            if item.allow_skip and not item.red_flag:
                if e.item_id not in acc.answers and e.item_id not in acc.skipped:
                    acc.skipped.append(e.item_id)
            else:
                self._reject(acc, e, "skip_not_allowed")
        elif e.value == "not_understood":
            acc.not_understood[e.item_id] = acc.not_understood.get(e.item_id, 0) + 1
        elif self._value_ok(pack, e.item_id, e.value):
            self._record(acc, e.item_id, e.value, [{"kind": "answer", "ref": f"event:{e.seq}"}], "answer")
        else:
            self._reject(acc, e, "invalid_value")

    def _frontier(self, acc: _Acc, pack: CompiledPack) -> Frontier:
        elapsed = (acc.last_at - acc.first_at).total_seconds() if acc.last_at and acc.first_at else 0.0
        return compute_frontier(
            pack,
            FrontierInput(
                answers={k: v["value"] for k, v in acc.answers.items()},
                skipped=frozenset(acc.skipped),
                planner_added=tuple(acc.planner_added),
                elapsed_s=elapsed,
                questions_answered=acc.questions_answered,
                finish_early=acc.finish_early,
            ),
        )

    def _triage(self, acc: _Acc, pack: CompiledPack) -> TriageResult:
        return evaluate(pack, {k: v["value"] for k, v in acc.answers.items()}, acc.review)

    def _derive(self, acc: _Acc) -> Frontier | None:
        if acc.department is None:
            return None
        pack = self.registry.pack(acc.department)
        result = self._triage(acc, pack)
        if acc.red is None and result.red_rule is not None and result.red_script_id is not None:
            acc.red = (result.red_rule, result.red_script_id)
        frontier = self._frontier(acc, pack)
        questioning_done = acc.extraction_done and not self._pending(acc) and frontier.stop
        if acc.stop_at is None and (acc.red is not None or questioning_done):
            acc.stop_at = acc.last_at
        acc.progress_max = max(acc.progress_max, self._raw_fraction(acc, frontier))
        return frontier

    @staticmethod
    def _pending(acc: _Acc) -> list[str]:
        return [fid for fid, f in acc.facts.items() if f.status == "pending"]

    @staticmethod
    def _answered_count(acc: _Acc) -> int:
        return len(acc.answers) + len(acc.skipped)

    def _raw_fraction(self, acc: _Acc, frontier: Frontier) -> float:
        if frontier.stop or acc.red is not None:
            return 1.0
        answered = self._answered_count(acc)
        return round(answered / (answered + len(frontier.askable)), 4)

    # ----------------------------------------------------------------- projection
    def _screen(self, acc: _Acc, frontier: Frontier | None, pack: CompiledPack | None) -> Screen:
        if acc.closed:
            return "done"
        if acc.red is not None:
            return "red"
        if not acc.consent:
            return "consent"
        if pack is None or frontier is None:
            return "department"
        if not acc.extraction_done:
            return "narrative"
        if self._pending(acc):
            return "confirm"
        if not frontier.stop:
            return "question"
        summary_sections = {s["section_id"] for s in self._summary_sections(acc, pack, frontier)}
        if not summary_sections <= acc.approved:
            return "summary"
        if acc.signed_id is None:
            return "readback"
        if "research" in acc.scopes and not acc.research_done:
            return "research"
        return "done"

    def _summary_sections(self, acc: _Acc, pack: CompiledPack, frontier: Frontier) -> list[dict[str, Any]]:
        summary = build_patient_summary(
            pack, frontier.active, acc.answers, acc.skipped, acc.approved, "GREEN"
        )
        sections: list[dict[str, Any]] = summary["sections"]
        return sections

    def _question(self, acc: _Acc, pack: CompiledPack, frontier: Frontier) -> dict[str, Any]:
        current = acc.presented[-1]["item_id"] if acc.presented else None
        item_id = current if current in frontier.eligible else apply_rank(frontier.eligible, None)[0]
        assert item_id is not None, "the question screen implies a non-empty frontier"
        item = pack.items[item_id]
        clarified = acc.not_understood.get(item_id, 0) > 0 and item_id in pack.clarify
        text_key = f"clarify:{item_id}" if clarified else f"item:{item_id}:text"
        loc = self._localized(pack.department_code, acc.language)
        # Same keys in every language: ``*_tr`` fields carry the session language's text.
        return {
            "item_id": item.id,
            "kind": item.kind,
            "language": loc.language,
            "text_tr": loc.clips[text_key].text,
            "help_tr": loc.help.get(item.id),
            "options": [{"code": o.code, "text_tr": loc.options[item.id][o.code]} for o in item.options],
            "unit": None if item.unit is None else {"code": item.unit.code, "text_tr": loc.units[item.id]},
            "allow_skip": item.allow_skip and not item.red_flag,
            "allow_unknown": item.allow_unknown,
            "tier": item.tier,
            "group_id": item.group_id,
            "min": item.min,
            "max": item.max,
            "clarified": clarified,
            "clip_sha256": loc.clips[text_key].sha256,
        }

    def _project(self, acc: _Acc, frontier: Frontier | None) -> EngineState:
        pack = self.registry.pack(acc.department) if acc.department else None
        screen = self._screen(acc, frontier, pack)
        booked = None
        if acc.booked is not None and self.registry.has(acc.booked):
            booked = {"code": acc.booked, "name_tr": self.registry.pack(acc.booked).name_tr}
        triage: dict[str, Any] = {"level": "GREEN", "rules_fired": [], "yellow_review": []}
        red = None
        pending: list[dict[str, Any]] = []
        time_left = None
        if pack is not None and frontier is not None:
            result = self._triage(acc, pack)
            fired = list(result.rules_fired)
            level = result.level
            if acc.red is not None:
                level = "RED"
                fired = list(dict.fromkeys([acc.red[0], *fired]))
                loc = self._localized(pack.department_code, acc.language)
                clip = loc.clips[f"red:{acc.red[1]}"]
                red = {
                    "script_id": acc.red[1],
                    "language": loc.language,
                    "text_tr": clip.text,  # shown and spoken to the patient, session language
                    "clip_sha256": clip.sha256,
                    "staff_text_tr": pack.red_scripts[acc.red[1]],  # Turkish, for staff
                }
            triage = {"level": level, "rules_fired": fired, "yellow_review": list(result.yellow_review)}
            loc = self._localized(pack.department_code, acc.language)
            for fid in self._pending(acc):
                f = acc.facts[fid]
                item = pack.items[f.item_id]
                pending.append(
                    {
                        "fact_id": fid,
                        "item_id": f.item_id,
                        "label_tr": loc.labels[f.item_id],
                        "value_tr": render_value(item, f.value, loc),
                        "value": f.value,
                        "spans": f.spans,
                        "source_text_ref": "narrative",
                    }
                )
            elapsed = (acc.last_at - acc.first_at).total_seconds() if acc.last_at and acc.first_at else 0.0
            time_left = max(0, int(pack.budget.time_cap_s.value - elapsed))
        answered = self._answered_count(acc)
        askable = len(frontier.askable) if frontier else 0
        stop = bool(frontier is not None and (frontier.stop or acc.red is not None))
        return EngineState(
            screen=screen,
            department=acc.department,
            department_name_tr=pack.name_tr if pack else None,
            booked_department=booked,
            language=acc.language,
            mode=acc.mode,
            pack_hash=pack.hash if pack else None,
            question=self._question(acc, pack, frontier)
            if screen == "question" and pack and frontier
            else None,
            eligible=list(frontier.eligible) if frontier and acc.red is None else [],
            active_items=list(frontier.active) if frontier else [],
            progress={
                "answered": answered,
                "estimated_total": answered + askable,
                "fraction": acc.progress_max,
            },
            time_left_s=time_left,
            triage=triage,
            red=red,
            pending_confirmations=pending,
            stop=stop,
            coverage=dict(frontier.coverage)
            if frontier
            else {"t0": 0.0, "t1": 0.0, "red_flags": 0.0, "t2": 0.0},
            can_finish_early=screen == "question",
            finish_early=acc.finish_early,
            consent_scopes=list(acc.scopes),
            answers={k: dict(v) for k, v in acc.answers.items()},
            skipped=list(acc.skipped),
            planner_added=list(acc.planner_added),
            presented=list(acc.presented),
            questions_answered=acc.questions_answered,
            approved_sections=[s.id for s in pack.sections if s.id in acc.approved] if pack else [],
            readback_recording_id=acc.readback_id,
            signed_document_id=acc.signed_id,
            started_at=_iso(acc.first_at),
            last_event_at=_iso(acc.last_at),
            stopped_at=_iso(acc.stop_at),
            last_seq=acc.last_seq,
            rejected_events=list(acc.rejected),
        )

    # ----------------------------------------------------------------- facade
    def static_next(self, state: EngineState) -> str | None:
        if state.screen != "question" or not state.eligible:
            return None
        return state.eligible[0]

    def choose_next(self, state: EngineState, ranked: str | None) -> str | None:
        """P3: the ranker's pick if it is eligible, else the static-order head."""
        if state.screen != "question":
            return None
        return apply_rank(tuple(state.eligible), ranked)[0]

    def merge_plan(self, state: EngineState, add_items: list[str]) -> list[str]:
        """P5: the planner's additions that are catalogue items not yet active or covered."""
        if state.department is None or state.screen not in {"narrative", "confirm", "question"}:
            return []
        pack = self.registry.pack(state.department)
        already = frozenset(state.active_items) | frozenset(state.answers) | frozenset(state.skipped)
        return apply_plan(pack, already, add_items)

    def patient_summary(self, state: EngineState, language: str | None = None) -> dict[str, Any]:
        """Patient-view summary in ``language`` (default: the session language). Pass ``"tr"`` for
        the hospital's Turkish record of the same answers."""
        pack = self._pack(state)
        return build_patient_summary(
            pack,
            state.active_items,
            state.answers,
            state.skipped,
            set(state.approved_sections),
            state.triage["level"],
            self._localized(pack.department_code, language or state.language),
        )
