"""PROPOSAL (C-FLOW v1.0.1, held for the medical gate; not signed): «nefes alamıyorum» was read by no
signed alert row of dahiliye, kardiyoloji or noroloji, so a denied ``breathless_at_rest`` stated in a later
reply was lost. The proposed rows reuse the signed gogus_hastaliklari cue "nefes alamiyor" for the same
common red flag; not its "nefesim kesil" (C-MED ruling: it also says breathlessness on exertion). This
pins what the booth's re-ask reader (``BoothService._reply_retold_flags``) reads: the signed alert rows,
a cue in a denied clause telling nothing, and breathlessness said only of the night no rest symptom now
(``AT_REST_NOW_ITEMS``)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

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
@pytest.mark.parametrize("text", ["nefes alamıyorum", "Hayır. nefes alamıyorum", "nefes alamıyor"])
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


@pytest.mark.parametrize("dept", DEPTS)
@pytest.mark.parametrize("text", ["nefesim kesiliyor", "merdiven çıkınca nefesim kesiliyor"])
def test_nefesim_kesil_tells_nothing_in_the_proposed_rows(dept: str, text: str) -> None:
    """C-MED ruling: «merdiven çıkarken nefesim kesiliyo» is breathlessness on exertion (kardiyoloji's signed
    design keeps cp_breathless apart from cp_breathless_rest), so "nefesim kesil" never tells
    ``breathless_at_rest`` in the proposed rows. No alert row can ask without telling, so the cue is left
    out."""
    assert not said(dept, text)


@pytest.mark.parametrize("text", ["nefesim kesiliyor", "merdiven çıkınca nefesim kesiliyor"])
def test_the_signed_row_still_reads_breathless_on_the_stairs_owner_item(text: str) -> None:
    """OWNER ITEM, unchanged in this unit: the signed gogus_hastaliklari cue "nefesim kesil" reads
    breathlessness on exertion as ``breathless_at_rest`` (an over-match). Only the owner can change it."""
    assert said(SIGNED, text)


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


def _story_told(dept: str) -> Any:
    from eventlog import Log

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
    return log


@pytest.mark.parametrize("dept", DEPTS)
def test_story_hit_waits_for_the_end_check_card_and_confirming_gives_red(dept: str) -> None:
    """FOR THE SIGNING NOTE: in dahiliye (no cough), kardiyoloji (no heart-failure trigger) and noroloji (no
    allergy clash) ``breathless_at_rest`` is not opened, so the story's told "yes" is never asked as a
    question: it waits as a pending told fact, is shown on the end-check confirm card, and confirming it
    gives RED (the signed allergy-reaction RED script). Not triage before the confirm (P2)."""
    from onvizit_protocols.engine import SessionEngine

    engine = SessionEngine(REG)
    pack = REG.pack(dept)
    log = _story_told(dept)
    asked = []
    for _ in range(120):
        state = engine.replay(log.events)
        if state.screen != "question" or state.question is None:
            break
        item_id = state.question["item_id"]
        asked.append(item_id)
        item = pack.items[item_id]
        if item.kind == "yes_no":
            value: Any = "no"
        elif item.kind in ("single_choice", "multi_choice"):
            first = item.options[0].code
            value = first if item.kind == "single_choice" else [first]
        elif item.kind in ("number", "scale"):
            value = 3
        else:
            value = "a"
        log.answer(item_id, value)
    assert FLAG not in asked and state.red is None
    assert state.screen == "confirm" and FLAG in [f["item_id"] for f in state.pending_confirmations]
    log.add("fact_decided", fact_id="s1", decision="confirm")
    state = engine.replay(log.events)
    assert state.red is not None and state.answers[FLAG]["value"] == "yes"


def test_story_hit_is_asked_directly_in_the_signed_department() -> None:
    """gogus_hastaliklari (signed): the item is in the path; the story's told "yes" is asked first."""
    from onvizit_protocols.engine import SessionEngine

    state = SessionEngine(REG).replay(_story_told(SIGNED).events)
    assert state.question["item_id"] == FLAG and state.question["told"]["value"] == "yes"
