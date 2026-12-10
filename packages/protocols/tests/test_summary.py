from __future__ import annotations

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
    note = engine.clinician_note(s, session_id="s-1")
    by_id = {i.item_id: i for sec in note.sections for i in sec.items}
    assert by_id["allergies"].value_tr == "Boş bırakıldı" and by_id["allergies"].value is None
    assert note.session_id == "s-1" and note.timings.completed_at is None and note.timings.duration_s is None
