"""PROPOSAL (C-FLOW v1.0.1, held for the medical gate; not signed): «kolum uyuştu» was read by no signed
alert row of noroloji or beyin_cerrahisi, so a denied ``sudden_one_side_weakness`` (signed question:
"Vücudunuzun bir tarafında ... birden güç kaybı veya his kaybı oldu mu?") stated in a later reply was
lost. The proposed rows name one limb or the face with a numbness word ("kolum uyuştu", "bacağım
uyuşuyor", "yüzümde uyuşma"). This pins what the booth's re-ask reader
(``BoothService._reply_retold_flags``) and the story reader (``red_flag_items``) read: the signed alert
rows only, a denied or another person's numbness telling nothing, and the long-standing hand numbness of
the noroloji story ("elim uyuşuyor") left to its own question."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_r9_reader import REG

from onvizit_protocols.decision_model import alert_cues, alert_rows, load_tables, match_alerts, validate_table
from onvizit_protocols.narrative_fill import alert_fact_from_narrative

TABLES = load_tables(Path(__file__).resolve().parents[3] / "content" / "decision", REG)
FLAG = "sudden_one_side_weakness"
DEPTS = ["noroloji", "beyin_cerrahisi"]


def said(dept: str, text: str) -> bool:
    table = TABLES[dept]
    if FLAG not in match_alerts(table, text):
        return False
    return (
        alert_fact_from_narrative(text, FLAG, alert_cues(table, FLAG), False, rows=alert_rows(table, FLAG))
        is not None
    )


@pytest.mark.parametrize("dept", DEPTS)
@pytest.mark.parametrize(
    "text",
    [
        "kolum uyuştu",
        "Hayır. kolum uyuştu, konuşamıyorum",
        "sol kolum uyuşuyor",
        "bacağım uyuştu",
        "yüzüm uyuşuyor",
        "yüzümde uyuşma var",
        "kolumda uyuşma oldu",
        "kolum uyuşuyo",
        "kolum uyuşuk",
    ],
)
def test_one_sided_numbness_is_read(dept: str, text: str) -> None:
    assert REG.pack(dept).items[FLAG].red_flag
    assert not validate_table(TABLES[dept], REG.pack(dept))
    assert said(dept, text)


@pytest.mark.parametrize("dept", DEPTS)
@pytest.mark.parametrize(
    "text",
    [
        "elim uyuşuyor",  # the noroloji story's long-standing numbness: its own question, not this flag
        "kolum uyuşmuyor",
        "kolumda uyuşma yok",
        "kollarım uyuşuyor",  # both arms: not one side
        "annemin kolu uyuştu",
        "kolum hiç uyuşmadı",
    ],
)
def test_not_read(dept: str, text: str) -> None:
    assert not said(dept, text)


@pytest.mark.parametrize("dept", ["noroloji", "beyin_cerrahisi"])
def test_the_weakness_flag_is_always_in_the_path_and_a_story_hit_is_asked_first(dept: str) -> None:
    """Gate check (item 6): ``sudden_one_side_weakness`` is a direct item of the pack (no module, no
    trigger), so it is asked on every path and a told hit is never left with nothing to do. The story's
    told "yes" puts it first, with its signed told text (``item:<id>:told``); only the «Evet» makes RED."""
    from eventlog import Log

    from onvizit_protocols.engine import SessionEngine

    pack = REG.pack(dept)
    item = pack.items[FLAG]
    assert item.red_flag and item.module is None
    assert f"item:{FLAG}:told" in pack.clips
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    fact = {
        "fact_id": "s1",
        "item_id": FLAG,
        "value": "yes",
        "spans": [{"start": 0, "end": 5}],
        "flag_check": True,
    }
    log.add("facts_extracted", facts=[fact], yellow_review=[])
    engine = SessionEngine(REG)
    state = engine.replay(log.events)
    assert state.question["item_id"] == FLAG and state.question["told"]["value"] == "yes"
    assert state.red is None  # P2: the told "yes" alone is no triage
    log.answer(FLAG, "yes")
    assert engine.replay(log.events).red is not None
