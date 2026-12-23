"""Sim review round 14 (rules only: the AI reader unavailable all round): pain-gate integrity.

* M3: the generic pain block leaked into non-pain complaints (an itch, asthma tightness). An insisted
  denial of the pain a question takes for granted ("agri yok ki, kasinti var dedim. ellerde", "agrim yok
  diyorum ya! kasinti", "ne alakasi var, agrimiyo. sadece kasiniyo", "ya agrı yok diyorum, hayır") is a
  correction (``premise_denied``), never a site, a frequency or a "why". A reply's bare site ("sadece
  ellerde") gives no pain its site; a pain item told only as an implied fact derives nothing further.
* M4: the items a pain gate alone opened are taken back (``answers_retracted``) once it is not "yes".
* M5: "göğsüm sıkışıyor" in an asthma story is no told chest pain and no chest pain site.
* M6: "su an 3 falan, geceleri 7 8 oluyo" to the severity question offers 3 first; the night's 7-8 is
  the peak (8).
* m11: vomiting asked in two modules is one answer.
* m14: the read-back says a site, a score or a number once and never ends a line with two stops.

Every quoted reply is the simulated patient's own, as typed in the round-14 transcripts.
"""

from __future__ import annotations

from typing import Any

import pytest
from eventlog import Log
from test_r9_reader import REG, term
from test_r13_flow import specs, told

from onvizit_protocols import SessionEngine
from onvizit_protocols.narrative_fill import peak_from_reply, site_facts_from_text
from onvizit_protocols.summary import readback_text
from onvizit_protocols.told_derivations import gate_of, gate_retractions, told_derivations
from onvizit_protocols.understand import PREMISE_DENIED, understand

ASTHMA_STORY = [
    "merhaba, astımım var kucuklukten beri. son zamanlar cok sıkıştırıyo ozellikle geceleri, nefes "
    "alamıyorum hırıltı yapıyo uyanıyorum",
    "babannemlerde pisik var ona gidince daha da kotu oluyo, evde toz olunca da. mavi ventalini "
    "kullanıyorum haftada 4 5 kere oldu son zamanlar",
    "bi de gogsum sıkısıyo gibi oluyo ama gecince geciyo. o kadar",
]


# --------------------------------------------------------------------------- M3 the reader


@pytest.mark.parametrize(
    ("dept", "item", "text", "denied", "said"),
    [
        ("dermatoloji", "pain_sites", "agri yok ki, kasinti var dedim. ellerde", "agri", "kasinti ellerde"),
        ("dermatoloji", "pain_frequency", "agrim yok diyorum ya! kasinti", "agri", "kasinti"),
        ("dermatoloji", "pain_qualities", "ne alakasi var, agrimiyo. sadece kasiniyo", "agri", "kasiniyo"),
        ("gogus_hastaliklari", "cp_palpation", "agrı yok ki, sıkısma dedim", "agri", "sikisma"),
        ("gogus_hastaliklari", "cp_movement", "ya agrı yok diyorum, hayır", "gogus", ""),
    ],
)
def test_m3_an_insisted_pain_denial_is_a_correction(dept: str, item: str, text: str, denied: str, said: str):
    u = understand(term(dept, item), text)
    assert u.intent == PREMISE_DENIED and not u.candidates, u
    assert u.premise is not None and (u.premise.denied, u.premise.said) == (denied, said)


@pytest.mark.parametrize(
    ("item", "text"),
    [
        ("pain_frequency", "kasinti gelip gidiyo"),  # no denial: read as before
        ("pain_frequency", "gece agri yok, gunduz oluyor"),  # a time-scoped denial is no correction
        ("pain_present", "hayir agri yok"),  # the gate's own question: a plain "no"
        ("pain_sites", "agri yok ama dizim agriyor"),  # a pain affirmed: no denial of the pain
    ],
)
def test_m3_other_replies_are_not_read_as_a_pain_denial(item: str, text: str) -> None:
    assert understand(term("dermatoloji", item), text).intent != PREMISE_DENIED


