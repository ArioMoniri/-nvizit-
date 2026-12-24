"""Sim review round 13 (rules only: the GPU warming all round): booth flow and record defects.

* M4: "burada, orta yani. gobek" is the area around the navel, never the lower belly and the flank
  ("bilmiyorum" read as "bele", "yani" as "yan"); "yok gitmiyor, sadece orada", "bir yere gitmiyor" and
  "vurmuyor" to "Ağrınız başka bir yere de vuruyor mu?" are "Yayılmıyor", never "Yandan kasığa doğru"
  ("sadece" read as "side"). An answer read from words with a check (``answer_recorded.check``) also
  waits in the end check; a reject there takes it back and its question is asked again.
* M6: "geceleri nefes alamıyorum … uyanıyorum" tells no breathlessness at rest now; the story closed by
  a told red flag opens again (``narrative_reopened``) once that flag is answered "no".
* M8: "kalkınca da başım dönüyor biraz", "ayağa kalkınca gözüm kararıyor" tell the gastroenterology
  pack's orthostatic red flag (``abd_faint``, still asked directly), never the headache's visual item.
* m4: "kuru öksürük" tells no sputum; a told knee with the side said is "Sağ diz" among the pain sites;
  a pain's severity is its pain score; a told "Sağ diz" (it opens no red flag) waits for the end check
  instead of being asked again after the orthopaedic site question.

Every quoted reply is the simulated patient's own, as typed, read against the real pack items.
"""

from __future__ import annotations

from typing import Any

import pytest
from eventlog import Log
from test_r9_reader import REG, term

from onvizit_protocols import SessionEngine
from onvizit_protocols.answer_support import interpret_answer
from onvizit_protocols.narrative_fill import alert_fact_from_narrative, cue_facts_from_narrative
from onvizit_protocols.told_derivations import told_derivations, triage_inputs
from onvizit_protocols.understand import understand

N = "needs_check"
LOCATION = term("dahiliye", "abd_location")
RADIATION = term("dahiliye", "abd_radiation")
CP_RADIATION = term("kardiyoloji", "cp_radiation")


def read(item, text: str) -> list[tuple[Any, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def specs(dept: str) -> list[dict[str, Any]]:
    pack = REG.pack(dept)
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options or []],
        }
        for i, it in pack.items.items()
    ]


def told(text: str, dept: str, reply: bool = False) -> dict[str, Any]:
    return {i: v for i, v, *_ in cue_facts_from_narrative(text, specs(dept), reply=reply)}


# --------------------------------------------------------------------------- M4 the location reading


@pytest.mark.parametrize(
    "text", ["bilmiyorum... burada, orta yani. gobek", "burada, orta yani. gobek", "gobek", "göbeğimde"]
)
def test_m4_the_navel_alone_is_around_the_navel(text: str) -> None:
    assert read(LOCATION, text) == [("gobek_cevresi", N)]


@pytest.mark.parametrize("text", ["göbeğimin altı", "göbeğin üstünde", "göbek değil, sağ alt"])
def test_m4_a_direction_with_the_navel_is_never_around_it(text: str) -> None:
    assert ("gobek_cevresi", N) not in read(LOCATION, text)


def test_m4_the_keyword_reader_reads_no_filler_as_an_option() -> None:
    """ "bilmiyorum" shares the consonants of "bele", "sadece" those of "side": other words."""
    assert "yan_bel" not in [
        c.value for c in interpret_answer(LOCATION, "bilmiyorum... burada, orta yani. gobek")
    ]
    assert [c.value for c in interpret_answer(RADIATION, "yok gitmiyor, sadece orada")] == []


@pytest.mark.parametrize(
    "text", ["yok gitmiyor, sadece orada", "bir yere gitmiyor", "vurmuyor", "yok, hep orada", "yayılmıyor"]
)
def test_m4_a_pain_that_stays_put_is_the_none_option(text: str) -> None:
    assert [v for v, _ in read(RADIATION, text)] == ["yayilmiyor"]
    assert [v for v, _ in read(CP_RADIATION, text)] == ["none"]


@pytest.mark.parametrize("text", ["sırta vuruyor", "sırtıma vuruyor, sadece orada değil"])
def test_m4_a_spreading_pain_is_never_the_none_option(text: str) -> None:
    assert "yayilmiyor" not in [v for v, _ in read(RADIATION, text)]


# --------------------------------------------------------------------------- M4 the end check of answers


def _questions(dept: str = "dahiliye") -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=180)
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished")
    return log


def _check(log: Log, item: str, value: Any) -> None:
    log.add("question_presented", item_id=item, chosen_by="static")
    log.add("answer_recorded", item_id=item, value=value, check=True)


def test_m4_an_answer_read_with_a_check_waits_in_the_end_check() -> None:
    engine = SessionEngine(REG)
    log = _questions()
    _check(log, "chronic_conditions", ["diabetes"])
    state = engine.replay(log.events)
    assert state.answers["chronic_conditions"]["value"] == ["diabetes"]
    waiting = [f for f in state.pending_confirmations if f["item_id"] == "chronic_conditions"]
    assert [(f["value"], f["origin"]) for f in waiting] == [(["diabetes"], "answer_check")]
    # It is no told fact: the story's covered list never shows it.
    assert all(c["item_id"] != "chronic_conditions" for c in state.narrative["covered"])


