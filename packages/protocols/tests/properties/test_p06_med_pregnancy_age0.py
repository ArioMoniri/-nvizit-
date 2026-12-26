"""P6 regression (C-MED, #271 8016451970 and ruling 8016730617): a told non-red ask-direct item.

C-MED's stored Hypothesis example (train b41d7e12; also seen on 9e56e980 and on kit 3f.1 46104d20), replayed
draw for draw. On beyin_cerrahisi the story tells ``pregnancy`` "no". The static run then answers five
questions, the last ``age_years`` 0, which shuts the pregnancy module for good. ``pregnancy`` there is on the
RB-22 ask-direct list only: it is no red flag, no RED rule reads it and it opens no red-flag question. C-MED
ruled the engine right (#438's deferral, ordering only): the told "no" waits for the end check. With age 30
and ``kadin`` the module is open and the told pregnancy is asked directly and first.
"""

from __future__ import annotations

from typing import Any

from properties.test_p06_red_flag_coverage import P06Machine

TOLD = {
    "fact_id": "f1",
    "item_id": "pregnancy",
    "value": "no",
    "level": "RED",
    "spans": [{"start": 0, "end": 0}],
}


class _Draws:
    """A stand-in for Hypothesis's ``data`` that hands back the recorded draws in order."""

    def __init__(self, values: list[Any]) -> None:
        self.values = list(values)

    def draw(self, _strategy: Any, label: Any = None) -> Any:
        return self.values.pop(0)


def _invariants(m: P06Machine) -> None:
    m.conditional_red_flags_are_covered_whenever_their_condition_holds()
    m.mentioned_red_flags_are_asked_directly_and_first()
    m.stop_implies_full_required_coverage()


def _told_pregnancy(answers: list[Any]) -> P06Machine:
    m = P06Machine()
    m.start(department="beyin_cerrahisi", research=False, max_turns=None, time_cap_s=None)
    m.narrative_turn(source="typed")
    m.extract(data=_Draws([[TOLD], []]))
    m.extract(data=_Draws([[], []]))
    _invariants(m)
    m.answer_run(data=_Draws(answers), n=len(answers))
    return m


def test_a_told_pregnancy_waits_once_age_0_shuts_its_module_cmed_8016451970() -> None:
    m = _told_pregnancy(["no", "a", "today", 0, 0])
    s = m.state
    assert s.screen == "question"
    assert s.answers["age_years"]["value"] == 0
    assert "pregnancy" in {f["item_id"] for f in s.pending_confirmations}
    assert "pregnancy" in s.deferred
    _invariants(m)


def test_a_told_pregnancy_is_asked_first_with_age_30_and_kadin_cmed_8016730617() -> None:
    m = _told_pregnancy(["no", "a", "today", 0, 30, "kadin"])
    s = m.state
    assert s.screen == "question"
    assert s.answers["age_years"]["value"] == 30
    assert "pregnancy" not in s.deferred
    assert s.eligible[0] == "pregnancy"
    assert s.candidates == ["pregnancy"]
    _invariants(m)
