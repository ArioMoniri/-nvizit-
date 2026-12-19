"""Simulation round 23 (rules only), the reply reader and the end-check edit reader. Each case replays a
quoted reply of the round-23 transcripts (or a probe next to one), read against the real pack items as
the booth reads them.

* C2: the baby not moving is said with a negated verb ("hiç kıpırdamıyo", "bebek oynamıyor"); that verb
  is the symptom, a checked yes on the reduced-movements red flag, never a "no"; with a leading "evet"
  too (it abstained). "azalmadı, normal oynuyor" stays a no.
* C3: an end-check edit of a red flag recorded "no" whose words the reader abstains on never leaves the
  "no" standing: unknown, the words kept.
* C4: a red flag the story's own alert cue named (``ItemTerms.story_alert``) takes a "no" only from a
  bare no word (checked, end check); any other "no" reading abstains and is flagged
  (``Understanding.story_conflict``).
* M4: a number put as a told check: a leading yes (hedged or not) is the told value; a reply with a
  current rate and a "normalde" baseline takes the current rate.
* M5: in a proxy session (``ItemTerms.proxy``) the relative written for is the patient: their clause is
  read, never set aside as someone else's.
* M9: "bilmiyorum" followed by content is a checked unknown, never a confident one.
* M10: the question's "birden" negated in the reply ("birden değil, hep öyle") is a checked no.
* M11: "ilk hamileliğim" is 1 pregnancy; "hiç", "hiç yapmadım" to "kaç kez …?" is 0 (checked).
* m2: a leading "yok" with the question's premise denied ("düşmedim") decides when nothing or another
  body part follows ("sadece ayağım döndü"); the face, a "but" or another blow is asked again.

The cases marked "Review of round 23" narrow C2, M10, M11 and m2 after an independent review: each reply
there reads as it did before the round.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_r9_reader import term

from onvizit_protocols.edit_reading import read_yes_no_edit
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import proxied_relative, understand

N, C = "needs_check", "confident"
LEX = load_lexicons()

MOVEMENTS = term("kadin_dogum", "preg_reduced_movements")
SWELLING = term("kadin_dogum", "obs_sudden_swelling")
GRAVIDA = term("kadin_dogum", "gravida")
PARITE = term("kadin_dogum", "parite")
ABORTUS = term("kadin_dogum", "abortus")
CONFUSED = term("dahiliye", "drowsy_confused")
RELIEVER = term("gogus_hastaliklari", "reliever_per_week")
HEAD_STRIKE = term("ortopedi", "fall_head_strike")
CHRONIC = term("kardiyoloji", "chronic_illness")
SEVERITY = term("kardiyoloji", "severity")
ABD_SUDDEN = term("dahiliye", "abd_sudden_severe")


def read(item, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


def abstain(item, text: str) -> object:
    return understand(item, text, lexicon=LEX).abstain


# --------------------------------------------------------------------------- C2


@pytest.mark.parametrize(
    "text",
    [
        "azalmak ne hic kipirdamiyo diyorum sabahtan beri",  # P8, live: recorded "Hayır"
        "hic kipirdamiyo",
        "bebek hic oynamiyo",
        "evet hic kipirdamiyo",  # live: abstained (episodic)
        "evet, sabahtan beri bebek hic kipirdamiyo",  # P8's end-check edit
        "bebek hareket etmiyor",
        "tekme atmiyo artik",
        "sabahtan beri hareket yok",
        "bebeğimi hissetmiyorum",
        "kıpırdamadı bugün hiç",
    ],
)
def test_c2_the_baby_not_moving_is_a_checked_yes(text: str) -> None:
    assert read(MOVEMENTS, text) == [("yes", N)]


@pytest.mark.parametrize("text", ["hayır", "yok kıpırdıyor", "hayır azalmadı"])
def test_c2_a_moving_baby_stays_a_no(text: str) -> None:
    assert [v for v, _ in read(MOVEMENTS, text)] == ["no"]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("azalmadı, normal oynuyor", "no"),
        ("yok, hareket ediyor", "no"),
        ("yok, bebek az oynuyor bugün", "yes"),
    ],
)
def test_c2_a_denial_beside_other_words_is_read_with_the_flags_cues(text: str, value: str) -> None:
    # Before pack revision 20 the flag had no cue, so a denial beside other content was asked again
    # ("episodic"). Sign-off item 1 (kadin_dogum table 0.1.3) gives it its own reader cues: a baby said to
    # move is a checked no, and "az oynuyor" (a signed cue, reduced movement) a checked yes, never a no.
    assert read(MOVEMENTS, text) == [(value, N)]


@pytest.mark.parametrize(
    "text",
    [
        "hareketlerinde azalma yok",
        "hareketlerde degisiklik yok",
        "hareketlerinde bir sorun yok",
        "hareketi normal bir azalma yok",
        "yok hareketleri ayni",
        "yok hareket ediyor",
        "hareket var azalma yok",
        "yok kıpırtıları aynı",
    ],
)
def test_c2_a_denial_in_the_questions_own_words_is_no_yes(text: str) -> None:
    # Review of round 23: "hareket … yok" in any order read these denials as a checked yes. "hareket yok"
    # is a cue only as two adjacent words in that order; every reading here is the one of round 22.
    assert "yes" not in [v for v, _ in read(MOVEMENTS, text)]


@pytest.mark.parametrize(
    "text",
    ["hareketlerinde azalma yok", "hareketlerde degisiklik yok", "hareketlerinde bir sorun yok"],
)
def test_c2_the_plain_denials_are_a_no_again(text: str) -> None:
    assert read(MOVEMENTS, text) == [("no", N)]


@pytest.mark.parametrize(
    "text", ["hareket yok", "hic hareket yok", "bebekte hareket yok", "bebeğin hareketi yok", "kıpırtı yok"]
)
def test_c2_no_movement_said_with_yok_is_a_checked_yes(text: str) -> None:
    assert read(MOVEMENTS, text) == [("yes", N)]


def test_c2_a_denied_cue_is_no_yes() -> None:
    assert "yes" not in [v for v, _ in read(MOVEMENTS, "kıpırdamıyor değil, kıpırdıyor")]


# --------------------------------------------------------------------------- C3


def test_c3_the_edit_of_the_transcript_is_a_yes() -> None:
    edit = read_yes_no_edit(MOVEMENTS, "evet, sabahtan beri bebek hic kipirdamiyo", previous="no")
    assert edit.value == "yes"


@pytest.mark.parametrize("text", ["şimdi yok ama sabah vardı", "eşim öyle diyor"])
def test_c3_an_abstained_edit_of_a_red_flag_no_is_unknown(text: str) -> None:
    assert understand(MOVEMENTS, text).abstain is not None  # the reader gives no answer on purpose
    edit = read_yes_no_edit(MOVEMENTS, text, previous="no")
    assert (edit.value, edit.noted) == ("unknown", True)


def test_c3_only_a_red_flag_recorded_no_is_lifted() -> None:
    text = "şimdi yok ama sabah vardı"
    assert read_yes_no_edit(MOVEMENTS, text).value is None  # no previous value: asked again, as before
    assert read_yes_no_edit(MOVEMENTS, text, previous="yes").value is None  # a yes is never weakened
    plain = replace(MOVEMENTS, red_flag=False)
    assert read_yes_no_edit(plain, text, previous="no").value is None
    assert read_yes_no_edit(MOVEMENTS, "mavi bulut", previous="no").value is None  # unrelated words


# --------------------------------------------------------------------------- C4

ALERTED = replace(MOVEMENTS, story_alert=True)


@pytest.mark.parametrize("text", ["hayır azalmadı", "yok kıpırdıyor", "yok azalmadı ki"])
def test_c4_a_no_against_the_storys_own_alert_is_not_read(text: str) -> None:
    assert [v for v, _ in read(MOVEMENTS, text)] == ["no"]  # without the story's alert: a no
    got = understand(ALERTED, text, lexicon=LEX)
    assert (got.candidates, got.abstain, got.story_conflict) == ((), "episodic", True)


@pytest.mark.parametrize("text", ["hayır", "yok", "yok hayır"])
def test_c4_a_bare_no_is_kept_for_the_explicit_check(text: str) -> None:
    got = understand(ALERTED, text, lexicon=LEX)
    assert [(c.value, c.confidence, c.end_check) for c in got.candidates] == [("no", N, True)]
    assert got.story_conflict is True


def test_c4_a_yes_is_unchanged() -> None:
    got = understand(ALERTED, "evet hiç kıpırdamıyor", lexicon=LEX)
    assert [c.value for c in got.candidates] == ["yes"] and got.story_conflict is False
    assert understand(MOVEMENTS, "hayır azalmadı", lexicon=LEX).story_conflict is False


# --------------------------------------------------------------------------- M4

TOLD = replace(RELIEVER, told_value=56)


@pytest.mark.parametrize("text", ["evet o kadar eder herhalde", "evet", "he dogru", "evet öyle galiba"])
def test_m4_a_yes_to_a_told_number_is_the_told_value(text: str) -> None:
    assert read(TOLD, text) == [(56, N)]  # P3, live: no reading, asked three times


def test_m4_a_yes_without_a_told_value_is_no_number() -> None:
    assert read(RELIEVER, "evet o kadar eder herhalde") == []


@pytest.mark.parametrize("text", ["evet ama daha fazla", "evet bazen daha cok", "evet bilmiyorum ki"])
def test_m4_a_yes_with_more_content_never_confirms_the_told_number(text: str) -> None:
    assert 56 not in [v for v, _ in read(TOLD, text)]


def test_m4_a_number_said_wins_over_the_told_value() -> None:
    assert read(TOLD, "evet 3") == [(3, C)]
    assert [v for v, _ in read(TOLD, "hayır 10")] == [10]


def test_m4_the_current_rate_wins_over_the_usual_one() -> None:
    text = "haftada demedim. 2 gundur 2 saatte bir cekiyorum. normalde haftada 1-2"
    now = read(RELIEVER, "2 saatte bir")
    assert now and now[0][1] == N
    assert read(TOLD, text) == now  # P3, live: conflicting_options
    assert read(RELIEVER, text) == now
    assert read(RELIEVER, "normalde haftada 1-2, simdi gunde 10") == read(RELIEVER, "gunde 10")


def test_m4_rates_that_disagree_with_no_baseline_still_abstain() -> None:
    text = "dedim ya 2 saatte bir, gunde 10 kere falan"  # r22 C4, unchanged
    assert read(RELIEVER, text) == [] and abstain(RELIEVER, text) == "conflicting_options"


# --------------------------------------------------------------------------- M5


@pytest.mark.parametrize("kin", ["dedem", "annem", "babam"])
def test_m5_the_proxied_relative_is_the_patient(kin: str) -> None:
    told = replace(CONFUSED, told_yes=True)
    # The proxy path: one clause that names the relative. Not a proxy session: someone else's.
    for text in (f"evet {kin} surekli uyuyo", f"he dogru {kin} kimseyi tanimiyo"):
        assert (read(told, text), abstain(told, text)) == ([], "other_person")
        assert read(replace(told, proxy=kin), text) == [("yes", N)]
    assert abstain(CONFUSED, f"{kin} kimseyi tanimiyo") == "other_person"
    # Read as the patient's own words ("kimseyi tanımıyo"): the negated verb is the symptom, asked again.
    got = understand(replace(CONFUSED, proxy=kin), f"{kin} kimseyi tanimiyo", lexicon=LEX)
    assert (got.candidates, got.abstain) == ((), "symptom_negation")


@pytest.mark.parametrize("kin", ["dedem", "annem", "babam"])
def test_m5_a_yes_in_its_own_clause_is_the_answer_with_or_without_proxy(kin: str) -> None:
    # P1, live: "he dogru, dedem kimseyi tanimiyo" abstained (episodic), RED one turn late. The yes stands
    # in a clause of its own, so it is the answer of whoever types, and the relative's clause is set aside:
    # a checked yes in any session, as "evet, dedem sürekli uyuyo" already was before round 23. It
    # abstained only because "tanımıyo" was taken for a denial beside the yes; that verb is the symptom
    # (``_SYMPTOM_NEG``). Accepted: a checked yes on a red flag, shown back to the patient.
    for item in (CONFUSED, replace(CONFUSED, told_yes=True)):
        for text in (f"he dogru, {kin} kimseyi tanimiyo", f"evet, {kin} surekli uyuyo"):
            assert read(item, text) == [("yes", N)]
            assert read(replace(item, proxy=kin), text) == [("yes", N)]
            assert read(replace(item, proxy="halam"), text) == [("yes", N)]  # another relative's clause


@pytest.mark.parametrize("text", ["kimseyi tanimiyo", "beni tanımıyor", "tanıyamadı beni"])
def test_m5_recognising_no_one_is_never_a_no(text: str) -> None:
    # Probe: it read "no" (checked); the negated verb is the confusion itself.
    got = understand(CONFUSED, text, lexicon=LEX)
    assert (got.candidates, got.abstain) == ((), "symptom_negation")
    assert read(CONFUSED, f"evet {text}") == [("yes", N)]


@pytest.mark.parametrize("text", ["yok tanıyor herkesi", "hayır", "kafası yerinde, herkesi tanıyor"])
def test_m5_recognising_people_is_no_confusion(text: str) -> None:
    assert "yes" not in [v for v, _ in read(CONFUSED, text)]


def test_m5_a_question_about_relatives_is_read_as_before() -> None:
    family = term("kardiyoloji", "family_history")
    text = "dedemde kalp vardı"
    assert understand(replace(family, proxy="dedem"), text, lexicon=LEX) == understand(
        family, text, lexicon=LEX
    )


def test_m5_another_relative_is_still_someone_else() -> None:
    proxy = replace(CONFUSED, proxy="dedem")
    assert abstain(proxy, "babam kimseyi tanimiyo") == "other_person"
    assert abstain(proxy, "evet babam kimseyi tanimiyo") == "other_person"
    # A leading yes in a clause of its own is the answer; the other relative's clause is still set aside.
    assert read(proxy, "he dogru, annem kimseyi tanimiyo") == [("yes", N)]
    assert abstain(proxy, "annem kimseyi tanimiyo, babam da") == "other_person"
    # The relative written for is denied in their own clause: read as the patient's "değil".
    assert read(proxy, "babamin kafasi karisik, dedemin degil") == [("no", N)]


@pytest.mark.parametrize(
    ("story", "word"),
    [
        ("dedem için yazıyorum 84 yaşında, kimseyi tanımıyor", "dedem"),
        ("annem icin geldim", "annem"),
        ("merhaba oğlum için yazıyorum 16 yaşında", "oglum"),
        ("dedem de şeker hastasıydı, benim başım ağrıyor", ""),
        ("", ""),
    ],
)
def test_m5_the_proxied_relative_of_a_story(story: str, word: str) -> None:
    assert proxied_relative(story) == word


# --------------------------------------------------------------------------- M9


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CHRONIC, "bilmiyom, kalp icin hap veriyolar iste"),  # P7, live: unknown, confident
        (SEVERITY, "bilmem ki.. epey rahatsiz ediyo"),
    ],
)
def test_m9_not_knowing_with_content_after_it_is_checked(item, text: str) -> None:
    got = understand(item, text, lexicon=LEX).candidates
    assert [(c.value, c.confidence) for c in got] == [("unknown", N)]
    assert got[0].quote == text  # the words stay with the reading


@pytest.mark.parametrize("text", ["bilmiyorum", "bilmiyom ki", "valla bilmiyorum yani", "bilmem"])
def test_m9_a_bare_not_knowing_stays_confident(text: str) -> None:
    assert read(CHRONIC, text) == [("unknown", C)]


# --------------------------------------------------------------------------- M10


@pytest.mark.parametrize(
    "text",
    [
        "ayaklarim biraz sisiyo aksamlari ama birden degil hep oyle",  # P8, live: "Evet"
        "şişiyor ama birden değil",
        "aniden değil, her zamanki gibi şişiyor",
    ],
)
def test_m10_the_questions_qualifier_negated_is_a_no(text: str) -> None:
    assert [v for v, _ in read(SWELLING, text)] == ["no"]


def test_m10_the_no_read_past_a_swelling_said_is_checked() -> None:
    text = "ayaklarim biraz sisiyo aksamlari ama birden degil hep oyle"
    got = understand(SWELLING, text, lexicon=LEX).candidates
    assert [(c.value, c.confidence, c.end_check) for c in got] == [("no", N, True)]


@pytest.mark.parametrize("text", ["evet birden şişti", "ayaklarım birden şişti dün", "evet"])
def test_m10_a_sudden_swelling_stays_a_yes(text: str) -> None:
    assert [v for v, _ in read(SWELLING, text)] == ["yes"]


@pytest.mark.parametrize(
    "text",
    [
        "hep oyle degildi, yeni sisti",  # "as always" denied, and new
        "yuzum sisti hep oyle duruyor",  # it stays swollen: not "as always"
        "ellerim ayaklarim sisti hep oyle kaliyo inmiyo",
        "dun yuzum sisti, eskiden beri tansiyonum var",  # "eskiden beri" is about something else
        "aniden olmadi ama yuzum cok sis",  # the swelling affirmed after the negated word
        "yuzum sisiyo ama hep oyle",  # the face: never lowered by "hep öyle"
        "ellerim hep oyle sisiyo",
    ],
)
def test_m10_a_swelling_said_new_worse_or_lasting_stays_a_yes(text: str) -> None:
    # Review of round 23: the item feeds y_obs_preeclampsia_symptom; each read "yes" before and "no" after.
    assert read(SWELLING, text) == [("yes", N)]


def test_m10_a_negated_sudden_with_a_worsening_after_a_but_is_asked_again() -> None:
    got = understand(SWELLING, "birden degil ama son iki gunde cok artti", lexicon=LEX)
    assert (got.candidates, got.abstain) == ((), "episodic")  # as before round 23


def test_m10_a_negated_sudden_with_more_after_a_but_keeps_the_earlier_reading() -> None:
    assert read(SWELLING, "birden değil ama sabahları kalkınca şiş") == [("yes", N)]


def test_m10_as_always_after_a_but_is_still_a_no() -> None:
    assert read(SWELLING, "birden degil ama hep oyle") == [("no", N)]


def test_m10_never_lowers_a_red_flag() -> None:
    # "birden değil ama çok şiddetli": the other part of the flag is affirmed; never a no from "birden değil".
    assert "no" not in [v for v, _ in read(ABD_SUDDEN, "birden degil ama cok siddetli")]


# --------------------------------------------------------------------------- M11


def test_m11_the_first_pregnancy_is_one() -> None:
    assert read(GRAVIDA, "ilk hamileligim") == [(1, N)]  # P8, live: no reading
    assert read(GRAVIDA, "bu ilk") == [(1, N)]
    assert read(GRAVIDA, "ilk gebeliğim bu") == [(1, N)]


@pytest.mark.parametrize(
    ("item", "text"),
    [(PARITE, "hic. ilk dedim"), (ABORTUS, "hic yapmadim"), (ABORTUS, "hiç"), (PARITE, "hiç olmadı")],
)
def test_m11_never_is_zero(item, text: str) -> None:
    assert read(item, text) == [(0, N)]  # P8, live: no reading


@pytest.mark.parametrize(
    "text",
    [
        "ilk degil",
        "bu ilk degil",
        "ilk degil ikinci",
        "ilk hamileligim degil ucuncu",
        "ilk hamileligimde dusuk oldu",  # in the first one: at least two
        "ilk hamileliğimi düşürdüm",
        "ilkinde sezaryen oldum",
        "ilk değil 2.",
    ],
)
def test_m11_a_negated_or_locative_first_is_no_one(text: str) -> None:
    # Review of round 23: each read 1 (checked), a wrong prefill of the pregnancy count.
    assert 1 not in [v for v, _ in read(GRAVIDA, text)]


@pytest.mark.parametrize(
    "text", ["ilk", "ilk bebeğim", "ilk kez hamileyim", "ilk hamileligim bu", "ilk dedim"]
)
def test_m11_the_first_said_plainly_is_still_one(text: str) -> None:
    assert read(GRAVIDA, text) == [(1, N)]


def test_m11_first_is_no_count_of_births() -> None:
    assert read(PARITE, "ilk doğumum olacak") == []  # the first birth is still to come: never 1


@pytest.mark.parametrize("text", ["hiç işe yaramıyo", "saymadım", "ise yaramiyo artik", "hiç bilmiyorum"])
def test_m11_a_negation_about_something_else_is_no_zero(text: str) -> None:
    assert 0 not in [v for v, _ in read(RELIEVER, text)]


def test_m11_a_number_said_is_unchanged() -> None:
    assert read(GRAVIDA, "3") == [(3, C)]
    assert read(PARITE, "2 kez") == [(2, C)]
    assert read(RELIEVER, "hiç kullanmıyorum") == [(0, N)]


# --------------------------------------------------------------------------- m2


@pytest.mark.parametrize(
    "text",
    [
        "yok dusmedim ki, sadece ayagim dondu",  # P6, live: abstained
        "yok düşmedim, ayağım burkuldu sadece",
        "hayır düşmedim ki sadece bileğim döndü",
    ],
)
def test_m2_a_no_with_the_premise_denied_decides(text: str) -> None:
    assert read(HEAD_STRIKE, text) == [("no", N)]


@pytest.mark.parametrize(
    "text",
    [
        "yok dusmedim ama basimi kapiya carptim",
        "yok dusmedim ki sadece basim dondu",
        "düşmedim ama kafamı vurdum",
    ],
)
def test_m2_the_head_named_after_it_is_never_a_no(text: str) -> None:
    assert "no" not in [v for v, _ in read(HEAD_STRIKE, text)]


@pytest.mark.parametrize(
    "text",
    [
        "hayir dusmedim, yuzumun ustune kapaklandim",
        "yok dusmedim, top geldi suratima",
        "yok dusmedim ama duvara tosladim",
        "yok düşmedim ama ayağım kapıya çarptı",  # a "but" with content after it
        "yok düşmedim, alnım kanadı",
        "hayır düşmedim, bir şey değdi",
        "yok düşmedim, merdivenden kaydım",  # no other body part named
    ],
)
def test_m2_a_blow_or_another_event_after_the_denial_is_asked_again(text: str) -> None:
    # Review of round 23: the item is a red flag (r_anticoag_head_strike); these abstained before and read
    # "no" after. The no decides only when nothing follows or another body part is what follows.
    got = understand(HEAD_STRIKE, text, lexicon=LEX)
    assert (got.candidates, got.abstain) == ((), "episodic")


@pytest.mark.parametrize("text", ["yok düşmedim", "yok dusmedim dizim agriyo", "hayır düşmedim ki"])
def test_m2_nothing_or_another_body_part_after_the_denial_decides(text: str) -> None:
    assert read(HEAD_STRIKE, text) == [("no", N)]


@pytest.mark.parametrize(
    ("typed", "shown"),
    [
        ("yok dusmedim ki, sadece ayagim dondu", "yok düşmedim ki, sadece ayağım döndü"),
        ("bilegim dondu", "bileğim döndü"),
        ("hep ayni", "hep aynı"),
        ("bobregimden tas dusurmustum", "böbreğimden taş düşürmüştüm"),
    ],
)
def test_m2_the_normaliser_reads_a_twisted_ankle_and_a_passed_stone(typed: str, shown: str) -> None:
    assert normalise_tr(typed) == shown


def test_m2_frozen_hands_stay_frozen() -> None:
    assert normalise_tr("ellerim dondu") == "ellerim dondu"
