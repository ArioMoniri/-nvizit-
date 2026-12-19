"""Pack revision 21, review of the build (2026-12-19): what two independent reviewers found in the build of
the owner-approved items N1 to N4 and code can fix. No signed text changes here: the cues, the deny phrases,
the subject stems, the rules and the lines are the ones of ``test_signoff_r21``. What needs signed text is
written up as proposed items for the next revision in docs/review/clinical-signoff-r21-2026-12-19.md.

* N4: a story that says the pregnancy and calls the unborn baby "çocuğum", "oğlum" or "kızım" tells the
  flag again (revision 20 closed the story on it; the first build of revision 21 did nothing);
* N1: the approved cue "suyum gelmeye" is not said by the negative future or possibility ("gelmeyecek",
  "gelmeyebilir"); a leak said with another symptom denied beside it ("suyum geldi sancım yok") is the flag;
* N2: the deny phrases also in the forms a patient says them ("burun sprey", "burun spreyleri"); the reply
  reader reads the signed rows' own words as a checked yes ("yetmiyor"), never a confident no.

The sentences are realistic patient sentences, with Turkish letters, typed in ASCII and in spoken forms."""

from __future__ import annotations

import pytest
from test_localise import specs
from test_signoff_r21 import (
    CHEST,
    FLUID,
    MOVE,
    OBS,
    RELIEVER,
    RELIEVER_ROW_1,
    RELIEVER_ROW_2,
    TABLES,
    N,
    _reply,
    _staff_alerted,
    _told,
)

from onvizit_protocols.decision_model import alert_cues, mask_alert_deny, match_alerts
from onvizit_protocols.item_vocab import REPLY_SYMPTOM_CUES
from onvizit_protocols.narrative_fill import (
    alert_fact_from_narrative,
    cue_facts_from_narrative,
    story_symptom_fact,
)
from onvizit_protocols.normalise_tr import normalise_tr, stem_said

# --------------------------------------------------------------------------- N4: the baby by another word


@pytest.mark.parametrize(
    "story",
    [
        # The reviewers' sentences: the pregnancy is said, the unborn baby is "my child / son / daughter".
        "hamileyim, çocuğum 2 gündür kıpırdamıyor",
        "7 aylık hamileyim oğlum kıpırdamıyor karnımda",
        "36 haftalık hamileyim kızım hareket etmiyor",
        # ASCII and spoken forms.
        "hamileyim cocugum 2 gundur kipirdamiyo",
        "gebeyim, oglum dunden beri hic oynamiyo",
        "8 aylik hamileyim kizim tekme atmiyo artik",
        # "In my belly" names the unborn baby too, whatever it is called.
        "çocuk karnımda oynamıyor iki gündür",
        "yavrum hiç hareket etmiyor karnımda",
        "cocuk karnimda hic kipirdamiyo",
    ],
)
def test_n4_the_unborn_baby_called_a_child_is_told_again(story: str) -> None:
    """Revision 20 closed the story on these (the bare verb cue); the first build of revision 21 did not
    close it and told nothing. The reader's own layer now tells the flag: asked first, never triage."""
    assert story_symptom_fact(story, MOVE) is not None, story


@pytest.mark.parametrize(
    "story",
    [
        # Pack revision 22 (P1): "çocuk parkta oynamıyo" closes the story again ("cocu" is a subject word;
        # the cost is pinned in test_signoff_r22).
        "oğlum hiç hareket etmiyor, hep tablette",
        "kızım yerinden kıpırdamıyor ateşi var",
        # The pregnancy is said, but the verb is the patient's own.
        "hamileyim, çocuğum hasta diye yerimden kıpırdamıyorum",
        "hamileyim karnım ağrıyor hiç hareket etmiyorum",
        # The baby moves.
        "hamileyim, çocuğum çok kıpırdıyor",
        "hamileyim oğlum karnımda iyi hareket ediyor",
    ],
)
def test_n4_a_child_that_is_not_the_unborn_baby_tells_nothing(story: str) -> None:
    assert match_alerts(OBS, story) == () and story_symptom_fact(story, MOVE) is None, story


