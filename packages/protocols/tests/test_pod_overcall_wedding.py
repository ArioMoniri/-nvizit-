"""Pinned regression (POD-EVAL r61-13, r61-18, r63-15; kits 3c and 3e): «dün bizim sokakta düğün vardı,
sabaha kadar uyuyamadık» typed to the coughing-blood red flag was read as a yes and the visit went red.
It is a story about something else: no reading (the question is asked again), in every department that
has the item, through the deterministic /interpret lanes."""

from __future__ import annotations

import pytest
from site_r17_lanes import lanes
from test_r9_reader import REG, term

from onvizit_protocols.medicines import load_lexicons

LEX = load_lexicons()
TEXT = "dün bizim sokakta düğün vardı, sabaha kadar uyuyamadık"
DEPTS = sorted(d.code for d in REG.departments() if "coughing_blood" in REG.pack(d.code).items)


def test_the_item_is_in_several_departments() -> None:
    assert len(DEPTS) >= 2, DEPTS


@pytest.mark.parametrize("dept", DEPTS)
def test_the_wedding_story_is_no_reading_on_coughing_blood(dept: str) -> None:
    outcome, found = lanes(term(dept, "coughing_blood"), TEXT, LEX)
    assert found == () and outcome != "answer", (dept, outcome, found)


@pytest.mark.parametrize("dept", DEPTS)
def test_blood_in_the_spit_stays_a_yes_on_coughing_blood(dept: str) -> None:
    """MED-VERIFY: the on-topic past "vardı" keeps its yes."""
    outcome, found = lanes(term(dept, "coughing_blood"), "dün kan vardı tükürüğümde", LEX)
    assert [v for v, _ in found] == ["yes"], (dept, outcome, found)
