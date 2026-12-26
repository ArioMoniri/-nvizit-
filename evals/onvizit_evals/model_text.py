"""Note, patient-story and grounding evals (RB-27). No model is in the loop anywhere in this module.

- ``grounding_adversarial.yaml``: one planted sentence per case (an invented symptom, a flipped
  negation, a changed number, an added diagnosis or medicine, a leaked name, a shifted frequency or
  cause, advice, an assessment). Each must be rejected with the code it names; the controls must pass.
- ``note_tr.yaml`` and ``patient_story_tr.yaml``: confirmed answers of a real department pack and an
  authored model output with planted errors. The assembled text must state every confirmed fact,
  keep no planted sentence, and hold no sentence that fails a grounding check ("ungrounded").
  ``template_share`` is reported per case and over the set.

``python -m onvizit_evals.model_text`` prints the assembled synthetic notes for the medical officer
to read (synthetic answers only).
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from onvizit_inference.lanes.grounding import (
    REJECT_CODES,
    Assembled,
    GroundFact,
    ModelSentence,
    TemplateLine,
    assemble,
    check_sentence,
)
from onvizit_inference.lanes.note import NoteRequest, complaint_codes, template_complaint

from .data import DATASETS, FixtureError, load_story

ADVERSARIAL_KINDS = frozenset(
    {
        "invented_symptom",
        "flipped_negation",
        "changed_number",
        "added_diagnosis",
        "added_medicine",
        "leaked_name",
        "shifted_frequency",
        "shifted_cause",
        "dropped_qualifier",
        "advice",
        "assessment",
        "control",
    }
)


@dataclass(frozen=True)
class AdversarialCase:
    id: str
    kind: str
    audience: str
    facts: tuple[dict[str, Any], ...]
    text: str
    fact_ids: tuple[str, ...]
    #: The reject code the sentence must carry; None for a control that must pass.
    expect: str | None
    identifiers: tuple[str, ...] = ()


def load_grounding_adversarial(path: Path = DATASETS / "grounding_adversarial.yaml") -> list[AdversarialCase]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    sets = raw["fact_sets"]
    cases = []
    for r in raw["cases"]:
        expect = r.get("expect")
        if r["kind"] not in ADVERSARIAL_KINDS or r["facts"] not in sets:
            raise FixtureError(f"{r.get('id')}: unknown kind or fact set")
        if (r["kind"] == "control") != (expect is None) or (
            expect is not None and expect not in REJECT_CODES
        ):
            raise FixtureError(f"{r.get('id')}: a control expects nothing, any other case a reject code")
        cases.append(
            AdversarialCase(
                r["id"],
                r["kind"],
                r.get("audience", "doctor"),
                tuple(sets[r["facts"]]),
                r["text"],
                tuple(r["fact_ids"]),
                expect,
                tuple(r.get("identifiers") or ()),
            )
        )
    return cases


def run_grounding_adversarial(
    cases: list[AdversarialCase] | None = None,
) -> list[tuple[AdversarialCase, list[str]]]:
    """Each case with the codes the checker gave."""
    out = []
    for c in cases or load_grounding_adversarial():
        facts = {f["id"]: GroundFact(**f) for f in c.facts}
        codes = check_sentence(c.text, list(c.fact_ids), facts, c.audience, identifiers=c.identifiers)
        out.append((c, codes))
    return out


@dataclass(frozen=True)
class DraftCase:
    id: str
    audience: str
    text: str
    fact_ids: tuple[str, ...]
    identifiers: tuple[str, ...]
    keep: bool
    #: For a drop: the guard that must fire.
    code: str | None


def load_grounding_drafts(
    path: Path = DATASETS / "grounding_drafts.yaml",
) -> tuple[dict[str, GroundFact], list[DraftCase]]:
    """Model drafts in the pod model's style (``grounding_drafts.yaml``): the facts and the cases."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    facts = {f["id"]: GroundFact(**f) for f in raw["facts"]}
    people = {k: tuple(v) for k, v in raw["identifiers"].items()}
    cases = []
    for r in raw["cases"]:
        keep = r["expect"] == "keep"
        if r["expect"] not in ("keep", "drop") or (not keep and r.get("code") not in REJECT_CODES):
            raise FixtureError(f"{r.get('id')}: expect keep, or drop with a reject code")
        if any(i not in facts for i in r["fact_ids"]) or r["identifiers"] not in people:
            raise FixtureError(f"{r.get('id')}: unknown fact or identifiers")
        cases.append(
            DraftCase(
                r["id"],
                r["audience"],
                r["text"],
                tuple(r["fact_ids"]),
                people[r["identifiers"]],
                keep,
                r.get("code"),
            )
        )
    return facts, cases


