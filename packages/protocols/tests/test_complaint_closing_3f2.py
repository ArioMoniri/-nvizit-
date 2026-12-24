"""Kit 3f.2 (owner finding 9): a closing clause ("Başka bir şey yok.") is never complaint text."""

from __future__ import annotations

import pytest

from onvizit_protocols.narrative_fill import complaint_from_narrative

STORY = "İki gündür merdiven çıkınca göğsümde baskı oluyor, dinlenince geçiyor."


@pytest.mark.parametrize(
    "closing", ["Başka bir şey yok.", "Başka şikâyetim yok.", "Başka bir şikayetim yok.", "Bu kadar."]
)
def test_a_turn_that_only_closes_the_story_gives_no_complaint(closing: str) -> None:
    assert complaint_from_narrative(closing, history_alone=False) is None
    assert complaint_from_narrative(closing, history_alone=True) is None


@pytest.mark.parametrize("history_alone", [True, False])
def test_a_closing_clause_after_the_story_is_left_out(history_alone: bool) -> None:
    got = complaint_from_narrative(f"{STORY} Başka bir şey yok.", history_alone=history_alone)
    assert got is not None and got[0] == STORY


def test_the_owner_reply_never_gives_the_closing_as_the_complaint() -> None:
    got = complaint_from_narrative(
        "Pazartesi başladı, orta şiddette, beş dakika kadar sürüyor. Başka bir şey yok.", history_alone=False
    )
    assert got is None or "başka" not in got[0].casefold()


@pytest.mark.parametrize("history_alone", [True, False])
@pytest.mark.parametrize(
    ("story", "kept"),
    [
        ("Göğsümde baskı var. Başka şikâyetim yok, bayıldım bir kere.", "bayıldım bir kere"),
        ("Göğsümde baskı var. Başka bir şey yok. Bayıldım bir kere.", "Bayıldım bir kere"),
        ("Başka bir şey yok ama nefesim daralıyor.", "nefesim daralıyor"),
        ("Başka bir şey yok, sadece göğsüm sıkışıyor.", "göğsüm sıkışıyor"),
    ],
)
def test_a_closing_clause_removes_only_itself(story: str, kept: str, history_alone: bool) -> None:
    """C-MED (#271 8018039781): a symptom told after the closing clause stays in Ana şikâyet."""
    got = complaint_from_narrative(story, history_alone=history_alone)
    assert got is not None and kept in got[0], got
    if story.startswith("Göğsümde"):
        assert got[0].startswith("Göğsümde baskı var."), got
