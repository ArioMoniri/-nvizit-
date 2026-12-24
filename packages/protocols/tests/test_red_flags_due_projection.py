"""C-MED gate of the medicine follow-up (#271): the state names the questions due before anything that waits
for the red flags (``narrative.red_flags_due``); the API asks the told-medicine checks only once it is empty.
No database: the engine alone."""

from __future__ import annotations

from test_story_reopen_after_red_flags import STORY, TOLD, Visit


def test_red_flags_due_is_named_until_they_are_answered() -> None:
    v = Visit("gogus_hastaliklari", STORY, TOLD)
    state = v.state()
    assert state.screen == "question"
    due = state.narrative["red_flags_due"]
    assert due, state.narrative
    for _ in range(80):
        state = v.state()
        if state.screen != "question" or not state.narrative["red_flags_due"]:
            break
        q = state.question["item_id"]
        v.answer(q, v.safe(q))
    assert state.screen != "question" or state.narrative["red_flags_due"] == [], state.narrative
    red = {i for i, it in v.pack.items.items() if it.red_flag}
    asked = {e["item_id"] for e in v.events if e["type"] == "answer_recorded"}
    assert set(due) & red <= asked
