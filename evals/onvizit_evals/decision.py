"""Decision-model eval: next-question cases (top-3) and scripted patients (questions to the stop).

Datasets in ``evals/decision`` (authored fixtures, not patient data):

* ``cases.yaml``: a story (narrative text, the facts an extraction would give, answers so far) and the
  items a clinician would accept as the next question (``expected``, up to three) plus items that
  must not come next (``never``). A case hits when the decision model's pick is in ``expected``.
* ``scripts.yaml``: scripted patients with an oracle for every answer. Each is run through the real
  protocol engine twice: **before** (static follow-up order, as a cold patient got it) and **after**
  (the decision model picks and may settle the optional T2 questions; the onset said in the story is
  filled from the narrative; the table's draft ``dedupe`` rules waive covered items and add implied
  pending facts, as the booth writes them). The metric is the number of questions asked until the
  engine's stop.

Pack revision 11: the **after** run is the booth's full order: red flags and urgent mentions first, then
the signed DDx scorer (``onvizit_protocols.ddx``, any eligible item across tiers while a complaint set
applies: the signed items are a question bank), then the decision model. ``department_lengths``
measures the questions to the stop per department for a neutral adult with and without the complaint.

Deterministic, no model, no network.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean
from typing import Any

import yaml
from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import ddx as ddx_scorer
from onvizit_protocols.decision_model import (
    DecisionTable,
    capped_items,
    decide,
    dedupe_actions,
    load_tables,
    settled,
)
from onvizit_protocols.narrative_fill import ONSET_ITEM, onset_from_narrative
from onvizit_protocols.told_derivations import told_derivations

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(__file__).resolve().parents[1] / "decision"
PACKS = ROOT / "content" / "packs"
TABLES = ROOT / "content" / "decision"
WEIGHTS = ddx_scorer.default_weights_path(ROOT / "content")
T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)
MAX_STEPS = 120
# The common opening questions every department asks first (T0: allergies, medicines, pregnancy,
# onset). A next-question case is about the department follow-ups, so its log starts with these
# answered unless the case gives them itself (or the story said the onset).
COMMON_ANSWERS: dict[str, Any] = {
    "allergies": "no",
    "current_medicines": "no",
    "pregnancy": "no",
    "onset": "weeks",
}


@dataclass(frozen=True)
class NextCase:
    id: str
    department: str
    narrative: str
    facts: dict[str, Any]
    answers: dict[str, Any]
    expected: tuple[str, ...]
    never: tuple[str, ...] = ()


@dataclass(frozen=True)
class Script:
    id: str
    department: str
    narrative: str
    facts: dict[str, Any]
    answers: dict[str, Any]


@dataclass
class Run:
    asked: list[str] = field(default_factory=list)
    #: Told items put to the patient as a check ("Anlattığınıza göre: …. Doğru mu?") before the end check
    #: (urgent told items, and those the hidden DDx needs now): not asked again, but one screen each.
    checked: list[str] = field(default_factory=list)
    stopped_by: str = ""
    triage: dict[str, Any] = field(default_factory=dict)
    red: dict[str, str] | None = None

    @property
    def questions(self) -> int:
        return len(self.asked) + len(self.checked)

    @property
    def reasked_told(self) -> int:
        """Sim review r15 M8 ("dedim ya" metric): the questions whose item the patient had already told,
        put to them again (as the told check) before the end check."""
        return len(self.checked)


def load_cases(path: Path = DATA / "cases.yaml") -> list[NextCase]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        NextCase(
            id=c["id"],
            department=c["department"],
            narrative=c.get("narrative", ""),
            facts=dict(c.get("facts") or {}),
            answers=dict(c.get("answers") or {}),
            expected=tuple(c["expected"]),
            never=tuple(c.get("never") or ()),
        )
        for c in raw["cases"]
    ]


def load_scripts(path: Path = DATA / "scripts.yaml") -> list[Script]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        Script(
            id=s["id"],
            department=s["department"],
            narrative=s.get("narrative", ""),
            facts=dict(s.get("facts") or {}),
            answers=dict(s.get("answers") or {}),
        )
        for s in raw["scripts"]
    ]


class _Log:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def add(self, type_: str, **fields: Any) -> None:
        at = T0 + dt.timedelta(seconds=5 * len(self.events))
        self.events.append({"type": type_, "seq": len(self.events) + 1, "at": at.isoformat(), **fields})


def _opening(department: str, narrative: str, facts: dict[str, Any], fill_onset: bool) -> _Log:
    log = _Log()
    log.add("session_started", department_booked=department, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="eval")
    log.add("department_set", code=department)
    log.add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
    found = dict(facts)
    said = onset_from_narrative(narrative) if fill_onset else None
    if said is not None and ONSET_ITEM not in found:
        found[ONSET_ITEM] = said[0]
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": f"f{n}", "item_id": item, "value": value, "spans": []}
            for n, (item, value) in enumerate(found.items())
        ],
        yellow_review=[],
        text_ref="n1",
    )
    log.add("narrative_finished", reason="patient_done")
    return log


def oracle_value(pack: Any, item_id: str, answers: dict[str, Any]) -> Any:
    """The scripted answer, else a neutral one: no for yes/no, unknown or the first option, a
    middle number, "yok" for free text."""
    if item_id in answers:
        return answers[item_id]
    item = pack.items[item_id]
    codes = [o.code for o in item.options]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return "unknown" if item.allow_unknown else codes[0]
    if item.kind == "multi_choice":
        return ["none"] if "none" in codes else codes[:1]
    if item.kind == "free_text":
        return "yok"
    low = item.min if item.min is not None else 0
    high = item.max if item.max is not None else low + 10
    return int((low + high) // 2)


class Harness:
    def __init__(
        self,
        packs: Path = PACKS,
        tables: Path = TABLES,
        weights: Path | None = WEIGHTS,
        *,
        told_checks: bool = False,
    ) -> None:
        #: ``ONVIZIT_DDX_TOLD_CHECKS`` (default off, as the booth since lean confirm).
        self.told_checks = told_checks
        self.registry = PackRegistry.load(packs)
        self.engine = SessionEngine(self.registry)
        self.tables: dict[str, DecisionTable] = load_tables(tables)
        self.ddx = ddx_scorer.load_model(weights) if weights is not None else None

    def booth_pick(self, table: DecisionTable, pack: Any, state: Any, text: str) -> tuple[str | None, str]:
        """The booth's deterministic lanes after red flags, as ``BoothService.advance`` orders them: the
        DDx scorer over every eligible item, then the decision model."""
        if self.ddx is not None:
            pick = ddx_scorer.choose(self.ddx, pack, state)
            # Sim review r15/r16 M7: a capped discriminator never comes next, whatever lane (as the booth).
            if pick is not None and pick not in capped_items(table, pack, state, text):
                return pick, "ddx"
        return decide(table, pack, state, text=text).item_id, "decision_model"

    def _answered_log(self, case: NextCase) -> _Log:
        pack = self.registry.pack(case.department)
        said = onset_from_narrative(case.narrative)
        common = {
            k: v
            for k, v in COMMON_ANSWERS.items()
            if k in pack.items
            and k not in case.answers
            and k not in case.facts
            and not (k == ONSET_ITEM and said is not None)
        }
        log = _opening(case.department, case.narrative, case.facts, fill_onset=True)
        for item_id, value in {**common, **case.answers}.items():
            log.add("question_presented", item_id=item_id, chosen_by="eval")
            log.add("answer_recorded", item_id=item_id, value=value, skipped=False)
        return log

    def next_pick(self, case: NextCase) -> tuple[str | None, list[str]]:
        """The decision model's pick and its top three candidates for ``case``."""
        state = self.engine.replay(self._answered_log(case).events)
        pack = self.registry.pack(case.department)
        choice = decide(self.tables[case.department], pack, state, text=case.narrative)
        return choice.item_id, [r.item_id for r in choice.ranked[:3]]

    def run(self, script: Script, *, decision_model: bool) -> Run:
        """Questions asked until the engine stops, with the static order or the decision model."""
        pack = self.registry.pack(script.department)
        table = self.tables[script.department]
        log = _opening(script.department, script.narrative, script.facts, fill_onset=decision_model)
        out = Run()
        for _ in range(MAX_STEPS):
            state = self.engine.replay(log.events)
            if decision_model and self._dedupe(table, pack, state, script.narrative, log):
                continue
            if state.screen == "confirm":
                for f in state.pending_confirmations:
                    log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
                continue
            out.triage, out.red = dict(state.triage or {}), state.red
            if state.screen != "question":
                out.stopped_by = state.screen
                return out
            if decision_model and self.ddx is not None:
                # The booth's DDx log steps (BoothService.ddx_steps): a told fact the differential
                # needs now is checked at once; a settled differential ends the optional questions.
                told = ddx_scorer.told_to_check(self.ddx, pack, state) if self.told_checks else None
                if told is not None:
                    log.add("told_check_requested", item_id=told)
                    continue
                if not state.finish_early and ddx_scorer.settled(self.ddx, pack, state):
                    log.add("finish_early_requested", reason="ddx")
                    continue
            if (
                decision_model
                and not state.finish_early
                and settled(table, pack, state, text=script.narrative)
            ):
                log.add("finish_early_requested", reason="decision_model")
                continue
            ranked, via = (
                self.booth_pick(table, pack, state, script.narrative) if decision_model else (None, "")
            )
            item = self.engine.choose_next(state, ranked) if ranked else self.engine.static_next(state)
            if item is None:
                out.stopped_by = "no_item"
                return out
            told = {f["item_id"] for f in state.pending_confirmations}
            log.add("question_presented", item_id=item, chosen_by=via if ranked else "static")
            log.add("answer_recorded", item_id=item, value=oracle_value(pack, item, script.answers))
            (out.checked if item in told else out.asked).append(item)
        out.stopped_by = "max_steps"
        return out

    @staticmethod
    def _dedupe(table: DecisionTable, pack: Any, state: Any, text: str, log: _Log) -> bool:
        """What the booth writes for the table's ``dedupe`` rules and the code-side derivations of
        told items (sim review r8 F7/F13, ``told_derivations``), as ``BoothService.dedupe`` does."""
        derived = told_derivations(pack, state)
        if derived:
            for item_id, value, source in derived:
                fact = {"fact_id": f"d{len(log.events)}", "item_id": item_id, "value": value, "spans": []}
                log.add("facts_extracted", origin="implied", text_ref=f"answer:{source}", facts=[fact])
            return True
        covers, implied = dedupe_actions(table, pack, state, text=text)
        for item_id, by in covers:
            log.add("item_covered", item_id=item_id, by=list(by), rule=table.ref)
        for item_id, value, source in implied:
            fact = {"fact_id": f"i{len(log.events)}", "item_id": item_id, "value": value, "spans": []}
            log.add("facts_extracted", origin="implied", text_ref=f"answer:{source}", facts=[fact])
        return bool(covers or implied)