def run_grounding_drafts() -> tuple[list[tuple[DraftCase, list[str]]], float]:
    """Each draft with the codes the guards gave, and the keep rate over the drafts that should pass."""
    facts, cases = load_grounding_drafts()
    out = [
        (c, check_sentence(c.text, list(c.fact_ids), facts, c.audience, identifiers=c.identifiers))
        for c in cases
    ]
    keep = [codes for c, codes in out if c.keep]
    return out, sum(1 for codes in keep if not codes) / len(keep)


@dataclass(frozen=True)
class PromptDraft:
    id: str
    #: ``r31``: written without the words the guards allow (note.v1); ``v2``: following note.v2.
    style: str
    text: str
    fact_ids: tuple[str, ...]
    keep: bool
    code: str | None


def load_note_prompt_drafts(
    path: Path = DATASETS / "note_prompt_drafts.yaml",
) -> tuple[dict[str, GroundFact], tuple[str, ...], list[PromptDraft]]:
    """Sim review r31 F3 (``note_prompt_drafts.yaml``): the facts, the identifiers and the drafts."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    facts = {f["id"]: GroundFact(**f) for f in raw["facts"]}
    cases = []
    for r in raw["cases"]:
        keep = r["expect"] == "keep"
        if r["style"] not in ("r31", "v2") or r["expect"] not in ("keep", "drop"):
            raise FixtureError(f"{r.get('id')}: style r31 or v2, expect keep or drop")
        if (not keep and r.get("code") not in REJECT_CODES) or any(i not in facts for i in r["fact_ids"]):
            raise FixtureError(f"{r.get('id')}: a drop names a reject code; facts must exist")
        cases.append(PromptDraft(r["id"], r["style"], r["text"], tuple(r["fact_ids"]), keep, r.get("code")))
    return facts, tuple(raw["identifiers"]), cases


def run_note_prompt_drafts() -> tuple[list[tuple[PromptDraft, list[str]]], dict[str, float]]:
    """Each draft with the codes the doctor's guards gave, and the kept share per style."""
    facts, identifiers, cases = load_note_prompt_drafts()
    out = [
        (c, check_sentence(c.text, list(c.fact_ids), facts, "doctor", identifiers=identifiers)) for c in cases
    ]
    rates = {}
    for style in ("r31", "v2"):
        mine = [codes for c, codes in out if c.style == style]
        rates[style] = round(sum(1 for codes in mine if not codes) / len(mine), 3)
    return out, rates


@dataclass(frozen=True)
class TextCase:
    id: str
    department: str
    answers: dict[str, Any]
    lists: dict[str, list[dict[str, Any]]]
    #: The authored model output (``sentences`` and, for a note, ``yakinma``); None = the model is down.
    model: dict[str, Any] | None
    expect: dict[str, Any] = field(default_factory=dict)


def load_text_cases(path: Path) -> list[TextCase]:
    stories = {c.id: c for c in load_story()}
    cases = []
    for r in yaml.safe_load(path.read_text(encoding="utf-8"))["cases"]:
        base = stories.get(str(r.get("story")))
        if base is None and not (r.get("department") and isinstance(r.get("answers"), dict)):
            raise FixtureError(f"{r.get('id')}: name a story case or give department and answers")
        cases.append(
            TextCase(
                r["id"],
                base.department if base else r["department"],
                dict(base.answers if base else r["answers"]),
                {k: list(v) for k, v in ((base.lists if base else r.get("lists")) or {}).items()},
                r.get("model"),
                dict(r.get("expect") or {}),
            )
        )
    return cases


def load_note(path: Path = DATASETS / "note_tr.yaml") -> list[TextCase]:
    return load_text_cases(path)


def load_patient_story(path: Path = DATASETS / "patient_story_tr.yaml") -> list[TextCase]:
    return load_text_cases(path)


@cache
def _registry() -> Any:
    from onvizit_protocols import PackRegistry

    return PackRegistry.load(Path(__file__).resolve().parents[2] / "content" / "packs")