def test_m4_rejecting_the_check_takes_the_answer_back_and_confirming_keeps_it() -> None:
    engine = SessionEngine(REG)
    log = _questions()
    _check(log, "chronic_conditions", ["diabetes"])
    fid = next(f["fact_id"] for f in engine.replay(log.events).pending_confirmations)
    rejected = Log()
    rejected.events = [*log.events]
    rejected.clock = log.clock
    rejected.add("fact_decided", fact_id=fid, decision="reject")
    assert "chronic_conditions" not in engine.replay(rejected.events).answers
    log.add("fact_decided", fact_id=fid, decision="confirm")
    state = engine.replay(log.events)
    assert state.answers["chronic_conditions"]["value"] == ["diabetes"]
    assert state.answers["chronic_conditions"]["source"] == "answer"


def test_m4_no_check_is_added_without_the_flag_or_for_unknown() -> None:
    engine = SessionEngine(REG)
    log = _questions()
    log.answer("chronic_conditions", ["diabetes"])
    _check(log, "fever_present", "unknown")
    pending = engine.replay(log.events).pending_confirmations
    assert all(f["origin"] != "answer_check" for f in pending)


# --------------------------------------------------------------------------- M6


def test_m6_night_breathlessness_is_no_breathlessness_at_rest_now() -> None:
    text = "son zamanlar cok kötülestı geceleri nefes alamıyorum hırıltı yapıyo uyanıyorum"
    cues = [("nefes", "alamiyor")]
    assert alert_fact_from_narrative(text, "breathless_at_rest", cues) is None
    assert alert_fact_from_narrative("şu an otururken bile nefes alamıyorum", "breathless_at_rest", cues)
    assert alert_fact_from_narrative("nefes alamıyorum", "breathless_at_rest", cues)


def _red_flag_story(max_turns: int = 4) -> Log:
    log = Log()
    log.add("session_started", department_booked="gogus_hastaliklari", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="gogus_hastaliklari")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=max_turns, time_cap_s=180)
    fact = {"fact_id": "f1", "item_id": "breathless_at_rest", "value": "yes", "spans": []}
    log.add("facts_extracted", facts=[fact], yellow_review=[])
    log.add("narrative_finished", reason="red_flag")
    return log