def report(harness: Harness | None = None) -> dict[str, Any]:
    """Top-3 accuracy on the next-question cases and mean questions before/after on the scripts."""
    h = harness or Harness()
    cases = load_cases()
    hits = 0
    per_case = []
    for case in cases:
        pick, top3 = h.next_pick(case)
        hit = pick in case.expected and not set(top3) & set(case.never)
        hits += hit
        per_case.append({"id": case.id, "pick": pick, "top3": top3, "hit": hit})
    scripts = load_scripts()
    runs = []
    for script in scripts:
        before = h.run(script, decision_model=False)
        after = h.run(script, decision_model=True)
        runs.append(
            {
                "id": script.id,
                "before": before.questions,
                "after": after.questions,
                "before_stop": before.stopped_by,
                "after_stop": after.stopped_by,
                "after_asked": after.asked,
                "before_checked": before.checked,
                "after_checked": after.checked,
                # Sim review r15 M8: told items put to the patient again, per session.
                "before_reasked_told": before.reasked_told,
                "after_reasked_told": after.reasked_told,
                "same_triage": before.triage == after.triage and before.red == after.red,
            }
        )
    return {
        "top3_accuracy": hits / len(cases),
        "cases": per_case,
        "mean_questions_before": mean(r["before"] for r in runs),
        "mean_questions_after": mean(r["after"] for r in runs),
        "mean_reasked_told_after": mean(r["after_reasked_told"] for r in runs),
        "scripts": runs,
    }