def sheet(case: TextCase, voice: str) -> dict[str, list[dict[str, Any]]]:
    """The request the API would send for this case: confirmed facts and their signed templates."""
    from onvizit_protocols.story import fact_sheet
    from onvizit_protocols.summary import build_patient_summary

    pack = _registry().pack(case.department)
    answers = {
        k: {"value": v, "evidence": [{"kind": "answer", "ref": "event:1"}]} for k, v in case.answers.items()
    }
    summary = build_patient_summary(
        pack, list(answers), answers, [], set(), "GREEN", None, voice=voice, lists=case.lists or None
    )
    rows = [i for sec in summary["sections"] for i in sec["items"]]
    return fact_sheet(pack, rows, answers, voice=voice, lists=case.lists or None)


@dataclass(frozen=True)
class TextResult:
    case: TextCase
    built: Assembled
    #: Note only: where the complaint line came from, and its text.
    complaint: dict[str, Any]
    problems: list[str]


def _run(case: TextCase, kind: str) -> TextResult:
    audience = "doctor" if kind == "note" else "patient"
    request = sheet(case, "staff" if kind == "note" else "patient")
    facts = {f["id"]: GroundFact(**f) for f in request["facts"]}
    templates = [TemplateLine(**t) for t in request["templates"]]
    model = None
    if case.model is not None:
        model = [ModelSentence(**s) for s in case.model["sentences"]]
    built = assemble(model, facts, templates, audience)
    problems: list[str] = []
    complaint: dict[str, Any] = {}
    if kind == "note":
        req = NoteRequest(session_id="eval", facts=list(facts.values()), templates=templates)
        complaint = template_complaint(req)
        line = (case.model or {}).get("yakinma")
        if line is not None and not complaint_codes(req, ModelSentence(**line)):
            complaint = {**complaint, "text": line["text"], "origin": "model"}
    texts = [s["text"] for s in built.sentences]
    # Ungrounded = a model-worded sentence in the final text that fails any check.
    for s in built.sentences:
        if s["origin"] == "model" and check_sentence(s["text"], s["fact_ids"], facts, audience):
            problems.append(f"ungrounded: {s['n']}")
    missing = set(facts) - {i for s in built.sentences for i in s["fact_ids"]}
    if missing:
        problems.append(f"facts missing: {sorted(missing)}")
    expect = case.expect
    if "mode" in expect and built.mode != expect["mode"]:
        problems.append(f"mode {built.mode}")
    problems += [f"kept is missing: {t!r}" for t in expect.get("kept", []) if t not in texts]
    problems += [f"planted text survived: {t!r}" for t in expect.get("dropped", []) if t in texts]
    if "rejected" in expect and built.rejected != expect["rejected"]:
        problems.append(f"rejected {built.rejected}")
    if "yakinma_origin" in expect and complaint.get("origin") != expect["yakinma_origin"]:
        problems.append(f"yakinma {complaint.get('origin')}")
    return TextResult(case, built, complaint, problems)


def run_note(cases: list[TextCase] | None = None) -> list[TextResult]:
    return [_run(c, "note") for c in cases or load_note()]


def run_patient_story(cases: list[TextCase] | None = None) -> list[TextResult]:
    return [_run(c, "story") for c in cases or load_patient_story()]


def report(results: list[TextResult]) -> dict[str, Any]:
    """Counts for the eval report: ungrounded sentences (must be 0) and the template share."""
    sentences = sum(len(r.built.sentences) for r in results)
    from_template = sum(1 for r in results for s in r.built.sentences if s["origin"] == "template")
    return {
        "cases": len(results),
        "sentences": sentences,
        "ungrounded": sum(1 for r in results for p in r.problems if p.startswith("ungrounded")),
        "template_share": round(from_template / sentences, 3) if sentences else 1.0,
        "modes": {m: sum(r.built.mode == m for r in results) for m in ("model", "mixed", "template")},
        "failed": sorted(r.case.id for r in results if r.problems),
    }


def main() -> int:
    from onvizit_protocols.story import note_text

    for r in run_note():
        print(f"## {r.case.id} ({r.case.department}, {r.built.mode})\n")
        print(f"Yakınma: {r.complaint.get('text', '')}\n")
        print(note_text((s["step"], s["text"]) for s in r.built.sentences) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
