"""Pack revision 20 (2026-12-19), the code the approved items need
(docs/review/clinical-signoff-r20-2026-12-19.md):

* item 4: "N saatte bir" is counted over 24 hours, so "2 saatte bir" is 84 a week, the signed threshold;
* item 5: the ortopedi RED core asks the signed weight-bearing question after the head-injury slots;
* item 6: the open closing question is asked once, as the last RED-core question, when the event names it;
* item 7: in a relative's session (``narrative_submitted.informant``) every item that has a signed
  third-person wording is asked with it;
* C1 of sim review r23: an alert row that names no red flag and no RED-rule input is rejected.

The signed content itself is pinned in test_signoff_r20.py. Older logs carry none of the new fields and
replay as they were (P15)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml
from eventlog import Log
from test_r9_reader import REG
from test_r22_reader import RELIEVER, read
from test_r22_story import told_story
from test_signoff_r19 import PROXY
from test_signoff_r33 import NEW_YES_NO as R33_NEW_YES_NO

from onvizit_protocols import SessionEngine, onset_subject
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.decision_model import (
    STORY_CLOSE_ONLY_ROWS,
    load_tables,
    parse_table,
    validate_table,
)
from onvizit_protocols.frontier import red_rule_inputs
from onvizit_protocols.red_core import (
    RED_CORE_AFTER_FOLLOW_UP_SLOTS,
    RED_CORE_CLOSING_ITEM,
    RED_CORE_DEPARTMENT_SLOTS,
    RED_CORE_FOLLOW_UP_SLOTS,
    RED_CORE_MAX_QUESTIONS,
    RED_CORE_ONLY_ITEMS,
    red_core_closing,
    red_core_flag_slots,
    red_core_plan,
    red_core_told_open,
)
from onvizit_protocols.staff_lines import staff_lines_tr
from onvizit_protocols.triage import evaluate

ENGINE = SessionEngine(REG)
DECISION = Path(__file__).resolve().parents[3] / "content" / "decision"
N = "needs_check"
CLOSING = "Eklemek istediğiniz başka bir şey var mı?"
CLOSING_PROXY = "Hasta hakkında eklemek istediğiniz başka bir şey var mı?"
HIP_LINE = "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"
CORE_VALUES: dict[str, Any] = {
    "age_years": 70,
    "sex": "kadin",
    "cannot_bear_weight": "hic",
    "red_core_anything_else": "atesi var gibi, cisi de az",
}
#: Answers that make the dahiliye core use its whole question limit (the two lists open).
FULL = {
    "allergies": "yes",
    "allergy_list": "penisilin",
    "current_medicines": "yes",
    "medicine_list": "aspirin",
}


def _core(log: Log, values: dict[str, Any] | None = None) -> list[str]:
    """Answer the RED core to its end; the items asked, in order."""
    values = {**CORE_VALUES, **(values or {})}
    asked = []
    for _ in range(14):
        state = ENGINE.replay(log.events)
        if state.screen != "red_core":
            break
        item = state.question["item_id"]
        asked.append(item)
        log.answer(item, values.get(item, "no"), chosen_by="red_core")
    return asked


def _started(pack: Any, plan: list[list[str]], **more: Any) -> dict[str, Any]:
    return {
        "slots": plan,
        "max_questions": RED_CORE_MAX_QUESTIONS,
        "flag_slots": red_core_flag_slots(pack, plan),
        **more,
    }


# --------------------------------------------------------------------------- item 4


@pytest.mark.parametrize(
    ("text", "count"),
    [("2 saatte bir", 84), ("2 saatte bi cekiyorum", 84), ("3 saatte bir", 56), ("4 saatte bir", 42)],
)
def test_item_4_the_reader_counts_every_n_hours_over_24_hours(text: str, count: int) -> None:
    assert read(RELIEVER, text)[0] == (count, N)


@pytest.mark.parametrize(
    ("story", "count"),
    [
        (["astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum"], 84),  # round-23 P3, as typed
        (["ventolini 3 saatte bir sikiyorum"], 56),
        (["ventolini 2 saatte bir, gunde 10 kere falan sikiyorum"], 84),  # the higher of the two
    ],
)
def test_item_4_the_story_counts_every_n_hours_over_24_hours(story: list[str], count: int) -> None:
    assert told_story("gogus_hastaliklari", story, pediatric=False).get("reliever_per_week") == count


def test_item_4_a_rate_beyond_the_items_bound_is_still_asked() -> None:
    told = told_story("gogus_hastaliklari", ["ventolini saatte bir sikiyorum"], pediatric=False)
    assert told.get("reliever_per_week") is None  # 168 a week: above the item's maximum, never guessed
    assert read(RELIEVER, "her saat")[0][0] == REG.pack("gogus_hastaliklari").items["reliever_per_week"].max


def test_item_4_two_hourly_with_a_failing_reliever_and_no_night_waking_is_red() -> None:
    """Round-23 P3 (M2): "2 saatte bir", "sprey pek ise yaramiyo artik", no night waking. The count the
    booth reads meets the signed 84, which is unchanged."""
    pack = REG.pack("gogus_hastaliklari")
    count = read(RELIEVER, "2 saatte bir")[0][0]
    answers = {"reliever_failing": "yes", "night_waking_per_week": 0, "reliever_per_week": count}
    result = evaluate(pack, answers)
    assert result.level == "RED" and "r_reliever_failing_severe" in result.rules_fired
    three_hourly = {**answers, "reliever_per_week": read(RELIEVER, "3 saatte bir")[0][0]}
    assert evaluate(pack, three_hourly).level != "RED"


# --------------------------------------------------------------------------- item 5


def _red_after_fall(*, head_strike: bool, **started: Any) -> Log:
    pack = REG.pack("ortopedi")
    log = Log().start("ortopedi")
    log.answer("recent_injury", "yes")
    if head_strike:
        log.answer("fall_head_strike", "yes")
        log.answer("current_medicines", "yes").answer("medicine_list", "coumadin")
    log.answer("severe_bleeding", "yes")
    plan = red_core_plan(pack, follow_ups=True)
    log.add("red_core_started", **_started(pack, plan, **started))
    return log


def test_item_5_the_weight_bearing_slot_follows_the_head_injury_slots() -> None:
    pack = REG.pack("ortopedi")
    assert RED_CORE_AFTER_FOLLOW_UP_SLOTS == {"ortopedi": (("cannot_bear_weight",),)}
    head = [list(s) for s in RED_CORE_FOLLOW_UP_SLOTS["ortopedi"]]
    plan = red_core_plan(pack, follow_ups=True)
    assert plan[:6] == [["age_years"], ["sex"], *head, ["cannot_bear_weight"]], plan
    # Without the follow-ups the signed slot still follows age and sex.
    assert red_core_plan(pack)[:3] == [["age_years"], ["sex"], ["cannot_bear_weight"]]
    # A signed question, asked with its signed text; not a red flag, so no event has to name it.
    assert not pack.items["cannot_bear_weight"].red_flag
    assert "cannot_bear_weight" not in red_core_flag_slots(pack, plan)
    # No other department has the slot, and the earlier department slots are as they were.
    assert set(RED_CORE_DEPARTMENT_SLOTS) == {"gastroenteroloji", "kardiyoloji"}
    assert all(
        ["cannot_bear_weight"] not in red_core_plan(REG.pack(d.code))
        for d in REG.departments()
        if d.code != "ortopedi"
    )


def test_item_5_round_23_p2_the_core_asks_weight_bearing_and_the_hip_line_shows() -> None:
    """P2: a fall with a head strike on a blood thinner (medicines answered before RED), hip pain, cannot
    stand on it. The core: age, sex, the three head-injury flags, then weight bearing: six questions."""
    log = _red_after_fall(head_strike=True)
    asked = _core(log)
    assert asked == [
        "age_years",
        "sex",
        "head_injury_vomiting",
        "head_injury_loc",
        "head_injury_drowsy",
        "cannot_bear_weight",
    ], asked
    state = ENGINE.replay(log.events)
    assert state.answers["cannot_bear_weight"]["value"] == "hic"
    assert state.triage["level"] == "RED"
    answers = {k: v["value"] for k, v in state.answers.items()} | {"pain_sites": ["sag_kalca"]}
    assert HIP_LINE in staff_lines_tr(REG.pack("ortopedi"), answers)


def test_item_5_without_a_head_strike_weight_bearing_comes_right_after_sex() -> None:
    asked = _core(_red_after_fall(head_strike=False))
    assert asked[:3] == ["age_years", "sex", "cannot_bear_weight"], asked


@pytest.mark.parametrize(
    "told",
    [
        {"fact_id": "f1", "item_id": "recent_injury", "value": "yes", "spans": []},  # the fall, told
        {"fact_id": "f1", "item_id": "cannot_bear_weight", "value": "hic", "spans": []},  # round-23 P2
    ],
)
def test_item_5_a_told_injury_or_told_weight_bearing_opens_the_slot_when_the_event_names_it(
    told: dict[str, Any],
) -> None:
    """A RED reached from the story has the fall told, not yet checked (P2: "ustune hic basamiyorum").
    The slot opens on it when the event names the slot; an older log names none and replays as it was."""
    pack = REG.pack("ortopedi")
    plan = red_core_plan(pack, follow_ups=True)
    assert red_core_told_open(pack, plan) == ["cannot_bear_weight"]
    assert red_core_told_open(REG.pack("dahiliye"), red_core_plan(REG.pack("dahiliye"))) == []

    def log(**started: Any) -> Log:
        out = Log()
        out.add("session_started", department_booked="ortopedi", language="tr")
        out.add("consent_given", scopes=["care"], terms_version="v1")
        out.add("department_set", code="ortopedi")
        out.add("narrative_submitted", text_ref="t1", source="typed")
        out.add("facts_extracted", facts=[told], yellow_review=[])
        out.answer("severe_bleeding", "yes")
        out.add("red_core_started", **_started(pack, plan, **started))
        return out

    named = log(told_open_slots=red_core_told_open(pack, plan))
    assert _core(named)[:3] == ["age_years", "sex", "cannot_bear_weight"]
    state = ENGINE.replay(named.events)
    # The patient's own answer in the core is what is recorded (P2); RED stays.
    assert state.answers["cannot_bear_weight"]["value"] == "hic" and state.triage["level"] == "RED"
    assert "cannot_bear_weight" not in _core(log())
    # A red flag is never opened this way, whatever the event names.
    flags = log(told_open_slots=["head_injury_vomiting", "cannot_bear_weight", "no_such_item"])
    assert not [i for i in _core(flags) if i.startswith("head_injury")]


def test_item_5_no_weight_bearing_question_without_an_injury() -> None:
    pack = REG.pack("ortopedi")
    log = Log().start("ortopedi").answer("severe_bleeding", "yes")
    log.add("red_core_started", **_started(pack, red_core_plan(pack, follow_ups=True)))
    assert "cannot_bear_weight" not in _core(log)


# --------------------------------------------------------------------------- item 6


def _red(dept: str = "dahiliye", **started: Any) -> Log:
    pack = REG.pack(dept)
    log = Log().start(dept).answer("severe_bleeding", "yes")
    log.add("red_core_started", **_started(pack, red_core_plan(pack, follow_ups=True), **started))
    return log


def test_item_6_the_closing_item_is_the_signed_one_in_every_department() -> None:
    assert RED_CORE_CLOSING_ITEM == "red_core_anything_else" and RED_CORE_CLOSING_ITEM in RED_CORE_ONLY_ITEMS
    without = set()
    for d in REG.departments():
        pack = REG.pack(d.code)
        if RED_CORE_CLOSING_ITEM not in pack.items:
            without.add(d.code)
            assert red_core_closing(pack) is None
            continue
        assert red_core_closing(pack) == RED_CORE_CLOSING_ITEM, d.code
        assert [RED_CORE_CLOSING_ITEM] not in red_core_plan(pack, follow_ups=True), d.code  # never a slot
    # The item is signed in the common pack; the children's pack has had its own since pack revision 31
    # (decision 134, R3.2: the signed relative's line; test_signoff_r31).
    assert without == set()


def test_item_6_asked_once_as_the_last_core_question_inside_the_six() -> None:
    """As approved: the last slot of the RED core. It counts against the six questions like every core
    question; a seventh question was not approved (review of the build)."""
    log = _red(closing_item=RED_CORE_CLOSING_ITEM)
    asked = _core(log)
    # The slots done below the limit: the closing question is the last, once.
    assert asked == [*_core(_red()), RED_CORE_CLOSING_ITEM], asked
    assert asked.count(RED_CORE_CLOSING_ITEM) == 1 and len(asked) <= RED_CORE_MAX_QUESTIONS, asked
    state = ENGINE.replay(log.events)
    assert state.screen == "red" and state.rejected_events == []
    assert state.answers[RED_CORE_CLOSING_ITEM]["value"] == CORE_VALUES[RED_CORE_CLOSING_ITEM]
    assert state.red_core["asked"][-1] == RED_CORE_CLOSING_ITEM and state.red_core["item_id"] is None


def test_item_6_never_a_seventh_question() -> None:
    """A core that used its six questions on the slots (the lists asked too) does not ask it."""
    full = _core(_red(closing_item=RED_CORE_CLOSING_ITEM), FULL)
    assert full == _core(_red(), FULL) and len(full) == RED_CORE_MAX_QUESTIONS, full
    assert RED_CORE_CLOSING_ITEM not in full


def test_item_6_the_question_is_the_signed_text() -> None:
    log = _red(closing_item=RED_CORE_CLOSING_ITEM)
    for _ in range(RED_CORE_MAX_QUESTIONS):
        state = ENGINE.replay(log.events)
        item = state.question["item_id"]
        if item == RED_CORE_CLOSING_ITEM:
            break
        log.answer(item, CORE_VALUES.get(item, "no"))
    q = ENGINE.replay(log.events).question
    assert (q["item_id"], q["kind"], q["text_tr"]) == (RED_CORE_CLOSING_ITEM, "free_text", CLOSING)
    assert q["clip_sha256"] == REG.pack("dahiliye").clips[f"item:{RED_CORE_CLOSING_ITEM}:text"].sha256


def test_item_6_asked_when_the_core_has_nothing_else_left() -> None:
    """Every core slot answered before RED: the closing question is the core's only question."""
    pack = REG.pack("dermatoloji")
    log = Log().start("dermatoloji")
    for item, value in [
        ("age_years", 40),
        ("sex", "erkek"),
        ("allergies", "no"),
        ("current_medicines", "no"),
    ]:
        log.answer(item, value)
    for slot in red_core_plan(pack):
        for item in slot:
            if item in ("chronic_illness", "chronic_conditions") and item in pack.items:
                log.answer(item, "no" if pack.items[item].kind == "yes_no" else [])
    log.answer("severe_bleeding", "yes")
    log.add("red_core_started", **_started(pack, red_core_plan(pack), closing_item=RED_CORE_CLOSING_ITEM))
    assert _core(log) == [RED_CORE_CLOSING_ITEM]


