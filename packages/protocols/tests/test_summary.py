from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.dsl import Item
from onvizit_protocols.summary import item_status, render_value


def mk(**kw: Any) -> Item:
    base: dict[str, Any] = {
        "id": "x",
        "kind": "number",
        "tier": "T2",
        "section": "s",
        "label_tr": "L",
        "text_tr": "T",
    }
    base.update(kw)
    return Item.model_validate(base)


@pytest.mark.parametrize(
    ("item", "value", "text"),
    [
        (mk(), 2.5, "2,5"),
        (mk(), 3.0, "3"),
        (mk(unit={"code": "gun", "text_tr": "gün"}), 4, "4 gün"),
        (mk(kind="scale", min=0, max=10), 7, "7 / 10"),
        (mk(kind="scale", min=0), 7, "7"),
        (mk(kind="free_text"), "Baş ağrısı", "Baş ağrısı"),
        (mk(kind="yes_no"), "no", "Hayır"),
        (mk(kind="yes_no"), "unknown", "Bilmiyorum"),
        (
            mk(kind="multi_choice", options=[{"code": "a", "text_tr": "A"}, {"code": "b", "text_tr": "B"}]),
            ["b", "a"],
            "B, A",
        ),
        (
            mk(kind="single_choice", options=[{"code": "a", "text_tr": "A"}, {"code": "b", "text_tr": "B"}]),
            "a",
            "A",
        ),
    ],
)
def test_render_value(item: Item, value: Any, text: str) -> None:
    assert render_value(item, value) == text


def test_item_status() -> None:
    answers = {"a": {"value": "yes"}, "u": {"value": "unknown"}}
    assert item_status("a", answers, []) == "answered"
    assert item_status("u", answers, []) == "unknown"
    assert item_status("s", answers, ["s"]) == "skipped"
    assert item_status("n", answers, []) == "not_asked"


def test_summary_shows_skipped_and_unknown(registry: PackRegistry) -> None:
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent))
    from eventlog import Log

    from onvizit_protocols import SessionEngine

    engine = SessionEngine(registry)
    log = Log().start().answer("allergies", None, skipped=True).answer("severe_bleeding", "unknown")
    s = engine.replay(log.events)
    items = {i["item_id"]: i for sec in engine.patient_summary(s)["sections"] for i in sec["items"]}
    assert items["allergies"]["status"] == "skipped" and items["allergies"]["value_tr"] == "Boş bırakıldı"
    assert (
        items["severe_bleeding"]["status"] == "unknown"
        and items["severe_bleeding"]["value_tr"] == "Bilmiyorum"
    )
    assert s.stopped_at is None


# C3 (sim-review 2026-12-11): a fact the patient told in the story but has not confirmed yet is shown to
# staff as told and unverified, never as "Sorulmadı". The patient's own summary is unchanged.
REPO = PackRegistry.load(Path(__file__).resolve().parents[3] / "content" / "packs")
PENDING = [
    {"fact_id": "f1", "item_id": "hypertension", "value": "yes", "origin": "narrative"},
    {"fact_id": "f2", "item_id": "chronic_conditions", "value": ["diabetes"], "origin": "narrative"},
    {"fact_id": "f3", "item_id": "allergies", "value": "no", "origin": "narrative"},
    {"fact_id": "f4", "item_id": "no_such_item", "value": "yes", "origin": "narrative"},
]


def _items(summary: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for sec in summary["sections"] for i in sec["items"]}


def test_told_from_pending_keeps_the_last_fact_per_item() -> None:
    from onvizit_protocols.summary import told_from_pending

    assert told_from_pending(PENDING[:3]) == {
        "hypertension": "yes",
        "chronic_conditions": ["diabetes"],
        "allergies": "no",
    }
    assert told_from_pending([{"item_id": 3}, "x", {"value": "yes"}]) == {}  # type: ignore[list-item]


def test_item_status_told_unconfirmed() -> None:
    answers = {"a": {"value": "yes"}}
    assert item_status("t", answers, [], told={"t": "yes"}) == "told_unconfirmed"
    assert item_status("a", answers, [], told={"a": "no"}) == "answered"  # a confirmed answer wins
    assert item_status("s", answers, ["s"], told={"s": "yes"}) == "skipped"


def test_staff_summary_marks_told_facts_unverified() -> None:
    from onvizit_protocols.summary import TOLD_UNCONFIRMED_TEXT, build_patient_summary, told_from_pending

    pack = REPO.pack("dahiliye")
    answers = {"allergies": {"value": "yes", "evidence": [{"kind": "answer", "ref": "event:1"}]}}
    active = ["hypertension", "chronic_conditions", "allergies", "diabetes"]
    patient = build_patient_summary(pack, active, answers, [], set(), "GREEN")
    staff = build_patient_summary(pack, active, answers, [], set(), "GREEN", told=told_from_pending(PENDING))

    # the patient view is unchanged: still "Sorulmadı", nothing told in the read-back
    assert _items(patient)["hypertension"]["status"] == "not_asked"
    assert _items(patient)["hypertension"]["value_tr"] == "Sorulmadı"

    items = _items(staff)
    label = TOLD_UNCONFIRMED_TEXT["tr"]
    assert items["hypertension"]["status"] == "told_unconfirmed"
    assert items["hypertension"]["value_tr"] == f"{label}: Evet"
    assert items["chronic_conditions"]["value_tr"] == f"{label}: Şeker hastalığı"
    assert items["allergies"]["status"] == "answered"  # the confirmed answer, not the told "no"
    assert items["diabetes"]["status"] == "not_asked"
    assert "no_such_item" not in items
    # told facts are never read back as the patient's confirmed answers
    assert "tansiyon" not in staff["readback_text_tr"].lower()
    assert staff["readback_text_tr"] == patient["readback_text_tr"]


def test_a_told_fact_outside_the_active_items_is_still_shown() -> None:
    from onvizit_protocols.summary import build_patient_summary

    pack = REPO.pack("dahiliye")
    staff = build_patient_summary(pack, [], {}, [], set(), "RED", told={"hypertension": "yes"})
    assert _items(staff)["hypertension"]["status"] == "told_unconfirmed"


def test_a_told_value_that_does_not_render_is_not_shown() -> None:
    from onvizit_protocols.summary import build_patient_summary

    pack = REPO.pack("dahiliye")
    staff = build_patient_summary(
        pack, ["hypertension"], {}, [], set(), "GREEN", told={"hypertension": "bogus"}
    )
    assert _items(staff)["hypertension"]["status"] == "not_asked"


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ({"onset": "months", "onset_unit": "ay", "onset_amount": 2}, "2 ay önce"),
        ({"onset": "few_days", "onset_unit": "gun", "onset_amount": 3}, "3 gün önce"),
        # The amount does not fit the bucket (a later onset answer said otherwise): the bucket stays.
        ({"onset": "today", "onset_unit": "ay", "onset_amount": 2}, "BUCKET"),
        ({"onset": "months"}, "BUCKET"),
    ],
)
def test_the_onset_reads_its_amount_when_one_was_recorded(answers: dict[str, Any], expected: str) -> None:
    """Sim review r3 M3: an onset edit "2 ay önce" recorded the amount and unit; the onset row showed
    only the bucket. Display only."""
    from onvizit_protocols.summary import composed_value

    recorded = {k: {"value": v} for k, v in answers.items()}
    assert composed_value("onset", "BUCKET", recorded, "tr") == expected