#: The complaint item and its "yes" per department, for ``department_lengths`` (the DDx complaint sets).
COMPLAINTS: dict[str, dict[str, Any]] = {
    "kardiyoloji": {"chest_pain_present": "yes"},
    "noroloji": {"headache_present": "yes"},
    "dahiliye": {"abdominal_pain": "yes"},
    "gastroenteroloji": {"abdominal_pain": "yes"},
    "genel_cerrahi": {"abdominal_pain": "yes"},
}


def department_lengths(harness: Harness | None = None) -> dict[str, dict[str, dict[str, int]]]:
    """Questions to the stop per department for a neutral patient (no story; every red flag and yes/no
    "no", the first option or a middle number, as ``oracle_value``): a man of 58 (a pregnant woman of 30
    in kadin_dogum; the child pack's own defaults in pediatri), without and, where a DDx complaint set
    exists, with the complaint confirmed. ``static`` is the catalogue order, ``booth`` the booth's
    deterministic order (DDx scorer, decision model, dedupe)."""
    h = harness or Harness()
    out: dict[str, dict[str, dict[str, int]]] = {}
    for dept in sorted(h.tables):
        pack = h.registry.pack(dept)
        if dept == "kadin_dogum":
            base: dict[str, Any] = {"age_years": 30, "sex": "kadin", "pregnancy": "yes"}
        elif dept == "pediatri":
            base = {}
        else:
            base = {"age_years": 58, "sex": "erkek"}
        rows: dict[str, dict[str, int]] = {}
        for label, extra in (("plain", {}), ("complaint", COMPLAINTS.get(dept))):
            if extra is None:
                continue
            answers = {k: v for k, v in {**base, **extra}.items() if k in pack.items}
            script = Script(id=f"{dept}_{label}", department=dept, narrative="", facts={}, answers=answers)
            rows[label] = {
                "static": h.run(script, decision_model=False).questions,
                "booth": h.run(script, decision_model=True).questions,
            }
        out[dept] = rows
    return out
