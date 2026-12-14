"""Sim review round 6 (2026-12-11): R6-M3, R6-M4, R6-M5, R6-M6, R6-M7. Every quoted patient reply, read
against the real pack items (and the department decision tables' cues, as the booth reads them).

* R6-M3: to the regular-use question, a medicine named with a use verb in the patient's own, non-negated
  clause is a checked yes ("dedim ya tansiyon hapi iciyrum"), never an abstention.
* R6-M6: "öyle bir şey" is glue: "yok bilmeyrum oyle bisey" is a checked no. Normaliser: "hergun",
  "aydur"; the list reader reads "hergun" as every day.
* R6-M4: a neighbour ("komşu …") is someone else; reported speech ("… mı içiyon dedi") is someone else's
  words; a medicine denied in the very next clause ("…, içmiyorum ki") is not the patient's.
* R6-M5: no implied "no" from a "Hiçbiri" said with not knowing ("ben bilmiyorum, hiç doktor yok"); a
  denial that names a body site ("karın ağrı yok") is never the general "no pain".
* R6-M7: a radiation verb ("sağ bacağa iniyo") names a pain site once the story named pain.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.decision_model import alert_cues, load_tables
from onvizit_protocols.item_mentions import reply_fact_drop
from onvizit_protocols.medicines import parse_medicines
from onvizit_protocols.narrative_fill import cue_facts_from_narrative, medicine_clauses, merge_medicine_text
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import KIN, reported_speech, says_not_known, tokens, understand

CONTENT = Path(__file__).resolve().parents[3] / "content"
REG = PackRegistry.load(CONTENT / "packs")
TABLES = load_tables(CONTENT / "decision")
N = "needs_check"


def term(dept: str, item_id: str) -> ItemTerms:
    locs = [REG.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    t = item_terms(REG.pack(dept), item_id, locs)
    return replace(t, cues=alert_cues(TABLES[dept], item_id)) if dept in TABLES else t


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


MEDS = term("dahiliye", "current_medicines")
ALLERGY = term("dahiliye", "allergies")
CHRONIC = term("dahiliye", "chronic_conditions")
PAIN = term("dahiliye", "pain_present")
P4 = "aspirin, ağrı kesici, metformin. komşu … o da demir hapı mı içiyon dedi, içmiyorum ki"


# --------------------------------------------------------------------------- R6-M3


@pytest.mark.parametrize(
    "text",
    [
        "dedim ya tansiyon hapi iciyrum",  # P1, live: was an abstention (said_before)
        "şeker ilacı kullanıyorum dedim ya",
        "dedim ya tansiyon ilacı kullanıyom",
        "söyledim ya metformin içiyorum",
        "dedim ya sabah aksam insulin yapiyorum",
    ],
)
def test_r6_m3_a_medicine_named_with_a_use_verb_is_a_checked_yes(text: str) -> None:
    assert read(MEDS, text) == [("yes", N)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Pack revision 15 (sign-off item 24, reverses R7-m5): occasional use is a checked yes.
        ("yok. agrikesici iciyom arada", [("yes", N)]),
        ("yok. ağrı kesici içiyom ara sıra", [("yes", N)]),
        ("tansiyon hapı içmiyorum dedim ya", [("no", N)]),
        ("hayır, ilaç kullanmıyorum", [("no", "confident")]),
    ],
)
def test_r6_m3_negated_or_occasional_use_is_never_a_yes(text: str, expected: list[Any]) -> None:
    assert read(MEDS, text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "dedim ya annem tansiyon hapı içiyor",  # a relative's medicine
        "dedim ya komşum tansiyon hapı içiyor",
        "dedim ya demir hapı mı içiyon dedi",  # someone asked, the patient did not say
    ],
)
def test_r6_m3_someone_elses_medicine_is_no_yes(text: str) -> None:
    assert ("yes", N) not in read(MEDS, text)


# --------------------------------------------------------------------------- R6-M6


@pytest.mark.parametrize(
    "text",
    [
        "yok bilmeyrum oyle bisey",  # P1, live: was "unknown"
        "yok bilmiyorum öyle bir şey",
        "bilmiyorum öyle bişey yok",
    ],
)
def test_r6_m6_oyle_bir_sey_is_glue_a_checked_no(text: str) -> None:
    # Sim review r15 m4: with "bilmiyorum" the allergy answer is unknown (checked), never "no"; "öyle bir
    # şey" stays glue (no abstention).
    assert read(ALLERGY, text) == [("unknown", N)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("öyle bir şey yok", [("no", "confident")]),
        ("öyle bir şey olmadı", [("no", "confident")]),
        ("bilmiyorum", [("unknown", "confident")]),
        ("biraz öyle", [("yes", "confident")]),  # "öyle" alone is still a yes word
    ],
)
def test_r6_m6_oyle_bir_sey_readings(text: str, expected: list[Any]) -> None:
    assert read(ALLERGY, text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("neredeyse hergun", "neredeyse her gün"),
        ("hergun iciyom", "her gün içiyorum"),
        ("2 aydur", "2 aydır"),
        ("iki aydur agriyo", "iki aydır ağrıyor"),
        ("yok bilmeyrum oyle bisey", "yok bilmiyorum öyle bir şey"),
        ("sag bacaga iniyo ayaga kadar", "sağ bacağa iniyor ayağa kadar"),
    ],
)
def test_r6_m6_normaliser(text: str, expected: str) -> None:
    assert normalise_tr(text) == expected


def test_r6_m6_hergun_is_every_day_in_the_list() -> None:
    (entry,) = parse_medicines("parol neredeyse hergun")
    assert entry.ingredient == "parasetamol"
    assert entry.frequency is not None and entry.frequency["per"] == "day"


# --------------------------------------------------------------------------- R6-M4


@pytest.mark.parametrize("word", ["komsu", "komsuya", "komsum", "komsumun", "komsular"])
def test_r6_m4a_a_neighbour_is_someone_else(word: str) -> None:
    assert KIN.match(word)


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("o da demir hapı mı içiyon dedi", True),
        ("komşum hanım demir içiyor musun diye sordu", True),
        ("doktor tansiyon hapı içiyon mu dedi", True),
        ("şeker var diyorlar", False),  # the patient's own diagnosis, heard from doctors
        ("doktor şekerin var dedi", False),
        ("tansiyon hapı içiyorum dedim", False),  # the patient's own words
    ],
)
def test_r6_m4b_reported_speech(text: str, said: bool) -> None:
    assert reported_speech([w for w in tokens(text) if w != "?"]) is said


@pytest.mark.parametrize(
    "text",
    [
        P4,  # P4's full sentence
        "komşu … o da demir hapı mı içiyon dedi, içmiyorum ki",
        "komşuya sordum o da demir hapı mı içiyon dedi, içmiyorum ki",
        "o da demir hapı mı içiyon dedi",  # reported speech alone
        "demir hapı, içmiyorum ki",  # denied in the next clause
        "komşum hanım demir hapı içiyor",
    ],
)
def test_r6_m4_no_demir_entry(text: str) -> None:
    assert not [e for e in parse_medicines(text) if e.ingredient == "demir"]


def test_r6_m4_p4_keeps_her_own_medicines() -> None:
    got = [e.ingredient for e in parse_medicines(P4)]
    assert got == ["asetilsalisilik asit", None, "metformin"]


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("aspirin içiyorum, başka bir şey içmiyorum", ["asetilsalisilik asit"]),
        ("metformin kullanıyorum, aspirin de", ["metformin", "asetilsalisilik asit"]),
        ("demir hapı içiyorum. doktor içiyon mu dedi", ["demir"]),  # her own words in their clause
    ],
)
def test_r6_m4_own_medicines_stay(text: str, kept: list[str]) -> None:
    assert [e.ingredient for e in parse_medicines(text)] == kept


def test_r6_m4_story_medicine_clauses_leave_hearsay_and_denied_out() -> None:
    spans = medicine_clauses(P4)
    assert not any("demir" in P4[a:b] for a, b in spans)
    value, _ = merge_medicine_text("aspirin, ağrı kesici, metformin", P4, [(0, 31)])
    assert "demir" not in value


def test_r6_m4_current_medicines_reads_past_the_hearsay() -> None:
    assert read(MEDS, "komşu … o da demir hapı mı içiyon dedi, içmiyorum ki") == [("no", N)]


# --------------------------------------------------------------------------- R6-M5


@pytest.mark.parametrize(
    ("text", "unsure"),
    [
        ("babam seker var. ben bilmiyorum, hic doktor yok. hicbiri yani", True),  # P7, live
        ("hiç doktora gitmedim", True),
        ("doktora gitmedim ki", True),
        ("hiçbiri", False),
        ("hiçbiri yok", False),
        ("doktor bir şey demedi, hiçbiri", False),
    ],
)
def test_r6_m5a_says_not_known(text: str, unsure: bool) -> None:
    assert says_not_known(text) is unsure


def _story() -> Log:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=[])
    return log


def test_r6_m5a_none_said_unsure_implies_no_negatives() -> None:
    engine = SessionEngine(PackRegistry.load(REPO_PACKS))
    log = _story()
    log.add("question_presented", item_id="chronic_conditions", chosen_by="static")
    log.add("answer_recorded", item_id="chronic_conditions", value=["none"], skipped=False, unsure=True)
    state = engine.replay(log.events)
    assert state.answers["chronic_conditions"]["value"] == ["none"]
    implied = [f for f in state.pending_confirmations if f.get("origin") == "implied"]
    assert implied == []  # diabetes and hypertension are asked, never "Hayır" by implication
    assert engine.replay(log.events) == state  # P15


def test_r6_m5a_a_plain_none_still_implies() -> None:
    engine = SessionEngine(PackRegistry.load(REPO_PACKS))
    log = _story()
    log.answer("chronic_conditions", ["none"])
    state = engine.replay(log.events)
    implied = {f["item_id"]: f["value"] for f in state.pending_confirmations if f.get("origin") == "implied"}
    assert implied == {"diabetes": "no", "hypertension": "no"}


@pytest.mark.parametrize(
    ("value", "text", "reason"),
    [
        ("no", "karin agri yok", "site_denial"),  # P7, live
        ("no", "başım ağrımıyor", "site_denial"),
        ("no", "belimde ağrı yok", "site_denial"),
        ("no", "ağrım yok", None),
        ("yes", "karnım ağrıyor", None),
    ],
)
def test_r6_m5b_a_site_denial_is_no_general_no_pain(value: str, text: str, reason: str | None) -> None:
    assert reply_fact_drop(PAIN, value, text, CHRONIC, related=False) == reason


# --------------------------------------------------------------------------- R6-M7


def _specs(dept: str) -> list[dict[str, Any]]:
    pack = REG.pack(dept)
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in pack.items.items()
    ]


@pytest.mark.parametrize(
    ("text", "before", "sites"),
    [
        ("belim agriyo. 2 aydir. sag bacaga iniyo ayaga kadar", "", ["bel", "sag_bacak"]),
        ("2 aydir. sag bacaga iniyo ayaga kadar", "belim agriyo", ["sag_bacak"]),  # P3: another turn
        ("belim ağrıyor, sol bacağıma vuruyor", "", ["bel", "sol_bacak"]),
        ("belimde ağrı var. sağ bacağıma yayılıyor", "", ["bel", "sag_bacak"]),
        ("2 aydir. sag bacaga iniyo ayaga kadar", "", None),  # no pain named: no site
        ("merdivenden iniyorum, sag bacak", "", None),
    ],
)
def test_r6_m7_radiation_names_a_site_after_pain(text: str, before: str, sites: list[str] | None) -> None:
    got = {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs("ortopedi"), before=before)}
    assert got.get("pain_sites") == sites


def test_r6_m4_cue_fill_leaves_reported_speech_out() -> None:
    got = {i for i, *_ in cue_facts_from_narrative("doktor sigara içiyon mu dedi", _specs("kardiyoloji"))}
    assert "smoking" not in got
    got = {i for i, *_ in cue_facts_from_narrative("40 yildur sigara icerum", _specs("kardiyoloji"))}
    assert "smoking" in got


@pytest.mark.parametrize(
    "text",
    ["yok. agrikesici iciyom arada", "ağrı kesici içiyom arada", "ağrıkesici bazen içiyorum"],
)
def test_r6_m4_p3_an_occasional_painkiller_is_an_as_needed_entry(text: str) -> None:
    (entry,) = parse_medicines(text)
    assert entry.drug_class == "analgesic" and entry.reason == "class_only"
    assert entry.frequency is not None and entry.frequency["as_needed"] is True


def test_r6_m4_bu_arada_is_not_as_needed() -> None:
    (entry,) = parse_medicines("bu arada parol içiyorum")
    assert entry.frequency is None
