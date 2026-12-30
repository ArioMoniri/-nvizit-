"""C-SIM verify-5 finding 12 (#271 comment 8034890471), C-MED ruling (c), pack revision 46 (sign-off pending).

A woman answers «Hayır» to the pregnancy question and a later reply states a pregnancy («Hamileyim, 26
haftalığım» to the last-period question). The pregnancy question is put once again, at once, as a check of
what was said: «Evet» opens the obstetric red flags and the told week's own check; «Bilmiyorum» opens the
obstetric red flags; «Hayır» keeps «no». Once per visit. The staff line keeps the
patient's words whatever the answer.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine

SAID = "Hamileyim, 26 haftalığım"
#: C-MED (gate of e712bc1ff): the staff line the API joins for a second statement.
JOINED = f'1. kez: "{SAID}"; 2. kez: "{SAID}"'
RESTATED = "Hamile olduğunuzu söylediniz. Şu anda hamile misiniz?"
RESTATED_PROXY = "Hastanın hamile olduğunu söylediniz. Hasta şu anda hamile mi?"
OBSTETRIC = (
    "preg_vaginal_bleeding",
    "preg_severe_abdominal_pain",
    "preg_reduced_movements",
    "preg_fluid_leak",
)
PREECLAMPSIA = "r_obs_preeclampsia_headache_vision"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _default(repo: PackRegistry, item_id: str) -> Any:
    item = repo.pack("kadin_dogum").items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "metin"


def _stated(
    log: Log, n: int, weeks: int | None, staff: str = "pregnancy_stated_later", words: str = SAID
) -> None:
    """The reply to the question on screen states a pregnancy (as the API sends it: ``told_part``
    "restated", the staff line as ``related``, the words joined for a later statement) and, if told, the
    week."""
    facts: list[dict[str, Any]] = [
        {
            "fact_id": f"p{n}",
            "item_id": "pregnancy",
            "value": "yes",
            "told_part": "restated",
            "spans": [{"start": 0, "end": 10}],
            "related": [{"item_id": staff, "value": words}],
        }
    ]
    if weeks is not None:
        facts.append(
            {
                "fact_id": f"w{n}",
                "item_id": "gestation_weeks",
                "value": weeks,
                "spans": [{"start": 11, "end": 24}],
            }
        )
    log.add("facts_extracted", text_ref=f"r{n}", source="typed", origin="reply", facts=facts)


def _visit(
    engine: SessionEngine,
    repo: PackRegistry,
    check: str,
    *,
    weeks: int | None = 26,
    sex: str = "kadin",
    age: int = 29,
    again: bool = False,
    informant: str | None = None,
    at: str | None = "lmp_days_ago",
    after: bool = False,
) -> tuple[list[tuple[str, str | None]], Any]:
    """C-SIM's visit: a headache, «Hayır» to pregnancy, the pregnancy stated at the last-period question;
    ``check`` answers the re-ask; the obstetric signs are answered «Evet». ``again``: stated again after the
    re-ask; ``at``: the question whose reply states it (None: the first one)."""
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language="tr", flow=1)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kadin_dogum")
    mark = {} if informant is None else {"informant": informant}
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600, **mark)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {
                "fact_id": "s1",
                "item_id": "headache_present",
                "value": "yes",
                "spans": [{"start": 0, "end": 4}],
            }
        ],
    )
    log.answer("sex", sex)
    log.answer("age_years", age)
    state = engine.replay(log.events)
    asked: list[tuple[str, str | None]] = []
    stated = 0
    for _ in range(90):
        q = state.question
        if state.screen != "question" or q is None:
            break
        item_id = q["item_id"]
        asked.append((item_id, q.get("confirm_tr")))
        reasked = any(i == "pregnancy" and c for i, c in asked[:-1])
        if (stated == 0 and item_id == (at or item_id)) or (
            again and stated == 1 and reasked and item_id != "pregnancy"
        ):
            stated += 1
            _stated(log, stated, weeks, *_staff(state, stated))
            state = engine.replay(log.events)
            continue
        if item_id == "pregnancy" and q.get("told"):
            value: Any = check
        elif item_id == "gestation_weeks" and q.get("told"):
            value = q["told"]["value"]
        elif item_id == "obs_severe_headache_vision":
            value = "yes"
        else:
            value = _default(repo, item_id)
        log.answer(item_id, value)
        state = engine.replay(log.events)
    if after:
        # Stated once more once the questions ended (after RED: RED is latched, nothing is asked).
        stated += 1
        _stated(log, stated, weeks, *_staff(state, stated))
        state = engine.replay(log.events)
    return asked, state


def _staff(state: Any, n: int) -> tuple[str, str]:
    """As the API chooses: the "denied, then stated" line once the pregnancy was answered or stated, else
    the "outside the gate" line; the words joined from the second statement on."""
    staff = (
        "pregnancy_stated_later"
        if "pregnancy" in state.answers or "pregnancy_stated_later" in state.answers
        else "pregnancy_stated_outside"
    )
    return staff, SAID if n == 1 else JOINED


def _after_reask(asked: list[tuple[str, str | None]]) -> list[str]:
    i = next(n for n, (item_id, confirm) in enumerate(asked) if item_id == "pregnancy" and confirm)
    return [item_id for item_id, _ in asked[i + 1 :]]


def test_p1_yes_opens_the_obstetric_flags_and_the_pre_eclampsia_red(
    engine: SessionEngine, repo: PackRegistry
) -> None:
    asked, state = _visit(engine, repo, "yes")
    i = next(n for n, (item_id, _) in enumerate(asked) if item_id == "lmp_days_ago")
    # The re-ask comes at once, before any other question.
    assert asked[i + 1] == ("pregnancy", RESTATED)
    after = _after_reask(asked)
    assert set(OBSTETRIC) <= set(after)
    # The told week is checked, never filled silently.
    assert "gestation_weeks" in after
    assert state.answers["gestation_weeks"]["value"] == 26
    assert state.answers["pregnancy"]["value"] == "yes"
    assert state.answers["pregnancy_stated_later"]["value"] == SAID
    assert PREECLAMPSIA in state.triage["rules_fired"] and state.triage["level"] == "RED"


def test_p2_no_keeps_no_and_the_staff_line(engine: SessionEngine, repo: PackRegistry) -> None:
    asked, state = _visit(engine, repo, "no")
    after = _after_reask(asked)
    assert not set(OBSTETRIC) & set(after)
    assert "obs_severe_headache_vision" not in after and "gestation_weeks" not in after
    assert state.answers["pregnancy"]["value"] == "no"
    assert state.answers["pregnancy_stated_later"]["value"] == SAID
    assert "gestation_weeks" not in state.answers
    # The week told with the statement is set aside: never checked next to a pregnancy denied (verifier).
    assert not [p for p in state.pending_confirmations if p["item_id"] == "gestation_weeks"]
    assert state.triage["level"] != "RED"
    # Asked once: the re-ask is not put a second time.
    assert sum(1 for item_id, c in asked if item_id == "pregnancy" and c) == 1


def test_p3_unknown_opens_the_obstetric_flags(engine: SessionEngine, repo: PackRegistry) -> None:
    asked, state = _visit(engine, repo, "unknown")
    after = _after_reask(asked)
    assert set(OBSTETRIC) <= set(after)
    assert "gestation_weeks" not in after and "gestation_weeks" not in state.answers
    assert state.answers["pregnancy"]["value"] == "unknown"
    assert state.answers["pregnancy_stated_later"]["value"] == SAID


@pytest.mark.parametrize("check", ["no", "yes"])
def test_p4_a_second_statement_is_never_re_asked(
    engine: SessionEngine, repo: PackRegistry, check: str
) -> None:
    asked, state = _visit(engine, repo, check, again=True)
    assert sum(1 for item_id, c in asked if item_id == "pregnancy" and c) == 1
    assert state.answers["pregnancy"]["value"] == check
    # C-MED: the staff line carries both statements (a later one can tell a new week or «ikiz»).
    assert state.answers["pregnancy_stated_later"]["value"] == JOINED


def test_p5_twelve_weeks_is_no_pre_eclampsia_red(engine: SessionEngine, repo: PackRegistry) -> None:
    _, state = _visit(engine, repo, "yes", weeks=12)
    assert state.answers["gestation_weeks"]["value"] == 12
    assert PREECLAMPSIA not in state.triage["rules_fired"]


def test_p6_a_mans_statement_goes_to_staff_and_opens_nothing(
    engine: SessionEngine, repo: PackRegistry
) -> None:
    """Owner rulings of 2026-12-26: a man is never asked the pregnancy question, its re-ask or an obstetric
    question; his words reach the staff line only."""
    asked, state = _visit(engine, repo, "yes", sex="erkek", age=29, at=None)
    assert not any(item_id == "pregnancy" for item_id, _ in asked)
    assert not set(OBSTETRIC) & {item_id for item_id, _ in asked}
    assert "pregnancy" not in state.answers and "pregnancy_stated_later" not in state.answers
    assert state.answers["pregnancy_stated_outside"]["value"] == SAID


@pytest.mark.parametrize("age", [70, 15, 17, 61])
def test_p8_a_womans_statement_opens_the_obstetric_flags_at_any_age(
    engine: SessionEngine, repo: PackRegistry, age: int
) -> None:
    """Owner ruling of 2026-12-26 (C-MED p8: a woman of 15 says «Hamileyim»): her own statement opens the
    obstetric red flags at any age, under 18 and over 60 included. It is a told fact (checked like the
    story's), never the "denied, then stated" re-ask, and never the men-only staff line."""
    asked, state = _visit(engine, repo, "yes", sex="kadin", age=age, at=None)
    assert ("pregnancy", RESTATED) not in asked
    assert set(OBSTETRIC) <= {item_id for item_id, _ in asked}
    assert state.answers["pregnancy"]["value"] == "yes"
    assert "pregnancy_stated_outside" not in state.answers


def test_p9_a_statement_after_red_keeps_its_words(engine: SessionEngine, repo: PackRegistry) -> None:
    """C-MED: after RED nothing is asked again (RED is latched), but the statement's words reach staff."""
    asked, state = _visit(engine, repo, "yes", after=True)
    assert state.triage["level"] == "RED"
    assert sum(1 for item_id, c in asked if item_id == "pregnancy" and c) == 1
    assert state.answers["pregnancy_stated_later"]["value"] == JOINED


def test_p7_the_relatives_form(engine: SessionEngine, repo: PackRegistry) -> None:
    asked, state = _visit(engine, repo, "yes", informant="proxy")
    assert ("pregnancy", RESTATED_PROXY) in asked
    assert state.answers["pregnancy"]["value"] == "yes"


def test_the_wording_is_the_reviewed_one(repo: PackRegistry) -> None:
    item = repo.pack("kadin_dogum").items["pregnancy"]
    assert item.text_told_restated_tr == RESTATED and item.text_told_restated_proxy_tr == RESTATED_PROXY
    for staff in ("pregnancy_stated_later", "pregnancy_stated_outside"):
        stated = repo.pack("kadin_dogum").items[staff]
        assert stated.staff_only and stated.derived_from == "pregnancy" and stated.kind == "free_text"


@pytest.mark.parametrize(
    ("text", "stated"),
    [
        ("Hamileyim, 26 haftalığım", True),
        ("12 haftalık gebeyim", True),
        ("hamileyim", True),
        ("Hamile değilim, 10 gün önce", False),
        ("hamile miyim bilmiyorum", False),
        ("gebelik istiyorum", False),
        ("Gebelik testim negatif", False),
        ("karnımda ağrı var", False),
        ("annem hamile", False),
        ("kızım hamile, ben değil", False),
        ("eşim gebe", False),
        ("annem de hamileyken böyleydi, ben de hamileyim", True),
    ],
)
def test_the_api_reads_a_statement_of_pregnancy(text: str, stated: bool) -> None:
    from onvizit_protocols.understand import pregnancy_stated_now

    assert pregnancy_stated_now(text) is stated


@pytest.mark.parametrize(
    ("text", "stated"),
    [
        ("hasta hamile", True),
        ("kızım hamile, 20 haftalık", True),
        ("eşim gebe", True),
        ("hamileyim ama hasta değil", False),
        ("annem de hamileyken böyleydi", False),
        ("hamile değil", False),
    ],
)
def test_a_relatives_reply_speaks_of_the_patient(text: str, stated: bool) -> None:
    """C-MED: in a relative's session «kızım hamile» is the patient's pregnancy; the relative's own
    «hamileyim» is not."""
    from onvizit_protocols.understand import pregnancy_stated_now

    assert pregnancy_stated_now(text, proxy=True) is stated


@pytest.mark.parametrize("age", [15, 17, 61, 70])
def test_cmed_a3_without_a_statement_no_pregnancy_question_outside_the_gate(
    engine: SessionEngine, repo: PackRegistry, age: int
) -> None:
    """C-MED a2/a3: the asked pregnancy question keeps its 18-60 gate; only the told statement crosses it."""
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("identity_verified", method="tc_appointment", sex="kadin", age_years=age)
    log.add("department_set", code="kadin_dogum")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=[])
    state = engine.replay(log.events)
    asked: list[str] = []
    for _ in range(200):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
        elif state.screen == "question" and state.question:
            asked.append(state.question["item_id"])
            log.answer(state.question["item_id"], _default(repo, state.question["item_id"]))
        else:
            break
        state = engine.replay(log.events)
    assert "pregnancy" not in asked, asked


