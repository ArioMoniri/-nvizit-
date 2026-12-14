"""Simulation round 15 (rules only): what the record keeps and shows. Each case is a quoted reply or end-check
edit of the round-15 transcripts, read against the real packs and the signed lexicons.

- M2: end-check edits. A yes/no edit that denies the label's time frame ("haftalardır değil, 5 gündür var")
  is neither yes nor no; a family-history edit "Babam şeker hastası" is diabetes only (never "Başka bir
  hastalık" from the generic "hasta"), and the relative named is kept as a note.
- M3: a told or answered list shows the entries the lexicon reader takes, the rest as the patient's note,
  filler left out; "tansiyon hapı" beside "belok" is one entry, "Beloc (tansiyon hapı)".
- M4: a piece without a symptom right after a history piece ("…, bırakamadım.") is history, never the
  complaint.
- m5: "göğsüm hırıltı yapıyor" is no chest pain; "şeker yok" is a told "no" to the diabetes item; the
  "Uzun süreli hastalıklar" row names the known conditions answered "yes".
- m6: the question count's total never goes down while questions are left; the brief keeps the complaint
  when its list sentences read the rows.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r9_story import _default, _fact, _log
from test_r14_facts import _specs

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.edit_reading import premise_denied, read_choice_edit, read_yes_no_edit
from onvizit_protocols.engine import SessionEngine
from onvizit_protocols.medicines import list_display_tr, load_lexicons
from onvizit_protocols.narrative_fill import (
    complaint_from_narrative,
    cue_facts_from_narrative,
    reply_facts_from_text,
)
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.summary import brief_with_list_rows, condition_list_shown

_REPO = PackRegistry.load(REPO_PACKS)
LEX = load_lexicons()


def _terms(dept: str, item_id: str):  # type: ignore[no-untyped-def]
    return item_terms(_REPO.pack(dept), item_id)


# ------------------------------------------------------------------ M2 end-check edits


P7_EDIT = "haftalardir degil, 5 gundur var, son gunlerde biraz artti gibi"


def test_m2_a_yes_no_edit_denying_the_label_premise_needs_clarification() -> None:
    ha = _terms("noroloji", "ha_progressive")
    assert premise_denied(ha, P7_EDIT)
    assert read_yes_no_edit(ha, P7_EDIT).value is None


@pytest.mark.parametrize("text", ["evet haftalardir artiyo", "evet", "son haftalarda artti"])
def test_m2_an_edit_without_a_premise_denial_is_read_as_before(text: str) -> None:
    ha = _terms("noroloji", "ha_progressive")
    assert not premise_denied(ha, text)
    assert read_yes_no_edit(ha, text).value == "yes"


@pytest.mark.parametrize("previous", [None, ["diabetes"]])
def test_m2_babam_seker_hastasi_is_diabetes_only_with_the_relative_kept(previous: Any) -> None:
    family = _terms("endokrinoloji", "family_history")
    edit = read_choice_edit(family, previous, "Babam şeker hastası")
    assert edit.codes == ["diabetes"]
    assert edit.kin and edit.unmatched == ()


def test_m2_another_illness_said_in_words_is_still_other() -> None:
    family = _terms("endokrinoloji", "family_history")
    edit = read_choice_edit(family, None, "annemde başka bir hastalık var")
    assert edit.codes is not None and "other" in edit.codes


def test_m2_a_relative_on_the_patient_s_own_item_names_no_option() -> None:
    chronic = _terms("dahiliye", "chronic_conditions")
    assert read_choice_edit(chronic, None, "Babam şeker hastası").codes is None


# ------------------------------------------------------------------ M3 lists shown as entries


def _shown(kind: str, said: str) -> str:
    return list_display_tr(kind, normalise_tr(said), LEX)  # type: ignore[arg-type]


P1_LIST = (
    "dedim ya tansiyon hapi bi de ator. dur aklima geldi tansiyon hapinin adi belok, sabahlari bi tane "
    "iciyrum ufak beyaz hap, kalp doktoru verdi"
)


def test_m3_the_class_word_and_the_brand_of_its_class_are_one_entry() -> None:
    shown = _shown("medicines", P1_LIST)
    # Sim review r16 M6: the words said after "belok" are Beloc's own, inside its entry.
    assert shown.startswith("Beloc (tansiyon hapı; "), shown
    assert shown.endswith(", Ator"), shown
    note = shown.removeprefix("Beloc (tansiyon hapı; ").removesuffix(", Ator")
    # the rest is the patient's note, filler left out
    assert "sabahları" in note and "kalp doktoru verdi" in note
    for filler in ("dedim", "aklıma geldi", "adi", "belok"):
        assert filler not in note, shown


def test_m3_two_named_medicines_and_the_story_as_a_note() -> None:
    shown = _shown("medicines", "Ventolin. bir de boğazım ağrıyordu doktor Largopen verdi onu içiyorum hala")
    # Sim review r16 M6: the story of the clause that names Largopen is Largopen's own.
    assert shown.startswith("Ventolin, Largopen ("), shown
    assert shown.count("Largopen") == 1 and "bir de" not in shown


def test_m3_a_class_only_word_without_the_filler() -> None:
    # "işte" goes; that the patient does not know the name stays, for staff
    # Sim review r16 M6: the words go with the entry they are about.
    assert _shown("medicines", "ağrı kesici işte, ismini bilmiyorum") == "ağrı kesici (ismini bilmiyorum)"


def test_m3_the_chronic_list_shows_the_condition() -> None:
    shown = _shown("conditions", "ben cocuklugumdan beri astımım var")
    assert shown.startswith("Astım"), shown
    assert "astımım" not in shown


def test_m3_allergens_by_their_lexicon_names() -> None:
    shown = _shown(
        "allergies", "pamador yiyince agzim kasinir. bir de nikel kupe takinca kulaklarim kizariyo"
    )
    assert shown.startswith("Domates (pamador), Nikel"), shown


def test_m3_a_word_the_lexicon_does_not_know_is_kept_as_said() -> None:
    assert _shown("medicines", "zırtapozin") == "zırtapozin"
    assert "zırtapozin" in _shown("medicines", "parol, bir de zırtapozin")


def test_m3_frequency_words_stay_with_their_medicine() -> None:
    assert _shown("medicines", "ara sira parol, bi kere de majesik ictim").startswith("Parol (")
    # a told note without a lexicon name stays as said (r14 m9)
    assert _shown("medicines", "Ara sıra: ağrı kesici") == "Ara sıra: ağrı kesici"


def test_m3_a_display_already_stored_keeps_the_patient_s_word() -> None:
    assert _shown("allergies", "Yumuşatıcı (yumos)") == "Yumuşatıcı (yumos)"
    assert _shown("conditions", "şeker") == "Diyabet (şeker)"


# ------------------------------------------------------------------ M4 complaint


P1_STORY = (
    "merhaba. bogrum sıkıştırıyi merdiven cikarken, aylardir boyle. duruyrum geciyi",
    "sigara iciyrum kirk senedir, birakamadum. tansiyonum da var, tansiyon hapi iciyrum ama adini bilmeyrum",
    "bi de nefesum daraliyi yokusta. kolestrol ilaci da iciyrum ator",
)


def test_m4_a_piece_right_after_smoking_is_history_not_the_complaint() -> None:
    pieces = [complaint_from_narrative(t, history_alone=k == 0) for k, t in enumerate(P1_STORY)]
    assert pieces[1] is None, pieces
    assert pieces[0] is not None and "sıkıştırıyi" in pieces[0][0]
    assert pieces[2] is not None and "nefesum" in pieces[2][0]


def test_m4_a_symptom_after_a_history_piece_is_still_the_complaint() -> None:
    found = complaint_from_narrative("sigara iciyorum, basim agriyor", history_alone=False)
    assert found is not None and "basim agriyor" in found[0]


# ------------------------------------------------------------------ m5 narrative mapping


@pytest.mark.parametrize("dept", ["gogus_hastaliklari", "genel"])
def test_m5_hirilti_is_never_chest_pain(dept: str) -> None:
    story = (
        "merhaba, ben cocuklugumdan beri astımım var. son zamanlarda cok kotu oldu, ozellikle gece "
        "uyandırıyo nefessizlikten, gogsum hırıltı yapıyo"
    )
    found = {i: v for i, v, *_ in cue_facts_from_narrative(story, _specs(dept))}
    assert "chest_pain_present" not in found, found
    assert "gogus" not in (found.get("pain_sites") or [])
    assert {i for i, *_ in cue_facts_from_narrative("gogsum hırıltı yapıyo", _specs(dept))} == set()


def test_m5_a_chest_pain_beside_a_wheeze_is_still_chest_pain() -> None:
    found = {i: v for i, v, *_ in cue_facts_from_narrative("gogsum agriyor, hırıltı da var", _specs("genel"))}
    assert found.get("chest_pain_present") == "yes"


def test_m5_seker_yok_is_a_told_no_to_diabetes() -> None:
    specs = _specs("kardiyoloji", ("heart_history",))
    found = {
        i: v
        for i, v, _ in reply_facts_from_text(
            "tansiyon dedim ya, bi de kolestrol. seker yok, kriz gecirmedum", specs, answered="heart_history"
        )
    }
    assert found.get("diabetes") == "no", found
    assert found.get("high_cholesterol") == "yes"


@pytest.mark.parametrize(
    "said", ["şekerim var, ama şimdi şeker yok", "şeker yok galiba", "babamın şekeri yok"]
)
def test_m5_no_told_diabetes_no_from_a_hedge_a_yes_or_a_relative(said: str) -> None:
    found = {i: v for i, v, *_ in cue_facts_from_narrative(said, _specs("kardiyoloji"))}
    assert found.get("diabetes") != "no", found


def _row(item_id: str, label: str, value: str) -> dict[str, Any]:
    return {"item_id": item_id, "label_tr": label, "value_tr": value, "status": "answered"}


def test_m5_the_chronic_list_row_names_the_conditions_answered_yes() -> None:
    rows = [
        _row("hypertension", "Yüksek tansiyon", "Evet"),
        _row("diabetes", "Diyabet (şeker hastalığı)", "Hayır"),
        _row("high_cholesterol", "Yüksek kolesterol", "Evet"),
        _row("chronic_illness_list", "Uzun süreli hastalıklar", "kolesterol"),
    ]
    # cholesterol is already in the list; hypertension is added; the "no" is not
    assert condition_list_shown(rows) == "Yüksek tansiyon, kolesterol"
    assert condition_list_shown(rows[:2] + [rows[3]]) == "Yüksek tansiyon, kolesterol"
    assert condition_list_shown([rows[1], rows[3]]) is None


# ------------------------------------------------------------------ m6 progress and read-back


def test_m6_the_question_total_never_goes_down_and_rises_slowly() -> None:
    engine = SessionEngine(_REPO)
    facts = [_fact("c", "chief_complaint", "göğsüm sıkışıyor"), _fact("p", "chest_pain_present", "yes")]
    log = _log("kardiyoloji", facts)
    log.add("narrative_finished", reason="patient_done")
    pack = _REPO.pack("kardiyoloji")
    totals: list[int] = []
    for _ in range(60):
        state = engine.replay(log.events)
        if state.screen != "question":
            break
        totals.append(state.progress["estimated_total"])
        item_id = state.question["item_id"]
        log.answer(item_id, _default(pack, item_id, {"sex": "erkek", "age_years": 68}))
    assert len(totals) > 3
    assert all(b >= a for a, b in zip(totals, totals[1:], strict=False)), totals
    assert all(b - a <= 2 for a, b in zip(totals, totals[1:], strict=False)), totals


def test_m6_the_brief_keeps_the_complaint_when_the_list_sentence_reads_the_row() -> None:
    brief = (
        "Göğüs ağrısı olduğunu belirttiniz. Düzenli olarak şu ilaçları kullanıyorsunuz: Beloc, Ator. "
        "Şunlara alerjiniz olduğunu söylediniz: Domates."
    )
    rows = [
        _row("medicine_list", "Kullanılan ilaçlar", "Beloc (tansiyon hapı), Ator; kalp doktoru verdi"),
        _row("allergy_list", "Alerjiler", "Domates (pamador)"),
    ]
    out = brief_with_list_rows(brief, rows)
    assert out.startswith("Göğüs ağrısı olduğunu belirttiniz. ")
    assert "kullanıyorsunuz: Beloc (tansiyon hapı), Ator; kalp doktoru verdi. " in out
    assert out.endswith("alerjiniz olduğunu söylediniz: Domates (pamador).")
    assert (
        brief_with_list_rows("Göğüs ağrısı olduğunu belirttiniz.", rows)
        == "Göğüs ağrısı olduğunu belirttiniz."
    )
