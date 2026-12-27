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
#: The signed row the proposal copies (gogus_hastaliklari): every pin below holds for it too.
SIGNED = "gogus_hastaliklari"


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


@pytest.mark.parametrize("dept", [*DEPTS, SIGNED])
@pytest.mark.parametrize(
    "text", ["nefes alamıyorum", "Hayır. nefes alamıyorum", "nefes alamıyor", "nefesim kesiliyor"]
)
def test_breathlessness_at_rest_is_read(dept: str, text: str) -> None:
    assert REG.pack(dept).items[FLAG].red_flag
    assert not validate_table(TABLES[dept], REG.pack(dept))
    assert said(dept, text)


@pytest.mark.parametrize("dept", [*DEPTS, SIGNED])
@pytest.mark.parametrize(
    "text", ["geceleri nefes alamıyorum, uyanıyorum", "nefes alamıyorum değil", "nefes almakta zorlanıyorum"]
)
def test_not_read(dept: str, text: str) -> None:
    assert not said(dept, text)


@pytest.mark.parametrize("dept", [*DEPTS, SIGNED])
def test_breathless_on_the_stairs_is_read_as_the_signed_row_reads_it(dept: str) -> None:
    """FOR THE MEDICAL GATE: «merdiven çıkınca nefesim kesiliyor» (breathless on exertion) is read as
    ``breathless_at_rest`` by the signed gogus_hastaliklari cue "nefesim kesil", and so by the proposed rows
    too (the awake-clause guard reads it as a symptom now). Nothing is decided from it: the flag is only
    asked, with its signed question (re-ask, or the story's red-flag question); triage needs the «Evet»."""
    assert said(dept, "merdiven çıkınca nefesim kesiliyor")


@pytest.mark.parametrize("dept", [*DEPTS, SIGNED])
def test_story_path_reads_the_flag_as_the_signed_department_does(dept: str) -> None:
    """The story path (``BoothService.red_flag_items``: the alert rows, then the awake-clause guard for an
    at-rest item) reads «iki gündür nefes alamıyorum» in each department as gogus_hastaliklari's signed row
    does, and keeps the night-only episode out."""
    table = TABLES[dept]

    def story(text: str) -> bool:
        return FLAG in match_alerts(table, text) and any(
            FLAG in match_alerts(table, c) for c in awake_clauses(text)
        )

    assert story("iki gündür nefes alamıyorum")
    assert story("geceleri nefes alamıyorum, uyanıyorum") is False
