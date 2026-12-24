"""P6 regression (CI run 51476337048, train head 9e56e980): a red flag told in a reply is never deferred.

The failing case Hypothesis found, replayed draw for draw (seed: ``@reproduce_failure('6.170.36',
b'AXicY3BkYXCEQEZHJhDBxQAEUCEGRgZHVke4AlRhRhCrMRG7WhxG0FcYu/tQRBkZQeK8jGDfMEIVOjI4MTQizAVqYQAAf7siRg==')``).
In endokrinoloji, after ten answers that include a "no" to the visit's own opening, a reply tells
``abd_vaginal_bleeding`` (a red flag) as "yes". On 9e56e980 the engine kept the told flag in
``pending_confirmations`` and in ``deferred`` (#438's deferral of a told item whose module a "no" shut),
so it was not asked directly and first. Kit 3f.1's b85c53db (MED-DIRECTOR) exempts red flags and RED-rule
inputs from that deferral. This test replays the same steps through the property machine and runs the P6
invariants after each.
"""

from __future__ import annotations

from typing import Any

from properties.test_p06_red_flag_coverage import P06Machine

#: The draws CI printed, in order, one list per rule call.
ANSWERS: list[list[Any]] = [
    ["", False, "no"],
    [None, False, "a"],
    ["", False, "today"],
    ["", False, 0],
    ["", False, 0],
    ["", False, "kadin"],
    ["", False, "yes"],
    ["", False, "yes"],
    ["", False, "a"],
    ["", False, "a"],
]
REPLY_FACTS = [
    {
        "fact_id": "f25-1",
        "item_id": "not_an_item",
        "value": "yes",
        "spans": [{"start": 0, "end": 0}],
        "level": "RED",
    },
    {
        "fact_id": "f25-0",
        "item_id": "abd_vaginal_bleeding",
        "value": "yes",
        "spans": [{"start": 0, "end": 0}],
        "level": "RED",
    },
]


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


def test_a_told_red_flag_in_endokrinoloji_is_never_deferred_ci_51476337048() -> None:
    m = P06Machine()
    m.start(department="endokrinoloji", research=False, max_turns=None, time_cap_s=None)
    _invariants(m)
    m.extract(data=_Draws([[], []]))
    _invariants(m)
    for draws in ANSWERS:
        m.answer(data=_Draws(draws))
        _invariants(m)
    m.reply_mentions_other_items(data=_Draws([REPLY_FACTS, []]))
    s = m.state
    assert s.screen == "question"
    assert "abd_vaginal_bleeding" in {f["item_id"] for f in s.pending_confirmations}
    assert "abd_vaginal_bleeding" not in s.deferred
    # Asked directly and first (P6/P9): the told red flag is the next question.
    assert s.eligible[0] == "abd_vaginal_bleeding"
    _invariants(m)
