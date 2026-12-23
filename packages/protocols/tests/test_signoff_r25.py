"""Clinical sign-off revision 25 (owner decision 117, 2026-12-21, clinician role; sim review r27 N11): the
uncontrolled-colic YELLOW rule ``y_uncontrolled_colic`` and its staff line ``d_uncontrolled_colic`` (uroloji)
also read a 0-10 pain score of 8 or more (``pain_score``). Escalation only: no rule was lowered or removed,
no other signed content changed, no patient-facing text changed (no clip)."""

from __future__ import annotations

import hashlib
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.decision_model import (
    DecisionTable,
    decide,
    dedupe_actions,
    load_tables,
    parse_table,
    validate_table,
)
from onvizit_protocols.staff_lines import staff_lines_tr
from onvizit_protocols.triage import evaluate

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
SECTION = "## Packs — revision 25"
R33_SECTION = "## Packs, decision tables and translations — revision 33"
#: The revision-25 uroloji table (v0.1.4), as recorded in its section.
R25_TABLE_SHA256 = "f05bc4350041e9b137bc07c05fe6fd15be5bb0337665c0459e1f026009bcbf55"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-21"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-19"}
COLIC_LINE = "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
#: The renal-colic persona's confirmed answers (sim review r27 P4, personas25.py "renal-colic-yellow"):
#: "sağ böğrüm dalga dalga ağrıyor", "midem bulanıyo bi kere kustum", the current severity "bilmiyorum"
#: (a harness artefact), the 0-10 pain score 9; the worst severity not asked.
PERSONA = {
    "pain_present": "yes",
    "pain_sites": ["sag_yan"],
    "uro_nausea": "yes",
    "severity": "unknown",
    "pain_score": 9,
    "kidney_stone_history": "yes",
    "fever_present": "no",
}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _fires(repo: PackRegistry, answers: dict[str, Any]) -> tuple[str, set[str]]:
    result = evaluate(repo.pack("uroloji"), answers)
    return result.level, set(result.rules_fired)


def _lines(repo: PackRegistry, answers: dict[str, Any]) -> list[str]:
    return staff_lines_tr(repo.pack("uroloji"), {k: {"value": v} for k, v in answers.items()})


def test_the_renal_colic_persona_is_yellow_with_the_colic_line(repo: PackRegistry) -> None:
    level, fired = _fires(repo, PERSONA)
    assert level == "YELLOW" and "y_uncontrolled_colic" in fired, fired
    assert COLIC_LINE in _lines(repo, PERSONA)


@pytest.mark.parametrize("score", [8, 9, 10])
def test_a_pain_score_of_8_or_more_with_nausea_fires_the_rule(repo: PackRegistry, score: int) -> None:
    answers = {"pain_score": score, "uro_nausea": "yes"}
    assert "y_uncontrolled_colic" in _fires(repo, answers)[1]
    # The staff line keeps its flank premise (revision 21, N3).
    assert COLIC_LINE not in _lines(repo, answers)
    assert COLIC_LINE in _lines(repo, {**answers, "pain_sites": ["sol_yan"]})


@pytest.mark.parametrize(
    "answers",
    [
        {"pain_score": 7, "uro_nausea": "yes", "pain_sites": ["sag_yan"]},
        {"pain_score": 9, "uro_nausea": "no", "pain_sites": ["sag_yan"]},
        {"pain_score": 9, "pain_sites": ["sag_yan"]},
        {"pain_score": "unknown", "uro_nausea": "yes", "pain_sites": ["sag_yan"]},
    ],
)
def test_not_without_both(repo: PackRegistry, answers: dict[str, Any]) -> None:
    assert "y_uncontrolled_colic" not in _fires(repo, answers)[1]
    assert COLIC_LINE not in _lines(repo, answers)


def test_the_rule_and_the_line_read_the_same_four_severities(repo: PackRegistry) -> None:
    pack = repo.pack("uroloji")
    rule = next(r for r in pack.yellow_rules if r.id == "y_uncontrolled_colic")
    line = next(r for r in pack.staff_lines if r.id == "d_uncontrolled_colic")
    for when in (rule.when, line.when):
        severities = when.all_[0]
        assert [(p.item, p.gte.value) for p in severities.any_] == [
            ("severity_peak", 8),
            ("severity_worst", 8),
            ("severity", 8),
            ("pain_score", 8),
        ]