@pytest.mark.parametrize("reason", ["patient_stop", "staff_arrived", "time_limit"])
def test_item_6_never_asked_once_the_core_ended_early(reason: str) -> None:
    log = _red(closing_item=RED_CORE_CLOSING_ITEM)
    log.answer("age_years", 70, chosen_by="red_core")
    log.add("red_core_ended", reason=reason)
    state = ENGINE.replay(log.events)
    assert state.screen == "red" and state.red_core["item_id"] is None


def test_item_6_a_log_that_names_no_closing_item_replays_as_it_was() -> None:
    asked = _core(_red(), FULL)
    assert RED_CORE_CLOSING_ITEM not in asked and len(asked) == RED_CORE_MAX_QUESTIONS


@pytest.mark.parametrize("named", ["severe_bleeding", "age_years", "no_such_item", "on_blood_thinner"])
def test_item_6_only_a_core_only_item_can_close_the_core(named: str) -> None:
    """The event cannot make any other item (a red flag, a derived marker) the closing question."""
    assert _core(_red(closing_item=named), FULL) == _core(_red(), FULL)
    assert _core(_red(closing_item=named)) == _core(_red())


def test_item_6_no_rule_trigger_or_staff_line_reads_the_reply() -> None:
    for d in REG.departments():
        raw = yaml.safe_dump(REG.pack(d.code).model_dump() if hasattr(REG.pack(d.code), "model_dump") else {})
        assert RED_CORE_CLOSING_ITEM not in raw
        pack = REG.pack(d.code)
        base = {"severe_bleeding": "no"}
        said = {**base, RED_CORE_CLOSING_ITEM: "gogsum agriyor, nefes alamiyorum, kan kusuyorum"}
        assert evaluate(pack, said).rules_fired == evaluate(pack, base).rules_fired, d.code
        assert staff_lines_tr(pack, said) == staff_lines_tr(pack, base), d.code


