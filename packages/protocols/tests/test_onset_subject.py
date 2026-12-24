"""Kit 3f.2e (owner test, cardiology): the onset question names what started ("Göğüs ağrınız ne zaman
başladı?"), and onset is ONE question: the count and unit come from the words of that answer, the day, week
and month count questions are never asked."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.onset_subject import ONSET_ITEMS, onset_text, subject

COUNTS = ("onset_days_count", "onset_weeks_count", "onset_months_count")


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _log(dept: str, item: str | None, value: Any) -> Log:
    log = Log().start(dept)
    if item is not None:
        log.add("question_presented", item_id=item, chosen_by="static")
        log.answer(item, value)
    return log


def _ask(engine: SessionEngine, log: Log, item_id: str) -> dict[str, Any]:
    log.add("question_presented", item_id=item_id, chosen_by="static")
    state = engine.replay(log.events)
    assert state.screen == "question" and state.question is not None
    assert state.question["item_id"] == item_id
    return state.question


@pytest.mark.parametrize(
    ("dept", "item", "value", "onset"),
    [
        (
            "kardiyoloji",
            "chest_pain_present",
            "yes",
            "Göğüs ağrınız ne zaman başladı?",
        ),
        (
            "gastroenteroloji",
            "abdominal_pain",
            "yes",
            "Karın ağrınız ne zaman başladı?",
        ),
        (
            "ortopedi",
            "pain_location",
            "knee",
            "Diz ağrınız ne zaman başladı?",
        ),
        (
            "genel",
            None,
            None,
            "Şikâyetiniz ne zaman başladı?",
        ),
    ],
)
def test_onset_and_its_count_name_the_complaint(
    engine: SessionEngine, dept: str, item: str | None, value: Any, onset: str
) -> None:
    log = _log(dept, item, value)
    q = _ask(engine, log, "onset")
    assert q["text_tr"] == onset
    assert q["clip_sha256"] == clip_sha256(normalise_clip_text(onset, "tr"), "tr")
    assert [o["code"] for o in q["options"]] == ["today", "yesterday", "few_days", "weeks", "months"]
    for bucket in ("few_days", "weeks", "months"):
        state = engine.replay([*log.events, *Log().answer("onset", bucket).events[-2:]])
        assert not set(COUNTS) & set(state.eligible), bucket


def test_paediatric_onset_names_the_childs_complaint(engine: SessionEngine) -> None:
    log = _log("pediatri", "cough", "yes")
    assert _ask(engine, log, "onset")["text_tr"] == "Çocuğunuzun öksürüğü ne zaman başladı?"
    plain = Log().start("pediatri")
    assert _ask(engine, plain, "onset")["text_tr"] == "Çocuğunuzun şikâyeti ne zaman başladı?"


def test_a_told_complaint_names_the_onset_too() -> None:
    # A story fact the patient has not yet confirmed counts for wording (never for triage).
    assert subject({"chest_pain_present": "yes"}) == ("Göğüs ağrınız", "göğüs ağrısı")
    assert subject({"chest_pain_present": "no"}) == ("Şikâyetiniz", "şikâyeti")
    assert onset_text("onset", {"headache_present": "yes"}, whose="Hastanın") == (
        "Hastanın baş ağrısı ne zaman başladı?"
    )
    assert onset_text("severity", {}) is None
    assert onset_text("onset_days_count", {}) is None
    assert ONSET_ITEMS == {"onset"}


@pytest.mark.parametrize("value", ["today", "yesterday"])
def test_no_count_follows_a_day_answer(engine: SessionEngine, value: str) -> None:
    log = _log("kardiyoloji", "chest_pain_present", "yes")
    _ask(engine, log, "onset")
    log.answer("onset", value)
    state = engine.replay(log.events)
    assert not set(COUNTS) & set(state.eligible)


def test_no_count_when_the_onset_answer_said_the_number(engine: SessionEngine) -> None:
    log = _log("kardiyoloji", "chest_pain_present", "yes")
    _ask(engine, log, "onset")
    log.add(
        "answer_recorded",
        item_id="onset",
        value="few_days",
        skipped=False,
        related=[{"item_id": "onset_unit", "value": "gun"}, {"item_id": "onset_amount", "value": 3}],
    )
    state = engine.replay(log.events)
    assert not set(COUNTS) & set(state.eligible)


def test_count_is_never_asked_before_the_onset(engine: SessionEngine) -> None:
    state = engine.replay(_log("kardiyoloji", "chest_pain_present", "yes").events)
    assert not set(COUNTS) & set(state.eligible)


def test_other_languages_keep_the_signed_text(engine: SessionEngine) -> None:
    log = _log("kardiyoloji", "chest_pain_present", "yes")
    log.add("question_presented", item_id="onset", chosen_by="static")
    log.events[0]["language"] = "en"
    state = engine.replay(log.events)
    assert state.question is not None and state.question["language"] == "en"
    assert (
        state.question["text_tr"]
        == engine.registry.localized("kardiyoloji", "en").clips["item:onset:text"].text
    )


@pytest.mark.parametrize(
    ("dept", "item", "value"),
    [
        ("kardiyoloji", "chest_pain_present", "yes"),
        ("ortopedi", "pain_location", "knee"),
        ("gastroenteroloji", "abdominal_pain", "yes"),
        ("pediatri", "cough", "yes"),
    ],
)
def test_a_whole_visit_asks_onset_exactly_once(
    engine: SessionEngine, dept: str, item: str, value: Any
) -> None:
    log = _log(dept, item, value)
    asked: list[str] = []
    for _ in range(120):
        state = engine.replay(log.events)
        if state.screen != "question" or state.question is None:
            break
        q = state.question
        asked.append(q["item_id"])
        log.answer(q["item_id"], _safe(q, few_days=True))
    assert asked.count("onset") == 1
    assert not set(COUNTS) & set(asked)


def _safe(q: dict[str, Any], few_days: bool = False) -> Any:
    if q["item_id"] == "onset" and few_days:
        return "few_days"
    if q["kind"] == "yes_no":
        return "no"
    if q["kind"] in {"single_choice", "multi_choice"}:
        code = q["options"][0]["code"]
        return [code] if q["kind"] == "multi_choice" else code
    if q["kind"] in {"number", "scale"}:
        return q["min"] if q["min"] is not None else 1
    return "yok"
