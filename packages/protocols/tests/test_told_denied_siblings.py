"""C-MED ruling 8023241104 (C-SIM finding 4, kit 3f.2b): a «Hayır» to a told symptom ("başım ağrıyor", then
«Hayır» to «Başınızın ağrıdığını söylediniz. Doğru anladım mı?») takes with it every fact that qualifies it
and was read from the same part of the story: the pain now, the head among the pain sites. Staff read one
«Çelişki» line; the patient's summary shows only what was answered. Red flags and RED-rule inputs stay
asked (revision 30): no red flag that would be asked without the withdrawal goes unasked with it."""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import engine as engine_mod

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
DEPTS = sorted(d.code for d in REG.departments())
T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)
HEAD = "İki gündür başım ağrıyor ve öksürüyorum."
BELLY = "Karnım ağrıyor, iki gündür."


def _events(dept: str, text: str, facts: list[tuple[str, Any, str]], answers: list[tuple[str, Any]]) -> list:
    ev: list[dict[str, Any]] = []

    def add(type_: str, **f: Any) -> None:
        at = (T0 + dt.timedelta(seconds=5 * len(ev))).isoformat()
        ev.append({"type": type_, "seq": len(ev) + 1, "at": at, **f})

    def span(words: str) -> list[dict[str, int]]:
        a = text.index(words)
        return [{"start": a, "end": a + len(words)}]

    add("session_started", department_booked=dept, language="tr")
    add("consent_given", scopes=["care"], terms_version="eval")
    add("department_set", code=dept)
    add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
    told = [
        {"fact_id": f"f{n}", "item_id": i, "value": v, "spans": span(w)} for n, (i, v, w) in enumerate(facts)
    ]
    add("facts_extracted", facts=told, yellow_review=[], text_ref="n1")
    add("narrative_finished", reason="patient_done")
    for item, value in answers:
        add("question_presented", item_id=item, chosen_by="static")
        add("answer_recorded", item_id=item, value=value)
    return ev


HEAD_FACTS = [
    ("chief_complaint", HEAD, HEAD),
    ("headache_present", "yes", "başım ağrıyor"),
    ("pain_present", "yes", "başım ağrıyor"),
    ("pain_sites", ["bas"], "başım"),
    ("cough_present", "yes", "öksürüyorum"),
    ("ha_valsalva", "yes", "başım ağrıyor ve öksürüyorum"),
]
BELLY_FACTS = [
    ("chief_complaint", BELLY, BELLY),
    ("abdominal_pain", "yes", "Karnım ağrıyor"),
    ("pain_present", "yes", "Karnım ağrıyor"),
    ("pain_sites", ["karin"], "Karnım"),
]


@pytest.mark.parametrize(
    ("text", "facts", "gate", "label"),
    [
        (HEAD, HEAD_FACTS, "headache_present", "Baş ağrısı"),
        (BELLY, BELLY_FACTS, "abdominal_pain", "Karın ağrısı"),
    ],
)
def test_a_denied_told_pain_takes_its_pain_facts_with_it(
    text: str, facts: list, gate: str, label: str
) -> None:
    state = ENGINE.replay(_events("dahiliye", text, facts, [(gate, "no")]))
    pending = {f["item_id"] for f in state.pending_confirmations}
    assert not pending & {"pain_present", "pain_sites"}, pending
    assert "chief_complaint" in pending  # the patient's own words stay theirs to check
    assert state.answers[gate]["value"] == "no"
    patient = json.dumps(ENGINE.patient_summary(state), ensure_ascii=False)
    staff = json.dumps(ENGINE.staff_summary(state), ensure_ascii=False)
    for voice in (patient, staff):
        assert "ağrınız var" not in voice and "Şu anda ağrı: Evet" not in voice
        assert f"{label} olmadığını" not in voice
    assert f"Çelişki: {label}: hikâyede “Evet” anlattı; soruda “Hayır” dedi." in staff
    assert "Çelişki" not in patient