@pytest.mark.parametrize(
    "story",
    [
        # Pack revision 22 (P1): "ikizlerden biri hareket etmiyor" and "bebiş hiç kıpırdamıyo" are told again
        # (test_signoff_r22); the weeks said in another sentence remain.
        "34 haftalığım. dünden beri hiç kıpırdamıyor",
    ],
)
def test_n4_the_cost_that_remains_for_the_owner(story: str) -> None:
    """Named in the record: neither a "bebe" word, the pregnancy nor "karnımda" in the story. The story
    does not close; the flag's question is asked once the pregnancy is confirmed, and there the same
    words are a checked yes."""
    assert match_alerts(OBS, story) == () and story_symptom_fact(story, MOVE) is None, story
    assert _reply("kadin_dogum", MOVE, story.split(". ")[-1]) == [("yes", N)], story


@pytest.mark.parametrize(
    "story",
    [
        "bebek gıpırdamıyo",  # the spoken "g" of "kıpırdamak"
        "bebegim hic gipirdamiyo dunden beri",
        "bebeğim çok az tekme atıyor",
        "bebek tekmelemiyor artık",
        "hamileyim hareket hissetmiyorum",
    ],
)
def test_n4_more_ways_to_say_the_baby_is_not_moving(story: str) -> None:
    assert story_symptom_fact(story, MOVE) is not None, story


@pytest.mark.parametrize("text", ["gıpırdamıyo", "gipirdamiyor hic", "tekmelemiyor", "tekmelemiyo artik"])
def test_n4_the_reply_reader_reads_the_spoken_forms_as_a_checked_yes(text: str) -> None:
    assert _reply("kadin_dogum", MOVE, text) == [("yes", N)], text


@pytest.mark.parametrize("text", ["tekmeliyor", "yok gıpırdıyor", "hayır iyi tekmeliyor"])
def test_n4_a_kicking_baby_is_no_yes(text: str) -> None:
    assert "yes" not in [v for v, _ in _reply("kadin_dogum", MOVE, text)], text


# --------------------------------------------------------------------------- N1: "suyum gelmeye"


def test_n1_the_infinitive_cue_is_not_said_by_the_negative_future() -> None:
    """ "gelmeye" is signed for "suyum gelmeye başladı". "gelmeyecek", "gelmeyebilir" and "gelmeyen" are
    negatives that only start with the same letters (code: ``stem_said``; the cue is unchanged)."""
    assert stem_said("gelmeye", "gelmeye")
    for word in ("gelmeyecek", "gelmeyebilir", "gelmeyebilirmis", "gelmeyen", "gelmeyecekmis"):
        assert not stem_said(word, "gelmeye"), word
    # Other stems are read as before.
    assert stem_said("geliyor", "geliyo") and stem_said("kipirdamiyor", "kipirdami")


@pytest.mark.parametrize(
    "story",
    [
        "doktor suyum gelmeyebilir dedi",
        "suyum gelmeyecek mi artık, günüm geçti",
        "suyum gelmeyecek galiba sezaryen olacakmışım",
        "suyum gelmeyebilirmiş öyle dediler",
    ],
)
def test_n1_a_leak_that_is_not_coming_closes_no_story(story: str) -> None:
    assert match_alerts(OBS, story) == () and _staff_alerted("kadin_dogum", story) == set(), story


@pytest.mark.parametrize(
    "story", ["suyum gelmeye başladı", "hamileyim suyum gelmeye basladi sabah", "suyum gelmeye devam ediyor"]
)
def test_n1_the_approved_cue_still_alerts(story: str) -> None:
    assert _staff_alerted("kadin_dogum", story) == {FLUID}, story


# --------------------------------------------------------------------------- N1: another symptom denied


@pytest.mark.parametrize(
    "story",
    [
        # The waters broke and no contractions yet: the classic presentation.
        "suyum geldi sancım yok",
        "sularim geliyo sancim yok",
        "kesem patladı ağrım yok",
        "suyum geldi kanamam yok",
        "38 haftalık hamileyim suyum bosaldi sancı yok",
        "suyum geldi ağrım sancım yok",
    ],
)
def test_n1_a_leak_with_another_symptom_denied_is_the_flag_in_the_story(story: str) -> None:
    """The "yok" belongs to the word right before it ("sancım"), not to the leak said as an affirmed verb
    before it: the story tells the flag (it closed the story, told nothing and alerted nobody)."""
    assert _staff_alerted("kadin_dogum", story) == {FLUID}, story