# --------------------------------------------------------------------------- item 7


def _proxy_log(dept: str, informant: str | None = "proxy") -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    mark = {} if informant is None else {"informant": informant}
    log.add("narrative_submitted", text_ref="narr-1", source="typed", **mark)
    log.add("facts_extracted", facts=[], yellow_review=[])
    return log


@pytest.mark.parametrize(
    ("dept", "item_id", "text"), [*PROXY, ("common", "red_core_anything_else", CLOSING_PROXY)]
)
def test_item_7_a_relatives_session_asks_the_signed_third_person_wording(
    dept: str, item_id: str, text: str
) -> None:
    dept = "dahiliye" if dept == "common" else dept
    pack = REG.pack(dept)
    q = ENGINE.question_for(_proxy_log(dept).events, item_id)
    assert q["text_tr"] == text == pack.items[item_id].text_proxy_tr
    assert q["clip_sha256"] == pack.clips[f"item:{item_id}:proxy"].sha256
    assert q["clarified"] is False
    # The patient's own session, and a log from before the field, keep the "siz" wording.
    for informant in ("patient", None):
        own = ENGINE.question_for(_proxy_log(dept, informant).events, item_id)
        assert own["text_tr"] == str(pack.items[item_id].text_tr) != text
        assert own["clip_sha256"] == pack.clips[f"item:{item_id}:text"].sha256


