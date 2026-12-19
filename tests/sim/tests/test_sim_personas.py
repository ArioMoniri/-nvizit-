"""Persona files: synthetic only, the required set, and scripts that agree with the signed packs."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from sim import checks, packs
from sim.persona import REQUIRED_TAGS, Persona, PersonaError, load_personas, parse_persona

PERSONA_DIR = Path(__file__).resolve().parents[1] / "personas"
PERSONAS = load_personas()


def test_one_file_per_persona_and_unique_ids() -> None:
    files = sorted(PERSONA_DIR.glob("*.yaml"))
    assert len(files) == len(PERSONAS) >= 14
    assert sorted(p.id for p in PERSONAS) == sorted(f.stem for f in files)


def test_every_required_tag_has_a_persona() -> None:
    covered = {tag for p in PERSONAS for tag in p.covers}
    assert covered >= set(REQUIRED_TAGS)
    assert covered <= set(REQUIRED_TAGS), "an unknown tag is a typing mistake"


@pytest.mark.parametrize("persona", PERSONAS, ids=lambda p: p.id)
def test_scripted_item_ids_exist_in_the_department_pack(persona: Persona) -> None:
    for visit in persona.visits:
        department = persona.appointments[visit.appointment].department
        known = packs.item_ids(department)
        scripted = set(visit.answers) | set(visit.interjections)
        assert scripted <= known, sorted(scripted - known)


@pytest.mark.parametrize("persona", PERSONAS, ids=lambda p: p.id)
def test_expected_red_is_what_the_signed_rules_give(persona: Persona) -> None:
    latched: dict[int, bool] = {}
    for visit in persona.visits:
        department = persona.appointments[visit.appointment].department
        answers = {**visit.answers, **visit.answers_when_told}
        red = bool(checks.rule_oracle(department, answers))
        latched[visit.appointment] = latched.get(visit.appointment, False) or red
    assert latched == {n: persona.expect.red[n] for n in latched}


def test_files_hold_no_identity_number_name_or_address() -> None:
    for path in PERSONA_DIR.glob("*.yaml"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\d{9,}", text), path.name
        assert not re.search(r"https?://|\b\d+\.\d+\.\d+\.\d+\b", text), path.name
        doc = yaml.safe_load(text)
        assert "name" not in doc and "tc" not in doc, path.name


def test_a_persona_with_an_unknown_key_or_a_demographic_answer_is_refused() -> None:
    good = yaml.safe_load((PERSONA_DIR / "rest-chest-pain.yaml").read_text(encoding="utf-8"))
    parse_persona(good)
    with pytest.raises(PersonaError):
        parse_persona({**good, "surname": "x"})
    bad = {**good, "visits": [{**good["visits"][0], "answers": {"age_years": 44}}]}
    with pytest.raises(PersonaError):
        parse_persona(bad)
    with pytest.raises(PersonaError):
        parse_persona({**good, "covers": ["no_such_tag"]})
