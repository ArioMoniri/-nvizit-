"""C-MED ruling 8020546853 (C-SIM finding 2, P0; ``TOLD_GATE_KEPT``, on since the owner's revision-30
sign-off): a fact the story told that gates red flags ("Dün evde düştüm" -> the recent injury "yes") keeps
those red flags asked after one "no" to the gate ("düşmedim"). The answer stays as given; only the red
flags' own answers decide triage, so this can only raise it. No rule's ``when`` or level changes."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import engine as engine_mod
from onvizit_protocols.frontier import red_relevant, told_gate_kept

REG = PackRegistry.load(REPO_PACKS)
DEPTS = sorted(d.code for d in REG.departments())


def _story(dept: str, told: dict[str, Any]) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="n", source="typed", max_turns=4, time_cap_s=600)
    facts = [
        {
            "fact_id": "f0",
            "item_id": "chief_complaint",
            "value": "Şikâyetim var",
            "spans": [{"start": 0, "end": 4}],
        }
    ]
    facts += [
        {"fact_id": f"f{k}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
        for k, (i, v) in enumerate(told.items(), 1)
    ]
    log.add("facts_extracted", text_ref="n", source="typed", facts=facts, yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    return log


def _answer(pack: Any, item_id: str, yes: frozenset[str]) -> Any:
    item = pack.items[item_id]
    if item.kind == "yes_no":
        return "yes" if item_id in yes else "no"
    if item.kind in ("single_choice", "multi_choice"):
        codes = [o.code for o in item.options]
        pick = next((c for c in ("hicbiri", "hic", "no") if c in codes), codes[0])
        return [pick] if item.kind == "multi_choice" else pick
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "Yok."


def _visit(dept: str, gate: str, denied: bool, yes: frozenset[str] = frozenset()) -> tuple[list[str], Any]:
    engine, pack = SessionEngine(REG), REG.pack(dept)
    log, asked, state = _story(dept, {gate: "yes"}), [], None
    for _ in range(150):
        state = engine.replay(log.events)
        if state.screen != "question" or state.red is not None:
            break
        item = engine.choose_next(state, None)
        if item is None:
            break
        asked.append(item)
        value = ("no" if denied else "yes") if item == gate else _answer(pack, item, yes)
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=value, skipped=False)
    return asked, state


@pytest.fixture
def kept_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_mod, "TOLD_GATE_KEPT", True)


def _told_gates(dept: str) -> list[str]:
    """Yes/no items whose "yes" opens a red-relevant item (a told gate)."""
    pack = REG.pack(dept)
    return sorted(
        i
        for i, item in pack.items.items()
        if item.kind == "yes_no" and told_gate_kept(pack, {i: "no"}, {i: "yes"})
    )


@pytest.fixture
def kept_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_mod, "TOLD_GATE_KEPT", False)


def test_the_flag_is_on_under_revision_30() -> None:
    """The owner signed revision 30 (#271 8022577785)."""
    assert engine_mod.TOLD_GATE_KEPT is True


@pytest.mark.usefixtures("kept_on")
def test_a_told_fall_denied_once_keeps_the_injury_red_flags() -> None:
    """C-SIM finding 2: the ortopedi fall told in the story, "düşmedim" at the recent-injury question."""
    asked, state = _visit("ortopedi", "recent_injury", denied=True)
    for flag in (
        "severe_bleeding",
        "limb_cold_numb",
        "cannot_bear_weight",
        "rising_pain_after_injury",
        "open_fracture",
        "fall_head_strike",
    ):
        assert flag in asked, (flag, asked)
    # The answer stays as given.
    assert state.answers["recent_injury"]["value"] == "no"


@pytest.mark.usefixtures("kept_on")
def test_a_kept_red_flag_answered_yes_still_makes_the_visit_red() -> None:
    asked, state = _visit("ortopedi", "recent_injury", denied=True, yes=frozenset({"open_fracture"}))
    assert "open_fracture" in asked and state.red is not None


@pytest.mark.usefixtures("kept_off")
def test_without_the_flag_the_signed_revision_29_behaviour_stays() -> None:
    asked, _ = _visit("ortopedi", "recent_injury", denied=True)
    assert "open_fracture" not in asked


@pytest.mark.usefixtures("kept_on")
@pytest.mark.parametrize("dept", DEPTS)
def test_no_red_flag_a_told_gate_opened_goes_unasked_after_one_denial(dept: str) -> None:
    """Every told gate of every department: told "yes", answered "no" once, everything else "no": each red
    flag the told "yes" opens (as with "yes" at the gate) is still asked."""
    pack = REG.pack(dept)
    missed: list[str] = []
    for gate in _told_gates(dept):
        with_yes, _ = _visit(dept, gate, denied=False)
        denied, state = _visit(dept, gate, denied=True)
        if gate not in denied:
            continue  # the gate was never asked as a question (told only): nothing was denied
        opened = told_gate_kept(pack, {gate: "no"}, {gate: "yes"})
        for flag in sorted(opened & set(with_yes)):
            if pack.items[flag].red_flag and flag not in denied and state.red is None:
                missed.append(f"{gate} -> {flag}")
    assert not missed, missed


def test_red_relevant_holds_every_red_flag() -> None:
    for dept in DEPTS:
        pack = REG.pack(dept)
        assert {i for i, it in pack.items.items() if it.red_flag} <= red_relevant(pack)


@pytest.mark.usefixtures("kept_on")
def test_the_staff_view_states_the_contradiction_not_a_bare_no() -> None:
    """C-MED ruling item 2: the staff story shows the told-then-denied fall as a contradiction and never
    reads "Yakın zamanda yaralanma olmadığını belirtti" alone."""
    _, state = _visit("ortopedi", "recent_injury", denied=True)
    assert state.told_denied == {"recent_injury": "yes"}
    staff = SessionEngine(REG).staff_summary(state)
    text = " ".join(str(v) for v in staff.values() if isinstance(v, str))
    assert "Çelişki" in text and "hikâyede “Evet” anlattı; soruda “Hayır” dedi" in text, text
    label = REG.pack("ortopedi").items["recent_injury"].label_tr
    assert f"{label.lower()} olmadığını" not in text.lower(), text


@pytest.mark.usefixtures("kept_off")
def test_without_the_flag_the_state_holds_no_contradiction() -> None:
    _, state = _visit("ortopedi", "recent_injury", denied=True)
    assert state.told_denied == {}
