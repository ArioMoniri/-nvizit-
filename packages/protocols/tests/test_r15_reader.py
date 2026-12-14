"""Sim review round 15 (rules only: the AI reader warming all round): the deterministic answer reader.

* C1: the dialect negative "-mıyı(m)" matched the noun-plus-copula "hanımıyım", so "ev hanımıyım,
  bulaşık çamaşır hep elimde" was a confident "no" to the wet-work question. The dialect ending now needs
  a verb-stem ending before it, and a "no" read only from an ambiguous verb ending (no no-word, not the
  item's own word) is never confident. A question put in the negative ("hiç dışkılayamıyor musunuz?")
  never takes a "no" from a negated verb that agrees with it.
* C2: a reply that denies one of the question's own alternatives and names another ("ağrı yok aslında,
  sıkışma gibi") is a checked yes; a "no" to what the story told as "yes" is never confident.
* M1: a severity reply with a "now" clause and an episode clause ("çıkarken olsa", "gece olunca") keeps
  the episode's numbers: the peak (``severity_peak``) and the patient's words as a note
  (``number_words_kept``); the number for now stays checked (and waits in the end check, r14 M6).
* M5: clause-level scope: "sadece ellerde, ateşim yok" is a checked no; "göz biraz bulanık" is another
  topic beside "kafa iyi"; "o da geçti" to a question about now is a checked no; "bana kimse söylemedi.
  babam şeker hastası" is "Hiçbiri" for the patient; "tuvalet normal" is a checked no to the bowel
  question.
* M6: multi-part answers keep every part ("tırda oturunca" is "Oturmak ya da araç kullanmak"; "batıyo"
  is "Batıcı"; "kızarık" makes "Kırmızı ve kabarık" a partial option for the end check), and
  "bilmiyom" followed by a description is never "unknown".
* m4: "bilmiyorum" in an allergy reply is unknown, checked; a range ("üç dört ay") keeps its words as a
  note; "düzenli yok, ağrı kesici içiyom arada" stays a no with the occasional medicine kept as a note.

Every quoted reply is the simulated patient's own, as typed in the round-15 transcripts.
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.answer_support import TR_NEG_VERB, ItemTerms, interpret_answer
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import medicine_facts_from_narrative, peak_from_reply
from onvizit_protocols.understand import number_words_kept, partial_options, understand

N = "needs_check"
C = "confident"

WET_WORK = term("dermatoloji", "skin_wet_work")
RASH_FEVER = term("dermatoloji", "rash_fever_widespread")
SKIN_LOOK = term("dermatoloji", "skin_appearance")
CHEST = term("kardiyoloji", "chest_pain_present")
SEVERITY = term("kardiyoloji", "severity")
ONSET_AMOUNT = term("kardiyoloji", "onset_amount")
DROWSY = term("dahiliye", "drowsy_confused")
PAIN_NOW = term("dahiliye", "pain_present")
CONDITIONS = term("dahiliye", "chronic_conditions")
NO_STOOL = term("dahiliye", "abd_no_stool_gas")
ALLERGIES = term("dahiliye", "allergies")
MEDICINES = term("dahiliye", "current_medicines")
DAILY = term("ortopedi", "daily_limits")
QUALITIES = term("ortopedi", "pain_qualities")


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def told(item: ItemTerms) -> ItemTerms:
    from dataclasses import replace

    return replace(item, told_yes=True)


# --------------------------------------------------------------------------- C1 negative-verb regex


@pytest.mark.parametrize(
    "text",
    [
        "ev hanimiyim, bulasik camasir hep elimde",  # P2, as typed
        "ev hanımıyım, bulaşık çamaşır hep elimde",
        "hanimiyim",
        "evet ev hanımıyım",
        "adamıyım ben",
        "öğretmenim, hep tebeşir elimde",
    ],
)
def test_c1_a_noun_with_a_copula_is_never_a_no(text: str) -> None:
    got = understand(WET_WORK, text)
    assert "no" not in [c.value for c in got.candidates], text
    if not got.candidates and got.abstain is None:
        # The booth's rules-only fallback (the keyword reader) must not read a no either.
        assert "no" not in [c.value for c in interpret_answer(WET_WORK, text)], text


@pytest.mark.parametrize("word", ["hanimiyim", "adamiyim", "hanimiyim", "kadiniyim"])
def test_c1_the_dialect_ending_needs_a_verb_stem(word: str) -> None:
    assert not TR_NEG_VERB.match(word)


@pytest.mark.parametrize("word", ["olmuyi", "bilmiyim", "gelmiyi", "anlamiyim", "istemiyim", "yemiyim"])
def test_c1_dialect_negatives_still_read(word: str) -> None:
    assert TR_NEG_VERB.match(word)


def test_c1_a_clear_negated_verb_stays_confident() -> None:
    assert read(PAIN_NOW, "karnım ağrımıyor") == [("no", C)]


@pytest.mark.parametrize("text", ["tuvalete cikamiyorum", "tuvalet normal değil"])
def test_c1_a_negation_agreeing_with_a_negative_question_is_never_a_no(text: str) -> None:
    assert "no" not in [c.value for c in understand(NO_STOOL, text).candidates]


def test_c1_the_negative_questions_own_verb_is_a_checked_yes() -> None:
    assert read(NO_STOOL, "gaz çıkaramıyorum") == [("yes", N)]


# --------------------------------------------------------------------------- C2 alternatives


@pytest.mark.parametrize(
    "text",
    [
        "agrı yok aslında, sıkısma gibi, nefes alamayınca oluyo",  # P6, as typed
        "ağrı değil, baskı var",
        "ağrı yok ama sıkışıyor",
    ],
)
def test_c2_affirming_one_of_the_questions_alternatives_is_a_checked_yes(text: str) -> None:
    assert read(CHEST, text) == [("yes", N)]


def test_c2_denying_every_alternative_stays_a_no() -> None:
    assert [v for v, _ in read(CHEST, "ağrı yok, sıkışma da yok")] == ["no"]


def test_c2_a_no_against_a_told_yes_is_never_confident() -> None:
    got = understand(told(CHEST), "yok").candidates
    assert [(c.value, c.confidence) for c in got] == [("no", N)]
    assert got[0].end_check


# --------------------------------------------------------------------------- M1 severity episodes


def test_m1_now_none_with_an_episode_keeps_the_episode() -> None:
    text = "simdi bisey yok, cikarken olsa 6 7 olur"  # P1, as typed
    got = read(SEVERITY, text)
    assert got[0] == (0, N) and {v for v, _ in got} == {0, 7, 6}
    assert all(conf == N for _, conf in got)
    assert peak_from_reply(text, 0) == 7
    assert number_words_kept(text)


def test_m1_now_and_night_keeps_the_night() -> None:
    text = "su an 3 ama gece olunca 7 8 oluyo"  # P6, as typed
    got = read(SEVERITY, text)
    assert got[0] == (3, N) and {v for v, _ in got} == {3, 7, 8}
    assert peak_from_reply(text, 3) == 8
    assert number_words_kept(text)


@pytest.mark.parametrize("text", ["5", "20 gün", "10 üzerinden 7", "yedi"])
def test_m1_a_plain_number_keeps_no_note(text: str) -> None:
    assert not number_words_kept(text)


# --------------------------------------------------------------------------- M5 clause scope


def test_m5_only_there_and_the_flag_denied_is_a_checked_no() -> None:
    assert read(RASH_FEVER, "yok, sadece ellerde, atesim yok") == [("no", N)]  # P2, as typed


def test_m5_an_alarm_beside_the_denial_still_abstains() -> None:
    assert "no" not in [v for v, _ in read(RASH_FEVER, "sadece ellerde ama kaskatı, ateşim yok")]


def test_m5_blurred_eyes_are_another_topic() -> None:
    assert read(DROWSY, "kafa iyi. ama goz biraz bulanik olmak bazen") == [("no", N)]  # P8, as typed


def test_m5_a_clouded_mind_is_never_another_topic() -> None:
    assert "no" not in [v for v, _ in read(DROWSY, "kafa iyi. ama bilincim biraz bulanik bazen")]


def test_m5_a_pain_that_passed_is_no_pain_now() -> None:
    got = understand(PAIN_NOW, "bogazım biraz agrıyodu o da geçti sayılır").candidates  # P6, as typed
    assert [(c.value, c.confidence) for c in got] == [("no", N)]
    assert got[0].end_check


def test_m5_a_pain_now_with_an_episode_still_abstains() -> None:
    # P1: "şimdi yok" beside an episode ("merdivende oluyor") stays open; the client never repeats the
    # same wording (patient-web ``guideReply`` "unclear": choices instead, sim review r4 R4-M1).
    got = understand(PAIN_NOW, "simdi yok, dedim ya merdivende oluyi")
    assert not got.candidates and got.abstain == "episodic"


def test_m5_other_person_is_split_by_clause() -> None:
    assert read(CONDITIONS, "bana kimse soylemedi. babam seker hastasi ama") == [("none", N)]  # P8


def test_m5_a_relatives_illness_alone_still_abstains() -> None:
    got = understand(CONDITIONS, "babam seker hastasi")
    assert not got.candidates and got.abstain == "other_person"


@pytest.mark.parametrize(
    "text", ["ne? tuvalet normal. buyuk tuvalet normal", "ne? tuvalet normal…", "hayir, yapiyorum, sorun yok"]
)
def test_m5_a_normal_toilet_is_a_no(text: str) -> None:
    assert [v for v, _ in read(NO_STOOL, text)] == ["no"]


# --------------------------------------------------------------------------- M6 every part kept


def test_m6_sitting_in_the_truck_is_sitting_or_driving() -> None:
    got = read(DAILY, "merdiven cikmak dedim ya. bi de uzun yol tirda oturunca")  # P3, as typed
    assert got == [("stairs", N), ("sitting_driving", N)]


def test_m6_a_quality_verb_after_not_knowing_is_read() -> None:
    # Revision 15 (item 22): "batıyo" and "sızlıyo" are aliases now (batici; diger).
    got = [v for v, _ in read(QUALITIES, "bilmiyom. sizliyo iste, bazen batiyo")]  # P3, as typed
    assert "batici" in got and "unknown" not in got


def test_m6_not_knowing_then_a_description_is_never_unknown() -> None:
    assert "unknown" not in [v for v, _ in read(QUALITIES, "bilmiyom. sizliyo iste")]
    assert read(QUALITIES, "bilmiyorum") == [("unknown", N)]


def test_m6_redness_beside_dry_cracks_goes_to_the_end_check() -> None:
    text = "kizarik, parmak aralari kuru kuru catliyo"  # P2, as typed
    # Revision 15 (items 20 and 22): "kızarık" reads the new "Kırmızı" option.
    assert ("kuru_catlak", N) in read(SKIN_LOOK, text)
    assert "kirmizi" in [v for v, _ in read(SKIN_LOOK, text)]
    assert partial_options(SKIN_LOOK, text) == []


# --------------------------------------------------------------------------- m4 uncertainty


@pytest.mark.parametrize("text", ["yok bilmeyrum alerji", "bilmiyorum, yok galiba"])  # P1, P3
def test_m4_not_knowing_of_an_allergy_is_unknown(text: str) -> None:
    assert read(ALLERGIES, text) == [("unknown", N)]


def test_m4_a_plain_no_allergy_stays_no() -> None:
    assert read(ALLERGIES, "yok") == [("no", C)]


def test_m4_a_spoken_range_keeps_its_words() -> None:
    text = "uc dort ay oldu"  # P1, as typed
    assert {v for v, _ in read(ONSET_AMOUNT, text)} == {3, 4}
    assert all(conf == N for _, conf in read(ONSET_AMOUNT, text))
    assert number_words_kept(text)


def test_m4_an_occasional_painkiller_is_kept_as_a_note() -> None:
    # Sim review r9 M7 / r14 M9: the medicine is the told list's note "Ara sıra: ağrı kesici" for the end
    # check. Pack revision 15 (sign-off item 24) reverses R7-m5: the regular-use question reads a yes.
    text = "duzenli yok, agrı kesici iciyom arada"  # P7, as typed
    assert read(MEDICINES, text) == [("yes", N)]
    specs = [{"item_id": "medicine_list", "kind": "free_text", "label_tr": "Kullanılan ilaçlar"}]
    facts = medicine_facts_from_narrative(text, specs, False, load_lexicons())
    assert [(i, v) for i, v, _ in facts] == [("medicine_list", "Ara sıra: ağrı kesici")]
