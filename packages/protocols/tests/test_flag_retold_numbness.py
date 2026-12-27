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
