"""RB-22 (owner decisions 97 and 99): the department's open opening prompt and the ask-direct list, with
their sign-off gate. The shipped file is checked as signed; the gate is checked with test overlays."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import open_prompts as op
from onvizit_protocols.overlay import text_sha256
from onvizit_protocols.registry import PackCompileError

SHIPPED = REPO_PACKS.parent / "overlays" / op.OPEN_PROMPTS_FILE
DEPT = "dahiliye"


def _doc(**changes: Any) -> op.OpenPromptsFile:
    doc = op.load_open_prompts(SHIPPED)
    assert doc is not None
    return doc.model_copy(update=changes)


def _signed(doc: op.OpenPromptsFile) -> op.OpenPromptsFile:
    """``doc`` signed again over its current words (what a new sign-off records)."""
    return doc.model_copy(update={"approved_sha256": op.approved_sha256(doc)})


@pytest.fixture(scope="module")
def shipped() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _opening(dept: str = DEPT) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    return log


def _told(item_id: str, value: Any, dept: str = DEPT) -> Log:
    log = _opening(dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add(
        "facts_extracted",
        facts=[{"fact_id": "f1", "item_id": item_id, "value": value, "spans": [{"start": 0, "end": 4}]}],
    )
    log.add("narrative_finished", reason="patient_done")
    return log


def test_the_shipped_file_is_signed_by_role_and_active_for_every_adult_department(shipped: PackRegistry):
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    assert raw["approved"] is True
    assert raw["signoff"] == {"role": "clinician", "at": "2026-12-20", "decision": 99}  # no person's name
    doc = op.load_open_prompts(SHIPPED)
    assert doc is not None and doc.approved_sha256 == op.approved_sha256(doc)
    active = shipped.open_prompts
    codes = {d.code for d in shipped.departments()}
    # Pediatri keeps its signed parent and child openings (RB-47).
    assert set(active.prompts) == codes - {"pediatri"}
    assert active.version == doc.approved_sha256
    for code, prompt in active.prompts.items():
        assert len(prompt) <= op.MAX_PROMPT_LENGTH and prompt.count("?") == 1
        assert active.covers[code][0] == op.OPENING_ITEM
        assert set(active.covers[code]) <= set(shipped.pack(code).items)
    assert doc.ask_direct == ("pregnancy", "allergies", "on_blood_thinner")


def test_the_open_prompt_is_the_opening_question_and_only_its_wording(shipped: PackRegistry):
    engine = SessionEngine(shipped)
    events = _opening().events
    q = engine.question_for(events, op.OPENING_ITEM)
    assert q["text_tr"] == shipped.open_prompts.prompts[DEPT]
    # Wording only: the pack, its hash and its rules are the signed ones.
    signed = PackRegistry.load(REPO_PACKS)
    signed.use_open_prompts(None)
    assert signed.pack(DEPT).hash == shipped.pack(DEPT).hash
    off = SessionEngine(signed).question_for(events, op.OPENING_ITEM)
    assert off["text_tr"] == shipped.pack(DEPT).items[op.OPENING_ITEM].text_tr != q["text_tr"]
    # The clip key follows the new words, so the old opening's audio is never played for it.
    assert shipped.localized(DEPT, "tr").clips[f"item:{op.OPENING_ITEM}:text"].text == q["text_tr"]


def test_a_told_ask_direct_item_is_asked_at_once_not_left_to_the_end_check(shipped: PackRegistry):
    state = SessionEngine(shipped).replay(_told("allergies", "yes").events)
    assert "allergies" not in state.deferred
    assert state.screen == "question" and state.question is not None
    assert state.question["item_id"] == "allergies"
    # Switched off: the told allergy waits for the batched check as before.
    off = PackRegistry.load(REPO_PACKS)
    off.use_open_prompts(None)
    state = SessionEngine(off).replay(_told("allergies", "yes").events)
    assert "allergies" in state.deferred


@pytest.mark.parametrize(
    "change",
    [
        {"approved": False, "signoff": None, "approved_sha256": None},
        # Words edited after the sign-off: the hash no longer matches.
        "edited",
    ],
)
def test_nothing_is_used_unless_the_words_are_exactly_the_signed_ones(change: Any):
    if change == "edited":
        doc = _doc()
        entry = doc.departments[DEPT].model_copy(update={"prompt_tr": "Sizi buraya ne getirdi?"})
        doc = doc.model_copy(update={"departments": {**doc.departments, DEPT: entry}})
    else:
        doc = _doc(**change)
    registry = PackRegistry.load(REPO_PACKS)
    registry.use_open_prompts(doc)
    assert registry.open_prompts == op.EMPTY_OPEN_PROMPTS
    assert registry.ask_direct(DEPT) == frozenset()


def test_a_stale_or_unknown_entry_is_passed_over_alone():
    doc = _doc()
    stale = doc.departments[DEPT].model_copy(update={"source_sha256": text_sha256("başka bir metin")})
    unknown = doc.departments["kardiyoloji"].model_copy(
        update={"covers": ("chief_complaint", "no_such_item")}
    )
    doc = _signed(
        doc.model_copy(update={"departments": {**doc.departments, DEPT: stale, "kardiyoloji": unknown}})
    )
    registry = PackRegistry.load(REPO_PACKS)
    registry.use_open_prompts(doc)
    assert DEPT not in registry.open_prompts.prompts and "kardiyoloji" not in registry.open_prompts.prompts
    assert "noroloji" in registry.open_prompts.prompts
    # The ask-direct list holds per pack, whatever the prompts.
    assert "allergies" in registry.ask_direct(DEPT)


def test_the_file_must_be_well_formed(tmp_path: Path):
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    for broken in (
        {**raw, "signoff": None},  # approved without a sign-off
        {**raw, "signoff": {"by": "a person", "role": "clinician", "at": "2026-12-20", "decision": 99}},
        {**raw, "departments": {DEPT: {**raw["departments"][DEPT], "prompt_tr": "Bir? İki?"}}},
        {**raw, "departments": {DEPT: {**raw["departments"][DEPT], "covers": ["onset"]}}},
    ):
        path = tmp_path / op.OPEN_PROMPTS_FILE
        path.write_text(yaml.safe_dump(broken, allow_unicode=True), encoding="utf-8")
        with pytest.raises(op.OpenPromptsError):
            op.load_open_prompts(path)
    assert op.load_open_prompts(tmp_path / "missing.yaml") is None


def test_a_malformed_file_stops_the_registry(tmp_path: Path):
    packs = tmp_path / "packs"
    packs.symlink_to(REPO_PACKS, target_is_directory=True)
    (tmp_path / "overlays").mkdir()
    (tmp_path / "overlays" / op.OPEN_PROMPTS_FILE).write_text("overlay_version: 2\n", encoding="utf-8")
    with pytest.raises(PackCompileError):
        PackRegistry.load(packs)


def test_the_sign_off_date_is_a_date():
    assert _doc().signoff == op.RoleSignOff(role="clinician", at=dt.date(2026, 12, 20), decision=99)
