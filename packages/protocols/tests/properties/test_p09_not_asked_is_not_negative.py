"""P9: unasked T2 items appear as not_asked, never as a negative."""

from __future__ import annotations

from hypothesis.stateful import invariant, precondition
from onvizit_schemas import NOT_ASKED_TR

from onvizit_protocols.summary import TOLD_PATIENT_TEXT, told_from_pending
from properties.machine import ENGINE, SessionMachine
from properties.settings import MACHINE


class P09Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def summary_marks_unasked_items(self) -> None:
        s = self.state
        summary = ENGINE.patient_summary(s)
        items = {i["item_id"]: i for sec in summary["sections"] for i in sec["items"]}
        # A fact the patient told but has not confirmed is never "not asked" (sim review r8 F2): it
        # reads "Anlattınız, kontrol edilmedi: <value>", never a bare value, and carries no evidence.
        told = told_from_pending(s.pending_confirmations)
        # Provisional items (a module opened only by an unconfirmed fact) are not in the patient's
        # summary until the fact is confirmed (an answer or a told fact still shows); every other
        # unasked item reads "Sorulmadı".
        for item_id in s.active_items:
            if item_id in s.answers or item_id in s.skipped:
                continue
            if item_id in told and item_id in items:
                assert items[item_id]["status"] == "told_unconfirmed"
            elif item_id in s.provisional_items:
                assert item_id not in items
            else:
                assert items[item_id]["status"] == "not_asked"
                assert items[item_id]["value_tr"] == NOT_ASKED_TR
                assert items[item_id]["evidence"] == []
        for item in items.values():
            if item["status"] == "told_unconfirmed":
                assert item["item_id"] in told and item["evidence"] == []
                assert item["value_tr"].startswith(f"{TOLD_PATIENT_TEXT['tr']}: ")
                assert item["value_tr"] not in summary["readback_text_tr"]
            if item["status"] == "not_asked":
                assert item["item_id"] not in told
                assert item["value_tr"] not in {"Hayır", "Yok", "Evet"}
                # Two signed items can share a label (ortopedi pain_location and common pain_sites,
                # both "Ağrının yeri"): the read-back line then belongs to the answered one.
                shared = any(
                    o["label_tr"] == item["label_tr"] and o["status"] != "not_asked"
                    for o in items.values()
                    if o is not item
                )
                if not shared:
                    assert f"{item['label_tr']}:" not in summary["readback_text_tr"]


TestP09Machine = P09Machine.TestCase
TestP09Machine.settings = MACHINE
