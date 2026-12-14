"""Sim review round 14 (rules-only path): the deterministic answer reader.

* M1: the posture question ("Baş ağrınız duruşunuzla değişiyor mu?") reads yat-/uzan- as lying and
  "ayağa kalk-"/"dikil-" as standing; "sabah kalkınca", "uyanınca" and "kalktığımda" are time phrases,
  never posture evidence (neither reader takes them for "Ayağa kalkınca artıyor"). A reply that supports
  both lying-worse and standing-worse abstains (``conflicting_options``): the patient chooses.
* M2: "haftalardır değil" (a negation scoped to a time word) corrects the question's premise; it is no
  answer. The other clauses are read: "bu 5 günde biraz arttı gibi" is a checked yes, sent to the end check.
* M7: a red flag whose label joins two parts with "ya da" ("Aşırı uyku hâli ya da kafa karışıklığı"),
  answered by affirming one part and denying the other, abstains (``mixed_parts``) in the flow and in
  the end-check edit alike: one reader, the same words give the same value.
* M8: a hedge beside an affirmative item verb ("öksürünce artıyo galiba") is a yes marked hedged and
  sent to the end check; a hedged no ("bilmiyorum. yok galiba") is a no marked hedged.
* M10: a leading no with a reassurance ("yok gözüm iyi") is a checked no; "bazen X" about another item
  does not make the asked item episodic; "başka yer yok" after a named option selects it.
* m3: the Karadeniz "-iyi" ("kaliyi" → "kalıyor"); a negated spreading verb after a no is "Yayılmıyor".
* m9: a clause naming an option beats a leading "bilmiyom".
* m13: "istemek" is never restored to "iştemek".

Every quoted reply is the simulated patient's own, as typed, read against the real pack items.
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.answer_support import ItemTerms, interpret_answer
from onvizit_protocols.edit_reading import read_yes_no_edit
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import understand

N = "needs_check"
C = "confident"

POSITIONAL = term("beyin_cerrahisi", "ha_positional")
PROGRESSIVE = term("beyin_cerrahisi", "ha_progressive")
VALSALVA = term("beyin_cerrahisi", "ha_valsalva")
VISUAL = term("beyin_cerrahisi", "ha_visual")
HA_DURATION = term("beyin_cerrahisi", "ha_duration")
PAIN_SITES = term("beyin_cerrahisi", "pain_sites")
ALLERGIES = term("dahiliye", "allergies")
DROWSY = term("dahiliye", "drowsy_confused")
DKA_VOMITING = term("dahiliye", "dka_vomiting")
ABD_SUDDEN = term("dahiliye", "abd_sudden_severe")
CHEST = term("kardiyoloji", "chest_pain_present")
RADIATION = term("kardiyoloji", "cp_radiation")


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def values(item: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(item, text).candidates]


def flow_values(item: ItemTerms, text: str) -> tuple[list[object], str | None]:
    """What the booth's rules-only flow would offer: the deterministic reading, or, when that gives
    nothing and does not abstain, the keyword reading (``booth_service.interpret``, model unavailable)."""
    got = understand(item, text)
    if got.candidates or got.abstain or got.intent:
        return [c.value for c in got.candidates], got.abstain
    return [c.value for c in interpret_answer(item, text)], None


# --------------------------------------------------------------------------- M1 posture


def test_m1_the_round14_reply_is_lying_worse_never_standing() -> None:
    text = "yatinca daha kotu sanki, sabah kalkinca cok"  # P7, as typed
    got, abstain = flow_values(POSITIONAL, text)
    assert "ayakta_artar" not in got
    assert got == ["yatinca_artar"] or abstain is not None
    assert read(POSITIONAL, text) == [("yatinca_artar", N)]


@pytest.mark.parametrize(
    "text",
    ["sabah kalkınca ağrıyor", "sabah kalkinca agriyo", "uyanınca ağrıyor", "kalktığımda ağrıyor oluyor"],
)
def test_m1_a_morning_time_phrase_is_no_posture(text: str) -> None:
    got, _ = flow_values(POSITIONAL, text)
    assert "ayakta_artar" not in got and "yatinca_artar" not in got, text


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("yatınca artıyor", "yatinca_artar"),
        ("uzanınca daha kötü", "yatinca_artar"),
        ("yatarken artıyor", "yatinca_artar"),
        ("ayağa kalkınca artıyor", "ayakta_artar"),
        ("dikilince artıyor", "ayakta_artar"),
        ("ayağa kalkınca artıyor, uzanınca azalıyor", "ayakta_artar"),
        ("yatınca geçiyor", "ayakta_artar"),
    ],
)
def test_m1_posture_synonyms(text: str, code: str) -> None:
    assert values(POSITIONAL, text) == [code], text


@pytest.mark.parametrize(
    "text", ["yatınca artıyor, ayağa kalkınca da artıyor", "uzanınca da dikilince de kötü"]
)
def test_m1_two_exclusive_options_abstain(text: str) -> None:
    got = understand(POSITIONAL, text)
    assert got.candidates == () and got.abstain == "conflicting_options", text


def test_m1_the_option_text_itself_still_reads() -> None:
    assert values(POSITIONAL, "Uzanınca artıyor") == ["yatinca_artar"]
    assert values(POSITIONAL, "duruşla değişmiyor") == ["degismiyor"]


# --------------------------------------------------------------------------- M2 time-scoped "değil"


def test_m2_a_time_scoped_degil_is_a_premise_correction_and_the_rest_is_read() -> None:
    text = "5 gundur var dedim, haftalardir degil. bu 5 gunde biraz artti gibi"  # P7, as typed
    got = understand(PROGRESSIVE, text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", N)]
    assert got.candidates[0].end_check
    # Sim review r15 M2 (b): as an end-check edit the denied time frame is neither yes nor no (asked again).
    assert read_yes_no_edit(PROGRESSIVE, text).value is None
    assert flow_values(PROGRESSIVE, text)[0] == ["yes"]


@pytest.mark.parametrize("text", ["haftalardır değil", "aylardir degil, 3 gundur var"])
def test_m2_a_time_scoped_degil_alone_is_never_a_no(text: str) -> None:
    assert "no" not in flow_values(PROGRESSIVE, text)[0], text


def test_m2_a_plain_no_is_still_a_no() -> None:
    assert values(PROGRESSIVE, "hayır artmadı") == ["no"]


# --------------------------------------------------------------------------- M7 mixed parts


@pytest.mark.parametrize(
    "text",
    [
        "uykulu biraz evet, yorgun oldugu icin. kafa karismak yok",  # P8 in the flow, as typed
        "biraz uykulu evet, yorgunluk. kafa karisik yok",  # P8 at the end-check edit, as typed
    ],
)
def test_m7_one_part_affirmed_the_other_denied_abstains_in_both_readers(text: str) -> None:
    got = understand(DROWSY, text)
    assert got.candidates == () and got.abstain == "mixed_parts", text
    assert flow_values(DROWSY, text) == ([], "mixed_parts")
    assert read_yes_no_edit(DROWSY, text).value is None


def test_m7_both_parts_the_same_way_still_read() -> None:
    assert values(DROWSY, "hayır, ikisi de yok") == ["no"]
    assert values(DROWSY, "evet çok uykuluyum, kafam da karışık") == ["yes"]


# --------------------------------------------------------------------------- M8 hedges


def test_m8_a_hedged_affirmative_is_a_yes_sent_to_the_end_check() -> None:
    got = understand(VALSALVA, "oksurunce artiyo galiba").candidates  # P7, as typed
    assert [(c.value, c.confidence, c.hedged) for c in got] == [("yes", N, True)]
    assert got[0].end_check


def test_m8_a_hedged_no_is_a_no_marked_uncertain() -> None:
    # Sim review r15 m4: on the allergy question "bilmiyorum" makes it unknown (checked), hedge kept.
    got = understand(ALLERGIES, "alerji? bilmiyorum. yok galiba").candidates  # P8, as typed
    assert [(c.value, c.confidence, c.hedged) for c in got] == [("unknown", N, True)]


# --------------------------------------------------------------------------- M10 clear answers


def test_m10_a_leading_no_with_reassurance_is_a_checked_no() -> None:
    assert read(VISUAL, "yok gozum iyi") == [("no", N)]  # P7, as typed


def test_m10_not_sudden_and_slow_is_a_no() -> None:
    assert read(ABD_SUDDEN, "yok, birden degil. yavas yavas. cok degil, biraz") == [("no", N)]  # P8


def test_m10_sometimes_about_another_item_is_not_episodic() -> None:
    assert values(DKA_VOMITING, "kusmak yok. bazen mide bulantı biraz, ama kusmak yok") == ["no"]  # P8


def test_m10_a_pressure_said_beside_not_quite_pain_is_a_yes() -> None:
    assert values(CHEST, "evet dedim ya sıkışma oluyo, agrı degil tam") == ["yes"]  # P6, as typed


def test_m10_baska_yer_yok_after_a_named_option_selects_it() -> None:
    got = understand(PAIN_SITES, "basim, baska yer yok")  # P7, as typed
    assert got.abstain is None
    assert [c.value for c in got.candidates] == ["bas"]


@pytest.mark.parametrize("text", ["başka yer yok", "ameliyat yeri yok, başım"])
def test_m10_without_a_named_option_before_it_a_negation_still_abstains(text: str) -> None:
    assert understand(PAIN_SITES, text).abstain == "negated_option", text


# --------------------------------------------------------------------------- m3, m9, m13


def test_m3_the_karadeniz_iyi_is_respelt() -> None:
    assert normalise_tr("burda kaliyi") == "burda kalıyor"


def test_m3_a_negated_spreading_verb_after_a_no_is_none() -> None:
    assert values(RADIATION, "yok bi yere vurmayi, burda kaliyi ortada") == ["none"]  # P1, as typed


def test_m9_a_clause_naming_an_option_beats_a_leading_bilmiyom() -> None:
    got, _ = flow_values(HA_DURATION, "bilmiyom ilac iciyom hemen, birkac saat suruyo")  # P7, as typed
    assert got and "unknown" not in got


def test_m9_a_bare_bilmiyom_is_still_unknown() -> None:
    assert values(HA_DURATION, "bilmiyom") == ["unknown"]


@pytest.mark.parametrize("text", ["istemek", "cok uyumak istemek", "istemiyorum"])
def test_m13_istemek_is_never_istemek_with_s_cedilla(text: str) -> None:
    assert "ş" not in normalise_tr(text), normalise_tr(text)


def test_m10_a_slow_start_beside_a_severe_now_is_never_a_no() -> None:
    assert "no" not in values(ABD_SUDDEN, "yok, yavaş yavaş başladı ama şimdi çok şiddetli")


def test_m7_a_shared_or_pain_stem_names_no_part() -> None:
    # "Karın ağrısıyla bayılma ya da bayılacak gibi olma": both parts are fainting, no mixed reading.
    faint = term("dahiliye", "abd_faint")
    assert understand(faint, "bayilmak yok. sadece yorgun, cok uyumak istemek").abstain != "mixed_parts"  # P8
