"""Clinical sign-off revision 39 (owner decision 195, 2026-12-23, clinician role).

"görme kaybı" (loss of sight) joins the göz department's sudden vision loss alert cues (decision table
``goz_hastaliklari`` 0.1.2, cue "gorme kayb"), so a story saying "aniden görme kaybı oldu" is a told red flag:
asked first, and, answered "Hayır", the decision-148 staff line. The pack itself is unchanged.

The booth flow over the API is in ``services/api/tests/test_site_safety.py`` (told, then denied).
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, previsit
from onvizit_protocols.decision_model import (
    alert_cues,
    alert_rows,
    load_tables,
    match_alerts,
    parse_table,
    validate_table,
)
from onvizit_protocols.narrative_fill import alert_fact_from_narrative

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
DECISION = REPO_PACKS.parent / "decision"
TABLES = load_tables(DECISION)
DEPT = "goz_hastaliklari"
ITEM = "sudden_vision_loss"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
SECTION = "## Decision table — revision 39 (owner decision 195, 2026-12-23)"
#: The row's cues as signed in revision 7, then the cue of decision 195.
R7_CUES = [("aniden", "goremiyor"), ("birden", "gormez"), ("gozum", "karard"), ("perde", "in")]
NEW_CUE = ("gorme", "kayb")
#: The göz pack hash, unchanged by this revision (the last row of goz_hastaliklari in SIGNOFF.md).
PACK_HASH = "c36b5989679095718dc177efbca6783224dcfd74ca398ca8b96e2335a8ff2936"

TOLD = [
    "aniden görme kaybı oldu",
    "Sağ gözümde aniden görme kaybı oldu.",
    "Dün akşamdan beri sol gözümde görme kaybım var",
    "birden görme kaybı yaşadım",
    "görmemi kaybettim",
]
NOT_TOLD = [
    "Gözümde görme kaybı olmadı, sadece kaşınıyor",
    "görme kaybı yok",
    "annemde görme kaybı oldu",
    "Gözüm kaşınıyor ve sulanıyor",
]


def _section() -> str:
    text = SIGNOFF.read_text(encoding="utf-8")
    start = text.index(SECTION)
    return text[start : text.index("\n## ", start + 1)]


def _start() -> Log:
    log = Log()
    log.add("session_started", department_booked=DEPT, language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=DEPT)
    log.add("identity_verified", age_years=58, sex="erkek")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    return log


def _told(text: str) -> Any:
    table = TABLES[DEPT]
    return alert_fact_from_narrative(text, ITEM, alert_cues(table, ITEM), rows=alert_rows(table, ITEM))


def test_the_goz_table_is_signed_in_revision_39() -> None:
    raw = (DECISION / f"{DEPT}.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    # 0.1.3: revision 33's 0.1.2 and this revision's 0.1.2, combined at integration on the hospital line
    # (no wording change), carrying this revision's signature; this revision's own 0.1.2 hash stays in its
    # section.
    assert data["version"] == "0.1.3" and data["status"] == "signed"
    assert data["signoff"] == {
        "role": "clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-23",
        "revision": 39,
        "decision": 195,
    }
    section = _section()
    assert (
        "c2484e2e735a6af5fd91411d8508d1e1395d5408737d7329cc6c56e9a3ed2147" in section
    )  # this revision's 0.1.2
    combined = SIGNOFF.read_text(encoding="utf-8").split("Combined at integration on the hospital line", 1)[1]
    assert (
        f"`content/decision/{DEPT}.yaml` is 0.1.3 (sha256 `{hashlib.sha256(raw.encode('utf-8')).hexdigest()}`"
        in (combined.split("\n\n", 1)[0])
    )
    rows = [line for line in SIGNOFF.read_text(encoding="utf-8").splitlines() if line.startswith("| 39 |")]
    assert len(rows) == 1 and "decision 195" in rows[0] and "The clinician (role only), 2026-12-23" in rows[0]


def test_the_sudden_vision_loss_row_gains_only_the_signed_cue() -> None:
    table = TABLES[DEPT]
    (row,) = alert_rows(table, ITEM)
    assert list(row.cues) == [*R7_CUES, NEW_CUE]
    assert row.items == (ITEM,) and not row.deny
    assert validate_table(table, REG.pack(DEPT)) == []


def test_only_the_goz_table_changed_in_revision_39() -> None:
    for path in sorted(DECISION.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert (data["signoff"]["revision"] == 39) == (path.stem == DEPT), path.stem


def test_the_goz_pack_is_unchanged() -> None:
    """This revision changed no pack: its goz hash stays in the record, and the current one (revision 38's
    common packs, decision 201) is signed."""
    text = SIGNOFF.read_text(encoding="utf-8")
    assert PACK_HASH in text
    assert f"| `{DEPT}` | `{REG.pack_hash(DEPT)}` |" in text


def test_the_revision_7_cues_missed_the_story() -> None:
    """The gap decision 195 closes: with the row's revision-7 cues alone the rules path missed it."""
    data = yaml.safe_load((DECISION / f"{DEPT}.yaml").read_text(encoding="utf-8"))
    for row in data["alerts"]:
        if row["items"] == [ITEM]:
            row["cues"] = [c for c in row["cues"] if c != "gorme kayb"]
    old = parse_table(data)
    assert ITEM not in match_alerts(old, "aniden görme kaybı oldu")
    assert ITEM in match_alerts(TABLES[DEPT], "aniden görme kaybı oldu")


@pytest.mark.parametrize("text", TOLD)
def test_a_story_telling_loss_of_sight_tells_the_red_flag(text: str) -> None:
    assert ITEM in match_alerts(TABLES[DEPT], text), text
    found = _told(text)
    assert found is not None and found[:2] == (ITEM, "yes"), (text, found)


@pytest.mark.parametrize("text", NOT_TOLD)
def test_a_denied_or_someone_elses_loss_of_sight_is_not_told(text: str) -> None:
    assert _told(text) is None, text


def test_told_then_denied_gives_the_decision_148_staff_line() -> None:
    told = _told("aniden görme kaybı oldu")
    assert told is not None
    log = _start()
    log.events[-1]["facts"] = [{"fact_id": "told-1", "item_id": ITEM, "value": "yes", "spans": []}]
    log.answer(ITEM, "no")
    state = ENGINE.replay(log.events)
    assert [m["item_id"] for m in state.told_denied_marks] == [ITEM]
    assert state.staff_triage["clinical_severity"] == "non_red"
    pack = REG.pack(DEPT)
    (entry,) = previsit.told_denied(pack, state.told_denied_marks)
    (line,) = previsit.told_denied_lines([entry])
    assert line["text_tr"] == "Şikâyette anlatıldı: Ani görme kaybı. Soruya yanıtı: hayır."


def test_told_then_confirmed_is_red() -> None:
    log = _start()
    log.events[-1]["facts"] = [{"fact_id": "told-1", "item_id": ITEM, "value": "yes", "spans": []}]
    log.answer(ITEM, "yes")
    state = ENGINE.replay(log.events)
    assert state.told_denied_marks == [] and state.staff_triage["clinical_severity"] == "red"