def test_item_7_the_other_questions_keep_their_wording() -> None:
    pack = REG.pack("dahiliye")
    events = _proxy_log("dahiliye").events
    without = [
        i for i in pack.items if f"item:{i}:proxy" not in pack.clips and pack.items[i].derived_from is None
    ]
    assert "severity" in without and "onset" in without
    for item_id in without:
        q = ENGINE.question_for(events, item_id)
        if item_id == "chief_complaint" and "dahiliye" in REG.open_prompts.prompts:
            # RB-22 (owner decision 99): the signed open prompt is the opening wording.
            assert q["text_tr"] == REG.open_prompts.prompts["dahiliye"]
            continue
        if item_id == "onset":
            # Kit 3f.2e: the onset question names the complaint, from the signed onset table.
            assert q["text_tr"] in onset_subject.SIGNED_TR
            assert q["clip_sha256"] == clip_sha256(normalise_clip_text(q["text_tr"], "tr"), "tr")
            continue
        assert q["clip_sha256"] == pack.clips[f"item:{item_id}:text"].sha256 or ":variant:" in str(
            [k for k, c in pack.clips.items() if c.sha256 == q["clip_sha256"]]
        ), item_id


def test_item_7_the_relatives_wording_is_asked_in_the_flow_and_in_the_red_core() -> None:
    pack = REG.pack("dahiliye")
    log = _proxy_log("dahiliye")
    seen: dict[str, str] = {}
    for _ in range(60):
        state = ENGINE.replay(log.events)
        if state.screen != "question":
            break
        q = state.question
        seen[q["item_id"]] = q["text_tr"]
        kind = q["kind"]
        value: Any = {"age_years": 84, "sex": "erkek"}.get(q["item_id"])
        if value is None:
            value = (
                "no"
                if kind == "yes_no"
                else "bilmiyorum"
                if kind == "free_text"
                else q["options"][0]["code"]
                if kind == "single_choice"
                else [q["options"][0]["code"]]
                if kind == "multi_choice"
                else q["min"] or 0
            )
        log.answer(q["item_id"], value)
    assert ENGINE.replay(log.events).rejected_events == []
    proxied = {i for i in seen if pack.items[i].text_proxy_tr}
    assert {"age_years", "sex", "allergies", "current_medicines"} <= proxied, sorted(seen)
    for item_id, text in seen.items():
        assert text == str(pack.items[item_id].text_proxy_tr or text), item_id
    assert seen["age_years"] == "Hastanın yaşı kaç?"
    # Kit 3f.2e: the relative's onset question from the signed onset table (no complaint told here).
    assert seen["onset"] == "Hastanın şikâyeti ne zaman başladı?"
    assert seen["onset"] in onset_subject.SIGNED_TR
    # RED: the core's questions and its closing question are the relative's too.
    red = _proxy_log("dahiliye").answer("severe_bleeding", "yes")
    red.add(
        "red_core_started",
        **_started(pack, red_core_plan(pack, follow_ups=True), closing_item=RED_CORE_CLOSING_ITEM),
    )
    texts = []
    for _ in range(10):
        state = ENGINE.replay(red.events)
        if state.screen != "red_core":
            break
        texts.append(state.question["text_tr"])
        red.answer(state.question["item_id"], CORE_VALUES.get(state.question["item_id"], "no"))
    assert texts[0] == "Hastanın yaşı kaç?" and texts[-1] == CLOSING_PROXY, texts


