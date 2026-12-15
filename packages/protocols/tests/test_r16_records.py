"""Simulation round 16 (rules only): what the record keeps and shows. Each case is a quoted reply, story
turn or end-check edit of the round-16 transcripts, read against the real packs and the signed lexicons.

- M4: no long-term illness from "ne alakası var kolesterolle?"; a list reply that denies having any is no list
  (``list_denied``); a list's parent rejected or answered "no" after a "yes" drops the list.
- M5: "hap içiyorum adını bilmiyorum" is a told medicine (asked about by the medicine clarification); "ağrı
  kesici içtim" (past tense) is kept as the told list's note.
- M6: a medicine's own words are shown with that medicine, never after the whole list.
- M9: an option named in part ("kırmızı" of "Kırmızı ve kabarık") is never coded by an edit; its words
  are kept.
- M8/m9: a reply's other words (a volunteered symptom, an option no code holds) stay for staff (residue).
- m4: a filler piece before the complaint ("o olmasa gelemezdim valla.") is left out.
- m7: "Karın" among the pain sites implies the belly pain; "öksürük var" in the story tells the cough.
- m8: the brief names "sağ diz" once, and one breathlessness.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r9_story import _fact, _log
from test_r13_flow import _state
from test_r14_facts import _specs

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.edit_reading import read_choice_edit
from onvizit_protocols.engine import SessionEngine
from onvizit_protocols.medicines import list_denied, list_display_tr, load_lexicons
from onvizit_protocols.narrative_fill import (
    complaint_from_narrative,
    cue_facts_from_narrative,
    medicine_facts_from_narrative,
    reply_facts_from_text,
    reply_residue,
)
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.story import brief_text
from onvizit_protocols.told_derivations import told_derivations

_REPO = PackRegistry.load(REPO_PACKS)
LEX = load_lexicons()


# ------------------------------------------------------------------ M4 side facts, list denial, dropped lists


P2_CHOLESTEROL = "ne alakasi var kolesterolle? yok bilmiyom olcturmedim"


def test_m4_a_why_asked_reply_fills_no_long_term_illness() -> None:
    specs = _specs("dermatoloji", ("high_cholesterol",))
    found = reply_facts_from_text(P2_CHOLESTEROL, specs, answered="high_cholesterol", answered_value="no")
    assert {i for i, *_ in found} & {"chronic_illness", "chronic_illness_list"} == set(), found


def test_m4_the_idiom_clause_tells_no_condition_in_a_story() -> None:
    found = {i for i, *_ in cue_facts_from_narrative("ne alakası var kolesterolle", _specs("dermatoloji"))}
    assert "chronic_illness" not in found and "chronic_illness_list" not in found


def test_m4_a_known_condition_still_tells_the_long_term_illness() -> None:
    found = {
        i: v for i, v, *_ in cue_facts_from_narrative("kolesterolüm var, ilaç kullanıyorum", _specs("genel"))
    }
    assert found.get("chronic_illness") == "yes", found


@pytest.mark.parametrize(
    ("kind", "said"),
    [
        ("conditions", "ne hastaligi? benim hastaligim yok ki, sadece bu ellerdeki"),
        ("conditions", "hiçbiri"),
        ("allergies", "yok alerjim yok"),
        ("medicines", "yok kullanmıyorum"),
    ],
)
def test_m4_a_list_reply_that_denies_having_any(kind: Any, said: str) -> None:
    assert list_denied(kind, said, LEX)


@pytest.mark.parametrize(
    ("kind", "said"),
    [
        ("conditions", "şeker var, tansiyon yok"),
        ("conditions", "bilmiyorum"),
        ("medicines", "ağrı kesici işte, ismini bilmiyorum"),
        ("allergies", "penisilin"),
    ],
)
def test_m4_a_list_reply_naming_something_is_no_denial(kind: Any, said: str) -> None:
    assert not list_denied(kind, said, LEX)


def _list_log(told_yes: bool) -> Any:
    facts = [_fact("ci", "chronic_illness", "yes")] if told_yes else []
    return _log("dermatoloji", facts)


def test_m4_rejecting_the_told_parent_drops_the_list() -> None:
    engine = SessionEngine(_REPO)
    log = _list_log(told_yes=True)
    log.answer("chronic_illness_list", "vault:list")
    assert "chronic_illness_list" in engine.replay(log.events).answers
    log.add("fact_decided", fact_id="ci", decision="reject")
    state = engine.replay(log.events)
    assert "chronic_illness_list" not in state.answers, state.answers


def test_m4_answering_the_parent_no_after_a_yes_drops_the_list() -> None:
    engine = SessionEngine(_REPO)
    log = _list_log(told_yes=False)
    log.answer("chronic_illness", "yes")
    log.answer("chronic_illness_list", "vault:list")
    log.answer("chronic_illness", "no")
    state = engine.replay(log.events)
    assert state.answers["chronic_illness"]["value"] == "no"
    assert "chronic_illness_list" not in state.answers, state.answers


def test_m4_a_list_stays_while_its_parent_is_yes() -> None:
    engine = SessionEngine(_REPO)
    log = _list_log(told_yes=True)
    log.answer("chronic_illness_list", "vault:list")
    log.add("fact_decided", fact_id="ci", decision="confirm")
    assert "chronic_illness_list" in engine.replay(log.events).answers


# ------------------------------------------------------------------ M5 medicines said but not named


P1_TURN2 = (
    "tansiyonum var, hap iciyorum adini bilmiyorum. sigara da iciyorum kirk senedir. "
    "nefesim da daraliyi yokusta"
)


def test_m5_an_unnamed_pill_taken_is_a_told_medicine() -> None:
    found = {i: v for i, v, _ in medicine_facts_from_narrative(P1_TURN2, _specs("kardiyoloji"), False, LEX)}
    assert found.get("current_medicines") == "yes", found
    assert "hap" in str(found.get("medicine_list")) and "bilmiyorum" in str(found.get("medicine_list"))


def test_m5_the_unnamed_pill_is_one_the_clarification_digs_for() -> None:
    from onvizit_protocols import medicine_clarify as mc
    from onvizit_protocols.medicines import parse_medicines

    entries = parse_medicines("hap içiyorum adını bilmiyorum", LEX)
    assert entries and all(mc.eligible(e.as_dict()) == "dig" for e in entries)


@pytest.mark.parametrize("said", ["agri kesici ictim pek gecmedi", "agri kesici ictim sadece"])
def test_m5_a_painkiller_taken_in_the_past_is_kept_as_the_note(said: str) -> None:
    found = {i: v for i, v, _ in medicine_facts_from_narrative(said, _specs("noroloji"), False, LEX)}
    assert found.get("medicine_list") == "Ara sıra: ağrı kesici", found
    # Pack revision 15 (sign-off item 24, reverses R7-m5): an as-needed note goes with a "yes".
    assert found.get("current_medicines") == "yes"


def test_m5_the_past_painkiller_after_a_no_to_regular_use_is_kept() -> None:
    lists = [c for c in _specs("noroloji") if c["item_id"] == "medicine_list"]
    found = medicine_facts_from_narrative("yok duzenli yok, agri kesici ictim sadece", lists, False, LEX)
    assert [(i, v) for i, v, _ in found] == [("medicine_list", "Ara sıra: ağrı kesici")]


@pytest.mark.parametrize("said", ["ilaç kullanmıyorum", "hap içmiyorum", "babam tansiyon hapı içiyor"])
def test_m5_no_medicine_from_a_denial_or_a_relative(said: str) -> None:
    found = {i for i, *_ in medicine_facts_from_narrative(said, _specs("kardiyoloji"), False, LEX)}
    assert "medicine_list" not in found, found


# ------------------------------------------------------------------ M6 per-entry rendering


P1_EDIT = (
    "Ator aksamlari kolestrol icin; bi de tansiyon hapi var adi belok, sabah bi tane, kucuk beyaz hap, "
    "kalp doktoru verdi"
)


def test_m6_each_medicine_keeps_its_own_words() -> None:
    shown = list_display_tr("medicines", normalise_tr(P1_EDIT), LEX)
    assert shown == (
        "Ator (akşamları; kolesterol için), "
        "Beloc (tansiyon hapı; sabah bir tane; küçük beyaz hap; kalp doktoru verdi)"
    ), shown


def test_m6_words_before_any_medicine_stay_the_list_note() -> None:
    shown = list_display_tr("medicines", normalise_tr("kalp doktoru verdi. ator"), LEX)
    assert shown.startswith("Ator"), shown
    assert shown.endswith("; kalp doktoru verdi"), shown


def test_m6_other_lists_keep_the_note_after_the_entries() -> None:
    shown = list_display_tr("allergies", normalise_tr("pamador yiyince agzim kasinir"), LEX)
    assert shown.startswith("Domates (pamador); "), shown


# ------------------------------------------------------------------ M9 partial options in an edit


# Pack revision 15 (sign-off item 20) split "Kırmızı ve kabarık" into "Kırmızı" and "Kabarık": the redness
# the r16 patient said is now an option named in full, so it is coded; "kabarık değil" still adds nothing.


def test_m9_the_redness_said_is_its_own_option_in_revision_15() -> None:
    terms = item_terms(_REPO.pack("dermatoloji"), "skin_appearance")
    edit = read_choice_edit(terms, ["kuru_catlak"], "kirmizi, kuru ve catlak; kabarik degil")
    assert edit.codes == ["kuru_catlak", "kirmizi"], edit
    assert not edit.unmatched, edit


def test_m9_an_edit_naming_the_redness_adds_it() -> None:
    terms = item_terms(_REPO.pack("dermatoloji"), "skin_appearance")
    edit = read_choice_edit(terms, ["kuru_catlak"], "kirmizi")
    assert edit.codes == ["kuru_catlak", "kirmizi"], edit


def test_m9_both_split_options_named_are_both_read() -> None:
    terms = item_terms(_REPO.pack("dermatoloji"), "skin_appearance")
    edit = read_choice_edit(terms, ["kuru_catlak"], "kirmizi ve kabarik")
    assert edit.codes == ["kuru_catlak", "kirmizi", "kabarik"], edit


# ------------------------------------------------------------------ M8 / m9 the other words, for staff


def _residue(dept: str, item_id: str, text: str, value: Any, chosen_only: bool = False) -> str | None:
    item = _REPO.pack(dept).items[item_id]
    chosen = value if isinstance(value, list) else [value]
    options = [o.text_tr for o in item.options if not chosen_only or o.code in chosen]
    return reply_residue(text, item_id, [item.label_tr, item.text_tr, *options], item.kind, value)


@pytest.mark.parametrize(
    ("dept", "item_id", "text", "value", "kept"),
    [
        ("dermatoloji", "severity", "6 gibi, gece kasintidan uyuyamiyom bazen", 6, "kasintidan uyuyamiyom"),
        ("dermatoloji", "pain_present", "agri yok, catlaklar biraz sizliyo o kadar", "no", "sizliyo"),
        ("noroloji", "ha_vomiting", "kusmadim, midem bulaniyo dedim ama", "no", "midem bulaniyo"),
        ("dahiliye", "abd_faint", "bayilmak yok. ama agiz hep kuru, kuru kuru", "no", "agiz hep kuru"),
        # Pack revision 16 (sign-off item 6): "sızlıyo" is now the option "Sızlayıcı" (an answer word, no
        # longer a volunteered one); a description no option names stays for staff.
        (
            "ortopedi",
            "pain_qualities",
            "bilmiyom karincalaniyo iste, zonkluyo bazen",
            ["zonklayici"],
            "karincalaniyo",
        ),
    ],
)
def test_m8_volunteered_words_stay_for_staff(
    dept: str, item_id: str, text: str, value: Any, kept: str
) -> None:
    said = _residue(dept, item_id, text, value)
    assert said is not None and kept in said, said


def test_m9_the_part_named_option_s_words_stay_for_staff() -> None:
    said = _residue(
        "dermatoloji",
        "skin_appearance",
        "kirmizi, biraz da kurudu catladi parmak aralari",
        ["kuru_catlak"],
        True,
    )
    assert said is not None and "kirmizi" in said, said


# ------------------------------------------------------------------ m4 complaint filler


P5_TURN1 = (
    "merhaba kizim, ben 74 yasindayim. torunum getirdi beni buraya, o olmasa gelemezdim valla. 3 haftadir "
    "yemekten sonra su kaburgalarin alti yaniyor, cayir cayir. bi de karnim davul gibi siskin oluyo"
)


def test_m4_minor_the_filler_before_the_complaint_is_left_out() -> None:
    found = complaint_from_narrative(P5_TURN1)
    assert found is not None and found[0].startswith("3 haftadir"), found


def test_m4_minor_a_condition_piece_before_the_symptom_stays() -> None:
    found = complaint_from_narrative("şekerim yükseldi, ağzım kuruyor")
    assert found is not None and found[0] == "şekerim yükseldi, ağzım kuruyor", found


# ------------------------------------------------------------------ m7 implications


def test_m7_the_belly_among_the_pain_sites_is_a_belly_pain() -> None:
    pack = _REPO.pack("dahiliye")
    state = _state({"pain_sites": ["karin"]}, {}, ["abdominal_pain", "pain_present"])
    assert ("abdominal_pain", "yes", "pain_sites") in told_derivations(pack, state)
    state = _state({"pain_sites": ["bas"]}, {}, ["abdominal_pain", "pain_present"])
    assert all(i != "abdominal_pain" for i, _, _ in told_derivations(pack, state))


def test_m7_a_told_cough_is_the_cough_item() -> None:
    story = "bi de öksürük var gece, merdiven çıkınca da nefesim daralıyo biraz"
    found = {i: v for i, v, *_ in cue_facts_from_narrative(story, _specs("gogus_hastaliklari"))}
    assert found.get("cough_present") == "yes", found
    found = {i for i, *_ in cue_facts_from_narrative("öksürük şurubu içiyorum", _specs("gogus_hastaliklari"))}
    assert "cough_present" not in found


# ------------------------------------------------------------------ m8 brief duplicates


def _row(pack: Any, item_id: str, value_tr: str) -> dict[str, Any]:
    return {
        "item_id": item_id,
        "label_tr": pack.items[item_id].label_tr,
        "value_tr": value_tr,
        "status": "answered",
    }


def test_m8_minor_the_knee_is_named_once_in_the_brief() -> None:
    pack = _REPO.pack("ortopedi")
    rows = [_row(pack, "pain_sites", "Sağ diz"), _row(pack, "pain_location", "Diz")]
    answers = {"pain_sites": {"value": ["sag_diz"]}, "pain_location": {"value": "knee"}}
    brief = brief_text(pack, rows, answers)
    assert "sağ diz ve diz" not in brief and "sağ diz" in brief, brief


def test_m8_minor_breathlessness_is_said_once() -> None:
    pack = _REPO.pack("kardiyoloji")
    rows = [
        _row(pack, "chest_pain_present", "Evet"),
        _row(pack, "exertional_dyspnea", "Evet"),
        _row(pack, "cp_breathless", "Evet"),
    ]
    answers = {i: {"value": "yes"} for i in ("chest_pain_present", "exertional_dyspnea", "cp_breathless")}
    brief = brief_text(pack, rows, answers)
    assert pack.items["cp_breathless"].label_tr.casefold() not in brief.casefold(), brief
    assert pack.items["exertional_dyspnea"].label_tr.casefold() in brief.casefold(), brief