def test_the_two_new_numbers_are_signed_by_role() -> None:
    def marks(node: Any) -> list[dict[str, Any]]:
        if isinstance(node, dict):
            if set(node) == {"value", "signoff"}:
                return [node] if node["signoff"].get("at") == "2026-12-21" else []
            return [m for v in node.values() for m in marks(v)]
        if isinstance(node, list):
            return [m for v in node for m in marks(v)]
        return []

    for path in sorted(REPO_PACKS.glob("*.yaml")):
        found = marks(yaml.safe_load(path.read_text(encoding="utf-8")))
        if path.stem == "uroloji":
            assert found == [{"value": 8, "signoff": NUMBER_SIGNOFF}] * 2
        else:
            assert not found, path.stem


def test_uroloji_carries_its_revision_25_version_translations_and_record(repo: PackRegistry) -> None:
    raw = (REPO_PACKS / "uroloji.yaml").read_text(encoding="utf-8")
    # 0.1.12: pack revision 29 (decision 130), the S2 staff line on `y_red_flag_unknown`; test_signoff_r29;
    # 0.1.13: pack revisions 31 (decision 134, the relative's fever line; test_signoff_r31) and 33 (decision
    # 160;
    # test_signoff_r33), drafted apart; 0.1.14: the draft revision 38 that reconciles them (test_signoff_r38).
    assert yaml.safe_load(raw)["version"] in ("0.1.11", "0.1.12", "0.1.13", "0.1.14")
    assert "Pack revision 25" in raw
    text = SIGNOFF.read_text(encoding="utf-8")
    assert SECTION in text and "| 25 |" in text
    assert repo.pack_hash("uroloji") in text
    for lang in ("en", "ar", "ru"):
        doc = yaml.safe_load((REPO_PACKS / "i18n" / lang / "uroloji.yaml").read_text(encoding="utf-8"))
        assert doc["draft"] is False and doc["signoff"] == ROLE
        status = repo.language_status(lang)
        assert status.complete and status.reviewed, status.problems
    assert [
        p.stem for p in sorted(REPO_PACKS.glob("*.yaml")) if "Pack revision 25" in p.read_text("utf-8")
    ] == ["uroloji"]


# --------------------------------------------------------------------------- the decision table: M4 removed

DECISION = REPO_PACKS.parent / "decision"
STORY = "sabahtan beri sag bogrum dalga dalga agriyo, kasiga vuruyo"


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _story(facts: dict[str, Any]) -> Log:
    log = Log()
    log.add("session_started", department_booked="uroloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="uroloji")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
            for n, (i, v) in enumerate(facts.items())
        ],
    )
    return log


def _booth(engine: SessionEngine, table: DecisionTable, log: Log) -> EngineState:
    """What the API does before it picks the next question (``BoothService.dedupe``, as test_dedupe)."""
    pack = engine.registry.pack("uroloji")
    state = engine.replay(log.events)
    for _ in range(10):
        covers, implied = dedupe_actions(table, pack, state, text=STORY)
        if not covers and not implied:
            return state
        for item_id, by in covers:
            log.add("item_covered", item_id=item_id, by=list(by), rule=table.ref)
        for item_id, value, source in implied:
            log.add(
                "facts_extracted",
                origin="implied",
                text_ref=f"answer:{source}",
                facts=[{"fact_id": f"imp-{len(log.events)}", "item_id": item_id, "value": value}],
            )
        state = engine.replay(log.events)
        assert not state.rejected_events, state.rejected_events
    raise AssertionError("dedupe never settled")


def _default(engine: SessionEngine, item_id: str) -> Any:
    item = engine.registry.pack("uroloji").items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[0].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "metin"