def test_item_7_not_understood_still_gives_the_signed_plain_wording() -> None:
    log = _proxy_log("dahiliye")
    log.add("question_presented", item_id="allergies", chosen_by="static")
    log.add("answer_recorded", item_id="allergies", value="not_understood", skipped=False)
    q = ENGINE.question_for(log.events, "allergies")
    assert q["clarified"] is True
    assert q["clip_sha256"] == REG.pack("dahiliye").clips["clarify:allergies"].sha256


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_item_7_the_relatives_wording_follows_the_session_language(lang: str) -> None:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language=lang)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="narr-1", source="typed", informant="proxy")
    log.add("facts_extracted", facts=[], yellow_review=[])
    loc = REG.localized("dahiliye", lang)
    q = ENGINE.question_for(log.events, "age_years")
    assert q["language"] == lang and q["text_tr"] == loc.clips["item:age_years:proxy"].text
    assert q["text_tr"] != loc.clips["item:age_years:text"].text


def test_item_7_the_signal_is_kept_from_any_story_turn() -> None:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=180)
    log.add("facts_extracted", facts=[], text_ref="t1")
    log.add("narrative_submitted", text_ref="t2", source="typed", informant="proxy")
    log.add("facts_extracted", facts=[], text_ref="t2")
    log.add("narrative_submitted", text_ref="t3", source="typed")
    log.add("facts_extracted", facts=[], text_ref="t3")
    assert ENGINE.replay(log.events).informant == "proxy"
    assert ENGINE.question_for(log.events, "age_years")["text_tr"] == "Hastanın yaşı kaç?"
    assert ENGINE.replay(_proxy_log("dahiliye", None).events).informant == "patient"


