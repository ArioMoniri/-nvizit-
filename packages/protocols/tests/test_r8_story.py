"""Sim review round 8 (2026-12-12): the rules-only story path (the GPU warmed all round) missed a lot.

* F1 (code part): exertional chest pain eased by rest ("merdiven çıkarken boğrum sıkışıyı, durunca
  geciyi") tells ``cp_trigger`` exertion and ``cp_relief_rest`` yes.
* F8: the headache story (aura, nausea, light, frequency, one side, a mother's migraine, daily
  painkillers) is read by the rules, mapped only to the packs' own option codes.
* F9: the onset is the complaint's, never a sub-event's ("kulağını çekiştiriyor dün akşamdan beri",
  "bu sabah kolum uyuştu"); a story turn that disagrees keeps the first amount in the told display.
* F10: a reply volunteers facts for other items ("ama baba şeker hasta", "kilo gitmek"); a severity
  reply with a peak number tells the worst severity.
* F7/F13: code-side derivations (pending implied facts, never triage inputs before the check).
* F14: the complaint is the first complaint clause(s); a fear goes to the staff concerns.

Every fill is a pending told fact (needs_check) the patient checks at the end (P2); the log replays
the same (P15). The quotes are the round-8 phrasing, anonymised.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.decision_model import load_tables
from onvizit_protocols.narrative_fill import (
    complaint_from_narrative,
    concerns_from_narrative,
    cue_facts_from_narrative,
    onset_facts_from_narrative,
    peak_from_reply,
    reply_facts_from_text,
)
from onvizit_protocols.told_derivations import told_derivations

_REPO = PackRegistry.load(REPO_PACKS)
#: The ortopedi decision table's signed ``implies`` pairs, as the booth passes them (sim review r28 R1):
#: since pack revision 33 (decision 160) `pain_location` is read by `r_fall_hip_cannot_bear`, so only these
#: may fill it.
_ORTO_SIGNED = frozenset(
    (i.source, i.item) for i in load_tables(REPO_PACKS.parent / "decision", _REPO)["ortopedi"].implies
)

P1 = (
    "merdiven çıkarken boğrum sıkışıyı, durunca geciyi birkac dakkada. simdi agri yok. "
    "40 yıldur sigara içerum, tansiyonum var"
)
P2_TURNS = [
    "başım ağrıyor 2 yıldır, hep bir tarafta",
    "ağrıdan önce gözümde şimşekler çakıyor 20 dk kadar",
    "midem bulanıyor, ışığa bakamıyorum. haftada 2 oluyor",
    "annemde de migren var. her gün ağrı kesici içiyorum. bu tümör mü??",
]
P5 = "oğlumun 3 gündür ateşi var, 39a kadar çıktı, kulağını çekiştiriyor dün akşamdan beri"
P6 = "bir haftadır başım dönüyor. bu sabah sağ kolum uyuştu, 15 dakika sonra geçti"


def _specs(dept: str) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "label_tr": it.label_tr,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in _REPO.pack(dept).items.items()
    ]


def _cues(text: str, dept: str, pediatric: bool = False, before: str = "") -> dict[str, Any]:
    return {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(dept), pediatric, before)}


def _story(dept: str = "noroloji") -> dict[str, Any]:
    found: dict[str, Any] = {}
    before = ""
    for turn in P2_TURNS:
        for item_id, value in _cues(turn, dept, before=before).items():
            found.setdefault(item_id, value)
        before = f"{before}\n{turn}"
    return found


# --------------------------------------------------------------------------- F1


def test_f1_p1_exertion_and_rest_relief_are_told() -> None:
    found = {i: (v, s, e) for i, v, s, e in cue_facts_from_narrative(P1, _specs("kardiyoloji"))}
    assert found["cp_trigger"][0] == "exertion"
    assert found["cp_relief_rest"][0] == "yes"
    assert found["chest_pain_present"][0] == "yes"
    _, s, e = found["cp_relief_rest"]
    assert P1[s:e] == "durunca geciyi birkac dakkada"  # the clause is the evidence
    codes = {o.code for o in _REPO.pack("kardiyoloji").items["cp_trigger"].options}
    assert "exertion" in codes  # an existing option code only


@pytest.mark.parametrize(
    ("text", "before", "expected"),
    [
        (
            "yokuşta göğsüm sıkışıyor, dinlenince geçiyor",
            "",
            {"cp_trigger": "exertion", "cp_relief_rest": "yes"},
        ),
        ("yürürken göğsümde baskı oluyor", "", {"cp_trigger": "exertion"}),
        ("durunca geçiyor", "göğsüm sıkışıyor", {"cp_relief_rest": "yes"}),
        ("merdiven cikarken oluyor", "bogrum sikisiyi", {"cp_trigger": "exertion"}),
    ],
)
def test_f1_exertion_cues(text: str, before: str, expected: dict[str, str]) -> None:
    found = _cues(text, "kardiyoloji", before=before)
    for item_id, value in expected.items():
        assert found.get(item_id) == value, (item_id, found)


@pytest.mark.parametrize(
    ("text", "before"),
    [
        ("merdiven çıkarken nefesim daralıyor", ""),  # breath, no chest pain told
        ("merdiven çıkarken nefesim daralıyor", "göğsüm ağrıyor"),  # breath, not the chest pain
        ("merdiven çıkarken nefes darlığı oluyor", "göğsüm ağrıyor"),
        ("babam merdiven çıkarken göğsü sıkışıyor", ""),  # someone else's
        ("göğsüm sıkışıyor, dinlenince geçmiyor", ""),  # not eased
        ("durunca geçiyor", ""),  # no chest pain told
        ("dururken de göğsüm sıkışıyor, merdivende de", ""),  # at rest too: not only exertion
    ],
)
def test_f1_never_fills_breath_others_or_rest_pain(text: str, before: str) -> None:
    found = _cues(text, "kardiyoloji", before=before)
    assert "cp_trigger" not in found and "cp_relief_rest" not in found, found


def test_f1_only_items_the_pack_has() -> None:
    assert "cp_trigger" not in _REPO.pack("dahiliye").items
    assert {"cp_trigger", "cp_relief_rest"}.isdisjoint(_cues(P1, "dahiliye"))


def test_f1_a_reply_needs_its_own_chest_words_for_the_trigger() -> None:
    specs = [s for s in _specs("kardiyoloji") if s["item_id"] != "cp_breathless"]
    found = {i: v for i, v, _ in reply_facts_from_text("biraz evet, merdivende", specs, story=P1[:33])}
    assert "cp_trigger" not in found  # the reply was about breath on the stairs
    found = {i: v for i, v, _ in reply_facts_from_text("merdivende sıkışıyor", specs, story=P1[:33])}
    assert found.get("cp_trigger") == "exertion"


# --------------------------------------------------------------------------- F8


def test_f8_p2_headache_story_is_read_by_the_rules() -> None:
    found = _story()
    assert found["headache_present"] == "yes"
    assert found["headache_side"] == "yes"
    assert found["aura_present"] == "yes"
    assert found["aura_minutes"] == 20
    assert found["headache_features"] == ["nausea", "light"]
    assert found["headache_frequency"] == "weekly"
    assert found["family_history"] == ["other"]
    assert found["analgesic_days_month"] == 30
    items = _REPO.pack("noroloji").items
    for item_id in ("headache_features", "headache_frequency"):
        codes = {o.code for o in items[item_id].options}
        value = found[item_id]
        assert set(value if isinstance(value, list) else [value]) <= codes
    assert set(found["family_history"]) <= {o.code for o in items["family_history"].options}


@pytest.mark.parametrize(
    ("text", "item_id"),
    [
        ("ışığa bakamıyorum", "headache_features"),  # no headache told
        ("şimşek gibi bir şey yok", "aura_present"),
        ("haftada 2 kez ağrı kesici içiyorum", "headache_frequency"),  # the painkiller's frequency
        ("haftada 2 kusuyorum", "headache_frequency"),  # another symptom's
        ("sağ tarafım uyuşuyor", "headache_side"),  # numbness, not the headache's side
        ("iki tarafta da ağrıyor", "headache_side"),
        ("annemde migren yok", "family_history"),
        ("eşim şeker hastası", "family_history"),  # a spouse is not family history
        ("anneannem şeker hastası", "family_history"),  # nor a grandparent
        ("ağrı kesici içmiyorum", "analgesic_days_month"),
    ],
)
def test_f8_never_guesses(text: str, item_id: str) -> None:
    before = "" if text == "ışığa bakamıyorum" else "başım ağrıyor"
    assert item_id not in _cues(text, "noroloji", before=before)


def test_f8_aura_minutes_from_the_next_clause_that_says_how_long() -> None:
    found = _cues("başım ağrıyor. önce ışıklar çakıyor, yarım saat sürüyor", "noroloji")
    assert found["aura_present"] == "yes" and found["aura_minutes"] == 30


# --------------------------------------------------------------------------- F9


def test_f9_p5_onset_is_the_complaint_clause_not_the_ear() -> None:
    assert [(i, v) for i, v, _, _ in onset_facts_from_narrative(P5)] == [
        ("onset", "few_days"),
        ("onset_unit", "gun"),
        ("onset_amount", 3),
        ("onset_days_count", 3),
    ]


def test_f9_p6_a_sub_event_this_morning_is_never_the_onset() -> None:
    # Sim review r25 D5 (r24 S7): "bir haftadır" is one bucket by ONSET_RULE (weeks), never "bu sabah".
    assert [(i, v) for i, v, _, _ in onset_facts_from_narrative(P6)][:3] == [
        ("onset", "weeks"),
        ("onset_unit", "hafta"),
        ("onset_amount", 1),
    ]
    text = "2 haftadır başım dönüyor. bu sabah sağ kolum uyuştu, 15 dakika sonra geçti"
    assert [(i, v) for i, v, _, _ in onset_facts_from_narrative(text)] == [
        ("onset", "weeks"),
        ("onset_unit", "hafta"),
        ("onset_amount", 2),
        ("onset_weeks_count", 2),
    ]


def test_f9_history_durations_say_no_start() -> None:
    # Pack revision 17 (sign-off item 10): "dün" is the onset option "Dün" (was "few_days").
    assert [v for i, v, _, _ in onset_facts_from_narrative("40 yıldır sigara içerim, göğsüm dün sıkıştı")][
        :1
    ] == ["yesterday"]
    assert onset_facts_from_narrative("40 yıldır sigara içerim") == []


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(_REPO)


def _fact(fid: str, item: str, value: Any, related: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "fact_id": fid,
        "item_id": item,
        "value": value,
        "spans": [{"start": 0, "end": 4}],
        "related": related or [],
    }


def _log(dept: str, facts: list[dict[str, Any]] | None = None, turns: int = 1) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=turns, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts or [])
    return log


def test_f9_conflict_keeps_the_first_amount_in_the_told_display(engine: SessionEngine) -> None:
    three_days = [{"item_id": "onset_unit", "value": "gun"}, {"item_id": "onset_amount", "value": 3}]
    log = _log("genel", [_fact("o1", "onset", "few_days", three_days)], turns=2)
    log.add("narrative_submitted", text_ref="t2", source="typed")
    log.add("facts_extracted", text_ref="t2", source="typed", facts=[_fact("o2", "onset", "today")])
    state = engine.replay(log.events)
    [fact] = [f for f in state.pending_confirmations if f["item_id"] == "onset"]
    assert fact["conflict"] is True
    assert "3 gün" in fact["value_tr"]  # the amount the patient said stays visible
    assert fact["related"] == []  # but is not recorded on confirm (A4a)
    assert engine.replay(log.events) == state  # P15


# --------------------------------------------------------------------------- F10


@pytest.mark.parametrize(
    ("text", "answered", "peak"),
    [
        ("su an 3 ama agri tutunca 8 9", 3, 9),
        ("şimdi 2, atakta 7", 2, 7),
        ("en kötü 8", 8, None),  # one number: nothing more to tell
        ("5", 5, None),
        ("agri tutunca 8 9", 9, None),  # the answer is the peak itself
        ("su an 3 ama agri tutunca 8 9", 8, None),
    ],
)
def test_f10_severity_reply_tells_the_peak(text: str, answered: int, peak: int | None) -> None:
    assert peak_from_reply(text, answered) == peak


def test_f10_kin_and_weight_in_a_reply_are_told() -> None:
    specs = _specs("dahiliye")
    found = {i: v for i, v, _ in reply_facts_from_text("ben yok. ama baba şeker hasta", specs)}
    assert found == {"family_history": ["diabetes"]}
    found = {i: v for i, v, _ in reply_facts_from_text("nefes normal. ama ben kilo gitmek, altı kilo", specs)}
    assert found.get("weight_loss") == "yes"


def test_f10_a_reply_to_the_medicine_question_leaves_its_list_to_the_list_question() -> None:
    from onvizit_protocols.medicines import load_lexicons

    specs = [s for s in _specs("dahiliye") if s["item_id"] != "current_medicines"]
    lex = load_lexicons()
    found = {
        i
        for i, _, _ in reply_facts_from_text(
            "tansiyon hapı içiyorum", specs, lexicon=lex, answered="current_medicines"
        )
    }
    assert "medicine_list" not in found and found <= {"hypertension"}
    other = {
        i for i, _, _ in reply_facts_from_text("tansiyon hapı içiyorum", _specs("dahiliye"), lexicon=lex)
    }
    assert "current_medicines" in other


def test_f10_peak_rides_on_the_severity_answer_as_its_derived_value(engine: SessionEngine) -> None:
    """The worst severity is derived from ``severity`` (C1, no rule): the answer's own words state it
    and it is recorded with that answer (the signed "Derived items" rule), never as a reply fact."""
    assert _REPO.pack("genel").items["severity_peak"].derived_from == "severity"
    log = _log("genel")
    log.add("question_presented", item_id="severity", chosen_by="static")
    log.add(
        "answer_recorded",
        item_id="severity",
        value=3,
        skipped=False,
        related=[{"item_id": "severity_peak", "value": peak_from_reply("su an 3 ama agri tutunca 8 9", 3)}],
    )
    state = engine.replay(log.events)
    assert state.answers["severity"]["value"] == 3 and state.answers["severity_peak"]["value"] == 9
    assert state.answers["severity_peak"]["evidence"] == state.answers["severity"]["evidence"]
    log.add("facts_extracted", origin="reply", text_ref="r1", facts=[_fact("p1", "onset_amount", 9)])
    assert any(r["reason"] == "derived_item" for r in engine.replay(log.events).rejected_events)


def test_f10_peak_numbers_far_apart_are_never_guessed() -> None:
    assert peak_from_reply("şimdi 3, tutunca 5 ya da 9", 3) is None


# --------------------------------------------------------------------------- F7 / F13


def _state(
    engine: SessionEngine, dept: str, facts: list[dict[str, Any]], answers: dict[str, Any] | None = None
) -> EngineState:
    log = _log(dept, facts)
    for item_id, value in (answers or {}).items():
        log.answer(item_id, value)
    return engine.replay(log.events)


def _derived(
    engine: SessionEngine, dept: str, facts: list[dict[str, Any]], answers: dict[str, Any] | None = None
) -> dict[str, Any]:
    state = _state(engine, dept, facts, answers)
    signed = _ORTO_SIGNED if dept == "ortopedi" else ()
    return {i: (v, src) for i, v, src in told_derivations(_REPO.pack(dept), state, signed=signed)}


def test_f7_pain_sites_bel_implies_the_back_location(engine: SessionEngine) -> None:
    found = _derived(engine, "ortopedi", [_fact("s", "pain_sites", ["bel", "sag_bacak"])])
    assert found["pain_location"] == ("back", "pain_sites")
    # Two locations: never guessed.
    found = _derived(engine, "ortopedi", [_fact("s", "pain_sites", ["bel", "boyun"])])
    assert "pain_location" not in found


def test_f7_child_fever_max_implies_fever(engine: SessionEngine) -> None:
    """Sim review r28 R1 (decision 117): ``child_fever`` is read by the RED ``r_infant_fever`` and the YELLOW
    ``y_infant_fever_unknown``, so a told highest fever no longer fills it: the fever question is asked."""
    assert "child_fever" not in _derived(engine, "pediatri", [_fact("f", "child_fever_max", 39)])
    assert "child_fever" not in _derived(engine, "pediatri", [_fact("f", "child_fever_max", 37)])


def test_f7_headache_implies_pain_now(engine: SessionEngine) -> None:
    found = _derived(engine, "noroloji", [_fact("h", "headache_present", "yes")])
    assert found["pain_present"] == ("yes", "headache_present")


def test_f13_no_long_term_illness_implies_no_diabetes_and_no_hypertension(engine: SessionEngine) -> None:
    found = _derived(engine, "ortopedi", [], {"chronic_illness": "no"})
    assert found["diabetes"] == ("no", "chronic_illness") and found["hypertension"] == (
        "no",
        "chronic_illness",
    )
    # Sim review r28 R1 (decision 117): noroloji's YELLOW ``y_neuro_red_diabetes_glucose`` reads ``diabetes``,
    # so there it is asked; the blood pressure (no rule reads it) is still implied.
    found = _derived(engine, "noroloji", [], {"chronic_illness": "no"})
    assert "diabetes" not in found and found["hypertension"] == ("no", "chronic_illness")


def test_f13_told_hypertension_fills_the_illness_list(engine: SessionEngine) -> None:
    dept = "ortopedi"
    found = _derived(engine, dept, [_fact("t", "hypertension", "yes")])
    assert found["chronic_illness"] == ("yes", "hypertension")
    # The list opens once the illness is told (pending): its value is the signed label.
    log = _log(dept, [_fact("t", "hypertension", "yes")])
    log.answer("chronic_illness", "yes")
    state = engine.replay(log.events)
    found = {i: v for i, v, _ in told_derivations(_REPO.pack(dept), state)}
    assert found["chronic_illness_list"] == _REPO.pack(dept).items["hypertension"].label_tr


def test_f13_chronic_conditions_none_is_left_to_sign_off(engine: SessionEngine) -> None:
    found = _derived(engine, "dahiliye", [], {"chronic_conditions": ["none"]})
    assert "chronic_illness" not in found  # decision table E8 (clinical owner): still asked


def test_derivations_are_pending_never_answers_and_replay_the_same(engine: SessionEngine) -> None:
    log = _log("noroloji", [_fact("h", "headache_present", "yes")])
    state = engine.replay(log.events)
    for item_id, value, source in told_derivations(_REPO.pack("noroloji"), state):
        log.add(
            "facts_extracted",
            origin="implied",
            text_ref=f"fact:{source}",
            facts=[_fact(f"i-{item_id}", item_id, value)],
        )
    state = engine.replay(log.events)
    told = {f["item_id"]: f for f in state.pending_confirmations}
    assert told["pain_present"]["origin"] == "implied" and "pain_present" not in state.answers
    assert told_derivations(_REPO.pack("noroloji"), state) == []  # nothing twice
    assert engine.replay(log.events) == state


def test_derivations_never_after_red_or_in_the_end_check(engine: SessionEngine) -> None:
    state = _state(engine, "noroloji", [_fact("h", "headache_present", "yes")])
    assert told_derivations(_REPO.pack("noroloji"), state.model_copy(update={"final_check": True})) == []
    assert (
        told_derivations(_REPO.pack("noroloji"), state.model_copy(update={"red": {"script_id": "x"}})) == []
    )


# --------------------------------------------------------------------------- F14


def test_f14_complaint_is_the_first_complaint_clauses() -> None:
    text = "  ".join([f"{t}." if not t.endswith(("?", ".")) else t for t in P2_TURNS])
    words, start, end = complaint_from_narrative(text) or ("", 0, 0)
    assert words.startswith("başım ağrıyor 2 yıldır")
    assert "migren" not in words and "tümör" not in words and "ağrı kesici" not in words
    assert text[start:end] == words
    assert concerns_from_narrative(text) == ["bu tümör mü??"]
    words, *_ = complaint_from_narrative(P1) or ("",)
    assert "sigara" not in words and "tansiyon" not in words and words.startswith("merdiven")


def test_f14_history_first_then_the_complaint() -> None:
    words, *_ = complaint_from_narrative("40 yıldır sigara içerim. göğsüm sıkışıyor") or ("",)
    assert words == "göğsüm sıkışıyor"
    # A turn of history alone keeps its words (the complaint is never lost).
    words, *_ = complaint_from_narrative("şekerim var, kontrole geldim") or ("",)
    assert words == "kontrole geldim"
    words, *_ = complaint_from_narrative("şekerim var, tansiyonum var") or ("",)
    assert words == "şekerim var, tansiyonum var"
    # A complaint that names a condition stays: "şekerim yükseldi" is not history.
    words, *_ = complaint_from_narrative("şekerim yükseldi, ağzım kuruyor") or ("",)
    assert words == "şekerim yükseldi, ağzım kuruyor"
