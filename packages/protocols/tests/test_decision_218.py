"""Decision 218 (owner signed the wording and the rule 2026-12-26; C-MED gate): new exertional chest pain is
RED in kardiyoloji. Exertional and begun today, yesterday or a few days ago: RED. Begun weeks ago: two T0
follow-ups (under two weeks? still in the last days?); RED when EACH is «Evet» or «Bilmiyorum» (owner's
reading A); a «Hayır» to either is not RED by 218. Begun months ago is not."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_exertion_20min import _ids, _log, _run

from onvizit_protocols import PackRegistry, SessionEngine

LT2 = "cp_exertion_lt2wk"
ONGOING = "cp_exertion_ongoing"
NEW, RECENT = "r_cp_exertion_new", "r_cp_exertion_recent"


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _visit(engine: SessionEngine, **given: Any) -> tuple[Any, list[str]]:
    state, asked = _run(engine, _log(), {"chest_pain_present": "yes", **given}, limit=80)
    return state, _ids(asked)


def test_the_items_are_as_signed(engine: SessionEngine) -> None:
    pack = engine.registry.pack("kardiyoloji")
    a, b = pack.items[LT2], pack.items[ONGOING]
    assert (a.text_tr, a.text_proxy_tr, a.label_tr) == (
        "Bu ağrı başlayalı iki haftadan az mı oldu?",
        "Hastanın bu ağrısı başlayalı iki haftadan az mı oldu?",
        "Efor ağrısı iki haftadan kısa süredir",
    )
    assert (b.text_tr, b.text_proxy_tr, b.label_tr) == (
        "Bu ağrı son günlerde de oluyor mu?",
        "Hastanın bu ağrısı son günlerde de oluyor mu?",
        "Efor ağrısı son günlerde de oluyor",
    )
    assert a.tier == b.tier == "T0" and not a.allow_skip and not b.allow_skip


@pytest.mark.parametrize("onset", ["today", "yesterday", "few_days"])
@pytest.mark.parametrize("trigger", ["exertion", "both"])
def test_exertional_and_new_is_red(engine: SessionEngine, onset: str, trigger: str) -> None:
    state, asked = _visit(engine, cp_trigger=trigger, onset=onset)
    assert NEW in state.triage["rules_fired"] and state.triage["level"] == "RED"
    assert LT2 not in asked and ONGOING not in asked


def test_weeks_under_two_weeks_and_ongoing_is_red(engine: SessionEngine) -> None:
    state, asked = _visit(engine, cp_trigger="exertion", onset="weeks", **{LT2: "yes", ONGOING: "yes"})
    assert asked.index(LT2) < asked.index(ONGOING)
    assert RECENT in state.triage["rules_fired"] and state.triage["level"] == "RED"


#: Owner decision on 218 (reading A, 2026-12-26): RED only when EACH follow-up is «Evet» or «Bilmiyorum».
READING_A = [
    (lt2, ongoing, lt2 != "no" and ongoing != "no")
    for lt2 in ("yes", "no", "unknown")
    for ongoing in ("yes", "no", "unknown")
]


@pytest.mark.parametrize("onset", ["weeks", "unknown"])
@pytest.mark.parametrize(("lt2", "ongoing", "red"), READING_A)
def test_owner_reading_a_all_nine_answer_combinations(
    engine: SessionEngine, onset: str, lt2: str, ongoing: str, red: bool
) -> None:
    """Each «Evet» or «Bilmiyorum» → RED by r_cp_exertion_recent; a «Hayır» to either → not RED by 218."""
    state, asked = _visit(engine, cp_trigger="exertion", onset=onset, **{LT2: lt2, ONGOING: ongoing})
    assert LT2 in asked and ONGOING in asked
    fired = state.triage["rules_fired"]
    assert NEW not in fired
    assert (RECENT in fired) is red, (lt2, ongoing, fired)
    if red:
        assert state.triage["level"] == "RED"


def test_reading_a_covers_exactly_nine_combinations_four_red() -> None:
    assert len(READING_A) == 9 and sum(r for *_, r in READING_A) == 4


def test_months_asks_neither_and_is_not_red_by_218(engine: SessionEngine) -> None:
    state, asked = _visit(engine, cp_trigger="exertion", onset="months")
    assert LT2 not in asked and ONGOING not in asked
    assert not {NEW, RECENT} & set(state.triage["rules_fired"])


@pytest.mark.parametrize("ongoing", ["yes", "unknown"])
@pytest.mark.parametrize("lt2", ["yes", "unknown"])
@pytest.mark.parametrize("trigger", ["exertion", "both"])
def test_cmed_unknown_onset_with_each_follow_up_evet_or_bilmiyorum_gives_s_red_cardiac(
    engine: SessionEngine, trigger: str, lt2: str, ongoing: str
) -> None:
    """C-MED gate: exertional chest pain, onset «Bilmiyorum», Q1 and Q2 each Evet/Bilmiyorum → RED card."""
    rule = next(r for r in engine.registry.pack("kardiyoloji").red_rules if r.id == RECENT)
    assert rule.script_id == "s_red_cardiac"
    state, asked = _visit(engine, cp_trigger=trigger, onset="unknown", **{LT2: lt2, ONGOING: ongoing})
    assert LT2 in asked and ONGOING in asked
    assert state.triage["level"] == "RED" and RECENT in state.triage["rules_fired"]
    assert state.red is not None and state.red["script_id"] == "s_red_cardiac"


@pytest.mark.parametrize("trigger", ["exertion", "both"])
def test_cmed_birkac_ay_once_stays_non_red(engine: SessionEngine, trigger: str) -> None:
    """C-MED gate: exertional pain begun «Birkaç ay önce» (months) asks neither follow-up; not RED."""
    state, asked = _visit(engine, cp_trigger=trigger, onset="months")
    assert LT2 not in asked and ONGOING not in asked
    assert not {NEW, RECENT} & set(state.triage["rules_fired"])
    assert state.triage["level"] != "RED" and state.red is None


@pytest.mark.parametrize("trigger", ["rest", "other"])
def test_rest_only_today_is_not_red_by_218(engine: SessionEngine, trigger: str) -> None:
    state, asked = _visit(engine, cp_trigger=trigger, onset="today")
    assert not {NEW, RECENT} & set(state.triage["rules_fired"])
    assert LT2 not in asked and ONGOING not in asked


def test_the_follow_ups_come_before_the_history(engine: SessionEngine) -> None:
    _, asked = _visit(engine, cp_trigger="exertion", onset="weeks")
    k = asked.index(ONGOING)
    opened = max(asked.index("onset"), asked.index("cp_trigger"))
    for later in ("allergies", "current_medicines", "heart_history", "smoking"):
        if later in asked and asked.index(later) > opened:
            assert asked.index(later) > k, (later, asked)


@pytest.mark.parametrize("twenty", ["yes", "no"])
def test_it_fits_with_the_20_minute_question(engine: SessionEngine, twenty: str) -> None:
    """Exertional, begun weeks ago: the 20-minute red flag and the 218 follow-ups live side by side; a ≥20
    minute pain is RED by its own rule, and the follow-ups decide the rest."""
    state, asked = _visit(
        engine, cp_trigger="exertion", onset="weeks", cp_exertion_20min=twenty, **{LT2: "yes", ONGOING: "yes"}
    )
    assert "cp_exertion_20min" in asked
    fired = state.triage["rules_fired"]
    assert state.triage["level"] == "RED"
    assert ("r_cp_exertion_20min" in fired) is (twenty == "yes")
    if twenty == "no":
        assert {LT2, ONGOING} <= set(asked) and RECENT in fired


def _told(item_id: str, value: Any, k: int) -> dict[str, Any]:
    return {"fact_id": f"s{k}", "item_id": item_id, "value": value, "spans": [{"start": k, "end": k + 1}]}


def test_the_demo_59f_shape_is_red(engine: SessionEngine) -> None:
    """Demo 12-24 59f (synthetic, same shape; no demo data here): a story of chest pressure on the stairs for
    two days that goes with rest was "complete" non-red. The told facts are checked and it is RED now."""
    told = [
        _told("chest_pain_present", "yes", 1),
        _told("cp_trigger", "exertion", 2),
        _told("onset", "few_days", 3),
        _told("cp_relief_rest", "yes", 4),
    ]
    state, asked = _run(engine, _log(facts=told), {}, limit=80)
    assert {"cp_trigger", "onset"} <= {q["item_id"] for q in asked} | set(state.answers)
    assert (
        state.answers["cp_trigger"]["value"] == "exertion" and state.answers["onset"]["value"] == "few_days"
    )
    assert NEW in state.triage["rules_fired"] and state.triage["level"] == "RED"


# C-MED rulings on revision 48 (2026-12-26).


@pytest.mark.parametrize("trigger", ["exertion", "both"])
def test_cmed_a_unknown_onset_asks_the_pair_and_is_not_red_by_itself(
    engine: SessionEngine, trigger: str
) -> None:
    state, asked = _visit(engine, cp_trigger=trigger, onset="unknown", **{LT2: "no", ONGOING: "no"})
    assert LT2 in asked and ONGOING in asked
    assert not {NEW, RECENT} & set(state.triage["rules_fired"])


def test_decision_217_the_questions_keep_coming_after_the_218_red(engine: SessionEngine) -> None:
    """Decision 217: after RED the full question flow continues (flow 2): the 20-minute red flag and the rest
    of the interview are still asked after r_cp_exertion_new is recorded, up to the end of the questions."""
    from test_flow_v2 import start

    state, raw = _run(
        engine,
        start("kardiyoloji", age_years=58, sex="erkek"),
        {"chest_pain_present": "yes", "cp_trigger": "exertion", "onset": "today"},
        limit=80,
    )
    asked = _ids(raw)
    assert state.flow == 2 and NEW in [m["rule_id"] for m in state.red_marks]
    red_at = max(asked.index("cp_trigger"), asked.index("onset"))
    later = set(asked[red_at + 1 :])
    # Flow 2 asks the allergies and medicines early; the rest of the interview still follows the RED.
    assert "cp_exertion_20min" in later and len(later) >= 5, asked
    assert {"allergies", "current_medicines"} <= set(asked), asked
    assert state.screen != "question"


@pytest.mark.parametrize("item_id", [LT2, ONGOING])
def test_cmed_b_an_unread_edit_never_leaves_a_follow_up_no_standing(
    engine: SessionEngine, item_id: str
) -> None:
    """C-MED ruling (b): the follow-ups are RED inputs, so their review edits get the red flags' protection:
    an edit the reader abstains on lifts a recorded «Hayır» to unknown (the 218 rule then decides)."""
    from onvizit_protocols.answer_support import item_terms
    from onvizit_protocols.edit_reading import EDIT_PROTECTED_RED_INPUTS, read_yes_no_edit
    from onvizit_protocols.understand import understand

    assert item_id in EDIT_PROTECTED_RED_INPUTS
    terms = item_terms(engine.registry.pack("kardiyoloji"), item_id)
    assert terms.red_flag  # C-MED P3: read as carefully as a red flag (no red flag in the pack)
    assert not engine.registry.pack("kardiyoloji").items[item_id].red_flag
    text = "eşim öyle diyor"
    assert understand(terms, text).abstain is not None
    edit = read_yes_no_edit(terms, text, previous="no")
    assert (edit.value, edit.noted) == ("unknown", True)
    assert read_yes_no_edit(terms, "evet", previous="no").value == "yes"


@pytest.mark.parametrize(
    ("item_id", "text"),
    [(i, t) for i in (LT2, ONGOING) for t in ("hayır galiba", "galiba hayır", "hayır sanki")],
)
def test_cmed_p3_a_hedged_no_to_a_follow_up_is_bilmiyorum(
    engine: SessionEngine, item_id: str, text: str
) -> None:
    """C-MED ruling P3: the follow-ups are read as carefully as a red flag; a hedged «hayır» is «Bilmiyorum»
    (the same result as on the red flag cp_exertion_20min), live and as an edit of a recorded «Hayır»."""
    from onvizit_protocols.answer_support import item_terms
    from onvizit_protocols.edit_reading import read_yes_no_edit
    from onvizit_protocols.understand import understand

    pack = engine.registry.pack("kardiyoloji")
    terms, flag = item_terms(pack, item_id), item_terms(pack, "cp_exertion_20min")
    assert terms.red_flag
    got = [c.value for c in understand(terms, text).candidates]
    assert got == [c.value for c in understand(flag, text).candidates]  # same reader, same result
    assert (
        read_yes_no_edit(terms, text, previous="no").value
        == read_yes_no_edit(flag, text, previous="no").value
    )
    if "galiba" in text:
        assert "no" not in got and read_yes_no_edit(terms, text, previous="no").value == "unknown"
    assert read_yes_no_edit(terms, "hayır", previous="yes").value == "no"  # a clear «Hayır» is a correction


# ----------------------------------- C-MED on reading A: a hedged «hayır» and a skipped follow-up, 2026-12-26


@pytest.mark.parametrize("hedged", ["lt2", "ongoing"])
def test_reading_a_a_hedged_hayir_galiba_reads_bilmiyorum_and_is_red(
    engine: SessionEngine, hedged: str
) -> None:
    """P3: «hayır galiba» to Q1 or Q2 reads «Bilmiyorum», so with the other «Evet» it is RED by reading A."""
    from onvizit_protocols.answer_support import item_terms
    from onvizit_protocols.understand import understand

    item = LT2 if hedged == "lt2" else ONGOING
    got = [
        c.value
        for c in understand(item_terms(engine.registry.pack("kardiyoloji"), item), "hayır galiba").candidates
    ]
    assert got == ["unknown"], got
    answers = {LT2: "yes", ONGOING: "yes", item: got[0]}
    state, _ = _visit(engine, cp_trigger="exertion", onset="weeks", **answers)
    assert RECENT in state.triage["rules_fired"] and state.triage["level"] == "RED"


@pytest.mark.parametrize("item", [LT2, ONGOING])
def test_reading_a_a_follow_up_cannot_be_skipped(engine: SessionEngine, item: str) -> None:
    """Both are T0 without a skip: a skip is refused and the question is asked again."""
    from test_exertion_20min import _skip_refused

    _skip_refused(
        engine, item, {"chest_pain_present": "yes", "cp_trigger": "exertion", "onset": "weeks", LT2: "yes"}
    )


def test_reading_a_an_unanswered_follow_up_is_empty_not_red_by_218(engine: SessionEngine) -> None:
    """Decision 221: a follow-up left unanswered when the visit ends is empty, not RED by 218."""
    log = _log()
    state = engine.replay(log.events)
    given = {"chest_pain_present": "yes", "cp_trigger": "exertion", "onset": "weeks", LT2: "yes"}
    for _ in range(40):
        q = state.question
        assert q is not None
        if q["item_id"] == ONGOING:
            break
        log.answer(q["item_id"], given[q["item_id"]] if q["item_id"] in given else _first(engine, q))
        state = engine.replay(log.events)
    assert ONGOING not in state.answers and RECENT not in state.triage["rules_fired"]


def _first(engine: SessionEngine, q: dict[str, Any]) -> Any:
    from test_exertion_20min import _value

    return _value(engine, q, {})