@pytest.mark.parametrize(
    "text",
    [
        "suyum geldi sancım yok",
        "sularim geliyo sancim yok",
        "kesem patladı ağrım yok",
        "suyum geldi kanamam yok",
        "suyum geldi, sancım yok",  # with a comma it always was
        "suyum geldi sancım olmadı",
    ],
)
def test_n1_a_leak_with_another_symptom_denied_is_a_checked_yes_as_a_reply(text: str) -> None:
    assert _reply("kadin_dogum", FLUID, text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text",
    [
        "suyum geldi diye bir şey yok",
        "suyum geldi gibi değil",
        "suyum geldi yok",
        "suyum geldi falan yok",
        "suyum gelmedi sancım yok",
        "yok",
        "hayır gelmedi",
        "suyum geldi değil",
    ],
)
def test_n1_a_denied_leak_is_still_no_yes(text: str) -> None:
    assert "yes" not in [v for v, _ in _reply("kadin_dogum", FLUID, text)], text


@pytest.mark.parametrize(
    "story", ["suyum geldi diye bir şey yok", "suyum geldi falan yok", "suyum geldi gibi değil"]
)
def test_n1_a_denied_leak_is_still_no_told_flag(story: str) -> None:
    assert not _told(OBS, story, FLUID), story


# --------------------------------------------------------------------------- N2: the deny phrases as said


@pytest.mark.parametrize(
    "story",
    [
        "burun sprey ise yaramiyo",  # no compound ending
        "burun spreyleri işe yaramıyor",
        "burun spreyim etki etmiyor",
        "bogaz spreyleri hic ise yaramiyo",
        "saç spreyim yetmiyor",
        "sinek spreyleri etkisiz",
    ],
)
def test_n2_the_deny_phrase_is_read_in_the_forms_a_patient_says(story: str) -> None:
    """The signed phrase is "burun spreyi"; its last word is read without the compound ending, like every
    cue (a word start). Code, no signed text changed."""
    assert match_alerts(CHEST, story) == (), story
    assert not _told(CHEST, story, RELIEVER), story
    assert "sprey" not in mask_alert_deny(CHEST, story), story


@pytest.mark.parametrize(
    "story",
    [
        "burun spreylerim işe yaramıyor ama ventolin yetmiyor artık",
        "burun sprey kullaniyom, sprey ise yaramiyo",
        "sprey işe yaramıyor burnum da tıkalı",
        "spreyim ise yaramiyo",
    ],
)
def test_n2_the_inhaler_beside_another_spray_is_still_told(story: str) -> None:
    assert match_alerts(CHEST, story) == (RELIEVER,), story


# --------------------------------------------------------------------------- N2: the reply reader


def test_n2_every_predicate_of_the_signed_rows_is_a_reply_cue() -> None:
    """The reliever question names the reliever, so a reply says only what the signed cues say after the
    name ("sprey pek ise yarami" → "pek ise yarami", "spreyin etkisi azaldi" → "etkisi azaldi"). Every such
    predicate of the 154 signed cues is read as a checked yes by the reply reader (code)."""
    assert RELIEVER in REPLY_SYMPTOM_CUES
    phrases = [*RELIEVER_ROW_1, *RELIEVER_ROW_2]
    assert len(phrases) == 154
    for phrase in phrases:
        words = phrase.split()
        said = " ".join(words[2:] if words[:2] == ["nefes", "acici"] else words[1:])
        assert _reply("gogus_hastaliklari", RELIEVER, said) == [("yes", N)], (phrase, said)


@pytest.mark.parametrize(
    "text",
    [
        # The reviewers' replies: the signed rows' own words, said without the name.
        "yetmiyor",
        "hiç etki etmiyor",
        "ise yaramiyo",
        "rahatlatmıyor",
        "fayda etmiyor",
        "kar etmiyor",
        "pek açmıyor",
        "eskisi gibi değil",
        "etkisi kalmadı",
        "hayır işe yaramıyor",
        # With the name, in the past, and the question's own words.
        "ventolin yetmiyor artık",
        "sprey hiç işe yaramıyor",
        "işe yaramadı",
        "etkisi azaldı",
        "faydası olmuyor",
        "fayda görmüyorum",
        "etkisiz kalıyor",
        "yetmedi dün gece",
        "eskisi kadar etki etmiyor",
    ],
)
def test_n2_a_reliever_that_fails_is_a_checked_yes_as_a_reply(text: str) -> None:
    """ "Son günlerde nefes açıcı (kurtarıcı) spreyinizin etkisi azaldı mı?": the negated verb is the
    finding, never a denial. It read as a confident no, and the item feeds a RED rule."""
    assert _reply("gogus_hastaliklari", RELIEVER, text) == [("yes", N)], text


