"""Simulation round 11b (pack revision 11, rules only): told and volunteered facts reach the brief.

* M3: the RED handoff complaint is the patient's own complaint, not an opener ("valla kızım nerden
  başlasam"), not someone else's clause ("ama onunki safra kesesiymiş"), and the run that names a
  symptom or a body site wins over the first run.
* M1/C3: story cues for breathlessness on exertion and with the chest pain ("nefesum da daraliyi"),
  passing urine at night ("gece 3 4 defa kalkiyorum"), a denied head injury ("düşmedim çarpmadım"),
  nausea ("midem bulaniyor") and a headache that does not go away ("hiç geçmiyor").
* M4: the words of a reply the answer did not use reach the staff brief verbatim (``reply_residue``),
  and a reply's nausea or throbbing pain fills the pack's item as a told fact.

Every fill is a pending told fact the patient checks (P2). Quotes from the round-11b review.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.narrative_fill import (
    complaint_from_narrative,
    cue_facts_from_narrative,
    reply_facts_from_text,
    reply_residue,
)

_REPO = PackRegistry.load(REPO_PACKS)


def _specs(dept: str) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "label_tr": it.label_tr,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in _REPO.pack(dept).items.items()
    ]


def _cues(text: str, dept: str, before: str = "") -> dict[str, Any]:
    return {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(dept), False, before)}


def _labels(dept: str, item_id: str) -> list[str]:
    it = _REPO.pack(dept).items[item_id]
    return [it.label_tr, it.text_tr, *(o.text_tr for o in it.options)]


# ------------------------------------------------------------------ M3

#: P5's story (74, black stool on aspirin and a painkiller), its two turns as the review quotes them,
#: completed where the review only summarises them (the burning after meals and the bloating).
P5_TURN_1 = "valla kızım nerden başlasam, ama onunki safra kesesiymiş. geçen hafta torunum getirdi"
P5_TURN_2 = (
    "valla kızım nerden başlasam, ama onunki safra kesesiymiş. geçen hafta torunum getirdi, yemekten "
    "sonra midem yanıyor, şişkinlik oluyor. dışkım da simsiyah oldu"
)


def test_m3_opener_and_someone_elses_clause_are_never_the_complaint() -> None:
    found = complaint_from_narrative(P5_TURN_2)
    assert found is not None
    words = found[0]
    assert "nerden" not in words and "onunki" not in words and "safra" not in words
    assert words.startswith("yemekten sonra midem yanıyor")
    assert "şişkinlik" in words


def test_m3_a_turn_of_opener_and_someone_else_only_has_no_complaint_when_told_already() -> None:
    assert complaint_from_narrative(P5_TURN_1, history_alone=False) is None


@pytest.mark.parametrize(
    "text",
    [
        "ne diyeyim, komşum ülser dedi. karnım ağrıyor",
        "nereden başlasam bilmem ki, karnım ağrıyor",
        "valla ne diyim, karnım ağrıyor",
    ],
)
def test_m3_openers_and_reported_words(text: str) -> None:
    found = complaint_from_narrative(text)
    assert found is not None and found[0].startswith("karnım ağrıyor"), found


def test_m3_the_run_with_a_symptom_wins_over_the_first_run() -> None:
    found = complaint_from_narrative("bugün hastaneye geldim, babam getirdi. başım çok ağrıyor")
    assert found is not None and found[0] == "başım çok ağrıyor"


# ------------------------------------------------------------------ M1 / C3


def test_m1_breathless_on_exertion_with_the_chest_pain_karadeniz() -> None:
    cues = _cues("merdiven çıkarken boğrum sıkışıyı, nefesum da daraliyi", "kardiyoloji")
    assert cues["exertional_dyspnea"] == "yes"
    assert cues["cp_breathless"] == "yes"
    assert cues["chest_pain_present"] == "yes"


def test_m1_breathless_on_exertion_in_chest_diseases() -> None:
    assert _cues("yokuş çıkınca nefesim daralıyor", "gogus_hastaliklari")["exertional_dyspnea"] == "yes"


def test_m1_breathless_at_night_is_not_on_exertion() -> None:
    cues = _cues("merdivende göğsüm sıkışıyor. gece yatınca nefesim daralıyor", "kardiyoloji")
    assert "exertional_dyspnea" not in cues
    assert cues["cp_breathless"] == "yes"


def test_m1_breathlessness_denied_is_no_cue() -> None:
    cues = _cues("merdivende göğsüm sıkışıyor, nefesim daralmıyor", "kardiyoloji")
    assert "exertional_dyspnea" not in cues and "cp_breathless" not in cues


@pytest.mark.parametrize("dept", ["dahiliye", "endokrinoloji"])
def test_m1_nocturia_with_urine_named(dept: str) -> None:
    assert _cues("gece 3 4 defa kalkiyorum tuvalete", dept)["polyuria"] == "yes"
    assert _cues("gece 3 4 defa kalkiyorum", dept, before="çok idrara çıkıyorum")["polyuria"] == "yes"


def test_m1_waking_at_night_without_urine_is_no_polyuria() -> None:
    assert "polyuria" not in _cues("gece 3 4 defa kalkiyorum, uyuyamıyorum", "dahiliye")


def test_c3_head_injury_denied_is_a_told_no() -> None:
    cues = _cues("başım ağrıyor, sabahlari daha kotu. düşmedim çarpmadım", "beyin_cerrahisi")
    assert cues["ha_head_injury"] == "no"
    assert cues["headache_present"] == "yes"


def test_c3_no_head_injury_without_a_headache_or_from_thinking() -> None:
    assert "ha_head_injury" not in _cues("karnım ağrıyor, düşmedim", "dahiliye")
    assert "ha_head_injury" not in _cues("başım ağrıyor, hiç düşünmedim", "noroloji")


def test_c3_nausea_with_a_headache() -> None:
    cues = _cues("başım ağrıyor her gün daha kötü, midem bulaniyor", "noroloji")
    assert cues["headache_features"] == ["nausea"]


def test_m1_a_pain_that_does_not_go_away_is_the_pain_itself() -> None:
    assert _cues("başım ağrıyor hiç geçmiyor", "noroloji")["headache_present"] == "yes"


# ------------------------------------------------------------------ M4: told facts from a reply


def _reply(text: str, dept: str, story: str, answered: str) -> dict[str, Any]:
    specs = [s for s in _specs(dept) if s["item_id"] != answered]
    return {i: v for i, v, _ in reply_facts_from_text(text, specs, False, story, None, answered)}


def test_m4_throbbing_reaches_the_pain_quality() -> None:
    told = _reply("bilmiyorum, zonkluyo gibi", "noroloji", "başım ağrıyor", "ha_pressing_band")
    assert told["pain_qualities"] == ["zonklayici"]
    assert "throbbing" in told["headache_features"]


def test_m4_nausea_reaches_the_digestive_complaints() -> None:
    told = _reply("kusmak yok. biraz mide bulanti bazen", "dahiliye", "çok su içiyorum", "dka_vomiting")
    assert told["digestive_symptoms"] == ["nausea"]


def test_m4_nausea_with_chest_pain() -> None:
    told = _reply("midem bulaniyor biraz", "kardiyoloji", "göğsüm sıkışıyor", "cp_cold_sweat")
    assert told["cp_nausea"] == "yes"


# ------------------------------------------------------------------ M4: residue for staff


@pytest.mark.parametrize(
    ("dept", "item", "text", "value", "residue"),
    [
        ("dermatoloji", "pain_present", "yok agri yok, kasinti var", "no", "kasinti var"),
        (
            "ortopedi",
            "hot_swollen_joint",
            "aksam sisiyo dedim. kizariklik sicaklik yok",
            "no",
            "aksam sisiyo dedim",
        ),
        # Pack revision 16 (sign-off item 6): "sızlama" is now the option "Sızlayıcı" (an answer word).
        (
            "ortopedi",
            "pain_qualities",
            "karincalanma gibi iste, dolgunluk",
            ["dolgunluk"],
            "karincalanma gibi iste",
        ),
        ("noroloji", "ha_pressing_band", "bilmiyorum, zonkluyo gibi", "unknown", "zonkluyo gibi"),
        (
            "dahiliye",
            "dka_vomiting",
            "kusmak yok. biraz mide bulanti bazen",
            "no",
            "biraz mide bulanti bazen",
        ),
        ("gogus_hastaliklari", "exertional_dyspnea", "haftada 4 5 kere", "yes", "haftada 4 5 kere"),
    ],
)
def test_m4_the_words_the_answer_did_not_use_are_kept_verbatim(
    dept: str, item: str, text: str, value: Any, residue: str
) -> None:
    kind = _REPO.pack(dept).items[item].kind
    assert reply_residue(text, item, _labels(dept, item), kind, value) == residue


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("evet", "yes"),
        ("hayır yok", "no"),
        ("bilmiyorum", "unknown"),
        ("evet şişiyor", "yes"),
        ("dedim ya yok", "no"),
    ],
)
def test_m4_nothing_left_is_no_residue(text: str, value: str) -> None:
    labels = _labels("ortopedi", "hot_swollen_joint")
    assert reply_residue(text, "hot_swollen_joint", labels, "yes_no", value) is None


def test_m4_a_partial_yes_to_a_compound_item_is_never_a_plain_no() -> None:
    labels = _labels("ortopedi", "hot_swollen_joint")
    assert reply_residue("şişiyor, kızarıklık yok", "hot_swollen_joint", labels, "yes_no", "no") == "şişiyor"


def test_m4_a_free_text_answer_has_no_residue() -> None:
    assert reply_residue("aspirin, ağrı kesici", "medicine_list", ["İlaçlar"], "free_text", "x") is None


def test_m3_a_first_turn_of_someone_elses_illness_gives_no_complaint() -> None:
    text = "valla kızım nerden başlasam, ama onunki safra kesesiymiş. geçen hafta torunum getirdi"
    assert complaint_from_narrative(text) is None


def test_m3_a_first_turn_of_history_keeps_its_history_words() -> None:
    got = complaint_from_narrative("40 yıldır sigara içerim, tansiyonum var")
    assert got is not None and "tansiyonum var" in got[0]
