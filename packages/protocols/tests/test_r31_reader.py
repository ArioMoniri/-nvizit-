"""Round-31 reader rules (``understand._r31``), the open sim findings fixed in code
(``docs/handoff/sim-review-r30.md`` (c); booth-level: ``services/api/tests/test_r31_flow.py``):

- R7: the child's vaccines said complete ("aşıları tam") or missing, to ``child_vaccines``: the signed option,
  always checked; a negated reply stays unread.
- N17: "biraz halsiz ama oynuyor" to ``child_lethargy``: a checked "no"; never with a strong drowsy word.
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.understand import understand

VACCINES = term("pediatri", "child_vaccines")
LETHARGY = term("pediatri", "child_lethargy")


def _read(item, text: str) -> list[tuple[object, str]]:
    return [(u.value, u.confidence) for u in understand(item, text).candidates]


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("aşıları tam", [("tam", "needs_check")]),
        ("tamamlandı hepsi", [("tam", "needs_check")]),
        ("eksiksiz yapıldı", [("tam", "needs_check")]),
        ("eksikleri var", [("eksik", "needs_check")]),
        ("tam değil", []),
        ("tam ama biri eksik", []),
    ],
)
def test_r7_vaccines_complete_or_missing(text: str, read: list[tuple[object, str]]) -> None:
    assert _read(VACCINES, text) == read


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("biraz halsiz ama oynuyor", [("no", "needs_check")]),
        ("halsiz fakat koşuyor", [("no", "needs_check")]),
        ("çok halsiz ama oynuyor", []),
        ("biraz halsiz", []),
        ("oynuyor", []),
    ],
)
def test_n17_a_child_said_to_be_playing(text: str, read: list[tuple[object, str]]) -> None:
    assert _read(LETHARGY, text) == read


def test_other_items_are_not_read_by_these_rules() -> None:
    assert _read(term("pediatri", "child_breathing_difficulty"), "biraz halsiz ama oynuyor") == []


# Signed revision 31 (decision 134): M2 option (a) and L1 option (b).
AT_REST = term("gogus_hastaliklari", "breathless_at_rest")
URINE = term("pediatri", "child_dehydration")


@pytest.mark.parametrize(
    ("text", "read", "abstain"),
    [
        ("evet merdivende", [], "episodic"),
        ("evet merdiven çıkınca", [], "episodic"),
        ("evet yürürken", [], "episodic"),
        ("evet yokuşta", [], "episodic"),
        ("evet", [("yes", "needs_check")], None),
        ("evet merdivende de otururken de", [("yes", "needs_check")], None),
    ],
)
def test_m2_a_contradicting_activity_word_abstains(
    text: str, read: list[tuple[object, str]], abstain
) -> None:
    got = understand(AT_REST, text)
    assert ([(u.value, u.confidence) for u in got.candidates], got.abstain) == (read, abstain)


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("çişi normal, su içiyor", [("no", "needs_check")]),
        ("çişini yapıyor", [("no", "needs_check")]),
        ("çişi az", [("yes", "needs_check")]),  # the urine part affirmed (U1, as before the split)
    ],
)
def test_l1_the_urine_said_normal_is_a_checked_no(text: str, read: list[tuple[object, str]]) -> None:
    assert _read(URINE, text) == read
