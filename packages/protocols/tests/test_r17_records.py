"""Simulation round 17 (rules only): what the record keeps and shows. Each case is a quoted reply, story
turn or end-check edit of the round-17 transcripts, read against the real packs and the signed lexicons.

- C1: the family doctor ("aile hekimi", "aile doktoru", "aile sağlığı") is no relative: the medicine they
  gave is the patient's own in every reader (list, story, reply, edit); "ailemde şeker var" stays a
  relative's. "fısfıs" beside a named inhaler is its form, never an entry; "geçen hafta" is no bedtime.
- M3: a nameless pill is kept beside a named one ("Ator; hap içiyorum adını bilmiyrum"), takes the class
  of the condition just named ("tansiyonum var, hap içiyorum …"); a "gave … I take it" tail is no note.
- M6: the told illness list keeps every condition the story told, across turns.
- M7: staff read "Şu an 0/10, en kötü 7/10" when the worst moment is higher than now.
- m3: "4 5 ay" is read back as "4-5 ay önce".
- M9: the normaliser's round-17 words; "yani" at the complaint's start and a lone "kalkınca" are no
  complaint.
"""

from __future__ import annotations

import pytest
from test_r14_facts import _specs

from onvizit_protocols.medicines import list_display_tr, load_lexicons, parse_conditions, parse_medicines
from onvizit_protocols.narrative_fill import (
    complaint_from_narrative,
    cue_facts_from_narrative,
    medicine_facts_from_narrative,
    medicine_list_from_reply,
    medicine_names_from_reply,
)
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.story import range_said, with_onset_range
from onvizit_protocols.summary import staff_severity
from onvizit_protocols.understand import has_kin, kin_at, tokens

LEX = load_lexicons()

# ------------------------------------------------------------------ C1 the family doctor is no relative

P6_LIST = "ventalin fısfıs. bi de geçen hafta boğazım ağrıyodu aile hekimi largopen verdi onu içiyorum hala"
P6_EDIT = "ventalin mavi fısfıs, bi de largopen (aile hekimi boğaz için verdi, hala içiyorum)"
P6_STORY = "bi de geçen hafta boğazım ağrıyodu aile hekimi largopen verdi onu içiyorum hala"


@pytest.mark.parametrize(
    "said",
    [
        "aile hekimi verdi",
        "aile doktorum yazdı",
        "aile sağlığı merkezinden aldım",
        "aile hekimimiz",
        "family doctor",
    ],
)
def test_c1_the_family_doctor_is_no_relative(said: str) -> None:
    assert not has_kin(tokens(said)), said


@pytest.mark.parametrize(
    "said", ["ailemde şeker var", "aile tarafımda var", "ailede herkes", "annem aile hekimi"]
)
def test_c1_a_relative_stays_a_relative(said: str) -> None:
    assert has_kin(tokens(said)), said


def test_c1_kin_at_is_the_word_in_its_place() -> None:
    words = tokens("aile hekimi annem")
    assert [kin_at(words, k) for k in range(len(words))] == [False, False, True]


@pytest.mark.parametrize("said", ["aile hekimi largopen verdi", P6_LIST, P6_EDIT])
def test_c1_the_family_doctor_s_largopen_is_read(said: str) -> None:
    names = [e.name for e in parse_medicines(said, LEX)]
    assert "Largopen" in names, names


def test_c1_a_relative_s_condition_is_still_left_out() -> None:
    assert parse_conditions("ailemde şeker var", LEX) == []
    found = {i for i, *_ in cue_facts_from_narrative("ailemde şeker var", _specs("dahiliye"))}
    assert "diabetes" not in found, found


def test_c1_the_story_turn_tells_largopen() -> None:
    found = {
        i: v for i, v, _ in medicine_facts_from_narrative(P6_STORY, _specs("gogus_hastaliklari"), False, LEX)
    }
    assert found.get("current_medicines") == "yes", found
    assert "largopen" in str(found.get("medicine_list")).casefold(), found


def test_c1_the_reply_names_largopen() -> None:
    assert "Largopen" in medicine_names_from_reply(P6_STORY, LEX, pediatric=False)
    found = {i: v for i, v, _ in medicine_list_from_reply(P6_LIST, _specs("gogus_hastaliklari"), False, LEX)}
    assert "largopen" in str(found.get("medicine_list")).casefold(), found


