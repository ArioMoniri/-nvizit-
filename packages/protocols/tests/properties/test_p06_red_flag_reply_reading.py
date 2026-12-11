"""P6 at the reply reader (sim review r5, R5-C1): a red flag the patient affirms with one of its own signed
cues is never read as "no", whatever another clause of the reply denies. Every red-flag item of every
department with decision-table alert cues; the reading is a checked yes, for the patient to confirm."""

from __future__ import annotations

from dataclasses import replace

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
