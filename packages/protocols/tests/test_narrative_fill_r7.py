"""Sim review round 7 (2026-12-12), R7-M2: the rules story fill (GPU never ready) keeps the patient's
medicines, history items (fatigue, weight loss, hypertension) and age, never someone else's, a denied
or a reported one. Always pending told facts, checked at the end (P2)."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.item_vocab import CUE_STEMS
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import (
    age_from_narrative,
    cue_facts_from_narrative,
    medicine_clauses,
    medicine_facts_from_narrative,
    merge_medicine_text,
)

_REPO = PackRegistry.load(REPO_PACKS)
LEX = load_lexicons()

P4 = "her gün aspirin içiyom bi de diz için ağrı kesici… metformin kullanıyom"
P1 = "tansiyonum var, tansiyon hapi icerum"
P7 = "çok yorgun olmak… kilo vermek, 6 kilo"


def _specs(dept: str) -> list[dict[str, Any]]:
    pack = _REPO.pack(dept)
    return [
        {
            "item_id": i,
            "label_tr": it.label_tr,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in pack.items.items()
    ]


def _meds(text: str, dept: str = "dahiliye", pediatric: bool = False) -> dict[str, Any]:
    return {
        i: (v, spans) for i, v, spans in medicine_facts_from_narrative(text, _specs(dept), pediatric, LEX)
    }


# ---------------------------------------------------------------- (a) medicines


def test_p4_medicines_are_told_with_every_drug() -> None:
    found = _meds(P4, "gastroenteroloji")
    assert found["current_medicines"][0] == "yes"
    value, spans = found["medicine_list"]
    folded = value.casefold()
    assert "aspirin" in folded and "ağrı kesici" in folded and "metformin" in folded
    assert all(P4[a:b] for a, b in spans)


def test_p1_blood_pressure_pill_is_a_medicine() -> None:
    found = _meds(P1)
    assert found["current_medicines"][0] == "yes"
    assert "tansiyon hap" in found["medicine_list"][0].casefold()
    [(a, b)] = found["medicine_list"][1]
    assert P1[a:b] == "tansiyon hapi icerum"


@pytest.mark.parametrize(
    "text",
    [
        "babam aspirin iciyo",  # kin
        "komşu Hatice nane limon iç dedi, aspirin mi içiyon dedi",  # reported speech
        "aspirin içmiyorum",  # denied
        "ilaç kullanmıyorum",
        "aspirin içerdim, içmiyorum ki",  # denied by the next clause
        "penisilin alerjim var",  # an allergy, not a medicine taken
        "eskiden coraspin icerdim biraktim",  # stopped
        "basim agriyo 3 gundur, atesim 39",  # a number after a word is no medicine
        "doktor ilac verdi ama gecmedi",  # no use, no named medicine
        "karnim agriyo, cok yorgunum",
    ],
)
def test_no_medicine_fill_for_someone_else_a_denial_or_no_medicine(text: str) -> None:
    assert _meds(text) == {}


def test_a_child_medicine_is_the_patient_in_pediatrics_only() -> None:
    text = "oğlum her gün ventolin kullanıyor"
    assert _meds(text, "dahiliye") == {}
    assert _meds(text, "pediatri", pediatric=True)["current_medicines"][0] == "yes"


def test_medicine_fill_skips_red_flags_derived_and_missing_items() -> None:
    specs = [s for s in _specs("dahiliye") if s["item_id"] != "medicine_list"]
    found = {i: v for i, v, _ in medicine_facts_from_narrative(P4, specs, False, LEX)}
    # Sim review r9 M10: the told metformin (an antidiabetic) tells diabetes too, pending.
    assert found == {"current_medicines": "yes", "diabetes": "yes"}
    red = [{**s, "red_flag": True} if s["item_id"] == "current_medicines" else s for s in _specs("dahiliye")]
    assert "current_medicines" not in {i for i, _, _ in medicine_facts_from_narrative(P4, red, False, LEX)}


def test_the_model_lane_merge_keeps_a_named_drug_without_a_medicine_word() -> None:
    # One path for both lanes (R7-M2): with the lexicon, "aspirin içiyom" is a medicine clause too.
    text = "her gün aspirin içiyom. metformin kullanıyom"
    assert [text[a:b] for a, b in medicine_clauses(text)] == ["metformin kullanıyom"]
    assert [text[a:b] for a, b in medicine_clauses(text, LEX)] == [
        "her gün aspirin içiyom",
        "metformin kullanıyom",
    ]
    value, added = merge_medicine_text("metformin", text, [(24, 44)], lexicon=LEX)
    assert "aspirin" in value.casefold() and [text[a:b] for a, b in added] == ["her gün aspirin içiyom"]
    # Without the lexicon the merge is as before.
    assert merge_medicine_text("metformin", text, [(24, 44)]) == ("metformin", [])


# ---------------------------------------------------------------- (b) history items


def test_new_cue_stems_name_only_pack_items() -> None:
    packs = [_REPO.pack(d.code) for d in _REPO.departments()]
    for item_id in ("fatigue", "weight_loss", "hypertension"):
        holding = [p for p in packs if item_id in p.items]
        assert item_id in CUE_STEMS and holding, item_id
        assert all(not p.items[item_id].red_flag for p in holding), item_id


def _cues(text: str, dept: str = "dahiliye") -> dict[str, Any]:
    return {i: v for i, v, _s, _e in cue_facts_from_narrative(text, _specs(dept))}


def test_p7_fatigue_and_weight_loss_are_told() -> None:
    found = _cues(P7)
    assert found.get("fatigue") == "yes" and found.get("weight_loss") == "yes"
    assert _cues("çok halsizim")["fatigue"] == "yes"
    assert _cues("son 2 ayda 6 kilo verdim", "gogus_hastaliklari")["weight_loss"] == "yes"


def test_p1_hypertension_is_told() -> None:
    assert _cues(P1)["hypertension"] == "yes"
    assert _cues("tansiyon hapı içiyorum")["hypertension"] == "yes"


@pytest.mark.parametrize(
    "text",
    [
        "tansiyonum yok",
        "annemin tansiyonu var",
        "tansiyonum var mı bilmiyorum",
        "tansiyon hapı içmiyorum",
        "yorgun değilim",
        "eşim çok yorgun",
        "kilo vermedim",
        "doktor kilo verdin mi dedi, yorgun musun dedi",
        "tansiyonum düştü",  # a low reading is not high blood pressure
        "kilo aldım",
    ],
)
def test_history_cues_respect_negation_kin_and_reported_speech(text: str) -> None:
    found = _cues(text)
    # Sim review r12 M1: the patient's own plain denial is a told "no" (checked at the end); never a
    # "yes", and nothing at all for someone else, a question, not knowing or a medicine not taken.
    plain_denial = {"yorgun değilim": "fatigue", "kilo vermedim": "weight_loss"}
    told = {i: v for i, v in found.items() if i in {"fatigue", "weight_loss", "hypertension"}}
    if text in plain_denial:
        assert told == {plain_denial[text]: "no"}, found
    else:
        assert not told, found


def test_history_cues_only_for_the_department_pack() -> None:
    # fatigue is a dahiliye item only; weight_loss is not in kardiyoloji.
    assert "fatigue" not in _cues("çok yorgunum", "kardiyoloji")
    assert "weight_loss" not in _cues("kilo verdim", "kardiyoloji")


# ---------------------------------------------------------------- (c) age


@pytest.mark.parametrize(
    ("text", "low", "high", "pediatric", "expected"),
    [
        ("4 yaşında, öksürüyor", 0, 17, True, 4),  # P5
        ("oğlum 4 yaşında", 0, 17, True, 4),
        ("ben 68 yaşındayım, göğsüm sıkışıyor", 0, 120, False, 68),
        ("kırk beş yaşındayım", 0, 120, False, 45),
        ("ben 35 yaşındayım", 0, 17, True, None),  # the parent's age: out of the child's bounds
        ("babam 80 yaşında", 0, 120, False, None),  # someone else
        ("kızım 4 yaşında", 0, 120, False, None),  # a child in an adult department
        ("40 yaşındayken ameliyat oldum", 0, 120, False, None),  # not the age now
        ("ben 68 yaşındayım. 70 yaşında", 0, 120, False, None),  # two ages: never guessed
        ("200 yaşındayım", 0, 120, False, None),
        ("başım ağrıyor", 0, 120, False, None),
    ],
)
def test_age_from_the_story(text: str, low: int, high: int, pediatric: bool, expected: int | None) -> None:
    found = age_from_narrative(text, low, high, pediatric)
    if expected is None:
        assert found is None
    else:
        assert found is not None
        value, start, end = found
        assert value == expected and "yaş" in text[start:end]