# --------------------------------------------------------------------------- C1 of sim review r23


def _table(dept: str) -> dict[str, Any]:
    return yaml.safe_load((DECISION / f"{dept}.yaml").read_text(encoding="utf-8"))


#: The signed rows that name a gate item only (its "yes" opens the red-flag questions): they close the
#: story and alert nobody, as before this check. Kept until their tables' next sign-off; never a new one.
LEGACY_ROWS = {
    ("dahiliye", ("abdominal_pain",)),
    ("enfeksiyon_hastaliklari", ("fever_present",)),
    ("noroloji", ("headache_present",)),
    ("tibbi_onkoloji", ("recent_chemotherapy",)),
}


def test_c1_every_signed_table_passes_the_hard_check() -> None:
    tables = load_tables(DECISION)
    assert tables
    for code, table in tables.items():
        assert validate_table(table, REG.pack(code)) == [], code
    assert set(STORY_CLOSE_ONLY_ROWS) == LEGACY_ROWS
    # Every exemption is still in use (a table signed without its row takes the exemption with it).
    for code, items in LEGACY_ROWS:
        assert any(row.items == items for row in tables[code].alerts), (code, items)


def test_c1_only_the_exempt_rows_name_no_red_flag_and_no_red_rule_input() -> None:
    for code, table in load_tables(DECISION).items():
        pack = REG.pack(code)
        reads = red_rule_inputs(pack)
        for row in table.alerts:
            alerts = any(pack.items[i].red_flag or i in reads for i in row.items)
            assert alerts or (code, row.items) in LEGACY_ROWS, (code, row.items)


