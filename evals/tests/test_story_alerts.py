"""Story alert cues (sim review r22 C1, no model): every alert cue of every signed decision table, said in a
story turn typed without Turkish letters and in a spoken or dialect form, names the alert's red flags."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from onvizit_protocols.decision_model import alert_cues, fold, load_tables, match_alerts
from onvizit_protocols.item_vocab import yes_cue_missing
from onvizit_protocols.narrative_fill import alert_fact_from_narrative

ROOT = Path(__file__).resolve().parents[2]
TABLES = load_tables(ROOT / "content" / "decision")
CASES = yaml.safe_load((ROOT / "evals" / "datasets" / "story_alerts_tr.yaml").read_text(encoding="utf-8"))[
    "cases"
]
BY_CUE = {c["cue"]: c for c in CASES}
#: Departments whose patient is a child: the story is read as a child's (``pediatric``).
PEDIATRIC = {"pediatri"}


def _rows() -> list[tuple[str, str, tuple[str, ...]]]:
    rows = []
    for dept, table in sorted(TABLES.items()):
        for alert in table.alerts:
            for cue in alert.cues:
                rows.append((dept, " ".join(cue), alert.items))
    return rows


ROWS = _rows()


def test_every_alert_cue_has_a_case() -> None:
    cues = {cue for _, cue, _ in ROWS}
    assert cues <= set(BY_CUE), sorted(cues - set(BY_CUE))
    assert set(BY_CUE) <= cues, sorted(set(BY_CUE) - cues)
    assert len(BY_CUE) == len(CASES)


def test_the_forms_are_ascii_and_differ() -> None:
    for c in CASES:
        assert c["ascii"].isascii() and c["dialect"].isascii(), c["cue"]
        assert fold(c["ascii"]) != fold(c["dialect"]), c["cue"]


@pytest.mark.parametrize(("dept", "cue", "items"), ROWS, ids=[f"{d}:{c}" for d, c, _ in ROWS])
@pytest.mark.parametrize("form", ["ascii", "dialect"])
def test_the_story_says_the_alert(dept: str, cue: str, items: tuple[str, ...], form: str) -> None:
    table = TABLES[dept]
    text = BY_CUE[cue][form]
    said = match_alerts(table, text)
    assert set(items) <= set(said), (text, said)
    for item_id in items:
        found = alert_fact_from_narrative(text, item_id, alert_cues(table, item_id), dept in PEDIATRIC)
        assert found is not None and found[:2] == (item_id, "yes"), (item_id, text)
        # The booth keeps the told fact only when its clause has a real cue (``item_vocab.YES_CUES``).
        assert not yes_cue_missing(item_id, "yes", text, [found[2:]]), (item_id, text)
