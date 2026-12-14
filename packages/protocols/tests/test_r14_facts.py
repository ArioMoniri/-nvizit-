"""Simulation round 14 (rules only): what the patient volunteers is kept. Each case is a quoted reply of
the round-14 transcripts, read against the real packs and the signed lexicons.

- M9: volunteered facts fill existing items only: nausea where the pack has a nausea item (the
  headache features, the digestive complaints, the chest-pain nausea); a painkiller named after a "no"
  to the regular-medicine question is the told list's note "Ara sıra: …"; a volunteered swelling is the
  joint-swelling item; an aggravating activity said beside another answer stays as the staff note.
- M11: the staff quote of a yes that also denies part of the item starts with the item's own cue.
- M8 (medicines): a hedged name keeps the hedge as an ``uncertain`` flag; staff see the list's own
  "(doğrulayınız)".
- m4: a multi-choice reply naming one option in full and one in part reads the full one; the partial
  one is offered for the end check.
- m5: dust and animals in the story are the exposure item's options (pisik → animals, toz → dust).
- m7: a truncated name with a single brand ("glif") is read as that brand, checked.
- m8: the yes to the surgery question that names the surgery fills the told surgery list.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r9_reader import term

from onvizit_protocols import PackRegistry
from onvizit_protocols.medicines import entry_line_tr, load_lexicons, parse_medicines
from onvizit_protocols.narrative_fill import (
    OCCASIONAL_NOTE,
    cue_facts_from_narrative,
    exposure_facts_from_narrative,
    medicine_note_after_no,
    reply_facts_from_text,
    reply_residue,
)
from onvizit_protocols.understand import partial_options, understand

_REPO = PackRegistry.load(REPO_PACKS)
LEX = load_lexicons()
N = "needs_check"


def _specs(dept: str, skip: tuple[str, ...] = ()) -> list[dict[str, Any]]:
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
        if i not in skip
    ]


def _reply(text: str, dept: str, answered: str, value: Any, story: str = "") -> dict[str, Any]:
    return {
        i: v
        for i, v, _ in reply_facts_from_text(
            text, _specs(dept, (answered,)), False, story, LEX, answered, value
        )
    }


def _labels(dept: str, item_id: str) -> list[str]:
    it = _REPO.pack(dept).items[item_id]
    return [it.label_tr, it.text_tr, *(o.text_tr for o in it.options)]


# ------------------------------------------------------------------ M9 nausea


NAUSEA_REPLY = "kusmadim ama midem bulaniyo sabahlari"


def test_m9_nausea_beside_no_vomiting_fills_the_headache_features() -> None:
    told = _reply(NAUSEA_REPLY, "noroloji", "ha_vomiting", "no", story="5 gundur basim agriyo")
    assert told.get("headache_features") == ["nausea"], told


def test_m9_nausea_fills_the_digestive_complaints() -> None:
    told = _reply("kusmak yok. bazen mide bulantı biraz, ama kusmak yok", "dahiliye", "dka_vomiting", "no")
    assert told.get("digestive_symptoms") == ["nausea"], told
    told = _reply(NAUSEA_REPLY, "dahiliye", "dka_vomiting", "no", story="cok su iciyom")
    assert told.get("digestive_symptoms") == ["nausea"], told


def test_m9_nausea_with_chest_pain_fills_the_chest_pain_nausea() -> None:
    told = _reply(NAUSEA_REPLY, "kardiyoloji", "cp_sweating", "no", story="gogsum agriyo")
    assert told.get("cp_nausea") == "yes", told


# ------------------------------------------------------------------ M9 painkiller after a "no"


@pytest.mark.parametrize("dept", ["beyin_cerrahisi", "noroloji"])
def test_m9_a_painkiller_said_after_no_is_the_occasional_note(dept: str) -> None:
    said = "yok sadece agri kesici iciyom bas icin"
    [(item, value, spans)] = medicine_note_after_no(said, _specs(dept), False, LEX)
    assert item == "medicine_list"
    assert value == f"{OCCASIONAL_NOTE}: ağrı kesici", value
    assert spans


@pytest.mark.parametrize(
    "said",
    [
        "yok",
        "yok kullanmiyorum",
        "yok, eskiden agri kesici iciyordum biraktim",
        "yok annem agri kesici iciyo",
        "agri kesici iciyom",  # no leading no: the reply reader decides the answer
    ],
)
def test_m9_no_note_without_a_medicine_taken_after_the_no(said: str) -> None:
    assert medicine_note_after_no(said, _specs("beyin_cerrahisi"), False, LEX) == []


# ------------------------------------------------------------------ M9 swelling


def test_m9_the_swelling_said_to_the_hot_joint_flag_is_the_joint_swelling() -> None:
    told = _reply("aksam sisiyo dedim. kizarik sicak degil", "ortopedi", "hot_swollen_joint", "no")
    assert told.get("joint_swelling") == "yes", told


def test_m9_the_story_swelling_is_the_joint_swelling() -> None:
    cues = {
        i: v
        for i, v, _, _ in cue_facts_from_narrative(
            "aksama sisiyo biraz. parol iciyom arada", _specs("ortopedi"), False, "sag dizim agriyo"
        )
    }
    assert cues.get("joint_swelling") == "yes", cues


@pytest.mark.parametrize("said", ["sislik yok", "sismiyor", "karnim davul gibi siskin", "sisman biriyim"])
def test_m9_no_joint_swelling_from_a_denial_or_another_body_part(said: str) -> None:
    cues = {i: v for i, v, _, _ in cue_facts_from_narrative(said, _specs("ortopedi"), False, "")}
    assert "joint_swelling" not in cues, cues


# ------------------------------------------------------------------ M9 aggravating activity (note)


def test_m9_the_aggravating_activity_stays_as_the_staff_note() -> None:
    said = "gelip gidiyo. yururken merdivende artiyo"
    kept = reply_residue(
        said, "pain_frequency", _labels("ortopedi", "pain_frequency"), "single_choice", "intermittent"
    )
    assert kept == "yururken merdivende artiyo"


# ------------------------------------------------------------------ M11 the staff quote


def test_m11_the_quote_starts_with_the_cue_not_the_denials() -> None:
    said = "evet dedim ya kapkara, kan gormedim ama kusmadim da"
    kept = reply_residue(said, "blood_vomit_stool", _labels("dahiliye", "blood_vomit_stool"), "yes_no", "yes")
    assert kept is not None and kept.startswith("evet dedim ya kapkara"), kept
    assert "kan gormedim" in kept  # nothing the patient said is dropped


def test_m11_komur_gibi_is_the_cue_too() -> None:
    said = "kakam komur gibi, kan gormedim"
    kept = reply_residue(said, "blood_vomit_stool", _labels("dahiliye", "blood_vomit_stool"), "yes_no", "yes")
    assert kept is not None and kept.startswith("kakam komur gibi"), kept


def test_m11_a_denial_beside_a_no_is_unchanged() -> None:
    said = "yok, kan gormedim"
    labels = _labels("dahiliye", "blood_vomit_stool")
    assert reply_residue(said, "blood_vomit_stool", labels, "yes_no", "no") == "kan gormedim"


# ------------------------------------------------------------------ M8 medicines: the hedge


def test_m8_belok_galiba_keeps_the_hedge() -> None:
    said = (
        "dedim ya, tansiyon hapi bir de ator. tansiyon hapinin adi belok galiba, sabahlari bir tane iciyrum"
    )
    entries = {e.name: e for e in parse_medicines(said, LEX) if e.name}
    assert entries["Beloc"].uncertain and not entries["Ator"].uncertain, entries
    assert entries["Beloc"].as_dict()["uncertain"] is True
    assert "uncertain" not in entries["Ator"].as_dict()


def test_m8_staff_see_the_list_note_on_a_hedged_name() -> None:
    [entry] = [e for e in parse_medicines("sanırım beloc", LEX) if e.name]
    assert entry.uncertain
    assert entry_line_tr(entry.as_dict()).endswith("(doğrulayınız)")
    [sure] = parse_medicines("beloc", LEX)
    assert "(doğrulayınız)" not in entry_line_tr(sure.as_dict())


# ------------------------------------------------------------------ m4 multi-choice partial


APPEARANCE = term("dermatoloji", "skin_appearance")


def test_m4_the_full_option_is_read_and_the_partial_one_goes_to_the_end_check() -> None:
    said = "kirmizi, bi de kuruyup catliyo"
    got = understand(APPEARANCE, said)
    assert got.abstain is None
    # Revision 15 (item 20): "Kırmızı" is a full option since the split, so nothing is partial.
    assert ("kuru_catlak", N) in [(c.value, c.confidence) for c in got.candidates]
    assert "kirmizi" in [c.value for c in got.candidates]
    assert partial_options(APPEARANCE, said) == []


def test_m4_the_partial_word_alone_still_lets_the_patient_choose() -> None:
    assert [c.value for c in understand(APPEARANCE, "kırmızı").candidates] == ["kirmizi"]
    assert partial_options(APPEARANCE, "kırmızı") == []


# ------------------------------------------------------------------ m5 exposure


def test_m5_the_story_fills_the_exposure_options() -> None:
    story = (
        "babannemlerde pisik var ona gidince daha da kotu oluyo, evde toz olunca da. mavi ventalini "
        "kullanıyorum haftada 4 5 kere oldu son zamanlar"
    )
    [(item, value, _)] = exposure_facts_from_narrative(story, _specs("gogus_hastaliklari"), LEX)
    assert item == "exposure" and value == ["dust", "animals"]


def test_m5_a_denied_exposure_is_not_taken() -> None:
    assert exposure_facts_from_narrative("evde kedi yok", _specs("gogus_hastaliklari"), LEX) == []
    # Only a department with the exposure item.
    assert exposure_facts_from_narrative("evde toz cok", _specs("kardiyoloji"), LEX) == []


# ------------------------------------------------------------------ m7 truncation


@pytest.mark.parametrize(
    ("said", "name"),
    [("glifo", "Glifor"), ("largo", "Largopen"), ("coras", "Coraspin"), ("augmen", "Augmentin")],
)
def test_m7_a_truncated_brand_is_read_and_checked(said: str, name: str) -> None:
    [entry] = parse_medicines(said, LEX)
    assert entry.name == name and entry.status == "check", entry


def test_m7_a_truncation_two_brands_start_is_never_a_name() -> None:
    # "glif" starts Glifor and two TİTCK brands of other ingredients: no single brand, nothing read.
    assert [e.name for e in parse_medicines("glif", LEX) if e.name] == []


# ------------------------------------------------------------------ m8 surgery list


def test_m8_the_yes_to_the_surgery_question_fills_the_told_list() -> None:
    told = _reply("sezaryen oldum bi kere", "beyin_cerrahisi", "previous_surgery", "yes")
    assert told.get("surgery_list") is not None and "sezaryen" in told["surgery_list"], told


@pytest.mark.parametrize("said", ["evet", "evet oldum", "evet bi kere oldum"])
def test_m8_a_bare_yes_leaves_the_surgery_list_to_its_question(said: str) -> None:
    assert "surgery_list" not in _reply(said, "beyin_cerrahisi", "previous_surgery", "yes")


def test_m8_a_no_never_fills_the_surgery_list() -> None:
    assert "surgery_list" not in _reply("sezaryen oldum bi kere", "beyin_cerrahisi", "previous_surgery", "no")