def test_c1_a_row_that_alerts_nobody_is_rejected() -> None:
    """The round-23 table: the baby's movements, the fluid and the bleeding all under ``pregnancy``, which
    is no red flag and feeds no RED rule, so the cue closed the story and alerted nobody."""
    pack = REG.pack("kadin_dogum")
    raw = _table("kadin_dogum")
    raw["alerts"] = [*raw["alerts"], {"cues": ["bebek kipirda"], "items": ["pregnancy"]}]
    errors = validate_table(parse_table(raw), pack)
    assert len(errors) == 1 and "pregnancy" in errors[0], errors
    assert "names no red-flag item and no RED-rule input" in errors[0], errors
    # Named with its own flag, as revision 20 signed it, the row is accepted.
    raw["alerts"][-1] = {"cues": ["bebek kipirda"], "items": ["pregnancy", "preg_reduced_movements"]}
    assert validate_table(parse_table(raw), pack) == []


def test_c1_an_exemption_is_for_its_own_table_only() -> None:
    raw = _table("kadin_dogum")
    raw["alerts"] = [*raw["alerts"], {"cues": ["atesim var"], "items": ["fever_present"]}]
    pack = REG.pack("kadin_dogum")
    if "fever_present" in pack.items and pack.items["fever_present"].kind == "yes_no":
        assert validate_table(parse_table(raw), pack) != []
    # A second gate-only row in an exempt table is a new row: the exemption names items, and a row with
    # other items is checked like any other.
    raw = _table("dahiliye")
    raw["alerts"] = [*raw["alerts"], {"cues": ["cok halsizim"], "items": ["allergies"]}]
    errors = validate_table(parse_table(raw), REG.pack("dahiliye"))
    assert len(errors) == 1 and "allergies" in errors[0], errors


def test_c1_a_red_rule_input_that_is_no_red_flag_is_allowed() -> None:
    """Item 2's row: ``reliever_failing`` is an input of ``r_reliever_failing_severe``, not a red flag."""
    pack = REG.pack("gogus_hastaliklari")
    assert not pack.items["reliever_failing"].red_flag
    table = load_tables(DECISION)["gogus_hastaliklari"]
    assert any(row.items == ("reliever_failing",) for row in table.alerts)
    assert validate_table(table, pack) == []


# --------------------------------------------------------------------------- item 10 (the booth's list)