# --------------------------------------------------------------------------- M3 the derivations


def _state(**kw: Any) -> dict[str, Any]:
    pack = REG.pack(kw.pop("dept", "dermatoloji"))
    return {
        "screen": "question",
        "red": None,
        "final_check": False,
        "answers": {k: {"value": v} for k, v in kw.pop("answers", {}).items()},
        "pending_confirmations": [
            {"item_id": i, "value": v, "origin": o} for i, v, o in kw.pop("pending", [])
        ],
        "active_items": list(pack.items),
        "presented": [],
        "skipped": [],
        "waived": {},
    }


def test_m3_an_implied_pain_site_never_makes_a_pain_now() -> None:
    pack = REG.pack("dermatoloji")
    implied = _state(pending=[("pain_sites", ["sag_el", "sol_el"], "implied")])
    assert all(d[0] != "pain_present" for d in told_derivations(pack, implied))
    said = _state(pending=[("pain_sites", ["sag_el", "sol_el"], "reply")])
    assert ("pain_present", "yes", "pain_sites") in told_derivations(pack, said)


def test_m3_an_implied_pain_now_never_makes_the_severity_a_pain_score() -> None:
    pack = REG.pack("dermatoloji")
    implied = _state(answers={"severity": 6}, pending=[("pain_present", "yes", "implied")])
    assert all(d[0] != "pain_score" for d in told_derivations(pack, implied))
    told_pain = _state(answers={"severity": 6}, pending=[("pain_present", "yes", "narrative")])
    assert ("pain_score", 6, "severity") in told_derivations(pack, told_pain)


def test_m3_a_bare_site_in_a_reply_gives_no_pain_its_site() -> None:
    dermo = [s for s in specs("dermatoloji") if s["item_id"] in ("pain_sites", "skin_sites")]
    reading = site_facts_from_text("yok ates yok, sadece ellerde", dermo, pending=("pain",), reply=True)
    assert all(f[0] != "pain_sites" for f in reading.facts), reading.facts
    # A pain word in the reply's own clause still places it.
    reading = site_facts_from_text("ellerim agriyor", dermo, reply=True)
    assert any(f[0] == "pain_sites" for f in reading.facts), reading.facts


def test_m3_the_gate_of_a_pain_follow_up_is_the_item_that_opens_it() -> None:
    assert gate_of(REG.pack("dermatoloji"), "pain_sites") == "pain_present"
    assert gate_of(REG.pack("dermatoloji"), "pain_frequency") == "pain_present"
    assert gate_of(REG.pack("gogus_hastaliklari"), "cp_palpation") == "chest_pain_present"
    assert gate_of(REG.pack("dermatoloji"), "skin_sites") is None


# --------------------------------------------------------------------------- M3/M4 the retraction


def _derm_with_pain() -> Log:
    log = Log()
    log.add("session_started", department_booked="dermatoloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dermatoloji")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=180)
    fact = {"fact_id": "f1", "item_id": "pain_present", "value": "yes", "spans": []}
    log.add("facts_extracted", facts=[fact], yellow_review=[])
    log.add("narrative_finished")
    log.answer("pain_frequency", "aralikli")
    log.answer("pain_qualities", ["diger"])
    return log


def test_m4_rejecting_the_gate_retracts_what_it_opened() -> None:
    engine = SessionEngine(REG)
    pack = REG.pack("dermatoloji")
    log = _derm_with_pain()
    state = engine.replay(log.events)
    assert {"pain_frequency", "pain_qualities"} <= set(state.answers)
    assert gate_retractions(pack, state, "pain_present") == []  # still told "yes"
    log.add("fact_decided", fact_id="f1", decision="reject")
    state = engine.replay(log.events)
    gone = gate_retractions(pack, state, "pain_present")
    assert set(gone) == {"pain_frequency", "pain_qualities"}
    log.add("answers_retracted", gate="pain_present", item_ids=gone, reason="gate_rejected")
    state = engine.replay(log.events)
    assert not {"pain_frequency", "pain_qualities"} & set(state.answers)
    assert not any(r.get("type") == "answers_retracted" for r in state.rejected_events)


