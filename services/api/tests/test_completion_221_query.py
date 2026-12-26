"""Owner decision 221 in the hospital's query answer: one status, always filled; no unanswered list."""

from __future__ import annotations

import pytest

from onvizit_api import previsit_query


@pytest.mark.parametrize(
    ("extras", "row", "want"),
    [
        ({"completion": {"status": "complete"}}, "complete", ("complete", "Tamamlandı")),
        ({"completion": {"status": "ended_early"}}, "incomplete", ("ended_early", "Erken bitirildi")),
        (
            {"completion": {"status": "incomplete", "reason": "timeout"}},
            "incomplete",
            ("abandoned", "Yarıda kaldı"),
        ),
        ({}, "incomplete", ("abandoned", "Yarıda kaldı")),  # a finish-early with the switch off
        ({}, "complete", ("complete", "Tamamlandı")),
        ({}, None, ("abandoned", "Yarıda kaldı")),  # before RB-63: may be an early finish
    ],
)
def test_the_completion_status_is_always_filled(extras, row, want) -> None:
    got = previsit_query._completion_status(extras, row)
    assert (got["code"], got["label"]) == want


def test_only_a_red_flag_answered_bilmiyorum_is_listed() -> None:
    """C-MED condition 1: «Bilmiyorum» is an answer and is exported; unasked and skipped items are empty."""
    extras = {
        "unanswered": [
            {"item_id": "syncope", "label_tr": "Bayılma", "status": "unknown"},
            {"item_id": "dyspnea", "label_tr": "Nefes darlığı", "status": "not_asked"},
            {"item_id": "family_history", "label_tr": "Ailede hastalık", "status": "skipped"},
        ]
    }
    assert previsit_query._answered_unknown(extras) == [{"label": "Bayılma", "reason": "bilmiyor"}]
    assert previsit_query._answered_unknown({}) == []
