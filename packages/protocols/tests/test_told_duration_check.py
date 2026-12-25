"""C-SIM verify-5 finding 13 (#271 comment 8034890471), C-MED ruling (a), pack revision 44 (owner sign-off
pending).

The story «yarım saattir göğsümde ezici bir ağrı var» told the chest pain's duration and no word of rest. The
fill still tells ``cp_rest_20min`` "yes" (revision 33's capture, so the flag is due at once as a told check),
but the check states only what was said and asks the rest: «Göğüs ağrınızın 20 dakikadan uzun sürdüğünü
söylediniz. Dinlenirken mi başladı?». "Evet" is the told "yes" (RED, unchanged); "Hayır" is a "no" and the
pack's other chest red flags are still asked in the same batch. A story that also said rest keeps the signed
check, which states both parts.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.narrative_fill import cue_facts_from_narrative, told_part

STORY = "Yarım saattir göğsümde ezici bir ağrı var, sol koluma vuruyor, terliyorum."
DUTY = "Göğüs ağrınızın 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?"
DUTY_PROXY = "Hastanın göğüs ağrısının 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?"
#: The pack's other chest-pain red flags (and the T0 gate of one), asked in the same batch after a "Hayır".
CHEST_RED = ("cp_cold_sweat", "cp_breathless", "cp_crescendo", "syncope")


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _specs(repo: PackRegistry, dept: str) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in repo.pack(dept).items.items()
    ]


def _part(repo: PackRegistry, text: str) -> tuple[bool, str | None]:
    found = {i: (v, a, b) for i, v, a, b in cue_facts_from_narrative(text, _specs(repo, "kardiyoloji"))}
    if "cp_rest_20min" not in found:
        return False, None
    value, start, end = found["cp_rest_20min"]
    return True, told_part("cp_rest_20min", value, text, start, end)


# --------------------------------------------------------------------------- the story fill marks the part


def test_a_told_duration_without_rest_is_the_duration_part(repo: PackRegistry) -> None:
    assert _part(repo, STORY) == (True, "duration")
    assert _part(repo, "40 dakkadır göğsüm sıkışıyor.") == (True, "duration")


@pytest.mark.parametrize(
    "text",
    [
        "Otururken başladı, yarım saattir göğsümde ezici bir ağrı var.",
        "Yatarken göğsüm sıkıştı, 1 saattir geçmiyor.",
    ],
)
def test_a_told_rest_keeps_the_whole_check(repo: PackRegistry, text: str) -> None:
    assert _part(repo, text)[1] is None


def test_only_the_rest_flag_and_only_a_yes_have_a_part() -> None:
    assert told_part("cp_cold_sweat", "yes", STORY, 0, len(STORY)) is None
    assert told_part("cp_rest_20min", "no", STORY, 0, len(STORY)) is None


# --------------------------------------------------------------------------- the check


def _start(
    part: str | None = "duration",
    language: str = "tr",
    informant: str | None = None,
    item: str = "cp_rest_20min",
    turns: int = 1,
) -> Log:
    log = Log()
    log.add("session_started", department_booked="kardiyoloji", language=language)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kardiyoloji")
    mark = {} if informant is None else {"informant": informant}
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=turns, time_cap_s=600, **mark)
    told = {"fact_id": "s1", "item_id": item, "value": "yes", "spans": [{"start": 0, "end": 20}]}
    if part is not None:
        told["told_part"] = part
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {
                "fact_id": "s0",
                "item_id": "chest_pain_present",
                "value": "yes",
                "spans": [{"start": 21, "end": 40}],
            },
            told,
        ],
    )
    return log


def _to(engine: SessionEngine, log: Log, item_id: str, limit: int = 12) -> Any:
    """Answer "Evet" to the told checks before ``item_id`` until it is the question."""
    state = engine.replay(log.events)
    for _ in range(limit):
        q = state.question
        assert q is not None, state.screen
        if q["item_id"] == item_id:
            return state
        log.answer(q["item_id"], q["told"]["value"] if q.get("told") else "no")
        state = engine.replay(log.events)
    raise AssertionError(f"{item_id} not asked")


def test_the_duration_part_is_checked_on_what_was_said(engine: SessionEngine, repo: PackRegistry) -> None:
    item = repo.pack("kardiyoloji").items["cp_rest_20min"]
    assert item.text_told_duration_tr == DUTY and item.text_told_duration_proxy_tr == DUTY_PROXY
    q = _to(engine, _start(), "cp_rest_20min").question
    assert q["confirm_tr"] == DUTY
    assert q["told"]["value"] == "yes" and q["told"]["part"] == "duration"
    assert q["text_tr"] == item.text_tr  # the signed question is unchanged


def test_the_relatives_and_the_translated_checks(engine: SessionEngine) -> None:
    assert _to(engine, _start(informant="proxy"), "cp_rest_20min").question["confirm_tr"] == DUTY_PROXY
    starts = {
        "en": "You said your chest pain lasted more than twenty minutes.",
        "ar": "ذكرتم أن ألم الصدر استمر أكثر من عشرين دقيقة.",
        "ru": "Вы сказали, что боль в груди длилась больше двадцати минут.",
    }
    for language, start in starts.items():
        q = _to(engine, _start(language=language), "cp_rest_20min").question
        assert q["confirm_tr"].startswith(start), (language, q["confirm_tr"])


def test_a_whole_told_fact_keeps_the_signed_check(engine: SessionEngine, repo: PackRegistry) -> None:
    q = _to(engine, _start(part=None), "cp_rest_20min").question
    assert q["confirm_tr"] == repo.pack("kardiyoloji").items["cp_rest_20min"].text_told_tr


def test_a_part_without_its_wording_asks_the_signed_question(engine: SessionEngine) -> None:
    # Never the whole-item check ("…: Evet. Doğru mu?") for a fact that told only a part.
    q = _to(engine, _start(item="cp_cold_sweat"), "cp_cold_sweat").question
    assert q["confirm_tr"] is None


def test_a_later_whole_telling_drops_the_part(engine: SessionEngine, repo: PackRegistry) -> None:
    log = _start(turns=2)
    log.add("narrative_submitted", text_ref="t2", source="typed", max_turns=2, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t2",
        source="typed",
        facts=[
            {"fact_id": "s2", "item_id": "cp_rest_20min", "value": "yes", "spans": [{"start": 0, "end": 9}]}
        ],
    )
    q = _to(engine, log, "cp_rest_20min").question
    assert q["confirm_tr"] == repo.pack("kardiyoloji").items["cp_rest_20min"].text_told_tr


# --------------------------------------------------------------------------- the answers (told 30 minutes)


def _answer(engine: SessionEngine, value: str) -> tuple[Any, list[str]]:
    log = _start()
    _to(engine, log, "cp_rest_20min")
    log.answer("cp_rest_20min", value)
    state = engine.replay(log.events)
    after: list[str] = []
    for _ in range(8):
        q = state.question
        if q is None:
            break
        after.append(q["item_id"])
        log.answer(q["item_id"], "no")
        state = engine.replay(log.events)
    return state, after


def test_evet_is_red(engine: SessionEngine) -> None:
    state, _ = _answer(engine, "yes")
    assert state.answers["cp_rest_20min"]["value"] == "yes"
    assert "r_cp_rest_20min" in state.triage["rules_fired"]


def test_hayir_is_a_no_and_the_chest_red_flags_are_still_asked(engine: SessionEngine) -> None:
    state, after = _answer(engine, "no")
    assert state.answers["cp_rest_20min"]["value"] == "no"
    assert "r_cp_rest_20min" not in state.triage["rules_fired"]
    asked = set(after)
    assert {"cp_breathless", "cp_crescendo", "syncope"} <= asked, after


def test_bilmiyorum_is_recorded_unknown(engine: SessionEngine) -> None:
    # Today an unknown rest flag is the staff line «Yanıtlanmadı: …» (y_red_flag_unknown), not RED. C-MED
    # asked for RED here; that is a new red rule waiting for the owner's sign-off (not in revision 44).
    state, _ = _answer(engine, "unknown")
    assert state.answers["cp_rest_20min"]["value"] == "unknown"
    assert "y_red_flag_unknown" in state.triage["rules_fired"]
    assert "r_cp_rest_20min" not in state.triage["rules_fired"]


@pytest.mark.parametrize(
    ("story", "part"),
    [
        ("Yatarken değil, yürürken de değil; yarım saattir göğsüm ağrıyor.", "duration"),
        ("Yatarken başladı, yarım saattir göğsüm ağrıyor.", None),
    ],
)
def test_a_denied_rest_word_says_no_rest(story: str, part: str | None) -> None:
    # Verifier defect 4: "yatarken değil" is no rest; the check asks it.
    start = story.index("yarım")
    assert told_part("cp_rest_20min", "yes", story, start, start + 10) == part