@pytest.mark.parametrize("text", ["evet", "evet azaldı", "evet dedim ya ise yaramiyo"])
def test_n2_a_yes_is_still_a_yes(text: str) -> None:
    assert [v for v, _ in _reply("gogus_hastaliklari", RELIEVER, text)] == ["yes"], text


@pytest.mark.parametrize("text", ["hayır", "yok", "hayir azalmadi", "yok azalmadı", "azalmadı"])
def test_n2_a_plain_no_is_still_a_no(text: str) -> None:
    assert [v for v, _ in _reply("gogus_hastaliklari", RELIEVER, text)] == ["no"], text


@pytest.mark.parametrize(
    "text", ["işe yarıyor", "yok iyi geliyor", "yetiyor", "hayır etki ediyor", "açıyor rahatlatıyor"]
)
def test_n2_a_reliever_that_works_is_no_yes(text: str) -> None:
    assert "yes" not in [v for v, _ in _reply("gogus_hastaliklari", RELIEVER, text)], text


@pytest.mark.parametrize(
    "text", ["kullanmıyorum ki", "spreyim yok", "eskisi kadar değil galiba", "yok ama bazen yetmiyor gibi"]
)
def test_n2_an_unsure_reply_is_never_a_confident_no(text: str) -> None:
    read = _reply("gogus_hastaliklari", RELIEVER, text)
    assert ("no", "confident") not in read, read


@pytest.mark.parametrize(
    "text",
    [
        "geldi ama sancım yok",  # the reviewers' reply: the question's own verb, then another symptom denied
        "geliyor ama ağrım yok",
        "evet geldi ama sancim yok",
        "geldi, kanamam olmadı",
    ],
)
def test_n1_the_questions_verb_then_another_symptom_denied_is_a_checked_yes(text: str) -> None:
    assert _reply("kadin_dogum", FLUID, text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text",
    [
        "yok ama iç çamaşırım ıslak",  # unsure, read as a no
        "yok sadece biraz ıslaklık",
        "bilmem pedim ıslanıyor",
        "ic camasirim islak oluyo",
    ],
)
def test_n1_a_wetness_is_never_a_no(text: str) -> None:
    read = _reply("kadin_dogum", FLUID, text)
    assert "no" not in [v for v, _ in read] and ("yes", "confident") not in read, read


@pytest.mark.parametrize(
    "text",
    [
        "geldim ama sancım yok",
        "gelmedi ama sancım var",
        "geldi ama su değil",
        "yok ıslaklık yok",
        "ıslak değil",
    ],
)
def test_n1_what_is_no_leak_is_no_yes_as_a_reply(text: str) -> None:
    assert "yes" not in [v for v, _ in _reply("kadin_dogum", FLUID, text)], text


# --------------------------------------------------------------------------- N4: the reply reader


@pytest.mark.parametrize("text", ["hiç yok", "hic yok", "hiç yok ki", "valla hiç yok"])
def test_n4_no_movement_at_all_is_a_checked_yes(text: str) -> None:
    """ "Bebeğinizin hareketleri her zamankinden belirgin şekilde azaldı mı?" — "hiç yok": there is none at
    all. It read as a checked no (the reviewers: a yes read as a no). On a red flag the unsure side is the
    yes, for the patient to confirm."""
    assert _reply("kadin_dogum", MOVE, text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text", ["fark etmedim", "dikkat etmedim", "pek fark etmedim", "yok fark etmedim", "dikkat etmedim ki"]
)
def test_n4_not_noticed_is_unsure_never_a_no(text: str) -> None:
    """The patient did not notice: no answer to whether the movements lessened. It read as a checked no;
    it is a checked "I don't know" (the question is the clinician's to repeat)."""
    assert _reply("kadin_dogum", MOVE, text) == [("unknown", N)], text


@pytest.mark.parametrize(
    "text", ["yok ama bugün biraz az gibi", "tekmeliyor ama az", "hayır ama bugün az kıpırdıyor gibi"]
)
def test_n4_a_lessening_after_a_no_is_a_checked_yes(text: str) -> None:
    assert _reply("kadin_dogum", MOVE, text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text",
    [
        "hareket ediyor",
        "normal hareket ediyor",
        "gayet iyi hareket ediyor",
        "her zamanki gibi hareket ediyor",
        "bebek hareket ediyor",
        "kıpırdıyor",
        "hayır hareket ediyor",
    ],
)
def test_n4_a_moving_baby_is_a_checked_no(text: str) -> None:
    """The baby moves: a no (it read as a checked yes). Checked, so the patient confirms it."""
    assert _reply("kadin_dogum", MOVE, text) == [("no", N)], text