@pytest.mark.parametrize(
    "said", ["ventalin fısfıs", "mavi fısfıs ventalin", "ventolin sprey", "ventolin pompa"]
)
def test_c1_the_inhaler_word_is_the_form_of_the_named_drug(said: str) -> None:
    entries = parse_medicines(said, LEX)
    assert [e.name for e in entries] == ["Ventolin"], [e.as_dict() for e in entries]


def test_c1_a_bare_inhaler_word_is_still_a_nameless_entry() -> None:
    entries = parse_medicines("fısfıs kullanıyorum", LEX)
    assert len(entries) == 1 and entries[0].name is None and entries[0].drug_class == "inhaler"


def test_c1_the_still_taking_note_stays_with_largopen() -> None:
    shown = list_display_tr("medicines", P6_EDIT, LEX)
    assert shown.startswith("ventalin (mavi fısfıs), Largopen ("), shown
    assert "hala içiyorum" in shown.split("Largopen", 1)[1], shown


def test_c1_last_week_is_no_bedtime() -> None:
    largopen = next(e for e in parse_medicines(P6_LIST, LEX) if e.name == "Largopen")
    assert largopen.frequency is None, largopen.as_dict()
    parol = parse_medicines("parol geceleri", LEX)[0]
    assert parol.frequency and parol.frequency["when"] == ["bedtime"]


# ------------------------------------------------------------------ M3 a nameless pill beside a named one


def test_m3_the_nameless_pill_stays_beside_ator() -> None:
    entries = parse_medicines(
        "Ator (kolesterol ilacı veriler onu da içiyorum); hap içiyorum adını bilmiyrum", LEX
    )
    assert [e.name for e in entries] == ["Ator", None], [e.as_dict() for e in entries]


@pytest.mark.parametrize(
    ("said", "cls"),
    [
        ("tansiyonum var, hap içiyorum adını bilmiyorum", "antihypertensive"),
        ("şeker hastasıyım, hap içiyorum adını bilmiyorum", "antidiabetic"),
    ],
)
def test_m3_the_nameless_pill_takes_the_condition_s_class(said: str, cls: str) -> None:
    [entry] = parse_medicines(said, LEX)
    assert entry.name is None and entry.drug_class == cls and entry.reason == "class_only", entry.as_dict()


@pytest.mark.parametrize(
    "said", ["annemin tansiyonu var, hap içiyorum adını bilmiyorum", "hap içiyorum adını bilmiyorum"]
)
def test_m3_no_class_without_the_patient_s_own_condition(said: str) -> None:
    [entry] = parse_medicines(said, LEX)
    assert entry.drug_class is None and entry.reason == "no_name", entry.as_dict()


def test_m3_the_story_keeps_the_condition_with_the_nameless_pill() -> None:
    turn = normalise_tr("tansiyonum var, hap iciyrum adini bilmiyrum. 40 senedir sigara iciyrum")
    found = {i: v for i, v, _ in medicine_facts_from_narrative(turn, _specs("kardiyoloji"), False, LEX)}
    [entry] = parse_medicines(found["medicine_list"], LEX)
    assert entry.drug_class == "antihypertensive", found


def test_m3_the_gave_tail_is_no_note() -> None:
    shown = list_display_tr(
        "medicines", normalise_tr("bi de kolestrol ilaci ator veriler onu da iciyrum"), LEX
    )
    assert shown == "Ator (kolesterol ilacı)", shown
    kept = list_display_tr("medicines", normalise_tr("ator, kalp doktoru verdi"), LEX)
    assert "kalp doktoru verdi" in kept, kept


# ------------------------------------------------------------------ M6 every told condition in the list


@pytest.mark.parametrize(
    ("before", "turn"),
    [
        (
            "tansiyonum var, hap içiyorum adını bilmiyrum",
            "bir de kolesterol ilacı ator veriler onu da içiyorum",
        ),
        ("kolesterolüm var", "tansiyonum da var"),
        ("", "tansiyonum var, kolesterolüm de var"),
    ],
)
def test_m6_the_illness_list_keeps_hypertension_and_cholesterol(before: str, turn: str) -> None:
    found = {i: v for i, v, _, _ in cue_facts_from_narrative(turn, _specs("kardiyoloji"), False, before)}
    shown = list_display_tr("conditions", found["chronic_illness_list"], LEX)
    assert "Hipertansiyon" in shown and "Yüksek kolesterol" in shown, shown


