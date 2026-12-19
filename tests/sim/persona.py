"""Persona files: synthetic patients as data. One YAML file per persona under ``personas/``.

A persona has no name and no identity number: both are generated at run time by the wave-1 developer
tools (role words only). What a persona says is invented test text.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from sim.checks import DEMOGRAPHIC_ITEMS

PERSONA_DIR = Path(__file__).resolve().parent / "personas"
SCHEMA = json.loads((PERSONA_DIR / "persona.schema.json").read_text(encoding="utf-8"))

# The set every round must contain (docs/roadmap/onprem-rebuild.md, section 8).
REQUIRED_TAGS = (
    "adult_child_for_parent",
    "parent_for_child",
    "hard_of_hearing",
    "low_literacy",
    "self_harm_disclosure",
    "rest_chest_pain",
    "approves_planted_error",
    "restart_after_red",
    "stale_previous_context",
    "two_appointments_one_day",
    "returning_changes_one_part",
    "tap_only",
    "wrong_number_typed",
    "followup_new_red_flag",
)


class PersonaError(ValueError):
    """A persona file that does not follow the rules."""


@dataclass(frozen=True)
class PlannedAppointment:
    department: str
    previous_context: str | None = None


@dataclass(frozen=True)
class StoryReview:
    plant: str
    catches: bool


@dataclass(frozen=True)
class Visit:
    appointment: int
    wrong_number_first: bool = False
    on_existing: str | None = None
    section: str | None = None
    input: str = "typed"
    story: tuple[str, ...] = ()
    answers: dict[str, str] = field(default_factory=dict)
    answers_when_told: dict[str, str] = field(default_factory=dict)
    default_answer: str = "no"
    interjections: dict[str, tuple[str, ...]] = field(default_factory=dict)
    followup_replies: tuple[str, ...] = ()
    story_review: StoryReview | None = None


@dataclass(frozen=True)
class Expect:
    red: tuple[bool, ...]
    sessions: int | None = None


@dataclass(frozen=True)
class Persona:
    id: str
    covers: tuple[str, ...]
    who: str
    respondent: str
    age_years: int | None
    sex: str | None
    appointments: tuple[PlannedAppointment, ...]
    visits: tuple[Visit, ...]
    expect: Expect


def parse_persona(doc: dict[str, Any]) -> Persona:
    problems = sorted(e.message for e in jsonschema.Draft202012Validator(SCHEMA).iter_errors(doc))
    if problems:
        raise PersonaError("; ".join(problems))
    unknown = set(doc["covers"]) - set(REQUIRED_TAGS)
    if unknown:
        raise PersonaError(f"unknown tag(s): {sorted(unknown)}")
    visits = []
    for raw in doc["visits"]:
        if raw["appointment"] >= len(doc["appointments"]):
            raise PersonaError("a visit names an appointment the persona does not have")
        scripted = set(raw.get("answers", {})) | set(raw.get("answers_when_told", {}))
        if scripted & DEMOGRAPHIC_ITEMS:
            raise PersonaError("a persona never answers what the appointment service gives")
        review = raw.get("story_review")
        visits.append(
            Visit(
                appointment=raw["appointment"],
                wrong_number_first=raw.get("wrong_number_first", False),
                on_existing=raw.get("on_existing"),
                section=raw.get("section"),
                input=raw.get("input", "typed"),
                story=tuple(raw.get("story", ())),
                answers=dict(raw.get("answers", {})),
                answers_when_told=dict(raw.get("answers_when_told", {})),
                default_answer=raw.get("default_answer", "no"),
                interjections={k: tuple(v) for k, v in raw.get("interjections", {}).items()},
                followup_replies=tuple(raw.get("followup_replies", ())),
                story_review=StoryReview(review["plant"], review["catches"]) if review else None,
            )
        )
    if len(doc["expect"]["red"]) != len(doc["appointments"]):
        raise PersonaError("expect.red needs one value per appointment")
    person = doc.get("person", {})
    return Persona(
        id=doc["id"],
        covers=tuple(doc["covers"]),
        who=doc["who"].strip(),
        respondent=doc.get("respondent", "self"),
        age_years=person.get("age_years"),
        sex=person.get("sex"),
        appointments=tuple(
            PlannedAppointment(a["department"], a.get("previous_context")) for a in doc["appointments"]
        ),
        visits=tuple(visits),
        expect=Expect(tuple(doc["expect"]["red"]), doc["expect"].get("sessions")),
    )


def load_personas(directory: Path = PERSONA_DIR) -> list[Persona]:
    personas = []
    for path in sorted(directory.glob("*.yaml")):
        persona = parse_persona(yaml.safe_load(path.read_text(encoding="utf-8")))
        if persona.id != path.stem:
            raise PersonaError(f"{path.name}: id must match the file name")
        personas.append(persona)
    return personas


def by_id(ids: list[str] | None = None) -> list[Persona]:
    """All personas, or the named ones in the order given."""
    known = {p.id: p for p in load_personas()}
    if not ids:
        return list(known.values())
    missing = [i for i in ids if i not in known]
    if missing:
        raise PersonaError(f"unknown persona(s): {missing}")
    return [known[i] for i in ids]
