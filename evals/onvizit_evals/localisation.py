"""RB-60 persona evals: each differential path of the localisation drafts, through the real engine.

Datasets in ``evals/localisation/personas.yaml`` (authored fixtures, not patient data). A persona tells its
story; the run answers every question that must come first (red flags, RED-rule inputs, told facts under
check: ``ddx._first_must``) with the oracle ("no" unless the persona says otherwise), then records the told
place and asks what the localisation lane (``onvizit_protocols.localisation_ddx.next_step``) picks, for up
to ``PICKS`` questions. The drafts are signed in memory for the run only (an evaluation, never a sign-off).

Deterministic, no model, no network.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from onvizit_protocols import ddx as ddx_scorer
from onvizit_protocols import localisation as loc
from onvizit_protocols import localisation_ddx as lddx
from onvizit_protocols.open_prompts import RoleSignOff

from .decision import ROOT, Harness, _opening, oracle_value

DATA = Path(__file__).resolve().parents[1] / "localisation" / "personas.yaml"
OVERLAYS = ROOT / "content" / "overlays"
#: The lane's picks looked at per persona.
PICKS = 3
_EVAL_ONLY = RoleSignOff(role="evaluation only", at=dt.date(2026, 12, 21), decision=1)


@dataclass(frozen=True)
class Persona:
    id: str
    path: str
    department: str
    narrative: str
    facts: dict[str, Any]
    place: dict[str, Any]
    answers: dict[str, Any]
    told: tuple[str, ...] = ()


@dataclass
class Result:
    persona: Persona
    first_asked: list[str] = field(default_factory=list)
    picks: list[tuple[str, str, bool]] = field(default_factory=list)
    red_left: bool = False
    stopped: str = ""


def load(path: Path = DATA) -> list[Persona]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        Persona(
            id=p["id"],
            path=p["path"],
            department=p["department"],
            narrative=p["narrative"],
            facts=dict(p.get("facts") or {}),
            place=dict(p["place"]),
            answers=dict(p.get("answers") or {}),
            told=tuple(p.get("told") or ()),
        )
        for p in raw["personas"]
    ]


def signed_drafts() -> tuple[loc.LocalisationFile, lddx.LocalisationDdxFile]:
    """The two drafts as signed in-memory copies, for this evaluation only."""
    place = loc.load_localisation(OVERLAYS / loc.LOCALISATION_FILE)
    paths = lddx.load_ddx(OVERLAYS / lddx.DDX_FILE)
    assert place is not None and paths is not None
    p = place.model_copy(
        update={"localisation": loc.Switch(enabled=True), "approved": True, "signoff": _EVAL_ONLY}
    )
    d = paths.model_copy(update={"ddx": lddx.Switch(enabled=True), "approved": True, "signoff": _EVAL_ONLY})
    return (
        p.model_copy(update={"approved_sha256": loc.approved_sha256(p)}),
        d.model_copy(update={"approved_sha256": lddx.approved_sha256(d)}),
    )


def run_one(h: Harness, persona: Persona, place_doc: Any, ddx_doc: Any) -> Result:
    pack = h.registry.pack(persona.department)
    log = _opening(persona.department, persona.narrative, persona.facts, fill_onset=True)
    # What the appointment and the story already settled (age, sex, the complaint): answered first, as the
    # booth has them by the time the place is asked.
    for item_id, value in persona.answers.items():
        if item_id in pack.items and not item_id.startswith("lq_"):
            log.add("question_presented", item_id=item_id, chosen_by="eval")
            log.add("answer_recorded", item_id=item_id, value=value, skipped=False)
    out = Result(persona)
    story = lddx.story_told(ddx_doc, persona.narrative)
    codes = list(persona.place["codes"])
    sides = {place_doc.region(c).side for c in codes} - {"orta"}
    laterality = "both" if len(sides) == 2 else ("one" if sides else None)
    note = loc.Note(
        places={persona.place["area"]: {"codes": codes, "laterality": laterality, "source": "map"}},
        told=story,
    )
    every = {i: str(it.kind) for i, it in pack.items.items()}
    fills = loc.fills(place_doc, persona.place["area"], codes, laterality, every)
    for _ in range(160):
        state = h.engine.replay(log.events)
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
            continue
        if state.screen != "question":
            out.stopped = state.screen
            return out
        answers = state.answers or {}
        if ddx_scorer._first_must(pack, state, answers):  # noqa: SLF001 - the booth's own guard
            item = h.engine.static_next(state)
            if item is None:
                out.stopped = "no_item"
                return out
            if out.picks:
                out.red_left = True  # a red flag still due after the lane picked: never
            out.first_asked.append(item)
            log.add("question_presented", item_id=item, chosen_by="static")
            log.add("answer_recorded", item_id=item, value=oracle_value(pack, item, persona.answers))
            continue
        if len(out.picks) >= PICKS:
            out.stopped = "picks"
            return out
        step = lddx.next_step(
            ddx_doc,
            note,
            pack=pack,
            answers=answers,
            eligible=list(state.eligible),
            pending=[str(f.get("item_id")) for f in state.pending_confirmations],
            signed_model=h.ddx,
            place_fills=fills,
        )
        if step is None:
            out.stopped = "lane_done"
            return out
        out.picks.append((step.kind, step.id, step.told))
        if step.kind == "question":
            value = "yes" if step.id in story else str(persona.answers.get(step.id, "no"))
            note = loc.Note(note.places, note.asked, note.story, {**note.answers, step.id: value}, note.told)
        else:
            log.add("question_presented", item_id=step.id, chosen_by="localisation")
            log.add("answer_recorded", item_id=step.id, value=oracle_value(pack, step.id, persona.answers))
    out.stopped = "max_steps"
    return out


def run(harness: Harness | None = None) -> list[Result]:
    h = harness or Harness()
    place_doc, ddx_doc = signed_drafts()
    return [run_one(h, p, place_doc, ddx_doc) for p in load()]
