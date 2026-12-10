"""P9: unasked T2 items appear as not_asked, never as a negative."""

from __future__ import annotations

from hypothesis.stateful import invariant, precondition
from onvizit_schemas import NOT_ASKED_TR

from properties.machine import ENGINE, SessionMachine
from properties.settings import MACHINE


class P09Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def summary_marks_unasked_items(self) -> None:
        s = self.state
        summary = ENGINE.patient_summary(s)
        items = {i["item_id"]: i for sec in summary["sections"] for i in sec["items"]}
        for item_id in s.active_items:
            if item_id not in s.answers and item_id not in s.skipped:
                assert items[item_id]["status"] == "not_asked"
                assert items[item_id]["value_tr"] == NOT_ASKED_TR
                assert items[item_id]["evidence"] == []
        for item in items.values():
            if item["status"] == "not_asked":
                assert item["value_tr"] not in {"Hayır", "Yok", "Evet"}
                assert f"{item['label_tr']}:" not in summary["readback_text_tr"]
        note = ENGINE.clinician_note(s)
        assert sorted(note.not_asked) == sorted(k for k, v in items.items() if v["status"] == "not_asked")


TestP09Machine = P09Machine.TestCase
TestP09Machine.settings = MACHINE
