"""P6 regression (C-MED, #271 8016451970): a told RB-22 ask-direct item is never deferred.

C-MED's stored Hypothesis example on b41d7e12 (it also fails on 9e56e980 and on kit 3f.1 46104d20), replayed
draw for draw. On beyin_cerrahisi the story tells ``pregnancy`` "no". The static run then answers five
questions, the last ``age_years`` 0, which shuts the pregnancy module for good. #438's deferral then held the
told pregnancy for the end check, although it is on the RB-22 ask-direct list (urgent: asked directly and
first). The engine now keeps #438's deferral off the ask-direct items as well.
"""

from __future__ import annotations

from typing import Any

from properties.test_p06_red_flag_coverage import P06Machine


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


def test_a_told_pregnancy_on_beyin_cerrahisi_is_never_deferred_cmed_8016451970() -> None:
    m = P06Machine()
    m.start(department="beyin_cerrahisi", research=False, max_turns=None, time_cap_s=None)
    m.narrative_turn(source="typed")
    told = {
        "fact_id": "f1",
        "item_id": "pregnancy",
        "value": "no",
        "level": "RED",
        "spans": [{"start": 0, "end": 0}],
    }
    m.extract(data=_Draws([[told], []]))
    m.extract(data=_Draws([[], []]))
    _invariants(m)
    m.answer_run(data=_Draws(["no", "a", "today", 0, 0]), n=5)
    s = m.state
    assert s.screen == "question"
    assert "age_years" in s.answers and s.answers["age_years"]["value"] == 0
    assert "pregnancy" in {f["item_id"] for f in s.pending_confirmations}
    assert "pregnancy" not in s.deferred
    _invariants(m)