def test_m4_the_engine_refuses_a_retraction_while_the_gate_is_yes() -> None:
    engine = SessionEngine(REG)
    log = _derm_with_pain()
    log.add("answers_retracted", gate="pain_present", item_ids=["pain_frequency"], reason="gate_no")
    state = engine.replay(log.events)
    assert "pain_frequency" in state.answers
    assert any(r.get("reason") == "nothing_to_retract" for r in state.rejected_events)


def test_m4_never_a_red_flag() -> None:
    pack = REG.pack("gogus_hastaliklari")
    state = _state(
        dept="gogus_hastaliklari",
        answers={"chest_pain_present": "no", "cp_abrupt_tearing": "no", "cp_palpation": "no"},
    )
    gone = gate_retractions(pack, state, "chest_pain_present")
    assert "cp_palpation" in gone and "cp_abrupt_tearing" not in gone


@pytest.mark.parametrize(
    ("dept", "gate", "answers", "kept", "rule"),
    [
        # "Adet gecikti: Evet" and the vaginal bleeding, asked under the abdominal pain: r_ectopic_signs
        # never reads the pain, so "no pain now" never closes the ectopic path.
        (
            "kadin_dogum",
            "abdominal_pain",
            {"abdominal_pain": "no", "abd_period_late": "yes", "abd_vaginal_bleeding": "yes"},
            {"abd_period_late", "abd_vaginal_bleeding"},
            "r_ectopic_signs",
        ),
        # Breathlessness with the chest pain feeds r_cp_breathless, which reads pain_present, not the gate.
        (
            "kardiyoloji",
            "chest_pain_present",
            {"chest_pain_present": "no", "cp_breathless": "yes", "cp_character": ["baski"]},
            {"cp_breathless"},
            "r_cp_breathless",
        ),
    ],
    ids=["kadin_dogum_ectopic", "kardiyoloji_breathless"],
)
def test_m4_never_an_input_of_a_red_rule_that_does_not_read_the_gate(
    dept: str, gate: str, answers: dict[str, Any], kept: set[str], rule: str
) -> None:
    """MED-VERIFY-2 (kit 3f.1): a retracted gate never takes back an input of a RED rule whose condition
    does not read that gate; the answer stays on the record, and triage still reads it."""
    from onvizit_protocols.engine import _predicate_items

    pack = REG.pack(dept)
    [red] = [r for r in pack.red_rules if r.id == rule]
    reads = _predicate_items(red.when)
    assert kept <= reads and gate not in reads
    assert all(pack.items[i].module in _opened_by(pack, gate) for i in kept)  # the gate's own follow-ups
    gone = gate_retractions(pack, _state(dept=dept, answers=answers), gate)
    assert not kept & set(gone), gone


def test_m4_a_follow_up_that_only_qualifies_the_pain_is_still_taken_back() -> None:
    """The control: "no pain now" still takes back what only describes the pain (``pain_qualities``), and
    the gate's own RED rule input (r_cp_breathless reads pain_present) too."""
    pack = REG.pack("kardiyoloji")
    state = _state(
        dept="kardiyoloji",
        answers={"pain_present": "no", "pain_qualities": ["baski"], "pain_frequency": "surekli"},
    )
    gone = gate_retractions(pack, state, "pain_present")
    assert "pain_qualities" in gone
    kadin = REG.pack("kadin_dogum")
    state = _state(
        dept="kadin_dogum",
        answers={
            "abdominal_pain": "no",
            "abd_period_late": "yes",
            "pain_present": "no",
            "pain_qualities": ["kramp"],
        },
    )
    assert "pain_qualities" in gate_retractions(kadin, state, "pain_present")


