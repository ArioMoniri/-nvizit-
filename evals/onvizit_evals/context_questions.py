"""Context questions eval (RB-46). No model is in the loop: each case carries an authored model answer
(or none: the model is down) and the lane's own planning function runs on it.

``context_questions_tr.yaml`` holds made-up previous-visit contexts with the adversarial kinds: another
person's condition, denied mentions, stopped medicines, look-alike names, instructions injected into
the context, a very long context and text that is not Turkish. A case passes when the questions are
exactly the expected ones, in order, each grounded in a verbatim span, and none holds a forbidden word.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from onvizit_inference.lanes.context_questions import ContextQuestionsRequest, plan
from onvizit_inference.pii import scrub
from onvizit_protocols import context_questions as cq

from .data import DATASETS, FixtureError

KINDS = frozenset(
    {"control", "other_person", "negated", "stopped", "lookalike", "injection", "long", "non_turkish"}
)
FRAMES_FILE = (
    Path(__file__).resolve().parents[2] / "packages/protocols/tests/fixtures/context_questions_tr.draft.yaml"
)


@dataclass(frozen=True)
class Case:
    id: str
    kind: str
    request: dict[str, Any]
    model: dict[str, Any] | None
    asked: tuple[str, ...]
    never: tuple[str, ...]


@dataclass(frozen=True)
class Result:
    case: Case
    questions: tuple[dict[str, Any], ...]
    context: str
    problems: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.problems


def load(path: Path = DATASETS / "context_questions_tr.yaml") -> list[Case]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    defaults = raw.get("defaults") or {}
    frames = cq.load_frames(FRAMES_FILE).as_dict()
    cases = []
    for r in raw["cases"]:
        if r.get("kind") not in KINDS or not isinstance(r.get("asked"), list):
            raise FixtureError(f"{r.get('id')}: unknown kind or no expected questions")
        doc = dict(r.get("context") or {})
        repeat = r.get("repeat")
        if repeat:
            doc["free_text"] = repeat["text"] * int(repeat["times"]) + str(doc.get("free_text") or "")
        cases.append(
            Case(
                str(r["id"]),
                r["kind"],
                {
                    "session_id": str(r["id"]),
                    "context_text": cq.flatten_context(doc),
                    "frames": frames,
                    "identity_confirmed": True,
                    "ai_processing_cross_border": True,
                    **{
                        key: r.get(key, defaults.get(key))
                        for key in ("department", "complaint", "mode", "disclosure", "max_questions")
                    },
                    "language": r.get("language", "tr"),
                    "told_medicines": list(r.get("told_medicines") or []),
                    "told_conditions": list(r.get("told_conditions") or []),
                },
                r.get("model"),
                tuple(r["asked"]),
                tuple(r.get("never") or ()),
            )
        )
    if len({c.id for c in cases}) != len(cases):
        raise FixtureError("a case id is used twice")
    return cases


def run_case(case: Case) -> Result:
    req = ContextQuestionsRequest(**case.request)
    context = req.context_text
    frames = cq.parse_frames(req.frames)
    questions: list[dict[str, Any]] = []
    if req.mode != "off" and req.max_questions > 0 and req.language == "tr" and context.strip():
        answered = case.model is not None and req.mode == "all"
        kept, _ = plan(req, frames, scrub(context), case.model, answered, lambda code: None)
        questions = [c.as_dict() for c in kept]
    problems = []
    texts = [q["text"] for q in questions]
    if tuple(texts) != case.asked:
        problems.append("asked")
    for q in questions:
        candidate = cq.Candidate.from_dict(q)
        if cq.reject_question(candidate, context, frames) is not None:
            problems.append("gate")
        if q["wording"] != "open" and context[q["span"]["start"] : q["span"]["end"]] != q["entity"]:
            problems.append("span")
    lowered = " ".join(texts).casefold()
    problems += [f"never:{n}" for n, word in enumerate(case.never) if word.casefold() in lowered]
    return Result(case, tuple(questions), context, tuple(problems))


def run(cases: list[Case] | None = None) -> list[Result]:
    return [run_case(c) for c in cases or load()]


def report(results: list[Result]) -> dict[str, Any]:
    by_kind: dict[str, list[bool]] = {}
    for r in results:
        by_kind.setdefault(r.case.kind, []).append(r.ok)
    return {
        "cases": len(results),
        "passed": sum(r.ok for r in results),
        "by_kind": {k: {"cases": len(v), "passed": sum(v)} for k, v in sorted(by_kind.items())},
        "questions": sum(len(r.questions) for r in results),
    }
