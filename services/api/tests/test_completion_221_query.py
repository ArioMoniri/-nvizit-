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
        ({}, None, ("complete", "Tamamlandı")),  # a row from before RB-63
    ],
)
def test_the_completion_status_is_always_filled(extras, row, want) -> None:
    got = previsit_query._completion_status(extras, row)
    assert (got["code"], got["label"]) == want