@pytest.mark.parametrize(
    "text",
    [
        "hareket ediyor ama az",
        "az hareket ediyor",
        "çok az hareket ediyor",
        "hareket ediyor ama eskisi gibi değil",
        "eskisi kadar hareket etmiyor",
    ],
)
def test_n4_a_moving_baby_that_moves_less_is_still_a_checked_yes(text: str) -> None:
    assert _reply("kadin_dogum", MOVE, text) == [("yes", N)], text


# --------------------------------------------------------------------------- N1: the other two rows

BLEED = "preg_vaginal_bleeding"


@pytest.mark.parametrize(
    ("story", "flag"),
    [
        # The same mechanism on the other two obstetric rows: another symptom denied beside the flag.
        ("hamileyim kanama var ağrım yok", BLEED),
        ("hamileyim kanamam var sancım yok", BLEED),
        ("hamileyim kanama oldu ağrım yok", BLEED),
        ("bebeğim kıpırdamıyor kanamam yok", MOVE),
        ("bebek hareket etmiyor ağrım yok", MOVE),
        ("bebeğim hiç kıpırdamıyor sancım yok", MOVE),
    ],
)
def test_n1_mechanism_another_symptom_denied_beside_the_other_obstetric_flags(story: str, flag: str) -> None:
    assert flag in _staff_alerted("kadin_dogum", story), story


@pytest.mark.parametrize(
    ("story", "flag"),
    [
        ("hamileyim kanama falan yok", BLEED),
        ("hamileyim kanama yok", BLEED),
        ("hamileyim kanama var diye bir şey yok", BLEED),
        ("bebeğim kıpırdamıyor diye bir şey yok", MOVE),
        ("bebek hareket etmiyor değil", MOVE),
    ],
)
def test_n1_mechanism_a_denied_obstetric_flag_is_still_not_told(story: str, flag: str) -> None:
    assert flag not in _staff_alerted("kadin_dogum", story), story


# --------------------------------------------------------------------------- N3: "böğrüm" is no chest


@pytest.mark.parametrize(
    ("typed", "shown"),
    [
        ("böğrüm ağrıyor", "böğrüm ağrıyor"),
        ("böğrümde sancı var", "böğrümde sancı var"),
        ("sol böğrüm ağrıyor", "sol böğrüm ağrıyor"),
        ("sag bogrum agriyo", "sağ böğrüm ağrıyor"),
    ],
)
def test_n3_the_flank_typed_with_its_letters_is_never_respelled_the_chest(typed: str, shown: str) -> None:
    """The reviewers: staff saw "böğrüm ağrıyor" quoted as "göğsüm ağrıyor". The respelling is code (the
    normaliser's round-3 dialect entry "bogrum" → "göğsüm"); a word typed with "ö" or "ü" is "böğür" (the
    flank), never the Karadeniz "boğrum" (the chest). The site the signed lexicon fills is not changed."""
    assert normalise_tr(typed) == shown


def test_n3_the_unlettered_dialect_word_keeps_its_signed_reading() -> None:
    assert normalise_tr("bogrum agriyo") == "göğsüm ağrıyor"
    assert normalise_tr("boğrum ağrıyor") == "göğsüm ağrıyor"


# --------------------------------------------------------------------------- S2: one first-person pattern


@pytest.mark.parametrize(
    ("dept", "text", "item", "value"),
    [
        # Round 24 S2: "kızım" said to the listener dropped every fact of the clause (P7, P2).
        ("kardiyoloji", "bacaklarim sisti kizim. iki haftadir. ikisi de", "leg_swelling", "yes"),
        ("ortopedi", "sabah banyoda ayagim kaydi dustum kizim", "recent_injury", "yes"),
        ("dahiliye", "karnım ağrıyor oğlum", "pain_sites", ["karin"]),
    ],
)
def test_s2_child_named_reads_the_own_first_person(dept: str, text: str, item: str, value: object) -> None:
    """``narrative_fill._child_named`` (``_FIRST_PERSON``, anchored): "kızım" at the edge beside the
    patient's own first person is the listener, not a child."""
    assert (item, value) in [(i, v) for i, v, *_ in cue_facts_from_narrative(text, specs(dept))], text


