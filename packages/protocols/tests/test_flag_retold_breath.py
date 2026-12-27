"""PROPOSAL (C-FLOW v1.0.1, held for the medical gate; not signed): «nefes alamıyorum» was read by no
signed alert row of dahiliye, kardiyoloji or noroloji, so a denied ``breathless_at_rest`` stated in a later
reply was lost. The proposed rows reuse the signed gogus_hastaliklari cues ("nefes alamiyor", "nefesim
kesil") for the same common red flag. This pins what the booth's re-ask reader
(``BoothService._reply_retold_flags``) reads: the signed alert rows, a cue in a denied clause telling
nothing, and breathlessness said only of the night no rest symptom now (``AT_REST_NOW_ITEMS``)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_r9_reader import REG

from onvizit_protocols.decision_model import alert_cues, alert_rows, load_tables, match_alerts, validate_table
from onvizit_protocols.narrative_fill import alert_fact_from_narrative, awake_clauses

TABLES = load_tables(Path(__file__).resolve().parents[3] / "content" / "decision", REG)
FLAG = "breathless_at_rest"
DEPTS = ["dahiliye", "kardiyoloji", "noroloji"]


def said(dept: str, text: str) -> bool:
    table = TABLES[dept]
    if FLAG not in match_alerts(table, text):
        return False
    if not any(FLAG in match_alerts(table, c) for c in awake_clauses(text)):
        return False
    return (
        alert_fact_from_narrative(text, FLAG, alert_cues(table, FLAG), False, rows=alert_rows(table, FLAG))
        is not None
    )


@pytest.mark.parametrize("dept", DEPTS)
@pytest.mark.parametrize(
    "text", ["nefes alamıyorum", "Hayır. nefes alamıyorum", "nefes alamıyor", "nefesim kesiliyor"]
)
def test_breathlessness_at_rest_is_read(dept: str, text: str) -> None:
    assert REG.pack(dept).items[FLAG].red_flag
    assert not validate_table(TABLES[dept], REG.pack(dept))
    assert said(dept, text)


@pytest.mark.parametrize("dept", DEPTS)
@pytest.mark.parametrize(
    "text", ["geceleri nefes alamıyorum, uyanıyorum", "nefes alamıyorum değil", "nefes almakta zorlanıyorum"]
)
def test_not_read(dept: str, text: str) -> None:
    assert not said(dept, text)
