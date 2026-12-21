"""RB-60: the next questions a told place opens (draft overlay, off until signed)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols import ddx as ddx_scorer
from onvizit_protocols.localisation import Note
from onvizit_protocols.localisation_ddx import (
    DDX_FILE,
    Switch,
    active,
    approved_sha256,
    load_ddx,
    loc_values,
    next_step,
    record_lines,
    story_told,
)
from onvizit_protocols.open_prompts import RoleSignOff

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def draft():
    doc = load_ddx(ROOT / "content" / "overlays" / DDX_FILE)
    assert doc is not None
    return doc


@pytest.fixture(scope="module")
def doc(draft):
    on = draft.model_copy(
        update={
            "ddx": Switch(enabled=True),
            "approved": True,
            "signoff": RoleSignOff(role="clinician", at=dt.date(2026, 12, 21), decision=1),
        }
    )
    return on.model_copy(update={"approved_sha256": approved_sha256(on)})


@pytest.fixture(scope="module")
def registry():
    return PackRegistry.load(ROOT / "content" / "packs")


@pytest.fixture(scope="module")
def signed_model():
    return ddx_scorer.load_model(ddx_scorer.default_weights_path(ROOT / "content"))


HEAD_ONE = Note(places={"head": {"codes": ["goz_sag"], "laterality": "one", "source": "map"}})


def _eligible(pack, *, red: bool = False) -> list[str]:
    return [i for i, it in pack.items.items() if red or not it.red_flag]


def test_the_file_is_signed_and_on_and_an_unsigned_or_changed_copy_is_never_active(draft, doc) -> None:
    assert draft.approved is True and draft.ddx.enabled is True and draft.signoff is not None
    assert draft.signoff.decision in (123, 125)
    # Owner decision 125 (the "siz" revision) waits for its signature as PENDING: never used until signed.
    assert active(draft) is (None if draft.approved_sha256 == "PENDING" else draft)
    assert active(doc.model_copy(update={"approved_sha256": "PENDING"})) is None
    assert (
        active(draft.model_copy(update={"approved": False, "signoff": None, "approved_sha256": None})) is None
    )
    assert active(doc) is doc
    assert active(draft.model_copy(update={"max_new_questions": 8})) is None


def test_every_signed_item_a_path_asks_is_in_a_signed_pack(draft, registry) -> None:
    items = {i for d in registry.departments() for i in registry.pack(d.code).items}
    for path in draft.paths:
        assert {i for i in path.ask if not i.startswith("lq_")} <= items, path.id


def test_new_questions_are_never_a_diagnosis_or_advice(draft) -> None:
    banned = ("migren", "küme", "cluster", "migraine", "tanı", "ilaç alın", "doktora gidin")
    for q in draft.questions:
        for text in [*q.text.values(), *q.check.values(), *q.record_tr.values()]:
            assert not any(b in text.lower() for b in banned), (q.id, text)


def test_places_without_a_signed_basis_are_listed_not_invented(draft) -> None:
    listed = {n.area for n in draft.needs_clinical_drafting}
    assert {"neck", "arm", "hand", "leg", "foot", "skin"} <= listed


def test_the_place_as_pseudo_answers() -> None:
    assert loc_values(HEAD_ONE) == {
        "loc_head_side": "one",
        "loc_head_region": ["goz_sag"],
        "loc_head_zone": ["goz"],
    }


def test_a_one_sided_headache_asks_its_discriminators(doc, registry, signed_model) -> None:
    pack = registry.pack("noroloji")
    step = next_step(
        doc, HEAD_ONE, pack=pack, answers={}, eligible=_eligible(pack), pending=[], signed_model=signed_model
    )
    assert step is not None
    head = next(p for p in doc.paths if p.id == "head_one_side")
    assert step.id in head.ask


def test_red_flags_always_win(doc, registry, signed_model) -> None:
    pack = registry.pack("noroloji")
    eligible = _eligible(pack, red=True)
    assert (
        next_step(
            doc, HEAD_ONE, pack=pack, answers={}, eligible=eligible, pending=[], signed_model=signed_model
        )
        is None
    )


def test_a_told_fact_is_checked_first(doc, registry, signed_model) -> None:
    pack = registry.pack("noroloji")
    eligible = _eligible(pack)
    step = next_step(
        doc,
        HEAD_ONE,
        pack=pack,
        answers={},
        eligible=eligible,
        pending=["ha_nausea"],
        signed_model=signed_model,
    )
    assert step is None  # the engine checks the told nausea first


def test_a_new_question_a_signed_answer_already_says_is_never_asked(doc, registry, signed_model) -> None:
    pack = registry.pack("noroloji")
    answers = {"headache_features": {"value": ["light"]}}
    asked = []
    note = HEAD_ONE
    for _ in range(20):
        step = next_step(
            doc, note, pack=pack, answers=answers, eligible=[], pending=[], signed_model=signed_model
        )
        if step is None:
            break
        assert step.kind == "question"
        asked.append(step.id)
        note = Note(note.places, note.asked, note.story, {**note.answers, step.id: "no"}, note.told)
    assert "lq_photophobia" not in asked
    assert len(asked) <= doc.max_new_questions


def test_a_question_the_story_told_is_a_check(doc, registry, signed_model) -> None:
    pack = registry.pack("noroloji")
    told = story_told(doc, "Ağrı olunca yerimde duramıyorum, burnum tıkanıyor")
    assert told == {"lq_restless": "yes", "lq_nasal": "yes"}
    assert story_told(doc, "ışık beni rahatsız etmiyor") == {}
    note = Note(HEAD_ONE.places, told=told)
    seen = set()
    for _ in range(10):
        step = next_step(doc, note, pack=pack, answers={}, eligible=[], pending=[], signed_model=signed_model)
        if step is None:
            break
        seen.add((step.id, step.told))
        note = Note(note.places, note.asked, note.story, {**note.answers, step.id: "no"}, note.told)
    assert all(t == (qid in told) for qid, t in seen)


def test_an_abdominal_quadrant_orders_the_signed_items(doc, registry, signed_model) -> None:
    pack = registry.pack("genel_cerrahi")
    note = Note(places={"abdomen": {"codes": ["karin_alt_sag"], "laterality": "one", "source": "map"}})
    step = next_step(
        doc,
        note,
        pack=pack,
        answers={"abdominal_pain": {"value": "yes"}},
        eligible=_eligible(pack),
        pending=[],
        signed_model=signed_model,
        place_fills={"abd_location": ["sag_alt"]},
    )
    rlq = next(p for p in doc.paths if p.id == "abd_right_lower")
    assert step is not None and step.kind == "item" and step.id in rlq.ask


def test_no_place_no_step(doc, registry, signed_model) -> None:
    pack = registry.pack("noroloji")
    assert (
        next_step(
            doc,
            Note(),
            pack=pack,
            answers={},
            eligible=_eligible(pack),
            pending=[],
            signed_model=signed_model,
        )
        is None
    )


def test_the_record_says_what_the_patient_answered(doc) -> None:
    note = Note(answers={"lq_restless": "yes", "lq_alcohol": "no", "lq_nasal": "unknown"})
    assert record_lines(doc, note) == [
        ("symptoms", "Ağrı sırasında yerinde duramıyor, huzursuz oluyor."),
        ("negatives", "Ağrının alkolle ilişkisi yok."),
    ]
