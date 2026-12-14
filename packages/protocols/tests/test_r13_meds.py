"""Simulation round 13 (rules only): medicines and allergies, each case a quoted reply of the round-13
transcripts (P1 chest pain, P2 dermatitis, P3 knee, P4 dizziness, P6 asthma).

- C1: the "yes" to the regular-medicine question that names lexicon medicines ("ventalin … largopen")
  fills the told medicine list; the names are never lost when only the yes is taken.
- M5: fuzzy keys ("belok" → Beloc, "majesik" → Majezik, "ventalin" → Ventolin, any letter case); the
  ambiguous and everyday-word guards stand; a one-off use is kept; "kolesterol ilacı ator" is a
  condition and a medicine, never a disease sentence; the said filler ("hah", "galiba", "dedim ya") is
  not stored; "glifo" stays a check (a truncation alias needs the pharmacist's sign-off).
- m7: the allergen lexicon reads "pamador" and "nikel küpe"; the reaction stays next to its allergen.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.medicines import load_lexicons, parse_allergies, parse_medicines, strip_list_filler
from onvizit_protocols.narrative_fill import (
    OCCASIONAL_NOTE,
    cue_facts_from_narrative,
    medicine_facts_from_narrative,
    reply_facts_from_text,
)

_REPO = PackRegistry.load(REPO_PACKS)
LEX = load_lexicons()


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


def _reply(text: str, dept: str, answered: str, value: Any = "yes") -> dict[str, Any]:
    return {i: v for i, v, _ in reply_facts_from_text(text, _specs(dept), False, "", LEX, answered, value)}


def _names(text: str) -> list[tuple[str | None, str]]:
    return [(e.name, e.status) for e in parse_medicines(text, LEX)]


# ------------------------------------------------------------------ M5 fuzzy keys


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("belok", "Beloc"),  # c/k
        ("majesik", "Majezik"),  # s/z
        ("Majesik", "Majezik"),
        ("ventalin", "Ventolin"),  # one vowel
        ("VENTOLIN", "Ventolin"),
        ("ventolin", "Ventolin"),
        ("largopen", "Largopen"),
        ("LARGOPEN", "Largopen"),
    ],
)
def test_m5_fuzzy_keys(said: str, name: str) -> None:
    [entry] = parse_medicines(said, LEX)
    assert entry.name == name, entry


def test_m5_sound_alike_names_are_taken_and_one_vowel_is_checked() -> None:
    assert _names("belok") == [("Beloc", "ok")]
    assert _names("majesik") == [("Majezik", "ok")]
    assert _names("ventalin") == [("Ventolin", "check")]


def test_m5_ambiguity_and_everyday_words_stand() -> None:
    [entry] = parse_medicines("eelix", LEX)
    assert entry.reason == "ambiguous" and set(entry.suggestions) == {"Delix", "Eliquis"}
    assert parse_medicines("eczane", LEX) == []


def test_m5_glifo_is_never_taken_without_the_patient() -> None:
    # A truncation alias ("glifo" → Glifor) needs the pharmacist's sign-off; until then a check only.
    [entry] = parse_medicines("glifo", LEX)
    assert entry.status == "check"


# ------------------------------------------------------------------ M5 one-off use


def test_m5_a_one_off_majesik_is_kept() -> None:
    [entry] = parse_medicines("bi de majesik içtim bi kere", LEX)
    assert entry.name == "Majezik" and (entry.frequency or {}).get("times") == 1
    told = {
        i: v
        for i, v, _ in medicine_facts_from_narrative(
            "bi de majesik içtim bi kere", _specs("ortopedi"), False, LEX
        )
    }
    assert "majesik" in told.get("medicine_list", "").casefold(), told
    assert told.get("current_medicines") != "yes", told  # once is no regular use


def test_m5_parol_now_and_then_and_majesik_once_are_both_kept() -> None:
    text = "aksamlari sisiyo. parol iciyom arada bi de majesik ictim bi kere"
    told = {i: v for i, v, _ in medicine_facts_from_narrative(text, _specs("ortopedi"), False, LEX)}
    listed = told["medicine_list"]
    assert f"{OCCASIONAL_NOTE}: Parol" in listed and "majesik" in listed.casefold(), listed
    assert told.get("current_medicines") == "yes"  # pack revision 15, sign-off item 24
    names = {e.name for e in parse_medicines(listed, LEX)}
    assert {"Parol", "Majezik"} <= names


def test_m5_a_regular_use_said_once_a_day_is_not_once() -> None:
    told = {
        i: v
        for i, v, _ in medicine_facts_from_narrative(
            "günde bir kere beloc içiyorum", _specs("kardiyoloji"), False, LEX
        )
    }
    assert told.get("current_medicines") == "yes"


# ------------------------------------------------------------------ M5 cholesterol medicine


@pytest.mark.parametrize(
    "text", ["kolesterol ilacı ator içiyorum", "bi de kolestrol ilaci ator iciyrum. hepsi bu"]
)
def test_m5_a_cholesterol_medicine_is_a_condition_and_a_medicine(text: str) -> None:
    cues = {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs("kardiyoloji"), False, "")}
    assert cues.get("high_cholesterol") == "yes"
    assert cues.get("chronic_illness_list") in (None, "kolesterol"), cues
    told = {i: v for i, v, _ in medicine_facts_from_narrative(text, _specs("kardiyoloji"), False, LEX)}
    assert "Ator" in {e.name for e in parse_medicines(told["medicine_list"], LEX)}


# ------------------------------------------------------------------ M5 filler


def test_m5_said_filler_is_not_stored() -> None:
    said = "dedim ya, tansiyon hapi bi de ator. hah tansiyon hapinin adi belok galiba, sabahlari bi tane"
    kept = strip_list_filler(said)
    for word in ("dedim", "hah", "galiba"):
        assert word not in kept.split() and word not in kept, kept
    assert "ator" in kept and "belok" in kept


# ------------------------------------------------------------------ C1 the yes reply names the list


def test_c1_the_yes_to_the_medicine_question_fills_the_told_list() -> None:
    text = (
        "mavi fısfıs ventalin kullanıyorum, son zamanlar haftada 4 5 kere. bi de boğazım için doktor "
        "largopen verdi onu içiyorum hala"
    )
    told = _reply(text, "gogus_hastaliklari", "current_medicines")
    listed = told["medicine_list"]
    assert {"Ventolin", "Largopen"} <= {e.name for e in parse_medicines(listed, LEX)}, listed
    assert "haftada 4 5" in listed


def test_c1_glifo_and_coraspin_said_with_the_yes_are_kept() -> None:
    told = _reply("var, seker icin glifo, bi de coraspin", "noroloji", "current_medicines")
    assert "glifo" in told["medicine_list"] and "coraspin" in told["medicine_list"], told


def test_c1_a_yes_naming_no_lexicon_medicine_leaves_the_list_to_its_question() -> None:
    told = _reply("var dedum ya, tansiyon hapi. bi de kolestrol ilaci", "kardiyoloji", "current_medicines")
    assert "medicine_list" not in told
    assert "medicine_list" not in _reply(
        "evet ventalin kullanıyorum", "gogus_hastaliklari", "current_medicines", "no"
    )


# ------------------------------------------------------------------ m7 allergies


def test_m7_the_allergen_lexicon_reads_pamador_and_nickel() -> None:
    found = parse_allergies(
        "pamador yeyince agzim kasiniyo, bi de nikel kupe takinca kulaklarim kizariyo", LEX
    )
    assert {e.code for e in found} >= {"tomato", "nickel"}


def test_m7_the_reaction_stays_next_to_its_allergen() -> None:
    text = (
        "penisiline alerjim var, kurdeşen döktürmüştü. bi de pisik tüyü ve ev tozu dokunuyo, "
        "parfüm yumuşatıcı kokusu da öksürtüyo"
    )
    listed = _reply(text, "gogus_hastaliklari", "allergies")["allergy_list"]
    assert listed.startswith("penisiline alerjim var, kurdeşen"), listed
