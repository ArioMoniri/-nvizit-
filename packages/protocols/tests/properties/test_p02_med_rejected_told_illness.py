"""P2 regression (C-MED, #271 8017949337): a rejected told ``chronic_illness`` drops the answered list.

The Hypothesis example seen on train 0d881dd1, 23fd9796 and c36d3fe5, replayed draw for draw. On
kadin_dogum the story tells ``chronic_illness`` "yes" (f6-0). The patient then ends the story early and
answers twenty questions directly, ``chronic_illness_list`` among them. At the end check they reject f6-0.

C-MED ruled this non-blocking for v1.0.0: triage reads confirmed answers only and stays equal to triage
over the oracle, and no RED rule or red-flag question reads ``chronic_illness_list``. But the engine drops
the patient's own confirmed answer from ``answers`` (and from the "done" rows of the panel), so the doctor
loses the list. That part is pinned as a strict xfail: the fix (engine owner) turns it into a pass and
must remove the marker.
"""

from __future__ import annotations

from typing import Any

import pytest

from properties.test_p02_confirmed_answers_only import P02Machine

TOLD = {
    "fact_id": "f6-0",
    "item_id": "chronic_illness",
    "value": "yes",
    "spans": [{"start": 0, "end": 0}],
    "level": "RED",
}
ANSWERS = [
    "a", "today", 0, 0, "kadin", "unknown", "yes", "a", "unknown", 0,
    "a", "unknown", "unknown", "yes", "yes", "yes", ["diabetes"], ["yurume_guclugu"], "current", "hic",
]


class _Draws:
    """A stand-in for Hypothesis's ``data`` that hands back the recorded draws in order."""

    def __init__(self, values: list[Any]) -> None:
        self.values = list(values)

    def draw(self, _strategy: Any, label: Any = None) -> Any:
        return self.values.pop(0)


def _rejected_told_illness() -> P02Machine:
    m = P02Machine()
    m.start(department="kadin_dogum", research=False, max_turns=None, time_cap_s=None)
    m.narrative_done()
    m.plan(data=_Draws([[], False]))
    m.extract(data=_Draws([[TOLD], []]))
    m.finish_early()
    m.answer_run(data=_Draws(ANSWERS), n=len(ANSWERS))
    m.decide(data=_Draws(["f6-0", "reject"]))
    return m


def test_triage_reads_confirmed_answers_only_after_the_reject_cmed_8017949337() -> None:
    m = _rejected_told_illness()
    assert m.oracle["chronic_illness_list"] == "a"
    assert "chronic_illness" not in m.oracle
    m.triage_equals_triage_over_confirmed()
    m.panel_preview_changes_nothing_but_the_panel()


@pytest.mark.xfail(strict=True, reason="engine drops the answered chronic_illness_list when the told chronic_illness is rejected (C-MED #271 8017949337)")
def test_the_answered_list_survives_the_reject_cmed_8017949337() -> None:
    m = _rejected_told_illness()
    m.engine_answers_equal_oracle()
    m.collected_panel_marks_only_confirmed_answers_done()
