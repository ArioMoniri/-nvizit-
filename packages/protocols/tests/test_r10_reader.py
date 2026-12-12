"""Sim review round 10: answer reading and story facts (C1, M6–M11, m3–m5, m7)."""

from __future__ import annotations

import pytest
from test_r8_story import _REPO, _derived, _specs, _state
from test_r8_story import engine as engine  # noqa: F401 (the module fixture)

from onvizit_protocols import SessionEngine
from onvizit_protocols.answer_support import _NEGATION, ItemTerms, lexicon_words, supports, tr_negative_verb
from onvizit_protocols.item_mentions import told_own
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import (
    allergy_list_from_reply,
    complaint_from_narrative,
    cue_facts_from_narrative,
    reply_facts_from_text,
)
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import first_duration, parse_duration, strip_said_words

# --------------------------------------------------------------------------- C1


@pytest.mark.parametrize("word", ["pamador", "pamidor", "kirmizi", "temiz", "tamam", "tamamdir", "simit"])
def test_c1_a_word_shaped_like_a_negated_verb_is_no_negation(word: str) -> None:
    assert not tr_negative_verb(word) and not _NEGATION.match(word)


@pytest.mark.parametrize("word", ["olmadi", "gecmiyor", "agrimiyor", "olmaz", "yapmamis", "yok", "hayir"])
def test_c1_real_negations_still_read(word: str) -> None:
    assert _NEGATION.match(word)


def test_c1_exact_lexicon_names_are_never_negated_verbs() -> None:
    assert "coumadin" in lexicon_words()
    assert not tr_negative_verb("coumadin")


def _allergy_specs(dept: str = "dahiliye") -> list[dict]:
    return [s for s in _specs(dept) if s["item_id"] == "allergy_list"]


def test_c1_the_allergy_reply_tells_the_list() -> None:
    lex = load_lexicons()
    found = allergy_list_from_reply("pamador yiyince ağzım kaşınıyo", _allergy_specs(), lex)
    assert [(i, v) for i, v, _ in found] and found[0][0] == "allergy_list"
    assert "pamador" in str(found[0][1]).casefold()
    assert allergy_list_from_reply("annemin çilek alerjisi var", _allergy_specs(), lex) == []


def test_c1_a_yes_to_the_allergy_question_fills_the_list_from_its_words() -> None:
    lex = load_lexicons()
    specs = _allergy_specs()
    text = "evet, pamador yiyince kaşınıyorum"
    got = reply_facts_from_text(text, specs, lexicon=lex, answered="allergies", answered_value="yes")
    assert [i for i, _, _ in got] == ["allergy_list"]
    assert reply_facts_from_text(text, specs, lexicon=lex, answered="allergies", answered_value="no") == []


# --------------------------------------------------------------------------- M7


def test_m7_karadeniz_progressive_is_normalised() -> None:
    assert normalise_tr("terleyirum") == "terliyorum"
    assert normalise_tr("çok terleyi") == "çok terliyor"


def _terms(dept: str, item_id: str) -> ItemTerms:
    from onvizit_protocols.answer_support import item_terms

    locs = [_REPO.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    return item_terms(_REPO.pack(dept), item_id, locs)


def test_m7_told_own_needs_a_word_of_the_item_alone() -> None:
    sweat = _terms("kardiyoloji", "cp_cold_sweat")
    chest = _terms("kardiyoloji", "chest_pain_present")
    assert told_own(sweat, "soğuk soğuk terliyorum", [chest])
    assert not told_own(sweat, "göğsüm sıkışıyor", [chest])  # "göğüs" names chest pain too
    assert not told_own(sweat, "terlemem yok", [chest])  # denied


# --------------------------------------------------------------------------- M8


def _cues(text: str, dept: str = "dahiliye") -> dict:
    return {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(dept))}


def test_m8_a_known_illness_is_a_told_chronic_illness_with_its_list() -> None:
    found = _cues("astımım var, nefesim daralıyor")
    if "chronic_illness" in {s["item_id"] for s in _specs("dahiliye")}:
        assert found.get("chronic_illness") == "yes"
    assert "tansiyon" not in str(_cues("tansiyonum var").get("chronic_illness_list", ""))


def test_m8_thirst_and_the_weight_lost() -> None:
    found = _cues("son zamanlarda çok su içmek istiyorum, altı kilo verdim")
    assert found.get("polydipsia") == "yes"
    assert found.get("weight_loss_kg") == 6
    assert "polydipsia" not in _cues("şu ilacı içiyorum")
    assert "weight_loss_kg" not in _cues("altı kilo aldım")


def test_m8_chronic_conditions_none_is_a_pending_no_for_diabetes_and_hypertension(
    engine: SessionEngine,
) -> None:
    """Already in place (the signed implications of the decision table): "Hiçbiri" gives a pending "no"
    for diabetes and high blood pressure; chronic_illness stays asked (decision E8, sign-off pending)."""
    state = _state(engine, "dahiliye", [], {"chronic_conditions": ["none"]})
    told = {f["item_id"]: f for f in state.pending_confirmations}
    assert told["diabetes"]["value"] == "no" and told["diabetes"]["origin"] == "implied"
    assert told["hypertension"]["value"] == "no"
    assert "chronic_illness" not in told
    assert "chronic_illness" not in _derived(engine, "dahiliye", [], {"chronic_conditions": ["none"]})


# --------------------------------------------------------------------------- M10


def test_m10_a_vocative_is_never_the_complaint() -> None:
    got = complaint_from_narrative("kızım, yemekten sonra yanma oluyor")
    assert got is not None and "kizim" not in got[0].casefold().replace("ı", "i")
    assert got[0].startswith("yemekten")
    # In pediatrics "kızım" is the child: kept.
    kept = complaint_from_narrative("kızım ateşlendi", pediatric=True)
    assert kept is not None and "kız" in kept[0]


# --------------------------------------------------------------------------- M11


@pytest.mark.parametrize(
    ("value", "quote", "ok"),
    [
        (5, "5 gündür ağrı var", False),
        (5, "beş gündür karnım ağrıyor", False),
        (3, "3 kere kustum", False),
        (5, "ağrım 5", True),
        (7, "10 üzerinden 7", True),
    ],
)
def test_m11_a_count_is_never_a_score(value: int, quote: str, ok: bool) -> None:
    assert (supports(_terms("dahiliye", "pain_score"), value, quote) is not None) is ok


# --------------------------------------------------------------------------- m4, m5


def test_m4_said_before_and_frustration_words_are_stripped() -> None:
    assert strip_said_words("astım ya, kaç kere diyeceğim") == "astım"
    assert strip_said_words("az önce söyledim ya penisilin") == "penisilin"


def test_m5_two_starts_are_never_summed() -> None:
    assert parse_duration("bi aydır kaşıntı var, 2 gündür kızarıklık") is None
    first = first_duration("bi aydır kaşıntı var, 2 gündür kızarıklık")
    assert first is not None and (first.unit, first.amount) == ("month", 1) and first.typo
    whole = parse_duration("bir ay iki gün")
    assert whole is not None and whole.low_days == 32