def test_item_10_the_labels_kept_in_the_old_read_back_are_yes_no_items_of_the_packs() -> None:
    """The booth (apps/patient-web) reads a yes/no answer back with the item's signed label and the signed
    ending, but for the 28 labels the build left in the old form (its own choice: the owner's read-through
    of the labels has not happened yet). Every id of that list is a yes/no item of a pack, and the sign-off
    record lists the same 28 and, for the owner, all 198 labels in the frame."""
    import re

    root = Path(__file__).resolve().parents[3]
    source = (root / "apps" / "patient-web" / "src" / "chat" / "readback.ts").read_text(encoding="utf-8")
    ids = re.findall(r'^\s+"([a-z0-9_]+)",$', source, flags=re.MULTILINE)
    assert len(ids) == len(set(ids)) == 28
    yes_no = {
        i for d in REG.departments() for i, item in REG.pack(d.code).items.items() if item.kind == "yes_no"
    }
    assert set(ids) <= yes_no
    record = (root / "docs" / "review" / "clinical-signoff-r20-2026-12-19.md").read_text(encoding="utf-8")
    line = next(ln for ln in record.splitlines() if ln.startswith("Read-back, old form kept (28):"))
    assert set(re.findall(r"`([a-z0-9_]+)`", line)) == set(ids)
    # The round-23 flag reads in the new frame.
    assert "preg_reduced_movements" not in ids and "preg_reduced_movements" in yes_no
    # The record claims no owner read-through and gives the owner every yes/no label in the frame.
    assert "owner check found" not in record and "has not happened" in record
    rows = [ln for ln in record.splitlines() if re.match(r"^\| `[a-z0-9_]+` \| (?:red flag)? ?\| Yani ", ln)]
    labelled = {
        (i, item.label_tr)
        for d in REG.departments()
        for i, item in REG.pack(d.code).items.items()
        if item.kind == "yes_no"
    }
    # Pack revision 22 (sign-off item SC2): the new yes/no item ``low_urine`` is listed in the frame by the
    # revision-22 record (the revision-20 record is kept as written).
    # Pack revision 23 (sign-off items H3, H6): the two new yes/no items, listed by the revision-23 record.
    later = {
        ("low_urine", "Çok az idrar yapma"),
        ("children_any", "Çocuk sahibi"),
        ("cp_exertion_lt2wk", "Efor ağrısı iki haftadan kısa süredir"),
        ("cp_exertion_ongoing", "Efor ağrısı son günlerde de oluyor"),
    }
    # Pack revision 43 (SIGNOFF row 43): the urine screen, a new yes/no item.
    later |= {("urine_change_screen", "İdrar değişikliği (sıklık, gece, yanma)")}
    later |= {("children_health", "Çocuklarda süregen sağlık sorunu")}
    # Pack revision 44 (SIGNOFF row 44): a staff-only item, never asked and never read back.
    later |= {("cp_told_20min", "Anlatımda 20 dakikadan uzun göğüs ağrısı")}
    # Pack revision 47 (SIGNOFF row 47): the exertional 20-minute red flag, a new yes/no item (frame).
    later |= {("cp_exertion_20min", "Eforla başlayıp dinlenmeyle 20 dakikada geçmeyen göğüs ağrısı")}
    # Pack revision 31 (decision 134): the child belly questions and the second half of the dehydration
    # question, listed by docs/review/signoff-r31.md (the revision-20 record is kept as written).
    later |= {
        ("child_belly_pain", "Karın ağrısı"),
        ("child_stool_blood", "Kakada kan ya da kapkara kaka"),
        ("child_belly_distension", "Karında belirgin şişlik"),
        ("child_pain_migration", "Göbek çevresinden sağ alta geçen ağrı"),
        ("child_dry_mouth", "Sıvı kaybı belirtileri"),
    }
    r22 = (root / "docs" / "review" / "clinical-signoff-r22-2026-12-19.md").read_text(encoding="utf-8")
    assert "| `low_urine` | red flag | Yani çok az idrar yapma yok, doğru mu? |" in r22
    labelled -= later
    # Pack revision 33 (decision 160; test_signoff_r33): its new yes/no items are recorded in
    # docs/review/signoff-r33.md, not in that record.
    labelled = {(i, label) for i, label in labelled if i not in R33_NEW_YES_NO}
    assert len(rows) == len(labelled) == 198
    assert {re.match(r"^\| `([a-z0-9_]+)`", ln).group(1) for ln in rows} == {i for i, _ in labelled}  # type: ignore[union-attr]
    kept = {re.match(r"^\| `([a-z0-9_]+)`", ln).group(1) for ln in rows if "old form kept by the build" in ln}  # type: ignore[union-attr]
    assert kept == set(ids)