@pytest.mark.parametrize("kind", ["again", "after"])
def test_a_staff_line_only_statement_is_never_refused(
    engine: SessionEngine, repo: PackRegistry, kind: str
) -> None:
    """C-MED (pregnancy API tests on d69d20c81): a later statement (``restated_once``) and one after RED
    (``after_red``) keep their staff line and are never a refused fact, since the API stores only the facts
    the engine keeps (``_admitted_facts``); no question is put again, and the triage is the visit's without
    it."""
    asked, state = _visit(engine, repo, "yes", **{kind: True})
    _, plain = _visit(engine, repo, "yes")
    assert state.answers["pregnancy_stated_later"]["value"] == JOINED
    assert not [r for r in state.rejected_events if r.get("reason") in {"restated_once", "after_red"}]
    assert sum(1 for item_id, c in asked if item_id == "pregnancy" and c) == 1  # the one re-ask only
    assert state.triage["level"] == plain.triage["level"]
    assert (state.question or {}).get("item_id") == (plain.question or {}).get("item_id")
    assert not [f for f in state.pending_confirmations if f["item_id"] == "pregnancy"]


def test_a_first_statement_after_red_takes_the_after_red_branch(
    engine: SessionEngine, repo: PackRegistry
) -> None:
    """C-MED (pregnancy API tests on d69d20c81, the ``after_red`` branch on its own): «Hayır» to the
    pregnancy, RED from the end-check edit of a red flag (kadin_dogum asks its headache flags before the
    pregnancy), then the first statement. The line is kept, nothing is refused, nothing is asked, RED stays
    the same RED, and no pregnancy fact waits for the end check."""
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language="tr", flow=1)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kadin_dogum")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {
                "fact_id": "s1",
                "item_id": "headache_present",
                "value": "yes",
                "spans": [{"start": 0, "end": 4}],
            }
        ],
    )
    log.answer("sex", "kadin")
    log.answer("age_years", 29)
    state = engine.replay(log.events)
    for _ in range(90):
        q = state.question
        if state.screen != "question" or q is None:
            break
        log.answer(q["item_id"], "no" if q["item_id"] == "pregnancy" else _default(repo, q["item_id"]))
        state = engine.replay(log.events)
    assert state.answers["pregnancy"]["value"] == "no" and state.red is None
    log.add("summary_edited", item_id="ha_thunderclap", value="yes")
    state = engine.replay(log.events)
    assert state.red is not None
    before = (state.red, state.triage["level"], state.screen, (state.question or {}).get("item_id"))
    _stated(log, 1, None, "pregnancy_stated_later", SAID)
    after = engine.replay(log.events)
    assert after.answers["pregnancy_stated_later"]["value"] == SAID
    assert after.answers["pregnancy"]["value"] == "no"  # not taken back after RED
    assert not after.rejected_events[len(state.rejected_events) :]
    assert (after.red, after.triage["level"], after.screen, (after.question or {}).get("item_id")) == before
    assert not [f for f in after.pending_confirmations if f["item_id"] == "pregnancy"]
