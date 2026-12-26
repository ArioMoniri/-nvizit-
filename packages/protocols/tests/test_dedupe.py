"""Repeated questions (live simulation round 3, 2026-12-11: M4, M5, M6, m1, m2).

The signed decision tables' ``dedupe`` rules (SIGNOFF.md revision 7) decide which items another
answer already covers (``item_covered``) and which answers state another item (implied pending
facts). The API writes both into the log, so replay never reads a table (P15); :func:`_booth` below
does what the API does after every step. Red flags and triage inputs are never covered or implied
(P6, P10), implied facts are pending until the patient confirms them (P2).
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.decision_model import (
    DecisionTable,
    decide,
    dedupe_actions,
    load_tables,
    parse_table,
    validate_table,
)

REPO_PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
DECISION_DIR = REPO_PACKS.parent / "decision"


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


@pytest.fixture(scope="module")
def tables() -> dict[str, DecisionTable]:
    return load_tables(DECISION_DIR)


def _story(dept: str, facts: dict[str, Any] | None = None) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
            for n, (i, v) in enumerate((facts or {}).items())
        ],
    )
    return log


def _booth(engine: SessionEngine, table: DecisionTable, log: Log, text: str) -> EngineState:
    """What the API does before it picks the next question (``BoothService.dedupe``)."""
    pack = engine.registry.pack(table.department)
    state = engine.replay(log.events)
    for _ in range(10):
        covers, implied = dedupe_actions(table, pack, state, text=text)
        if not covers and not implied:
            return state
        for item_id, by in covers:
            log.add("item_covered", item_id=item_id, by=list(by), rule=table.ref)
        for item_id, value, source in implied:
            log.add(
                "facts_extracted",
                origin="implied",
                text_ref=f"answer:{source}",
                facts=[{"fact_id": f"imp-{len(log.events)}", "item_id": item_id, "value": value}],
            )
        state = engine.replay(log.events)
        assert not state.rejected_events, state.rejected_events
    raise AssertionError("dedupe never settled")


def _default(engine: SessionEngine, dept: str, item_id: str) -> Any:
    item = engine.registry.pack(dept).items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[0].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "metin"


def _run(
    engine: SessionEngine,
    table: DecisionTable,
    log: Log,
    text: str,
    answers: dict[str, Any],
    *,
    use_model: bool = True,
) -> EngineState:
    """Answer every question (``answers`` or a default) through the end check, as the booth would."""
    dept = table.department
    pack = engine.registry.pack(dept)
    state = _booth(engine, table, log, text)
    for _ in range(120):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
        elif state.screen == "question":
            pick = decide(table, pack, state, text=text).item_id if use_model else None
            item = engine.choose_next(state, pick)
            assert item is not None
            log.answer(item, answers.get(item, _default(engine, dept, item)))
        else:
            return state
        state = _booth(engine, table, log, text)
    raise AssertionError("the session never ended")


def _asked(log: Log) -> list[str]:
    return [e["item_id"] for e in log.events if e["type"] == "question_presented"]


# --------------------------------------------------------------------------- M4 / R2-M3

P1_STORY = "merdiven cikarken bogrum sikisiyi. ama bazen sol kolum da agirlasiyi yokusta"


def test_pain_score_is_not_asked_after_severity_when_the_complaint_is_pain(engine, tables) -> None:
    """P1: "Şu anda ne kadar şiddetli?" → 0, then "Ağrınıza 0 ile 10 arasında kaç puan verirsiniz?"
    → "bunu sordun ya demin" (recorded 6). The summary showed both, contradicting each other."""
    table = tables["kardiyoloji"]
    log = _story("kardiyoloji", {"chest_pain_present": "yes", "pain_present": "yes"})
    state = _run(
        engine, table, log, P1_STORY, {"severity": 0, "chest_pain_present": "yes", "pain_present": "yes"}
    )
    asked = _asked(log)
    assert "severity" in asked and "pain_score" not in asked
    assert state.waived.get("pain_score") == ["severity"]
    covered = [e for e in log.events if e["type"] == "item_covered"]
    assert [e["item_id"] for e in covered if e["item_id"] == "pain_score"] == ["pain_score"]
    summary = engine.patient_summary(state)
    shown = {i["item_id"] for s in summary["sections"] for i in s["items"]}
    assert "severity" in shown and "pain_score" not in shown  # not "Sorulmadı" either (P9)
    assert engine.replay(log.events) == state  # P15


def test_pain_score_is_still_asked_when_the_complaint_is_not_pain(engine, tables) -> None:
    """A cough with some knee pain: the complaint's severity is not the pain's score."""
    table = tables["gogus_hastaliklari"]
    log = _story("gogus_hastaliklari", {"pain_present": "yes"})
    _run(engine, table, log, "iki haftadir oksuruyorum, balgam var", {"pain_present": "yes", "severity": 4})
    assert "pain_score" in _asked(log)


def test_a_negated_pain_cue_does_not_cover_the_pain_score(engine, tables) -> None:
    table = tables["gogus_hastaliklari"]
    log = _story("gogus_hastaliklari", {"pain_present": "yes"})
    _run(engine, table, log, "oksuruyorum, agri yok", {"pain_present": "yes", "severity": 4})
    assert "pain_score" in _asked(log)


def test_an_unknown_severity_covers_nothing(engine, tables) -> None:
    table = tables["kardiyoloji"]
    log = _story("kardiyoloji", {"pain_present": "yes"})
    _run(engine, table, log, P1_STORY, {"severity": "unknown", "pain_present": "yes"}, use_model=False)
    assert "pain_score" in _asked(log)


# --------------------------------------------------------------------------- M5


def test_kardiyoloji_pain_module_does_not_repeat_the_chest_pain_items(engine, tables) -> None:
    """P1: after cp_character, cp_trigger and chest_pain_present were known the booth still asked
    "Ağrınız nerede?", "Ağrınızı en iyi hangileri anlatıyor?" and "Ağrınız sürekli mi?"."""
    table = tables["kardiyoloji"]
    told = {
        "chest_pain_present": "yes",
        "pain_present": "yes",
        "cp_trigger": "exertion",
        "cp_character": ["pressure"],
    }
    log = _story("kardiyoloji", told)
    # Decision 218: an exertional chest pain begun in the last days is RED; this story's pain is an old one.
    answers = {"chest_pain_present": "yes", "pain_present": "yes", "severity": 0, "onset": "months"}
    state = engine.replay(log.events)
    asked_before_check: list[str] = []
    state = _booth(engine, table, log, P1_STORY)
    for _ in range(80):
        if state.screen != "question":
            break
        item = engine.choose_next(
            state, decide(table, engine.registry.pack("kardiyoloji"), state, text=P1_STORY).item_id
        )
        assert item is not None
        asked_before_check.append(item)
        log.answer(item, answers.get(item, _default(engine, "kardiyoloji", item)))
        state = _booth(engine, table, log, P1_STORY)
    assert state.screen == "confirm"
    for item in ("pain_sites", "pain_qualities", "pain_frequency", "pain_score"):
        assert item not in asked_before_check, item
    assert state.waived["pain_qualities"] == ["cp_character"]
    pending = {f["item_id"]: f for f in state.pending_confirmations}
    # Owner decision 203: the implied "Göğüs" is the chest pain the patient confirmed ("Evet" to the told
    # chest pain): confirmed through it, never on the end-check card a second time.
    assert "pain_sites" not in pending and state.answers["pain_sites"]["value"] == ["gogus"]
    marks = {m["item_id"]: m for m in state.confirmed_facts}
    assert (marks["pain_sites"]["path"], marks["pain_sites"]["by"]) == ("restated", "chest_pain_present")
    # Implied, pending, checked at the end (P2): never a direct answer before the patient confirms.
    assert pending["pain_frequency"]["value"] == "aralikli"
    assert "pain_frequency" not in state.answers
    for f in state.pending_confirmations:
        log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
    state = engine.replay(log.events)
    assert state.answers["pain_sites"]["value"] == ["gogus"]
    assert engine.replay(log.events) == state  # P15


def test_an_implied_site_joins_the_sites_the_story_told(engine, tables) -> None:
    """The story named the left arm; the chest is added to the same pending fact, not a second one."""
    table = tables["kardiyoloji"]
    log = _story("kardiyoloji", {"pain_present": "yes", "pain_sites": ["sol_kol"]})
    log.answer("chest_pain_present", "yes")
    # Pack revision 10 (F1): r_cp_breathless reads pain_present, so a told pain is asked directly first.
    log.answer("pain_present", "yes")
    state = _booth(engine, table, log, P1_STORY)
    sites = [f for f in state.pending_confirmations if f["item_id"] == "pain_sites"]
    assert len(sites) == 1 and sites[0]["value"] == ["sol_kol", "gogus"]


def test_a_generic_quality_answer_covers_the_chest_pain_character(engine, tables) -> None:
    table = tables["kardiyoloji"]
    log = _story("kardiyoloji")
    log.answer("pain_present", "yes")
    log.answer("pain_qualities", ["sikistirici"])
    log.answer("chest_pain_present", "yes")
    _run(engine, table, log, "gogsum sikisiyor", {"chest_pain_present": "yes"})
    assert "cp_character" not in _asked(log)


# --------------------------------------------------------------------------- m2


@pytest.mark.parametrize(
    "listed", [["other_chronic"], ["diabetes", "other_chronic"]], ids=["baska", "diyabet_baska"]
)
def test_an_illness_outside_the_history_list_is_still_recorded(engine, tables, listed) -> None:
    """E8, revision 11 (C12): the history list covers the long-term-illness yes/no, and its "Başka uzun
    süreli bir hastalık" option opens the same open question, so an illness outside the list ("guatr")
    is still told (P2: nothing is lost)."""
    table = tables["dahiliye"]
    log = _story("dahiliye")
    log.answer("chronic_conditions", listed)
    state = _run(
        engine,
        table,
        log,
        "cok su iciyorum, 6 kilo verdim",
        {"chronic_illness_list": "guatr"},
        use_model=False,
    )
    asked = _asked(log)
    assert "chronic_illness" not in asked
    assert "chronic_illness_list" in asked
    assert [e for e in log.events if e["type"] == "item_covered" and e["item_id"] == "chronic_illness"]
    assert state.answers["chronic_illness_list"]["value"] == "guatr"
    assert state.answers["chronic_conditions"]["value"] == listed
    # deterministic replay (P15): the same log gives the same answers
    assert engine.replay(log.events).answers == state.answers


def test_none_of_the_list_asks_no_open_question(engine, tables) -> None:
    table = tables["dahiliye"]
    log = _story("dahiliye")
    log.answer("chronic_conditions", ["none"])
    _run(engine, table, log, "cok su iciyorum, 6 kilo verdim", {}, use_model=False)
    asked = _asked(log)
    assert "chronic_illness" not in asked and "chronic_illness_list" not in asked


def test_no_cover_rule_drops_free_text_history(engine, tables) -> None:
    """E8: no table covers a free-text history question (illnesses, medicines, allergies, surgeries).
    Revision 11 (C12): a covered history yes/no is covered only by a list with an "other" option that
    opens the same free-text follow-up."""
    for dept, table in tables.items():
        pack = engine.registry.pack(dept)
        for c in table.covers:
            item = pack.items[c.item]
            assert item.kind != "free_text", (dept, c.item)
            if item.section == "history":
                assert c.item in {"chronic_illness", "diabetes", "hypertension"}, (dept, c.item)
                for by in c.by:
                    assert "other_chronic" in {o.code for o in pack.items[by].options}, (dept, by)
                opener = [
                    t for t in pack.triggers if t.when.item in c.by and t.when.contains == "other_chronic"
                ]
                assert opener and "chronic_detail" in opener[0].activate_modules, (dept, c.item)


# --------------------------------------------------------------------------- m1


def test_the_universal_bleeding_screen_comes_after_the_department_red_flags(engine, tables) -> None:
    """Pack revision 15 (sign-off item 4): without injury, bleeding or a blood thinner the bleeding
    screen is not asked at all; the department red flags still come first."""
    table = tables["dahiliye"]
    pack = engine.registry.pack("dahiliye")
    log = _story("dahiliye")
    log.answer("abdominal_pain", "yes")
    state = engine.replay(log.events)
    order: list[str] = []
    for _ in range(12):
        pick = decide(table, pack, state, text="karnim agriyor").item_id
        if pick is None:
            break
        if pack.items[pick].red_flag:
            order.append(pick)
        log.answer(pick, "no" if pack.items[pick].kind == "yes_no" else _default(engine, "dahiliye", pick))
        state = engine.replay(log.events)
        if "severe_bleeding" in order:
            break
    assert "severe_bleeding" not in order
    assert "blood_vomit_stool" in order and "abd_sudden_severe" in order


def test_a_bleeding_alert_still_puts_the_bleeding_screen_first(engine, tables) -> None:
    """Pack revision 10 (F18): the bleeding told in the story (the API's rules fill writes the alert as a
    told fact) lifts the precedence rows, so the bleeding screen is asked first."""
    table = tables["dahiliye"]
    pack = engine.registry.pack("dahiliye")
    state = engine.replay(_story("dahiliye", {"severe_bleeding": "yes"}).events)
    assert state.eligible[0] == "severe_bleeding"
    assert decide(table, pack, state, text="kanama durmuyor").item_id == "severe_bleeding"


# --------------------------------------------------------------------------- safety guards


@pytest.mark.parametrize(
    ("item_id", "by", "reason"),
    [
        ("severe_bleeding", ["severity"], "not_waivable"),  # red flag (P6)
        # Pack revision 44 retired y_chest_pain_exertion (cp_trigger is no triage input since): another one.
        ("palpitations", ["severity"], "not_waivable"),  # read by a YELLOW rule
        ("pain_score", ["severity"], "cover_unknown"),  # severity not answered yet
        ("pain_score", ["nope"], "unknown_item"),
    ],
)
def test_the_engine_never_waives_a_red_flag_a_triage_input_or_on_nothing(
    engine, item_id: str, by: list[str], reason: str
) -> None:
    log = _story("kardiyoloji")
    log.add("item_covered", item_id=item_id, by=by)
    state = engine.replay(log.events)
    assert state.rejected_events[-1]["reason"] == reason and item_id not in state.waived


def test_an_implied_red_flag_is_rejected(engine) -> None:
    log = _story("kardiyoloji")
    log.add(
        "facts_extracted",
        origin="implied",
        text_ref="x",
        facts=[{"fact_id": "i1", "item_id": "syncope", "value": "yes"}],
    )
    state = engine.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "not_implied"
    assert state.triage["level"] != "RED"


def test_the_dedupe_rules_validate_against_the_packs(tables) -> None:
    for code, table in tables.items():
        # uroloji: pack revision 25 (decision 117) removed the cover; the colic rule reads the pain score.
        if code not in ("pediatri", "uroloji"):
            assert any(c.item == "pain_score" for c in table.covers), code
        if code == "uroloji":
            assert not any(c.item == "pain_score" for c in table.covers), code
        assert "severe_bleeding" in table.order_last, code
    data = yaml.safe_load((DECISION_DIR / "kardiyoloji.yaml").read_text(encoding="utf-8"))
    bad = copy.deepcopy(data)
    bad["dedupe"]["covers"].append({"item": "syncope", "by": ["severity"]})
    bad["dedupe"]["implies"].append(
        {"when": {"item": "severity", "eq": "yes"}, "item": "cp_rest_20min", "value": "yes"}
    )
    pack = PackRegistry.load(REPO_PACKS).pack("kardiyoloji")
    errors = validate_table(parse_table(bad), pack)
    assert any("syncope" in e for e in errors) and any("cp_rest_20min" in e for e in errors)


# --------------------------------------------------------------------------- M6 / R2-M4

_REG = PackRegistry.load(REPO_PACKS)


def _specs(dept: str) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in _REG.pack(dept).items.items()
    ]


@pytest.mark.parametrize(
    ("dept", "text", "pediatric", "item", "value"),
    [
        # P2 "Başınız ağrıyor mu?" → "evet dedim ya"
        ("noroloji", "merhaba ya basim agriyor, 3 gundur", False, "headache_present", "yes"),
        ("noroloji", "kafam çok ağrıyor", False, "headache_present", "yes"),
        # P5 "Çocuğunuzun ateşi var mı?" → "evet dedim ya"
        ("pediatri", "oglumun 3 gundur atesi var", True, "child_fever", "yes"),
        ("pediatri", "dün akşam ateşlendi", True, "child_fever", "yes"),
        ("dahiliye", "iki gündür ateşim var", False, "fever_present", "yes"),
        ("enfeksiyon_hastaliklari", "ateşlendim titredim", False, "fever_present", "yes"),
        # P1 "Ağrı başka bir yere vuruyor mu?" → "dedim ya sol kola"
        ("kardiyoloji", P1_STORY, False, "cp_radiation", "left_arm"),
        ("kardiyoloji", "göğsüm sıkışıyor, çeneme vuruyor", False, "cp_radiation", "jaw"),
        # P6 one-sided weakness after "sağ elim bardağı tutamadı" (a red flag: still asked, with the
        # told fact shown)
        ("noroloji", "sabah sağ elim bardağı tutamadı", False, "sudden_one_side_weakness", "yes"),
        ("noroloji", "elim tutmadı birden", False, "sudden_one_side_weakness", "yes"),
        # "yokuşta" is not "yok": the clause is not a denial
        ("kardiyoloji", P1_STORY, False, "chest_pain_present", "yes"),
    ],
)
def test_story_cues_fill_presence_items(dept: str, text: str, pediatric: bool, item: str, value: Any) -> None:
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    got = {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(dept), pediatric)}
    assert got.get(item) == value


@pytest.mark.parametrize(
    ("dept", "text", "pediatric"),
    [
        ("noroloji", "ağrı dün başladı, başka yerim de ağrıyor", False),  # "başladı", "başka": not the head
        ("noroloji", "başım ağrımıyor", False),
        ("dahiliye", "ateş mafi", False),
        ("dahiliye", "ateş ma fi", False),
        ("dahiliye", "ateşim yoktur", False),
        ("dahiliye", "ateşim yok", False),
        ("dahiliye", "annemin ateşi var", False),
        ("dahiliye", "3 gündür ateşi var", False),  # someone else's fever outside pediatrics
        ("pediatri", "ablamin atesi var", True),
        ("kardiyoloji", "kolay kolay gecmiyor", False),
        ("kardiyoloji", "koluma vurmuyor", False),
        ("noroloji", "elim tutmadı diye bir şey olmadı", False),
        ("noroloji", "babamin eli tutmadi", False),
    ],
)
def test_story_cues_never_fill_a_denied_other_or_unrelated_presence(
    dept: str, text: str, pediatric: bool
) -> None:
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    # Sim review r12 M1: the patient's own plain denial ("başım ağrımıyor", "ateşim yok") may be a told
    # "no" for an item that is no red flag; never a "yes", never for someone else.
    found = {i: v for i, v, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric)}
    got = {i for i, v in found.items() if v != "no"}
    assert not got & {
        "headache_present",
        "fever_present",
        "child_fever",
        "cp_radiation",
        "sudden_one_side_weakness",
    }
    if any(w in text for w in ("annemin", "ablamin", "ateşi var", "babamin")):
        assert "no" not in found.values(), found


def test_a_told_red_flag_is_asked_as_a_check_of_what_the_patient_said(engine) -> None:
    """P6: "sağ elim bardağı tutamadı" → the red flag is still asked directly and first (P6, P9), and
    the question carries the told fact (signed label and value), never the patient's words."""
    log = _story("noroloji", {"sudden_one_side_weakness": "yes"})
    state = engine.replay(log.events)
    assert state.screen == "question" and state.question is not None
    assert state.question["item_id"] == "sudden_one_side_weakness"
    assert state.question["told"] == {
        "label_tr": "Tek tarafta ani güçsüzlük veya uyuşma",
        "value_tr": "Evet",
        "origin": "narrative",
        "value": "yes",
        "fact_id": "s0",
        "part": None,  # finding 13: the story told the whole item
    }
    # Pack revision 10 (F7): put as a check; pack revision 33 (decision 152, signed in decision 160): with the
    # item's own confirmation of the told "yes". The signed question is unchanged.
    assert state.question["confirm_tr"] == (
        "Yüzünüzün, kolunuzun ya da bacağınızın bir tarafında birden güçsüzlük veya uyuşma olduğunu "
        "söylediniz. Doğru anladım mı?"
    )
    assert state.triage["level"] != "RED"  # told only: triage waits for the answer (P2)
    log.answer("sudden_one_side_weakness", "yes")
    assert engine.replay(log.events).screen == "red"


def test_a_question_without_a_told_fact_has_no_told(engine) -> None:
    state = engine.replay(_story("noroloji").events)
    assert state.question is not None and state.question["told"] is None


@pytest.mark.parametrize(
    ("text", "sites"),
    [
        ("başım dönüyo karnım ağrıyo", ["karin"]),  # sim r5 R5-m12: dizziness is not a head pain site
        ("başım dönüyor ve ağrıyor", ["bas"]),
        ("başım ağrıyor", ["bas"]),
        ("başım dönüyo, başım da ağrıyo", ["bas"]),
    ],
)
def test_dizziness_is_never_a_head_pain_site(text: str, sites: list[str]) -> None:
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative, dizziness_not_head_pain, tokens

    got = {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs("genel"))}
    assert got.get("pain_sites") == sites
    assert dizziness_not_head_pain(tokens("başım dönüyo"))
    assert not dizziness_not_head_pain(tokens("başım ağrıyo"))