def test_m6_the_story_opens_again_once_its_red_flag_is_answered_no() -> None:
    engine = SessionEngine(REG)
    log = _red_flag_story()
    state = engine.replay(log.events)
    assert state.screen == "question" and state.question["item_id"] == "breathless_at_rest"
    log.answer("breathless_at_rest", "no")
    log.add("narrative_reopened", item_id="breathless_at_rest")
    state = engine.replay(log.events)
    assert state.screen == "narrative" and state.narrative["open"]
    assert state.narrative["turns"] == 1 and state.narrative["closed_reason"] is None
    # The patient goes on with the story; "done" closes it and the questions follow.
    log.add("narrative_submitted", text_ref="t2", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    assert state.screen == "question" and state.narrative["closed_reason"] == "patient_done"


def test_m6_the_story_opens_again_only_once_and_only_with_turns_left() -> None:
    engine = SessionEngine(REG)
    log = _red_flag_story(max_turns=1)
    log.answer("breathless_at_rest", "no")
    log.add("narrative_reopened", item_id="breathless_at_rest")
    state = engine.replay(log.events)
    assert state.screen == "question"
    assert any(r.get("reason") == "narrative_not_reopenable" for r in state.rejected_events)


# --------------------------------------------------------------------------- M8


@pytest.mark.parametrize(
    "text",
    [
        "kalkinca da basim donuyo biraz",
        "ayağa kalkınca gözüm kararıyor",
        "kaburganin alti yaniyor. kalkinca da basim donuyo biraz",
    ],
)
def test_m8_dizziness_on_standing_tells_the_orthostatic_red_flag(text: str) -> None:
    facts = told(text, "gastroenteroloji")
    assert facts.get("abd_faint") == "yes"
    assert "ha_visual" not in facts


def test_m8_a_denied_dizziness_tells_nothing() -> None:
    assert "abd_faint" not in told("kalkınca başım dönmüyor", "gastroenteroloji")


# --------------------------------------------------------------------------- m4


def test_m4_minor_a_dry_cough_brings_up_no_sputum() -> None:
    assert (
        told("evet var, özellikle gece. kuru öksürük", "gogus_hastaliklari", reply=True)["sputum"] == "none"
    )


def _state(answers: dict[str, Any], told_facts: dict[str, Any], active: list[str]) -> dict[str, Any]:
    return {
        "screen": "question",
        "red": None,
        "final_check": False,
        "answers": {k: {"value": v} for k, v in answers.items()},
        "pending_confirmations": [{"item_id": k, "value": v} for k, v in told_facts.items()],
        "active_items": active,
        "presented": [{"item_id": k} for k in answers],
        "skipped": [],
        "waived": {},
    }


def test_m4_minor_a_knee_with_its_side_is_the_side_s_knee_among_the_pain_sites() -> None:
    pack = REG.pack("ortopedi")
    state = _state({"pain_location": "knee"}, {}, ["pain_sites", "pain_present"])
    # Pack revision 33 (on-site round 4, decision 160): the RED rule `r_fall_hip_cannot_bear` reads
    # `pain_sites`, and a triage input is asked, never filled by a code derivation (sim review r28 R1,
    # decision 117), so the side's knee is no longer derived in ortopedi.
    assert "pain_sites" in triage_inputs(pack)
    assert all(i != "pain_sites" for i, _, _ in told_derivations(pack, state, location_side="sag"))
    # Signed by a decision-table ``implies`` row, the derivation is the side's knee as before.
    signed = [("pain_location", "pain_sites")]
    derived = told_derivations(pack, state, location_side="sag", signed=signed)
    assert ("pain_sites", ["sag_diz"], "pain_location") in derived
    assert all(i != "pain_sites" for i, _, _ in told_derivations(pack, state, signed=signed))


def test_m4_minor_a_pain_s_severity_is_its_pain_score() -> None:
    pack = REG.pack("beyin_cerrahisi")
    state = _state({"headache_present": "yes", "severity": 7}, {}, ["pain_score"])
    assert ("pain_score", 7, "severity") in told_derivations(pack, state)
    state = _state({"severity": 7}, {}, ["pain_score"])
    assert all(i != "pain_score" for i, _, _ in told_derivations(pack, state))


def test_m4_minor_a_told_pain_site_is_still_checked_at_once() -> None:
    """A told pain site ("Sağ diz", "Bel") is checked at once, never left for the end check: the check is
    where the patient adds the site that opens the back-pain red flags (sim review r13 follow-up)."""
    engine = SessionEngine(REG)
    log = Log()
    log.add("session_started", department_booked="ortopedi", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="ortopedi")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=180)
    facts = [
        {"fact_id": "a", "item_id": "pain_sites", "value": ["sag_diz"], "spans": []},
        {"fact_id": "b", "item_id": "pain_present", "value": "yes", "spans": []},
    ]
    log.add("facts_extracted", facts=facts, yellow_review=[])
    log.add("narrative_finished")
    state = engine.replay(log.events)
    assert "pain_sites" not in state.deferred
    back = Log()
    back.add("session_started", department_booked="ortopedi", language="tr")
    back.add("consent_given", scopes=["care"], terms_version="v1")
    back.add("department_set", code="ortopedi")
    back.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=180)
    back.add("facts_extracted", facts=[{**facts[0], "value": ["bel"]}], yellow_review=[])
    back.add("narrative_finished")
    assert "pain_sites" not in engine.replay(back.events).deferred


# --- Sim review r13 m11: readback wording ---------------------------------------------------------------


def _brief(dept: str, answers: dict[str, Any]) -> str:
    from onvizit_protocols.summary import build_patient_summary

    summary = build_patient_summary(REG.pack(dept), list(answers), answers, [], set(), "GREEN", None)
    return str(summary["readback_text_tr"])


def _a(value: Any) -> dict[str, Any]:
    return {"value": value, "evidence": [{"kind": "answer", "ref": "event:1"}]}


def test_r13_m11_onset_reads_once_with_its_number() -> None:
    text = _brief(
        "dermatoloji",
        {
            "chief_complaint": _a("kaşıntı var"),
            "onset": _a("weeks"),
            "onset_amount": _a(3),
            "onset_unit": _a("hafta"),
            "onset_weeks_count": _a(3),
        },
    )
    assert text.count("3 hafta") == 1, text
    assert "Başlayalı geçen hafta" not in text
    assert "birimi" not in text


def test_r13_m11_onset_count_after_a_bucket_reads_in_the_onset_sentence() -> None:
    text = _brief(
        "dermatoloji",
        {"chief_complaint": _a("kaşıntı var"), "onset": _a("weeks"), "onset_weeks_count": _a(3)},
    )
    assert "Şikâyetiniz 3 hafta önce başladı." in text, text
    assert "Başlayalı geçen hafta" not in text


def test_r13_m11_no_regular_medicine_line_once_a_medicine_list_is_told() -> None:
    text = _brief(
        "ortopedi",
        {
            "chief_complaint": _a("dizim ağrıyor"),
            "current_medicines": _a("no"),
            "medicine_list": _a("Ara sıra: Parol"),
        },
    )
    assert "Parol" in text
    assert "ilaç olmadığını" not in text and "kullanılan ilaç" not in text.lower(), text


def test_r13_m6_awake_clauses_leave_out_the_night_only_clause() -> None:
    from onvizit_protocols.narrative_fill import awake_clauses

    assert awake_clauses("geceleri nefes alamıyorum, uyanıyorum") == []
    assert awake_clauses("şu an da nefes alamıyorum, geceleri de uyanıyorum") == ["şu an da nefes alamıyorum"]
