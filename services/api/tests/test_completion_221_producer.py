"""Owner decision 221 (signed 2026-12-26): every written pre-visit carries its completion status
(``complete``, ``ended_early``, ``abandoned``), and, as machine data only, the ids of the items left
without an answer. An unanswered item stays empty for the doctor and staff, never a text; «Bilmiyorum»
stays an answer."""

from __future__ import annotations

from onvizit_api import previsit_store
from onvizit_api.previsit_flow import completion_block


def _state(**over):
    base = {
        "answers": {"onset": {"value": "2_days"}, "fever": {"value": "unknown"}},
        "skipped": ["smoking"],
        "presented": [
            {"item_id": "onset"},
            {"item_id": "fever"},
            {"item_id": "smoking"},
            {"item_id": "chest_pain"},
        ],
        "askable": ["chest_pain", "cough", "weight_loss"],
        "waived": {"duration": ["onset"]},
    }
    return {**base, **over}


ROWS = [
    {"item_id": "onset", "status": "answered"},
    {"item_id": "fever", "status": "unknown"},
    {"item_id": "smoking", "status": "skipped"},
    {"item_id": "chest_pain", "status": "not_asked"},
    {"item_id": "cough", "status": "not_asked"},
    {"item_id": "duration", "status": "not_asked"},
    {"item_id": "alcohol", "status": "not_asked"},
]
STOPPED = {
    "reason": "timeout",
    "screen": "question",
    "item_id": "chest_pain",
    "minute": 6.0,
    "asked": 4,
    "answered": 2,
}


def test_a_visit_left_mid_way_names_what_was_put_unanswered_and_what_was_never_reached() -> None:
    block = completion_block(_state(), ROWS, STOPPED)
    assert block["status"] == "abandoned"
    assert {k: block[k] for k in STOPPED} == STOPPED
    # The red-flag question on screen got no answer before the end.
    assert block["presented_unanswered"] == ["chest_pain"]
    assert block["not_reached"] == ["cough", "weight_loss"]
    assert block["skipped_by_patient"] == ["smoking"]
    # An item another answer covers says by which; it is never "not asked by design" too.
    assert block["covered_by"] == {"duration": "onset"}
    assert block["not_asked_by_design"] == ["alcohol"]
    # «Bilmiyorum» is an answer: it is in none of the lists.
    assert all("fever" not in block[k] for k in ("presented_unanswered", "not_reached", "skipped_by_patient"))


def test_the_patient_finishing_early_is_ended_early_and_a_whole_visit_complete() -> None:
    assert completion_block(_state(), ROWS, {**STOPPED, "reason": "finish_early"})["status"] == "ended_early"
    assert completion_block(_state(), ROWS, {**STOPPED, "reason": "abandoned"})["status"] == "abandoned"
    whole = completion_block(_state(askable=[]), ROWS, None)
    assert whole["status"] == "complete" and "reason" not in whole
    # A complete visit has nothing "not reached", even with an item still marked askable.
    assert completion_block(_state(), ROWS, None)["not_reached"] == []


def test_a_rows_status_is_always_one_of_the_three_signed_ones() -> None:
    status = previsit_store.completion_status
    assert status("complete", None) == "complete"
    assert status("complete", {"_onvizit": {"completion": {"status": "ended_early"}}}) == "ended_early"
    # A row written before the decision: its RB-63 mark and stop reason.
    assert status(
        "incomplete", {"_onvizit": {"completion": {"status": "incomplete", "reason": "finish_early"}}}
    ) == ("ended_early")
    assert status("incomplete", {"_onvizit": {}}) == "abandoned"
    assert set(previsit_store.COMPLETION_LABEL_TR.values()) == {
        "Tamamlandı",
        "Erken bitirildi",
        "Yarıda kaldı",
    }
    assert set(previsit_store.COMPLETION_LABEL_EN.values()) == {"Complete", "Ended early", "Not finished"}
