"""Sim review round 12 (main 93dbe9a, rules-only path): the deterministic answer reader.

* C1: "kafa tamam" (and "kafam yerinde", "aklım başımda") said to the drowsy/confused red flag was a
  YES and a false RED: "tamam" after an item word says the item is fine. On a red flag, a reply with a
  negation and none of the flag's cues is never a yes.
* C3(i) + M3: "bilmiyorum" with a negated notice or test verb ("dikkat etmedim", "fark etmedim",
  "baktırmadım", "doktora gitmedim hiç") is "unknown", never a no; the untested reading covers
  ``chronic_illness`` and ``high_cholesterol``. A hedged no is never kept on a red flag or on an item
  that guards one (a ``protected`` row of a pack, or its gate).
* Novelty: "evet böyle olmazdı", "hiç böyle değildi", "olmuyordu" answer a "farklı mı" question yes.
* M2: "yok öyle bir şey yok, sıkışıyı sadece" (tearing flag) and "yok, biraz ağrı. ben su çok içmek
  asıl" (sudden severe abdomen) are checked no; the dialect "-mayı" negative ("yayılmayı", "vurmayı")
  reads as "-mıyor"; a leading "şimdi yok" to a now item is a checked no when the rest is about
  something else; "boğazım biraz ağrıyo hala" is a yes to the now-pain question.
* M6: "ateş gibi yanıyor" (a simile) fills no fever item.
* M7: a one-word partial hit on a two-attribute option ("kırmızı" for "Kırmızı ve kabarık") is never
  taken: the patient chooses (``partial_option``); "kurudu çatladı" names "Kuru ya da çatlak".
* M12: "şimdi yok bişey otururken. merdivende altı yedi" to the "şu anda" severity offers the now value
  (0) first; "şu an 3 ama gece 7" offers 3 first.
* Minor: the normaliser keeps drug suffix words ("kardiyo", "forte", "plus") and never changes an
  already readable word ("bastiri", "suramda").

Every quoted reply is the simulated patient's own, as typed, read against the real pack items.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from test_r9_reader import REG, term

from onvizit_protocols.answer_support import ItemTerms
from onvizit_protocols.item_vocab import RED_FLAG_GUARDS
from onvizit_protocols.narrative_fill import cue_facts_from_narrative, peak_from_reply
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import understand

N = "needs_check"
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def values(item: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(item, text).candidates]


DROWSY = term("dahiliye", "drowsy_confused")
VALSALVA = term("beyin_cerrahisi", "ha_valsalva")
PATTERN = term("beyin_cerrahisi", "ha_pattern_change")
CHRONIC = term("dahiliye", "chronic_illness")
CHOLESTEROL = term("dahiliye", "high_cholesterol")
CHOLESTEROL_GH = term("gogus_hastaliklari", "high_cholesterol")
TEARING = term("kardiyoloji", "cp_abrupt_tearing")
SUDDEN_ABDOMEN = term("dahiliye", "abd_sudden_severe")
RADIATION = term("kardiyoloji", "cp_radiation")
PAIN_NOW_K = term("kardiyoloji", "pain_present")
PAIN_NOW_G = term("gogus_hastaliklari", "pain_present")
PAIN_NOW = term("genel", "pain_present")
HA_FEVER = term("beyin_cerrahisi", "ha_fever")
APPEARANCE = term("dermatoloji", "skin_appearance")
SEVERITY_K = term("kardiyoloji", "severity")
SEVERITY_G = term("gogus_hastaliklari", "severity")


# --------------------------------------------------------------------------- C1 "kafa tamam"


@pytest.mark.parametrize(
    "text",
    [
        "kafa tamam",
        "kafam yerinde",
        "aklım başımda",
        "uykulu degil, yorgun sadece. kafa tamam",  # P8, as typed
        "uykulu degil. kafa tamam",
        "uykum yok, sadece yorgunum",
        "kafam tamam",
        "kafa tamamdir",
    ],
)
def test_c1_a_fine_head_is_never_a_yes_to_the_drowsy_flag(text: str) -> None:
    assert "yes" not in values(DROWSY, text), text


@pytest.mark.parametrize(
    "text",
    ["kafa tamam", "kafam yerinde", "uykulu degil, yorgun sadece. kafa tamam", "uykum yok, sadece yorgunum"],
)
def test_c1_a_fine_head_is_a_checked_no(text: str) -> None:
    assert read(DROWSY, text) == [("no", N)], text


def test_c1_tamam_alone_and_the_flag_said_stay_yes() -> None:
    assert values(DROWSY, "evet tamam") == ["yes"]
    assert values(DROWSY, "evet kafam karışık") == ["yes"]
    assert values(DROWSY, "çok uykulu oluyorum") == ["yes"]


@pytest.mark.parametrize(
    ("dept", "item", "text"),
    [
        ("dahiliye", "drowsy_confused", "uykulu degil ama tamam"),
        ("dahiliye", "drowsy_confused", "hayir, kafa tamam"),
        ("dahiliye", "abd_sudden_severe", "yok, karnım tamam"),
        ("kardiyoloji", "cp_abrupt_tearing", "yırtılma yok, tamam"),
    ],
)
def test_c1_a_negation_without_a_flag_cue_is_never_a_red_flag_yes(dept: str, item: str, text: str) -> None:
    assert "yes" not in values(term(dept, item), text), text


# --------------------------------------------------------------------------- C3(i) + M3 not known


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (VALSALVA, "bilmiyorum dikkat etmedim"),  # P7, as typed
        (VALSALVA, "bilmiyorum fark etmedim"),
        (VALSALVA, "bilmiyom, hiç dikkat etmedim"),
        (VALSALVA, "bilmem farketmedim"),
        (CHRONIC, "bilmiyorum, doktor gitmedim hic"),  # M3, as typed
        (CHOLESTEROL, "yok bilmiyorum hiç baktırmadım"),  # M3, as typed
        (CHOLESTEROL_GH, "yok bilmiyorum hiç baktırmadım"),
        (CHOLESTEROL, "bilmiyorum hiç baktirmadim"),
        (CHOLESTEROL, "bilmiyorum doktora gitmedim hiç"),
    ],
)
def test_c3_not_known_with_a_negated_notice_or_test_verb_is_unknown(item: ItemTerms, text: str) -> None:
    got = values(item, text)
    assert got == ["unknown"], (text, got)
    assert "no" not in got


def test_m3_never_tested_without_bilmiyorum_is_unknown_on_the_diagnosis_items() -> None:
    assert values(CHOLESTEROL, "hiç baktırmadım") == ["unknown"]
    assert values(CHRONIC, "hiç doktora gitmedim") == ["unknown"]


def test_c3_a_plain_no_stays_no() -> None:
    assert values(VALSALVA, "hayır") == ["no"]
    assert values(VALSALVA, "yok öyle bir şey") == ["no"]
    assert values(CHOLESTEROL, "yok") == ["no"]
    assert values(CHRONIC, "yok hiç bir hastalığım yok") == ["no"]
    # Elsewhere the hedged no stays (sim review r11b m5): not a red flag, guards none.
    assert read(term("dahiliye", "previous_surgery"), "bilmiyorum. yok galiba") == [("no", N)]


@pytest.mark.parametrize("text", ["bilmiyorum. yok galiba", "yok galiba", "sanmıyorum", "yok herhalde"])
def test_c3_a_hedged_no_is_never_kept_on_an_item_that_guards_a_red_flag(text: str) -> None:
    for item in (VALSALVA, term("beyin_cerrahisi", "ha_progressive"), PATTERN):
        got = values(item, text)
        assert "no" not in got, (item.item_id, text, got)


def test_c3_the_guard_set_covers_the_red_flag_protections_of_the_packs() -> None:
    """``item_vocab.RED_FLAG_GUARDS`` holds each item a red-flag protection keeps in the session (the
    headache raised-pressure row, the periods with abdominal pain) and the yes/no gates its ``when``
    reads. The dermatology core row protects no red flag."""
    rows = {"p_ha_raised_pressure", "p_periods_abdominal_pain"}
    want: set[str] = set()
    for path in PACKS.glob("ddx_*.yaml"):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for row in data.get("protected") or ():
            if row["id"] not in rows:
                continue
            rows.discard(row["id"])
            want.update(row.get("items") or ())
            when = row.get("when") or {}
            preds = when.get("any") or when.get("all") or [when]
            want.update(p["item"] for p in preds if p.get("eq") == "yes" and p["item"] != "abdominal_pain")
    assert not rows, f"protected rows not found: {rows}"
    assert want <= RED_FLAG_GUARDS, sorted(want - RED_FLAG_GUARDS)


# --------------------------------------------------------------------------- novelty


@pytest.mark.parametrize(
    "text",
    ["evet boyle olmazdi", "hiç böyle değildi", "olmuyordu", "hic boyle olmazdi", "önceden böyle olmuyordu"],
)
def test_novelty_never_so_before_is_a_yes(text: str) -> None:
    assert read(PATTERN, text) == [("yes", N)], text


def test_novelty_same_as_always_stays_no() -> None:
    assert values(PATTERN, "hayır hep böyle olur") == ["no"]
    assert values(PATTERN, "hayır") == ["no"]


# --------------------------------------------------------------------------- M2 clear answers


def test_m2_no_such_thing_beside_the_known_complaint_is_a_checked_no_on_the_tearing_flag() -> None:
    assert read(TEARING, "yok oyle bisey yok, sikisiyi sadece") == [("no", N)]  # P1, as typed


@pytest.mark.parametrize(
    "text", ["yok oyle bisey yok, sirtima vuruyo", "yok oyle bisey yok, parcalaniyor sanki"]
)
def test_m2_words_of_the_flag_after_no_such_thing_still_abstain(text: str) -> None:
    assert values(TEARING, text) == [], text


def test_m2_a_little_pain_is_no_to_the_sudden_severe_flag() -> None:
    assert read(SUDDEN_ABDOMEN, "yok, biraz agri. ben su cok icmek asil") == [("no", N)]  # P8, as typed
    assert values(SUDDEN_ABDOMEN, "yok, çok şiddetli ağrı birden") != ["no"]


@pytest.mark.parametrize("text", ["yok, bi yere vurmayi, ortada", "yok yayilmayi"])  # P1, as typed
def test_m2_the_dialect_mayi_negative_is_not_radiating(text: str) -> None:
    assert read(RADIATION, text) == [("none", N)], text


def test_m2_normaliser_reads_mayi_as_miyor() -> None:
    assert normalise_tr("yok yayilmayi") == "yok yayılmıyor"
    assert normalise_tr("yok, bi yere vurmayi, ortada") == "yok, bir yere vurmuyor, ortada"
    assert normalise_tr("içmeyi bıraktım") == "içmeyi bıraktım"  # the accusative before its verb stays


def test_m2_a_leading_now_none_with_other_talk_is_a_checked_no_to_a_now_item() -> None:
    text = "simdi yok. ha aklima geldi, tansiyon hapinin adi belok, sabah bir tane iciyrum"  # P1, as typed
    # C-MED ruling on #271 (8015390773, the form of MED-DIRECTOR's r25 U1 ruling 8009805138): a leading
    # «şimdi yok» with other talk is no reading or a checked no, never a yes.
    assert read(PAIN_NOW_K, text) in ([], [("no", N)])
    # The pain affirmed at another time still abstains (r11b, r11-09).
    assert understand(PAIN_NOW, "simdi yok, merdivende oluyi dedim").abstain == "episodic"


@pytest.mark.parametrize("text", ["boğazım biraz ağrıyo hala", "boğazım biraz ağrıyo hala, o kadar"])  # P6
def test_m2_a_body_part_that_aches_is_a_yes_to_now_pain(text: str) -> None:
    assert read(PAIN_NOW_G, text) == [("yes", N)], text


def test_m2_a_body_part_that_does_not_ache_is_no_yes() -> None:
    assert "yes" not in values(PAIN_NOW_G, "boğazım ağrımıyor")
    assert "yes" not in values(PAIN_NOW_G, "annemin boğazı ağrıyor")
    assert "yes" not in values(PAIN_NOW_G, "dün ağrıyordu")


# --------------------------------------------------------------------------- M6 simile


@pytest.mark.parametrize("text", ["ates gibi yaniyor", "ateş gibi yanıyor midem", "ateş ateş yanıyor"])
def test_m6_a_fire_simile_is_no_fever(text: str) -> None:
    assert "yes" not in values(HA_FEVER, text), text
    for dept in ("gastroenteroloji", "dahiliye", "beyin_cerrahisi"):
        specs = [
            {
                "item_id": i,
                "kind": it.kind,
                "red_flag": it.red_flag,
                "derived_from": it.derived_from,
                "options": [],
            }
            for i, it in REG.pack(dept).items.items()
        ]
        got = {i for i, *_ in cue_facts_from_narrative(text, specs)}
        assert not got & {"ha_fever", "fever_present", "fever"}, (dept, text, got)


def test_m6_a_real_fever_still_reads() -> None:
    assert values(HA_FEVER, "evet ateşim var") == ["yes"]
    assert values(HA_FEVER, "ateşim yanıyor") == ["yes"]


# --------------------------------------------------------------------------- M7 compound options


def test_m7_a_partial_hit_on_a_two_attribute_option_needs_a_choice() -> None:
    # Revision 15 (2026-12-14, item 20) split "Kırmızı ve kabarık" into two options, so "kırmızı"
    # alone is now an option of its own; see test_signoff_r15.
    got = understand(APPEARANCE, "kirmizi")
    assert [c.value for c in got.candidates] == ["kirmizi"] and got.abstain is None
    got = understand(APPEARANCE, "kirmizi, bi de kurudu catladi")  # P2, as typed
    assert "kirmizi_kabarik" not in [c.value for c in got.candidates]
    assert "kuru_catlak" in [c.value for c in got.candidates]
    assert got.abstain is None


def test_m7_both_attributes_or_an_or_option_still_read() -> None:
    assert values(APPEARANCE, "kırmızı ve kabarık") == ["kirmizi", "kabarik"]
    assert values(APPEARANCE, "kirmizi kabarik") == ["kirmizi", "kabarik"]
    assert read(APPEARANCE, "kurudu catladi") == [("kuru_catlak", N)]
    assert values(APPEARANCE, "kurudu") == ["kuru_catlak"]
    assert values(APPEARANCE, "çatladı") == ["kuru_catlak"]


# --------------------------------------------------------------------------- M12 now first


def test_m12_now_none_first_on_a_now_severity() -> None:
    got = values(SEVERITY_K, "simdi yok bisey otururken. merdivende alti yedi")  # P1, as typed
    assert got[0] == 0 and set(got) == {0, 7, 6}
    assert values(SEVERITY_G, "şu an 3 ama gece 7")[0] == 3  # P6


def test_m12_the_peak_is_kept_beside_a_recorded_zero() -> None:
    assert peak_from_reply("simdi yok bisey otururken. merdivende alti yedi", 0) == 7
    assert peak_from_reply("şimdi bir şey yok", 0) is None


# --------------------------------------------------------------------------- normaliser


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("aspirin kardiyo", "aspirin kardiyo"),
        ("coraspin forte", "coraspin forte"),
        ("aferin plus", "aferin plus"),
    ],
)
def test_normaliser_keeps_drug_suffixes(text: str, expected: str) -> None:
    assert normalise_tr(text) == expected


@pytest.mark.parametrize(
    ("text", "allowed"), [("bastiri", {"bastiri", "bastırı"}), ("suramda", {"suramda", "şuramda"})]
)
def test_normaliser_never_turns_a_readable_word_into_another(text: str, allowed: set[str]) -> None:
    assert normalise_tr(text) in allowed
