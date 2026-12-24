"""Site retest P0 (C-FLOW, for C-MED's gate): «öksürürken kan geliyor, göğsüm de ağrıyor», then «Hayır» to the
told coughing-blood check. The told chest pain survives the denial, and its set (the gate and its red flags)
is asked before the story the red flag closed opens again (sim review r13 M6, in owner decision 111's order:
the red flags first). ``narrative.story_reopen`` names the denied flag only once no red-flag question is due.
No database: the engine alone, as the API drives it (``BoothService.finish``)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, SessionEngine

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)
STORY = "iki haftadır öksürüyorum, öksürürken kan geliyor, göğsüm de ağrıyor"
TOLD = [
    ("chief_complaint", STORY, STORY),
    ("cough_present", "yes", "öksürüyorum"),
    ("coughing_blood", "yes", "öksürürken kan geliyor"),
    ("chest_pain_present", "yes", "göğsüm de ağrıyor"),
]
CP_RED_FLAGS = {"breathless_at_rest", "cp_abrupt_tearing", "sudden_breathless_onset"}


class Visit:
    def __init__(self, dept: str, story: str, told: list[tuple[str, Any, str]]) -> None:
        self.pack = REG.pack(dept)
        self.events: list[dict[str, Any]] = []
        self.add("session_started", department_booked=dept, language="tr")
        self.add("consent_given", scopes=["care"], terms_version="eval")
        self.add("department_set", code=dept)
        self.add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
        facts = []
        for n, (item, value, words) in enumerate(t for t in told if t[0] in self.pack.items):
            start = story.index(words)
            spans = [{"start": start, "end": start + len(words)}]
            facts.append({"fact_id": f"f{n}", "item_id": item, "value": value, "spans": spans})
        self.add("facts_extracted", facts=facts, yellow_review=[], text_ref="n1")
        self.add("narrative_finished", reason="red_flag")  # the told red flag closed the story

    def add(self, type_: str, **fields: Any) -> None:
        at = (T0 + dt.timedelta(seconds=5 * len(self.events))).isoformat()
        self.events.append({"type": type_, "seq": len(self.events) + 1, "at": at, **fields})

    def state(self) -> Any:
        return ENGINE.replay(self.events)

    def answer(self, item: str, value: Any) -> None:
        self.add("question_presented", item_id=item, chosen_by="static")
        self.add("answer_recorded", item_id=item, value=value)

    def safe(self, item: str) -> Any:
        it = self.pack.items[item]
        if it.kind == "yes_no":
            return "no"
        if it.kind == "multi_choice":
            return [it.options[0].code]
        if it.kind == "single_choice":
            return it.options[0].code
        if it.kind in ("number", "scale"):
            return it.min or 1
        return "Yok."

    def drive(self, answers: dict[str, Any]) -> list[str]:
        """The API's loop: a question answered; ``story_reopen`` opens the story; the patient is done."""
        log: list[str] = []
        for _ in range(90):
            state = self.state()
            reopen = (state.narrative or {}).get("story_reopen")
            if reopen is not None:
                self.add("narrative_reopened", item_id=reopen)
                log.append("<reopen>")
                continue
            if state.screen == "narrative":
                self.add("narrative_finished", reason="patient_done")
                log.append("<done>")
                continue
            if state.screen != "question":
                break
            item = ENGINE.static_next(state)
            assert item is not None
            log.append(item)
            self.answer(item, answers.get(item, self.safe(item)))
        return log


def test_the_told_chest_pain_and_its_red_flags_come_before_the_story_opens_again() -> None:
    visit = Visit("gogus_hastaliklari", STORY, TOLD)
    log = visit.drive({"chest_pain_present": "yes", "coughing_blood": "no"})
    assert log[0] == "coughing_blood", log
    reopen = log.index("<reopen>")
    before = log[:reopen]
    assert "chest_pain_present" in before, log
    assert CP_RED_FLAGS <= set(before), log
    assert log[reopen + 1] == "<done>" and log.count("<reopen>") == 1, log
    after = log[reopen + 2 :]
    assert after and not {"coughing_blood", "chest_pain_present"} & set(after), log
    state = visit.state()
    assert state.screen == "confirm" and state.red is None, (state.screen, log)


def test_the_told_chest_pain_survives_the_denied_coughing_blood() -> None:
    visit = Visit("gogus_hastaliklari", STORY, TOLD)
    visit.answer("coughing_blood", "no")
    state = visit.state()
    assert state.screen == "question", state.screen
    assert ENGINE.static_next(state) == "chest_pain_present"
    assert (state.narrative or {}).get("story_reopen") is None  # its red flags are still due
    pending = {f["item_id"]: f["value"] for f in state.pending_confirmations}
    assert pending.get("chest_pain_present") == "yes", state.pending_confirmations


def test_no_reopen_once_a_red_flag_is_answered_yes() -> None:
    visit = Visit("gogus_hastaliklari", STORY, TOLD)
    log = visit.drive({"chest_pain_present": "yes", "coughing_blood": "no", "breathless_at_rest": "yes"})
    assert "<reopen>" not in log, log


def test_a_lone_denied_red_flag_still_opens_the_story_once_the_red_flags_are_asked() -> None:
    story = "öksürürken kan geliyor"
    visit = Visit(
        "gogus_hastaliklari", story, [("chief_complaint", story, story), ("coughing_blood", "yes", story)]
    )
    log = visit.drive({"coughing_blood": "no"})
    assert log[0] == "coughing_blood" and log.count("<reopen>") == 1, log
    assert log[log.index("<reopen>") + 1] == "<done>", log
    assert visit.state().screen == "confirm", log