def _run(engine: SessionEngine, table: DecisionTable, log: Log, answers: dict[str, Any]) -> list[str]:
    """Answer every question (``answers`` or a default) through the end check; the items asked, in order."""
    pack = engine.registry.pack("uroloji")
    state = _booth(engine, table, log)
    for _ in range(120):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
        elif state.screen == "question":
            item = engine.choose_next(state, decide(table, pack, state, text=STORY).item_id)
            assert item is not None
            log.answer(item, answers.get(item, _default(engine, item)))
        else:
            assert not [e for e in log.events if e["type"] == "item_covered" and e["item_id"] == "pain_score"]
            assert "pain_score" not in state.waived
            return [e["item_id"] for e in log.events if e["type"] == "question_presented"]
        state = _booth(engine, table, log)
    raise AssertionError("the session never ended")


def test_the_uroloji_table_no_longer_covers_the_pain_score() -> None:
    raw = (DECISION / "uroloji.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    # 0.1.5: pack revision 33 (decision 160; test_signoff_r33) added two alert rows and signed the table
    # again.
    assert data["version"] == "0.1.5" and data["status"] == "signed"
    assert data["signoff"] == {
        "role": "clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-23",
        "revision": 33,
        "decision": 160,
    }
    assert data["dedupe"]["covers"] == []
    assert data["dedupe"]["order_last"] == ["severe_bleeding"]  # m1 kept
    tables = load_tables(DECISION)
    assert not tables["uroloji"].covers
    # Every other table keeps its M4 cover (pediatri never had one).
    assert all(
        any(c.item == "pain_score" for c in t.covers)
        for c, t in tables.items()
        if c not in ("pediatri", "uroloji")
    )
    section = SIGNOFF.read_text(encoding="utf-8").split(SECTION, 1)[1].split("\n## ", 1)[0]
    # The revision-25 file stays recorded here; the revision-33 section records the file that replaced it.
    assert R25_TABLE_SHA256 in section
    r33 = SIGNOFF.read_text(encoding="utf-8").split(R33_SECTION, 1)[1].split("\n## ", 1)[0]
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    assert f"sha256 `{digest}`; it replaces v0.1.4, sha256 `{R25_TABLE_SHA256}`" in r33
    assert "escalation only; no patient-facing text changed (no clip)" in section.lower()


def test_the_old_cover_is_refused_now_that_the_colic_rule_reads_the_pain_score(repo: PackRegistry) -> None:
    """The revision-22 M4 cover would cover a triage input of the revision-25 pack (P6, P10)."""
    data = yaml.safe_load((DECISION / "uroloji.yaml").read_text(encoding="utf-8"))
    assert validate_table(parse_table(data), repo.pack("uroloji")) == []
    m4 = {
        "item": "pain_score",
        "by": ["severity"],
        "cues": ["agri", "agriy", "sanci", "sizl", "zonk", "sikis"],
    }
    old = {**data, "dedupe": {**data["dedupe"], "covers": [m4]}}
    errors = validate_table(parse_table(old), repo.pack("uroloji"))
    assert errors == ["covers pain_score: a red flag, derived or triage item is never covered"], errors


def test_the_pain_score_is_a_triage_input_and_is_never_waived_in_uroloji(engine: SessionEngine) -> None:
    log = _story({"pain_present": "yes"})
    log.answer("severity", 6)
    log.add("item_covered", item_id="pain_score", by=["severity"])
    state = engine.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "not_waivable" and "pain_score" not in state.waived


@pytest.mark.parametrize("told", [False, True])
def test_pain_score_is_asked_after_a_told_severity_in_uroloji(engine: SessionEngine, told: bool) -> None:
    """Revision 7's M4 skipped "Ağrınıza 0 ile 10 arasında kaç puan verirsiniz?" once the severity of a pain
    complaint was answered. In urology it is asked after the severity now, told in the story or answered."""
    table = load_tables(DECISION)["uroloji"]
    facts = {"pain_present": "yes", **({"severity": 6} if told else {})}
    asked = _run(engine, table, _story(facts), {"pain_present": "yes", "severity": 6, "pain_score": 9})
    assert "pain_score" in asked, asked
    if not told:
        assert "severity" in asked and asked.index("severity") < asked.index("pain_score"), asked