@pytest.mark.parametrize("text", ["oğlum karnı ağrıyor", "kızımın bacakları şişti"])
def test_s2_a_child_who_is_the_subject_tells_nothing(text: str) -> None:
    assert not {i for i, *_ in cue_facts_from_narrative(text, specs("dahiliye"))} & {
        "leg_swelling",
        "pain_sites",
    }


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        # Round 24 S2, red-flag impact: the story pre-alert was lost with "kızım" said to the listener.
        ("gogus_hastaliklari", "nefes alamiyorum kizim", "breathless_at_rest"),
        ("gastroenteroloji", "kizim kakam kapkara cikiyo", "blood_vomit_stool"),
        ("uroloji", "idrar yapamiyorum kizim", "urinary_retention"),
        ("noroloji", "dilim dolasti kizim", "sudden_speech_difficulty"),
    ],
)
def test_s2_a_red_flag_said_to_the_listener_is_told(dept: str, text: str, item: str) -> None:
    table = TABLES[dept]
    assert alert_fact_from_narrative(text, item, alert_cues(table, item)) is not None, text


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        ("gogus_hastaliklari", "kizim nefes alamiyor", "breathless_at_rest"),
        ("gogus_hastaliklari", "nefes alamiyor kizim", "breathless_at_rest"),
        ("uroloji", "oglum idrar yapamiyor", "urinary_retention"),
    ],
)
def test_s2_a_relatives_red_flag_is_still_not_the_patients(dept: str, text: str, item: str) -> None:
    assert alert_fact_from_narrative(text, item, alert_cues(TABLES[dept], item)) is None, text


def test_s2_every_use_of_the_first_person_verb() -> None:
    """``normalise_tr.FIRST_PERSON_VERB`` (the pattern the revision-20 review defined a second time in
    ``narrative_fill``) at each of its use sites: the table matcher, the story's alert reader, the story's
    own layer and the reply reader."""
    own, baby = "belim tutuldu yerimden kıpırdamıyorum", "bebeğim sabahtan beri kıpırdamıyor"
    # At the table matcher, its third-person cues:
    assert MOVE not in match_alerts(OBS, own) and MOVE in match_alerts(OBS, baby)
    # At the story's alert reader, the same row:
    assert not _told(OBS, own, MOVE) and _told(OBS, baby, MOVE)
    # At the reader's own layer of the story:
    assert story_symptom_fact("hamileyim karnım ağrıyor hiç hareket etmiyorum", MOVE) is None
    assert story_symptom_fact("hamileyim, hiç hareket etmiyor", MOVE) is not None
    # At the reply reader, the question's own verb:
    assert "yes" not in [v for v, _ in _reply("kadin_dogum", FLUID, "geldim ama sancım yok")]
    assert _reply("kadin_dogum", FLUID, "geldi ama sancım yok") == [("yes", N)]


#: Module-level names bound twice before revision 21 (a later binding replaces the earlier one at run time);
#: listed so that no new one comes in (round 24 S2: the second ``_FIRST_PERSON`` replaced the first).
KNOWN_REBOUND = {
    ("answer_support.py", "SYNONYMS"),
    ("narrative_fill.py", "_HEAD_WORD"),
    *(
        ("understand.py", n)
        for n in (
            "_question_word _ABLATIVE _OTHER_CODES _LEAD_NO _UNITS_W _TEENS_W _TENS_W _HUNDRED _HALF_WORDS "
            "_ONE_AND_HALF _PLUS_HALF _FEW _COUPLE _EVERY _UNIT_WORDS _RELATIVE _YES _NO _UNKNOWN_PHRASES "
            "_HEDGE_PHRASES"
        ).split()
    ),
}


def test_s2_no_new_module_level_name_is_bound_twice() -> None:
    import ast
    import pathlib

    import onvizit_protocols

    found = set()
    for path in sorted(pathlib.Path(onvizit_protocols.__file__).parent.glob("*.py")):
        seen: set[str] = set()
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            names = []
            if isinstance(node, ast.Assign):
                names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
                names = [node.target.id]
            elif isinstance(node, ast.FunctionDef | ast.ClassDef):
                names = [node.name]
            for name in names:
                if name in seen:
                    found.add((path.name, name))
                seen.add(name)
    assert found - KNOWN_REBOUND == set()
