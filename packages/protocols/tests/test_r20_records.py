"""Simulation round 20 (rules only), the records: the RED core.

* m (confusion persona): the medicine list was answered before RED ("soyledim ya glifor bide prostat
  ilaci"), then the RED core asked "Her gün ya da düzenli kullandığınız bir ilaç var mı?" as its last
  question. A list answered with entries says the patient takes medicines: the core passes the yes/no over
  (``red_core_started.skip_listed``). An older core event without it replays as it was (P15).
"""

from __future__ import annotations

from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.red_core import (
    RED_CORE_LISTED,
    RED_CORE_MAX_QUESTIONS,
    RED_CORE_TOLD_LISTS,
    red_core_plan,
)

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)


def _asked(listed: bool, medicines: object = "glifor, prostat ilacı") -> list[str]:
    log = Log().start("dahiliye").answer("age_years", 85).answer("sex", "erkek")
    log.answer("medicine_list", medicines).answer("severe_bleeding", "yes")
    extra = {"skip_listed": dict(RED_CORE_LISTED)} if listed else {}
    log.add(
        "red_core_started",
        slots=red_core_plan(REG.pack("dahiliye")),
        max_questions=RED_CORE_MAX_QUESTIONS,
        skip_told=list(RED_CORE_TOLD_LISTS),
        **extra,
    )
    asked = []
    for _ in range(10):
        s = ENGINE.replay(log.events)
        if s.screen != "red_core":
            break
        item = s.question["item_id"]
        asked.append(item)
        log.add("question_presented", item_id=item, chosen_by="red_core")
        log.add("answer_recorded", item_id=item, value="no")
    return asked


def test_a_medicine_list_answered_before_red_passes_the_medicine_yes_no_over() -> None:
    asked = _asked(listed=True)
    assert "current_medicines" not in asked, asked
    assert "allergies" in asked, asked


def test_an_older_core_event_still_asks_the_medicine_yes_no() -> None:
    assert "current_medicines" in _asked(listed=False)


def test_a_list_answered_unknown_never_passes_the_yes_no_over() -> None:
    assert "current_medicines" in _asked(listed=True, medicines="unknown")
