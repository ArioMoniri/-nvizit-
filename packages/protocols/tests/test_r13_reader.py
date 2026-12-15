"""Sim review round 13 (rules-only path): the deterministic answer reader.

* M2: on a change/worsening question ("giderek", "daha sık", "daha şiddetli", "eskisinden", "arttı"),
  a "same" reply ("5 gündür var, her gün aynı gibi", "hep aynı", "değişmedi") is a checked no; a bare
  "var" is no evidence (no reading); "evet gittikçe artıyor" is a yes. A yes on a red flag or an item
  that guards one (``RED_FLAG_GUARDS``) not said with an explicit yes word is always checked.
* M3: a leading no that denies the asked description ("yok öyle değil, sıkışma gibi, yavaş yavaş
  geliyor" to the tearing flag; "yok, hep aynı, ikinci kata çıkınca geliyor" to the crescendo flag) is a
  checked no. "kusmadım ama midem bulanıyor" to a vomiting question is a no (the nausea is told through
  the reply facts where the pack has a nausea item). A partial two-attribute option beside a fully
  named one keeps the full one ("kırmızı, biraz da kuru çatlak gibi oldu" → "Kuru ya da çatlak").
* M1: "kaburganın altı yanıyor, ateş gibi" (the burning verb before the simile) names no fever; a story
  tells the headache set's fever (``ha_fever``) only when a headache is told.
* m5: "bilmiyorum" to a multi-choice question is "unknown" (the booth offers it only where the item
  allows unknown), never a loop.
* m6: "hep var", "sürekli var", "geçmiyor" read as the continuous option.

Every quoted reply is the simulated patient's own, as typed, read against the real pack items.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_r9_reader import REG, term
from test_r12_told import _cues

from onvizit_protocols.answer_support import ItemTerms, fold
from onvizit_protocols.item_vocab import fever_simile_spans
from onvizit_protocols.narrative_fill import reply_facts_from_text
from onvizit_protocols.understand import change_question, tokens, understand

N = "needs_check"
C = "confident"


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def values(item: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(item, text).candidates]


PROGRESSIVE = term("beyin_cerrahisi", "ha_progressive")
CRESCENDO = term("kardiyoloji", "cp_crescendo")
TEARING = term("kardiyoloji", "cp_abrupt_tearing")
HA_VOMITING = term("beyin_cerrahisi", "ha_vomiting")
DKA_VOMITING = term("dahiliye", "dka_vomiting")
MORNING = term("beyin_cerrahisi", "ha_morning_worse")
VALSALVA = term("beyin_cerrahisi", "ha_valsalva")
PATTERN = term("beyin_cerrahisi", "ha_pattern_change")
APPEARANCE = term("dermatoloji", "skin_appearance")
QUALITIES = term("ortopedi", "pain_qualities")
FREQUENCY = term("beyin_cerrahisi", "pain_frequency")
HA_FEVER = term("beyin_cerrahisi", "ha_fever")


def _specs(dept: str) -> list[dict[str, object]]:
    pack = REG.pack(dept)
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options or ()],
        }
        for i, it in pack.items.items()
    ]


# --------------------------------------------------------------------------- M2 change questions


def test_m2_the_change_questions_are_known() -> None:
    assert change_question(PROGRESSIVE) and change_question(CRESCENDO)
    assert not change_question(VALSALVA) and not change_question(PATTERN) and not change_question(TEARING)


@pytest.mark.parametrize(
    "text",
    [
        "5 gundur var, her gun ayni gibi",  # P7, as typed
        "5 gündür var her gün aynı gibi",
        "hep aynı",
        "hep ayni",
        "her gün aynı gibi",
        "aynı",
        "değişmedi",
        "yok, hep aynı",
    ],
)
def test_m2_a_same_reply_is_a_checked_no_to_progressive(text: str) -> None:
    assert read(PROGRESSIVE, text) == [("no", N)], text


@pytest.mark.parametrize(
    "text",
    [
        "yok, hep ayni, ikinci kata cikinca geliyi",  # P1, as typed
        "yok, hep aynı, ikinci kata çıkınca geliyor",
        "hep aynı",
    ],
)
def test_m2_m3_a_same_reply_is_a_checked_no_to_crescendo(text: str) -> None:
    assert read(CRESCENDO, text) == [("no", N)], text


@pytest.mark.parametrize("item", [PROGRESSIVE, CRESCENDO])
def test_m2_a_bare_var_is_no_evidence(item: ItemTerms) -> None:
    assert values(item, "var") == []


def test_m2_a_said_growth_is_a_yes() -> None:
    assert values(PROGRESSIVE, "evet gittikçe artıyor") == ["yes"]
    assert values(CRESCENDO, "evet gittikçe artıyor") == ["yes"]
    assert read(PROGRESSIVE, "evet") == [("yes", C)]


def test_m2_a_same_reply_after_a_yes_word_is_no_answer() -> None:
    assert values(PROGRESSIVE, "evet hep aynı") == []


def test_m2_a_told_crescendo_needs_an_explicit_no() -> None:
    told = replace(CRESCENDO, told_yes=True)
    assert values(told, "hep aynı") == []
    assert read(told, "yok, hep aynı") == [("no", N)]


def test_m2_a_said_growth_is_never_a_no() -> None:
    assert values(PROGRESSIVE, "aynı değil, arttı") == []
    assert read(PROGRESSIVE, "hep artıyor") == [("yes", N)]
    assert read(PROGRESSIVE, "artmadı") == [("no", N)]


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (PROGRESSIVE, "giderek artıyor"),
        (PROGRESSIVE, "daha sık oluyor"),
        (MORNING, "sabahları daha kötü oluyor"),
    ],
)
def test_m2_a_guard_yes_without_a_yes_word_is_checked(item: ItemTerms, text: str) -> None:
    got = read(item, text)
    assert [v for v, _ in got] == ["yes"] and all(c == N for _, c in got), (text, got)


# --------------------------------------------------------------------------- M3 leading no


def test_m3_another_character_after_oyle_degil_is_a_checked_no() -> None:
    assert read(TEARING, "yok oyle degil, sikisma gibi, yavas yavas geliyi") == [("no", N)]  # P1
    assert read(TEARING, "yok öyle değil, sıkışma gibi, yavaş yavaş geliyor") == [("no", N)]


def test_m3_a_tearing_word_after_oyle_degil_still_abstains() -> None:
    assert values(TEARING, "yok öyle değil, ama yırtılır gibi oluyor bazen") == []


@pytest.mark.parametrize("item", [HA_VOMITING, DKA_VOMITING])
def test_m3_no_vomiting_but_nausea_is_a_no(item: ItemTerms) -> None:
    assert read(item, "kusmadim ama midem bulaniyo bazen") == [("no", N)]  # P7, as typed


def test_m3_vomiting_said_after_the_no_is_never_a_no() -> None:
    assert "no" not in values(HA_VOMITING, "kusmadım ama bazen kusuyorum")


def test_m3_the_nausea_is_told_through_the_reply_facts() -> None:
    specs = [s for s in _specs("dahiliye") if s["item_id"] != "dka_vomiting" and not s["red_flag"]]
    got = {i: v for i, v, _ in reply_facts_from_text("kusmadım ama midem bulanıyor bazen", specs)}
    assert got.get("digestive_symptoms") == ["nausea"]


def test_m3_a_full_option_beside_a_partial_one_is_kept() -> None:
    got = read(APPEARANCE, "kirmizi, biraz da kuru catlak gibi oldu")  # P2
    assert ("kuru_catlak", N) in got
    # Revision 15 (item 20): "kırmızı" is an option of its own since the split.
    assert understand(APPEARANCE, "kırmızı").abstain is None


# --------------------------------------------------------------------------- M1 fever simile


def _simile(text: str) -> list[tuple[int, int]]:
    return fever_simile_spans([t for t in tokens(fold(text)) if t != "?"])


@pytest.mark.parametrize(
    "text",
    ["kaburganin alti yaniyor, ates gibi", "yakıyor ateş gibi", "ateş gibi yanıyor", "ateş gibi yakıyor"],
)
def test_m1_the_simile_is_found_either_side(text: str) -> None:
    assert _simile(text), text


@pytest.mark.parametrize("text", ["ateş basıyor", "ateşim var", "ateşim var ama başım ağrımıyor"])
def test_m1_a_real_fever_is_no_simile(text: str) -> None:
    assert not _simile(text), text


def test_m1_a_real_fever_still_reads() -> None:
    assert values(HA_FEVER, "ateş basıyor") == ["yes"]
    assert values(HA_FEVER, "kaburganın altı yanıyor, ateş gibi") != ["yes"]


P5_STORY = (
    "kizim valla nerden baslasam, torunum getirdi beni buraya, cok iyi cocuktur universitede okuyor. "
    "3 hafta oldu yemekten sonra su kaburganin alti yaniyor, ates gibi. sismanlik da var karnimda balon gibi"
)


def test_m1_the_p5_story_tells_no_fever() -> None:
    found = _cues(P5_STORY, "gastroenteroloji")
    assert not {"ha_fever", "fever", "fever_present"} & set(found), found


@pytest.mark.parametrize("dept", ["gastroenteroloji", "dahiliye"])
def test_m1_ha_fever_needs_a_told_headache(dept: str) -> None:
    assert "ha_fever" not in _cues("ateşim var ama başım ağrımıyor", dept)
    assert "ha_fever" not in _cues("karnım ağrıyor, ateşim de var", dept)


def test_m1_ha_fever_with_a_told_headache_still_reads() -> None:
    assert _cues("başım ağrıyor, ateşim de var", "beyin_cerrahisi").get("ha_fever") == "yes"
    told = _cues("ateşim de var", "beyin_cerrahisi", before="iki gündür başım ağrıyor")
    assert told.get("ha_fever") == "yes"


# --------------------------------------------------------------------------- m5 multi-choice unknown


@pytest.mark.parametrize("text", ["bilmiyorum"])
def test_m5_not_knowing_a_multi_choice_is_unknown(text: str) -> None:
    assert values(QUALITIES, text) == ["unknown"], text


def test_m5_not_knowing_then_a_description_is_other() -> None:
    # Sim review r15 M6 (supersedes r13 m5 for this reply): the patient went on to say what it is like;
    # "Diğer", checked, with the words kept as its note by the booth.
    # Pack revision 16 (sign-off item 6): "sızlıyo" is its own option now, "Sızlayıcı", checked.
    assert values(QUALITIES, "bilmiyom. sizliyo iste") == ["sizlayici"]  # P3, as typed
    assert values(QUALITIES, "bilmiyom. karincalaniyo iste") == ["diger"]


def test_m5_an_option_with_not_knowing_keeps_the_option() -> None:
    assert "unknown" not in values(QUALITIES, "bilmiyorum, batıcı galiba")


# --------------------------------------------------------------------------- m6 continuous


@pytest.mark.parametrize(
    "text", ["hep var, sabahlari daha cok", "sürekli var", "geçmiyor", "hiç geçmiyor", "hep var"]
)  # P7, as typed first
def test_m6_always_there_is_continuous(text: str) -> None:
    assert values(FREQUENCY, text) == ["surekli"], text


@pytest.mark.parametrize("text", ["gelip gidiyor", "bazen var bazen geçiyor"])
def test_m6_come_and_go_is_never_continuous(text: str) -> None:
    assert "surekli" not in values(FREQUENCY, text), text
