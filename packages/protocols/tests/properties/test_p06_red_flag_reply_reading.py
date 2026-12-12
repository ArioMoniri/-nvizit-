"""P6 at the reply reader (sim review r5, R5-C1): a red flag the patient affirms with one of its own signed
cues is never read as "no", whatever another clause of the reply denies. Every red-flag item of every
department with decision-table alert cues; the reading is a checked yes, for the patient to confirm."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.decision_model import alert_cues, load_tables
from onvizit_protocols.understand import understand
from properties.machine import REGISTRY, REPO_PACKS

TABLES = load_tables(REPO_PACKS.parent / "decision")
FLAGS = [
    (dept, item_id, cue)
    for dept, table in sorted(TABLES.items())
    for item_id in sorted({i for a in table.alerts for i in a.items})
    if (item := REGISTRY.pack(dept).items.get(item_id)) is not None and item.red_flag
    for cue in alert_cues(table, item_id)
]
DENIALS = ["yok", "hayır", "hiç olmadı", "kan yok", "ateşim yok", "ağrım yok", "kusmadım", "görmedim", "mafi"]
JOINS = [", ", ". ", " ama ", ", ama ", "; ", ". ama "]
AFTER = ["", " oldu", " dün", " bu sabah", " evet"]
BEFORE = ["", "dedim ya ", "valla ", "bir de "]


def _terms(dept: str, item_id: str):
    terms = item_terms(REGISTRY.pack(dept), item_id, [REGISTRY.localized(dept, "tr")])
    return replace(terms, cues=alert_cues(TABLES[dept], item_id))


def test_p06_every_red_flag_with_cues_is_under_test() -> None:
    assert len({(d, i) for d, i, _ in FLAGS}) >= 25


@settings(max_examples=400, deadline=None)
@given(
    st.sampled_from(FLAGS),
    st.sampled_from(DENIALS),
    st.sampled_from(JOINS),
    st.sampled_from(BEFORE),
    st.sampled_from(AFTER),
    st.booleans(),
)
def test_p06_a_red_flag_cue_beside_a_denial_is_never_no(flag, denial, join, before, after, cue_first) -> None:
    dept, item_id, cue = flag
    said = before + " ".join(cue) + after
    text = f"{said}{join}{denial}" if cue_first else f"{denial}{join}{said}"
    got = understand(_terms(dept, item_id), text)
    values = [c.value for c in got.candidates]
    assert "no" not in values, (dept, item_id, text)
    assert values == ["yes"], (dept, item_id, text, got)
    assert all(c.confidence == "needs_check" for c in got.candidates)


# Sim review r7 (R7-C1): a frightened question that names the flag's disease ("bu felç mi?", "felç olur
# muyum diye korkuyorum") is no affirmation. Beside a denial it is a checked no; never a yes.
DISEASE_NAMES = frozenset({"felc", "inme", "havale", "nobet", "kriz", "kanser", "enfarktus", "menenjit"})
DISEASE_FLAGS = [
    (dept, item_id, cue) for dept, item_id, cue in FLAGS if len(cue) == 1 and cue[0] in DISEASE_NAMES
]
QUESTIONS = [
    "bu {x} mi?",
    "{x} mi bu",
    "{x} mi yoksa??",
    "{x} mi geçiriyorum?",
    "{x} olur muyum diye korkuyorum",
    "{x} diye korkuyorum",
    "{x} olabilir mi?",
    "acaba {x} mi",
]
FEAR_DENIALS = ["yok", "hayır", "hayir yok", "hiç olmadı", "yok yok", "öyle bir şey yok"]
FEAR_JOINS = [". ", ", ", " ama ", "; "]


def test_p06_every_disease_name_flag_is_under_test() -> None:
    assert {cue[0] for _, _, cue in DISEASE_FLAGS} >= {"felc", "inme", "havale", "nobet"}


@pytest.mark.parametrize(("dept", "item_id", "cue"), DISEASE_FLAGS)
@pytest.mark.parametrize("question", QUESTIONS)
@pytest.mark.parametrize("denial", FEAR_DENIALS)
@pytest.mark.parametrize("join", FEAR_JOINS)
def test_p06_a_denial_and_a_disease_question_is_never_yes(dept, item_id, cue, question, denial, join) -> None:
    text = f"{denial}{join}{question.format(x=cue[0])}"
    got = understand(_terms(dept, item_id), text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("no", "needs_check")], (dept, item_id, text)


@pytest.mark.parametrize(("dept", "item_id", "cue"), DISEASE_FLAGS)
@pytest.mark.parametrize("question", QUESTIONS)
def test_p06_a_disease_question_alone_is_never_yes(dept, item_id, cue, question) -> None:
    got = understand(_terms(dept, item_id), question.format(x=cue[0]))
    assert got.candidates == () and got.abstain == "question", (dept, item_id, question)