def test_m6_a_relative_s_hypertension_is_not_merged() -> None:
    found = {
        i: v
        for i, v, _, _ in cue_facts_from_narrative(
            "astımım var", _specs("kardiyoloji"), False, "annemde tansiyon var"
        )
    }
    assert "tansiyon" not in str(found.get("chronic_illness_list")), found


# ------------------------------------------------------------------ M7 now and at worst, staff only


def _a(**values: object) -> dict:
    return {k: {"value": v, "evidence": []} for k, v in values.items()}


def test_m7_staff_read_now_and_worst() -> None:
    assert staff_severity("severity", _a(severity=0, severity_peak=7), "tr") == "Şu an 0/10, en kötü 7/10"
    assert staff_severity("severity", _a(severity=3, severity_peak=8), "tr") == "Şu an 3/10, en kötü 8/10"


@pytest.mark.parametrize(
    "answers", [_a(severity=5), _a(severity=7, severity_peak=7), _a(severity=8, severity_peak=6)]
)
def test_m7_no_worst_moment_reads_as_before(answers: dict) -> None:
    assert staff_severity("severity", answers, "tr") is None
    assert staff_severity("pain_score", _a(pain_score=2, severity_peak=7), "tr") is None


# ------------------------------------------------------------------ m3 a range read back as said


def _noted(text: str) -> dict:
    return {"evidence": [{"kind": "answer", "ref": "event:1"}, {"kind": "note", "ref": text}]}


@pytest.mark.parametrize(
    ("said", "n", "shown"), [("4 5 ay oldi", 5, "4-5"), ("4-5 ay", 5, "4-5"), ("1-2 ay diyorum", 2, "1-2")]
)
def test_m3_minor_the_range_said(said: str, n: int, shown: str) -> None:
    assert range_said(_noted(said), n) == shown


@pytest.mark.parametrize(("said", "n"), [("5 ay", 5), ("4 5 ay", 4), ("2 10 ay", 10), ("3 4 ay", 5)])
def test_m3_minor_no_range(said: str, n: int) -> None:
    assert range_said(_noted(said), n) is None


def test_m3_minor_the_read_back_says_the_range() -> None:
    rows = [{"item_id": "onset_months_count", **_noted("4 5 ay oldi")}]
    text = "Şikâyetiniz 5 ay önce başladı."
    assert with_onset_range(text, rows, _a(onset_months_count=5), "tr") == "Şikâyetiniz 4-5 ay önce başladı."
    assert (
        with_onset_range("Şikâyetiniz 4-5 ay önce başladı.", rows, _a(onset_months_count=5), "tr").count(
            "4-5"
        )
        == 1
    )


# ------------------------------------------------------------------ M9 wording


@pytest.mark.parametrize(
    ("typed", "written"),
    [
        ("tas gibi oturiyi", "taş gibi oturuyor"),
        ("kupe takinca kasiniyo", "küpe takınca kaşınıyor"),
        ("yemek yeyince", "yemek yiyince"),
        ("sabahlari daha kotu oluyo, kalkinca", "sabahları daha kötü oluyor, kalkınca"),
        ("tas var", "tas var"),  # a bowl, or a stone: left as typed
    ],
)
def test_m9_the_normaliser_s_round_17_words(typed: str, written: str) -> None:
    assert normalise_tr(typed) == written


def test_m9_yani_at_the_complaint_s_start_is_left_out() -> None:
    got = complaint_from_narrative("merhaba doktor. ben su cok icmek, yani iki ay. cok su icmek, hep susamak")
    assert got is not None and not got[0].startswith("yani"), got


def test_m9_mafi_is_never_dropped() -> None:
    got = complaint_from_narrative("cok yorgun olmak, mafi guc")
    assert got is not None and "mafi" in got[0], got


def test_m9_a_lone_sub_clause_word_is_no_complaint() -> None:
    got = complaint_from_narrative("sabahlari daha kotu oluyo, kalkinca", history_alone=False)
    assert got is not None and got[0] != "kalkinca" and "sabah" in got[0], got
    assert complaint_from_narrative("kalkinca", history_alone=False) is None
    assert complaint_from_narrative("ishal", history_alone=False) is not None
