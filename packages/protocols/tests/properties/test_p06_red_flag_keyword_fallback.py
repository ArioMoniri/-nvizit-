"""P6 at the booth's last reading lane (sim review r16 C1): with the model lane cold, the booth fell back to
the keyword reader when the deterministic reader gave nothing, and the keyword reader turned "yorgun var
ama kafa iyi" into a red "Evet" and "geçen hafta … vardı şimdi yok" into a fever "Hayır". For every
red-flag item of every department, and every yes/no item whose question asks about a time window, the
fallback (``keyword_fallback``) never gives a value the deterministic reader (``understand``) did not."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols.answer_support import item_terms, keyword_fallback, time_window_question
from onvizit_protocols.understand import understand
from properties.machine import DEPARTMENTS, REGISTRY

ITEMS = [
    (dept, item_id)
    for dept in sorted(DEPARTMENTS)
    for item_id, item in sorted(REGISTRY.pack(dept).items.items())
    if item.red_flag or (item.kind == "yes_no" and time_window_question(getattr(item, "text_tr", None)))
]
WORDS = [
    "yok", "var", "evet", "hayır", "biraz", "vardı", "şimdi", "geçen", "hafta", "yorgun", "kafa", "iyi",
    "ama", "kan", "ateş", "oldu", "olmadı", "bilmiyorum", "galiba", "ne", "demek", "?", ",", ".", "uyku",
    "ağrı", "çok", "değil", "dün", "sabah", "hep", "mafi", "dedim", "ya",
]  # fmt: skip


def _terms(dept: str, item_id: str):
    return item_terms(REGISTRY.pack(dept), item_id, [REGISTRY.localized(dept, "tr")])


def test_p06_fallback_items_are_under_test() -> None:
    assert len(ITEMS) >= 25


@settings(max_examples=300, deadline=None)
@given(st.sampled_from(ITEMS), st.lists(st.sampled_from(WORDS), min_size=1, max_size=8))
def test_p06_keyword_fallback_never_adds_a_red_flag_value(item, words) -> None:
    dept, item_id = item
    terms = _terms(dept, item_id)
    text = " ".join(words)
    read = {str(c.value) for c in understand(terms, text).candidates}
    added = {str(c.value) for c in keyword_fallback(terms, text)} - read
    assert not added, (dept, item_id, text, added)
