"""Story alert cues (sim review r22 C1, no model): every alert cue of every signed decision table, said in a
story turn typed without Turkish letters and in a spoken or dialect form, names the alert's red flags.

Sim review r23 C1 (the fetal-movement row passed while it alerted nobody: the check read only that the cue
matches): a row may carry ``alerted``, the item ids the staff pre-alert must name for both forms
(:func:`staff_alerted`: what the booth alerts from the story, a red flag that a RED rule reads). Rows
without the key keep exactly their earlier checks."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from onvizit_protocols import PackRegistry
from onvizit_protocols.decision_model import alert_cues, alert_rows, fold, load_tables, match_alerts
from onvizit_protocols.frontier import red_rule_inputs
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
REG = PackRegistry.load(ROOT / "content" / "packs")


def staff_alerted(dept: str, text: str, table: Any = None) -> set[str]:
    """The items the booth's story pre-alert names for ``text`` in ``dept`` (the API's
    ``story_red_flag_alert``): said by an alert row, a red flag of the pack, and read by a RED rule. An
    alert item that is neither closes the story but alerts nobody. ``table``: instead of the signed one."""
    pack = REG.pack(dept)
    reads = red_rule_inputs(pack)
    said = match_alerts(table if table is not None else TABLES[dept], text)
    return {i for i in said if pack.items[i].red_flag and i in reads}


#: (department, cue, form, the item ids the row says must be alerted): rows with ``alerted`` only.
ALERTED_ROWS = [
    (dept, cue, form, tuple(BY_CUE[cue]["alerted"]))
    for dept, cue, _ in ROWS
    if "alerted" in BY_CUE.get(cue, {})
    for form in ("ascii", "dialect")
]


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
        # Pack revision 21: each row with what it signs beside its cues (deny words, the story subject).
        found = alert_fact_from_narrative(
            text, item_id, alert_cues(table, item_id), dept in PEDIATRIC, rows=alert_rows(table, item_id)
        )
        assert found is not None and found[:2] == (item_id, "yes"), (item_id, text)
        # The booth keeps the told fact only when its clause has a real cue (``item_vocab.YES_CUES``).
        assert not yes_cue_missing(item_id, "yes", text, [found[2:]]), (item_id, text)


def test_alerted_names_items_of_the_cue_rows() -> None:
    """``alerted`` (optional) is a non-empty list of item ids that the cue's alert rows list."""
    for c in CASES:
        if "alerted" not in c:
            continue
        listed = {i for _, cue, items in ROWS if cue == c["cue"] for i in items}
        assert isinstance(c["alerted"], list) and c["alerted"], c["cue"]
        assert set(c["alerted"]) <= listed, (c["cue"], c["alerted"], sorted(listed))


def test_the_story_alerts_the_named_items() -> None:
    """Every row with ``alerted`` (none until a table's next sign-off adds one): both forms alert them."""
    for dept, cue, form, alerted in ALERTED_ROWS:
        text = BY_CUE[cue][form]
        assert set(alerted) <= staff_alerted(dept, text), (dept, text, sorted(staff_alerted(dept, text)))


def test_the_alerted_check_tells_an_alerting_row_from_a_story_close_only_row() -> None:
    """Sim review r23 C1, on tables built here (never the signed ones): the same cue mapped to an item that
    is no red-flag RED-rule input alerts nobody; mapped to the red flag itself it alerts that item."""
    from onvizit_protocols.decision_model import parse_table

    raw = yaml.safe_load((ROOT / "content" / "decision" / "kadin_dogum.yaml").read_text(encoding="utf-8"))
    close_only = parse_table({**raw, "alerts": [{"cues": ["bebek kipirda"], "items": ["pregnancy"]}]})
    assert match_alerts(close_only, "bebek kipirdamiyo") == ("pregnancy",)
    assert staff_alerted("kadin_dogum", "bebek kipirdamiyo", close_only) == set()
    both = [{"cues": ["bebek kipirda"], "items": ["pregnancy", "preg_reduced_movements"]}]
    alerting = parse_table({**raw, "alerts": both})
    assert staff_alerted("kadin_dogum", "bebek kipirdamiyo", alerting) == {"preg_reduced_movements"}
    # A signed row that already names its red flag: the check holds for it as it stands.
    assert staff_alerted("gastroenteroloji", BY_CUE["kan kus"]["dialect"]) == {"blood_vomit_stool"}


#: Sim review r24 (S1, S2): rows of a cue said with a fear tail or a vocative (``told_with``).
TOLD_WITH = yaml.safe_load(
    (ROOT / "evals" / "datasets" / "story_alerts_tr.yaml").read_text(encoding="utf-8")
)["told_with"]


@pytest.mark.parametrize("row", TOLD_WITH, ids=[r["text"] for r in TOLD_WITH])
def test_a_fear_tail_or_a_vocative_never_hides_the_told_flag(row: dict[str, Any]) -> None:
    """Sim review r24: "… bebek kıpırdamıyo çok korkuyorum" (S1) and "nefes alamıyorum kızım" (S2) tell
    the red flag in the story; "kıpırdamazsa diye korkuyorum" and a child's own symptom do not."""
    dept, item = row["department"], row["item"]
    table = TABLES[dept]
    found = alert_fact_from_narrative(row["text"], item, alert_cues(table, item), dept in PEDIATRIC)
    assert (found is not None and found[:2] == (item, "yes")) is row["tells"], (row["text"], found)
    if row["tells"]:
        assert item in match_alerts(table, row["text"])