def _opened_by(pack: Any, gate: str) -> set[str]:
    from onvizit_protocols.engine import _predicate_items

    return {m for t in pack.triggers if gate in _predicate_items(t.when) for m in t.activate_modules}


# --------------------------------------------------------------------------- M5


def test_m5_asthma_tightness_is_no_told_chest_pain() -> None:
    before = "\n".join(ASTHMA_STORY[:2])
    facts = told(ASTHMA_STORY[2], "gogus_hastaliklari") | {
        i: v for i, v in told_with_before(ASTHMA_STORY[2], before).items()
    }
    assert "chest_pain_present" not in told_with_before(ASTHMA_STORY[2], before)
    assert "gogus" not in (told_with_before(ASTHMA_STORY[2], before).get("pain_sites") or [])
    assert facts is not None


def told_with_before(text: str, before: str, dept: str = "gogus_hastaliklari") -> dict[str, Any]:
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    return {i: v for i, v, *_ in cue_facts_from_narrative(text, specs(dept), before=before)}


@pytest.mark.parametrize(
    "text",
    [
        "merdiven cikarken bogrum sikisiyi, aylardir boyle. duruyrum geciyi",  # persona 1: angina
        "gogsum sikisiyor, nefesim daraliyor",  # breathless, no asthma: still a chest pain
        "astimim var ama gogsum agriyor",  # a pain word proper
    ],
)
def test_m5_a_chest_pain_outside_an_asthma_tightness_is_still_told(text: str) -> None:
    assert told(text, "kardiyoloji").get("chest_pain_present") == "yes"


# --------------------------------------------------------------------------- M6


def test_m6_the_number_said_for_now_comes_first_and_the_night_is_the_peak() -> None:
    reply = "su an 3 falan, geceleri 7 8 oluyo"
    read = [c.value for c in understand(term("gogus_hastaliklari", "severity"), reply).candidates]
    assert read[0] == 3
    assert peak_from_reply(reply, 3) == 8


# --------------------------------------------------------------------------- m11


def test_m11_vomiting_answered_once_is_the_other_modules_pending_fact() -> None:
    """Sim review r28 R1 (decision 117): both vomiting items are read by a YELLOW rule in dahiliye and
    endokrinoloji (``y_dka_vomiting``; ``y_abd_obstruction_pattern``, ``y_abd_rlq_pattern``), and their time
    frames differ ("son bir iki günde" / "bu ağrı başladığından beri"): neither is filled from the other any
    more, both are asked. ``SAME_ANSWER`` now applies only where neither item is a triage input."""
    for dept in ("dahiliye", "endokrinoloji"):
        pack = REG.pack(dept)
        state = _state(dept=dept, answers={"dka_vomiting": "no"})
        assert "abd_vomiting" not in {i for i, _, _ in told_derivations(pack, state)}
        state = _state(dept=dept, answers={"abd_vomiting": "yes"})
        assert "dka_vomiting" not in {i for i, _, _ in told_derivations(pack, state)}


# --------------------------------------------------------------------------- m14


def _row(item_id: str, label: str, value: str) -> dict[str, Any]:
    return {"item_id": item_id, "label_tr": label, "value_tr": value, "status": "answered"}


def test_m14_the_read_back_says_each_thing_once_with_one_stop() -> None:
    text = readback_text(
        [
            _row("chief_complaint", "Ana şikâyet", "merdiven çıkarken göğsüm sıkışıyor, merdivende."),
            _row("severity", "Şikâyetin şiddeti", "6 / 10"),
            _row("pain_score", "Ağrı puanı", "6 / 10"),
            _row("pain_sites", "Ağrının yeri", "Sağ diz"),
            _row("pain_location", "Ağrının yeri", "Diz"),
        ]
    )
    assert ".." not in text, text
    assert "Ağrı puanı" not in text, text
    assert "Sağ diz, Diz" not in text and "Sağ diz" in text, text