def test_another_symptom_and_a_wider_never_asked_fact_stay_on_the_end_check() -> None:
    """The cough is its own part of the story; «Öksürmekle artan ağrı», read across both parts, was never
    asked: it stays a pending fact for the end check, never an answer (C-MED 8023241104)."""
    state = ENGINE.replay(_events("dahiliye", HEAD, HEAD_FACTS, [("headache_present", "no")]))
    pending = {f["item_id"] for f in state.pending_confirmations}
    assert {"cough_present", "ha_valsalva"} <= pending
    assert "ha_valsalva" not in state.answers


def test_a_yes_withdraws_nothing() -> None:
    """A «Evet» agrees with the story: nothing is withdrawn and no «Çelişki» (the pain facts it restates leave
    the end check by decision 203, as before)."""
    engine = SessionEngine(REG)
    events = _events("dahiliye", HEAD, HEAD_FACTS, [("headache_present", "yes")])
    state = engine.replay(events)
    assert not state.told_denied
    assert "Çelişki" not in json.dumps(engine.staff_summary(state), ensure_ascii=False)


def test_without_revision_30_nothing_is_withdrawn(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine_mod, "TOLD_GATE_KEPT", False)
    state = SessionEngine(REG).replay(_events("dahiliye", HEAD, HEAD_FACTS, [("headache_present", "no")]))
    assert {"pain_present", "pain_sites"} <= {f["item_id"] for f in state.pending_confirmations}


def _gates(dept: str) -> list[str]:
    pack = REG.pack(dept)
    read = {i for t in pack.triggers for i in engine_mod._predicate_items(t.when)}
    return sorted(i for i in read if i in pack.items and pack.items[i].kind == "yes_no")


def _siblings(dept: str, gate: str) -> list[tuple[str, Any, str]]:
    """Every non-red item the gate's triggers open, and the pain items, told "yes" (or every code) from
    the gate's own words."""
    pack = REG.pack(dept)
    opened = [t for t in pack.triggers if gate in engine_mod._predicate_items(t.when)]
    modules = {m for t in opened for m in t.activate_modules}
    ids = {i for t in opened for i in t.activate_items} | {
        i for i, it in pack.items.items() if it.module in modules
    }
    ids |= {"pain_present", "pain_sites"} & set(pack.items)
    out: list[tuple[str, Any, str]] = []
    for i in sorted(ids - {gate}):
        item = pack.items[i]
        if item.red_flag:
            continue
        if item.kind == "yes_no":
            out.append((i, "yes", "Şikâyet"))
        elif item.kind == "multi_choice" and item.options:
            out.append(
                (i, [o.code for o in item.options if o.code not in ("hicbiri", "hic", "no")][:3], "Şikâyet")
            )
    return out


def _red_active(state: Any, dept: str) -> set[str]:
    pack = REG.pack(dept)
    return {i for i in state.active_items if pack.items[i].red_flag and i not in state.answers}


@pytest.mark.parametrize("dept", DEPTS)
def test_no_red_flag_goes_unasked_because_of_a_withdrawal(dept: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """For every yes/no gate of every department: told "yes" with the facts that qualify it, then
    «Hayır». The red flags left to ask with the withdrawal hold every one left without it."""
    text = "Şikâyetim var."
    for gate in _gates(dept):
        facts = [(gate, "yes", "Şikâyet"), *_siblings(dept, gate)]
        events = _events(dept, text, facts, [(gate, "no")])
        with_withdrawal = SessionEngine(REG).replay(events)
        with monkeypatch.context() as m:
            m.setattr(engine_mod, "_withdraw_siblings", lambda *a: None)
            without = SessionEngine(REG).replay(events)
        missing = _red_active(without, dept) - _red_active(with_withdrawal, dept)
        assert not missing, (gate, sorted(missing))
