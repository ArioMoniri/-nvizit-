"""Owner decision 221 (signed 2026-12-26): every written pre-visit carries its completion status
(``complete``, ``ended_early``, ``abandoned``), and, as machine data only, the ids of the items left
without an answer. An unanswered item stays empty for the doctor and staff, never a text; «Bilmiyorum»
stays an answer."""

from __future__ import annotations

from pathlib import Path

import pytest
from onvizit_protocols import PackRegistry, previsit
from onvizit_protocols import completion as completion_rules
from onvizit_protocols.summary import TOLD_UNCONFIRMED_TEXT, build_patient_summary

from onvizit_api import previsit_store
from onvizit_api.previsit_flow import completion_block

REGISTRY = PackRegistry.load(Path(__file__).resolve().parents[3] / "content" / "packs")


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


@pytest.mark.parametrize(
    ("dept", "item"), [("kardiyoloji", "cp_cold_sweat"), ("uroloji", "urinary_retention")]
)
def test_a_told_red_flag_cut_by_a_timeout_keeps_its_told_reading_for_staff(dept: str, item: str) -> None:
    """C-MED (2026-12-26): a red flag the patient told in the story, then a timeout before its check, is
    not an unanswered item: the staff row shows the told reading with its told mark, «Yanıtlanmadı» does
    not name it (owner ruling under 221), and the visit reads abandoned."""
    pack = REGISTRY.pack(dept)
    summary = build_patient_summary(
        pack, [item], answers={}, skipped=[], approved=[], level="GREEN", told={item: "yes"}, voice="staff"
    )
    (row,) = [i for s in summary["sections"] for i in s["items"] if i["item_id"] == item]
    assert row["status"] == "told_unconfirmed"
    assert row["value_tr"].startswith(f"{TOLD_UNCONFIRMED_TEXT['tr']}: ") and row["value_tr"].endswith("Evet")
    rows = [
        {"item_id": item, "label_tr": row["label_tr"], "status": row["status"], "value_tr": row["value_tr"]}
    ]
    lines = previsit.row_staff_lines(pack, {}, rows=rows)
    assert not [x for x in lines if x["text_tr"].startswith("Yanıtlanmadı: ")], lines
    state = {"answers": {}, "skipped": [], "presented": [{"item_id": item}], "askable": [item]}
    stopped = {
        "reason": "timeout",
        "screen": "question",
        "item_id": item,
        "minute": 4,
        "asked": 1,
        "answered": 0,
    }
    block = completion_block(state, rows, stopped)
    assert block["status"] == "abandoned"
    assert previsit_store.completion_status("incomplete", {"_onvizit": {"completion": block}}) == "abandoned"


@pytest.mark.parametrize("status", [None, "", "done", "COMPLETE", 3])
def test_a_block_with_a_status_not_ours_is_never_read_as_complete(status: object) -> None:
    """C-MED (2026-12-26): a missing, unknown or malformed status reads abandoned, never a false complete."""
    block = {} if status is None else {"status": status}
    assert completion_rules.status_of({"completion": block}) == "abandoned"
    assert previsit_store.completion_status("complete", {"_onvizit": {"completion": block}}) == "abandoned"
