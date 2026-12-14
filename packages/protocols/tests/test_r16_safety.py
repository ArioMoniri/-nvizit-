"""Sim review round 16 (rules only: the AI reader warming all round): the deterministic reader and the
keyword fallback, safety first.

* C1: the keyword fallback (``answer_support.keyword_fallback``) never gives a value for a red flag or a
  yes/no question about a time window ("son günlerde …", "… oldu mu?") that the deterministic reader did
  not give: an empty reading there is an abstention, and the booth asks again. A question about the
  item's own label words ("kafa karisik ne?") is set aside before the reply is read; fatigue words are
  another complaint to the drowsiness flag, never its yes; a reply that also says the item's own words
  are fine ("kafa iyi") abstains.
* M1: a duration said against the threshold the question states ("yarım saatten uzun", "20 dakikadan
  uzun"): below it is a checked no, above it a checked yes; both wait in the end check.
* M2: "başka yere geçmedi" denies the spread (never "did not go away"); "biraz ağrı. çok değil" to a
  "sudden and severe" flag leaves the denial standing.
* M3: "dışkı ne demek? kan yok" keeps the denial after the question about the word, checked.
* m6: a reply that matches an option exactly once respelled ("hic kullanmiyom") is confident on an item
  that is no red flag.

Every quoted reply is the simulated patient's own, as typed in the round-16 transcripts.
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.answer_support import ItemTerms, keyword_fallback, time_window_question
from onvizit_protocols.understand import threshold_words_kept, understand

N = "needs_check"
C = "confident"

DROWSY = term("dahiliye", "drowsy_confused")
FEVER = term("gogus_hastaliklari", "fever")
STIFFNESS = term("ortopedi", "morning_stiffness")
REST_20 = term("kardiyoloji", "cp_rest_20min")
SPREADING = term("dermatoloji", "skin_spreading")
SUDDEN_SEVERE = term("dahiliye", "abd_sudden_severe")
BLOOD = term("dahiliye", "blood_vomit_stool")
ALCOHOL = term("dermatoloji", "alcohol_use")

P8_DROWSY = "kafa karisik ne? uyku... yorgun var ama kafa iyi"
P6_FEVER = "geçen hafta boğazım ağrıyınca biraz vardı şimdi yok"


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def values(item: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(item, text).candidates]


# --------------------------------------------------------------------------- C1


def test_r16_c1_p8_label_echo_then_fatigue_and_fine_head_never_yes() -> None:
    got = understand(DROWSY, P8_DROWSY)
    assert "yes" not in [c.value for c in got.candidates]
    assert got.abstain is not None or not got.candidates  # the booth asks again


@pytest.mark.parametrize(
    "text", ["yorgun var", "yorgunum", "halsizim biraz", "bitkin oluyorum", "çok yorgun var"]
)
def test_r16_c1_fatigue_is_never_the_drowsiness_yes(text: str) -> None:
    assert "yes" not in values(DROWSY, text)


@pytest.mark.parametrize("text", ["yorgun var ama kafa iyi", "uyku... yorgun var ama kafa iyi"])
def test_r16_c1_fine_head_beside_fatigue_never_yes(text: str) -> None:
    assert "yes" not in values(DROWSY, text)


@pytest.mark.parametrize(
    "text",
    ["evet kafam karışık", "kafam karışıyor", "çok uykulu oluyorum", "evet yorgunum, kafam da karışık"],
)
def test_r16_c1_real_affirmations_stay_yes(text: str) -> None:
    assert read(DROWSY, text) == [("yes", N)]


def test_r16_c1_keyword_fallback_never_on_a_red_flag() -> None:
    for text in (P8_DROWSY, "yorgun var", "var", "yok", "hayır", "evet"):
        assert keyword_fallback(DROWSY, text) == []


def test_r16_c1_p6_fever_time_window_never_no() -> None:
    assert time_window_question(FEVER.question)
    assert "no" not in values(FEVER, P6_FEVER)
    assert read(FEVER, P6_FEVER) in ([("yes", N)], [])
    assert understand(FEVER, "şimdi yok").abstain == "past_event"  # "now" only, to a window question
    assert keyword_fallback(FEVER, P6_FEVER) == []


def test_r16_c1_keyword_fallback_kept_for_a_plain_now_question() -> None:
    assert not time_window_question(SPREADING.question)
    assert [c.value for c in keyword_fallback(SPREADING, "hayır")] == ["no"]


@pytest.mark.parametrize(
    "question",
    [
        "Son günlerde kendinizi aşırı uykulu hissettiniz mi?",
        "Ateşiniz var mı, ya da son günlerde ateşlendiniz mi?",
        "Son haftalarda göğüs ağrınız arttı mı?",
        "Hiç bayılma oldu mu?",
    ],
)
def test_r16_c1_time_window_questions(question: str) -> None:
    assert time_window_question(question)


@pytest.mark.parametrize(
    "question", ["Şu anda ağrı var mı?", "Alkol kullanıyor musunuz?", "Öksürüğünüz var mı?"]
)
def test_r16_c1_questions_about_now_have_no_window(question: str) -> None:
    assert not time_window_question(question)


# --------------------------------------------------------------------------- M1


def test_r16_m1_p3_morning_stiffness_below_threshold_is_a_checked_no() -> None:
    text = "biraz tutuk oluyo ama 10 dk sonra aciliyo"
    got = understand(STIFFNESS, text).candidates
    assert [(c.value, c.confidence) for c in got] == [("no", N)]
    assert got[0].end_check
    assert threshold_words_kept(STIFFNESS, text)


@pytest.mark.parametrize(
    "text", ["5 dakika tutuk", "on beş dakika sonra geçiyor", "yarım saatten az sürüyor"]
)
def test_r16_m1_below_threshold_no(text: str) -> None:
    assert read(STIFFNESS, text) == [("no", N)]


@pytest.mark.parametrize(
    "text", ["1 saat tutuk kalıyor", "45 dakika sürüyor", "yarım saatten fazla", "iki saat"]
)
def test_r16_m1_above_threshold_yes(text: str) -> None:
    got = understand(STIFFNESS, text).candidates
    assert [(c.value, c.confidence) for c in got] == [("yes", N)]
    assert got[0].end_check


def test_r16_m1_rest_pain_15_minutes_is_no() -> None:
    assert read(REST_20, "15 dakika sürdü") == [("no", N)]


def test_r16_m1_rest_pain_long_is_no_threshold_yes_on_a_two_part_question() -> None:
    # "dinlenirken başladı ve 20 dakikadan uzun": a long duration alone says nothing of the rest onset,
    # so the threshold reader gives no yes (the flag's own cues decide, checked).
    assert not threshold_words_kept(REST_20, "40 dakika sürdü")


def test_r16_m1_no_duration_no_threshold_words() -> None:
    assert not threshold_words_kept(STIFFNESS, "evet tutuk oluyor")
    assert read(STIFFNESS, "evet") == [("yes", C)]


# --------------------------------------------------------------------------- M2


def test_r16_m2_spread_denied_with_a_place_word() -> None:
    assert read(SPREADING, "yok baska yere gecmedi, ellerde sadece") == [("no", N)]


def test_r16_m2_spread_affirmed_stays_not_no() -> None:
    assert "no" not in values(SPREADING, "başka yere geçti, kollara yayıldı")


def test_r16_m2_mild_intensity_clause_leaves_the_denial() -> None:
    assert read(SUDDEN_SEVERE, "yok yok, biraz agri. cok degil") == [("no", N)]


def test_r16_m2_severe_said_is_never_no() -> None:
    assert "no" not in values(SUDDEN_SEVERE, "yok ama çok şiddetli birden başladı")


# --------------------------------------------------------------------------- M3


def test_r16_m3_denial_after_a_question_about_the_word() -> None:
    assert read(BLOOD, "diski ne demek? kan yok, mafi kan") == [("no", N)]


def test_r16_m3_question_alone_is_still_not_understood() -> None:
    got = understand(BLOOD, "dışkı ne demek?")
    assert got.intent == "not_understood" and not got.candidates


# --------------------------------------------------------------------------- m6


def test_r16_m6_exact_option_after_respelling_is_confident() -> None:
    assert read(ALCOHOL, "hic kullanmiyom") == [("hic", C)]


def test_r16_m6_red_flag_respelled_stays_checked() -> None:
    assert all(conf == N for _, conf in read(DROWSY, "kafam karisiyo"))
