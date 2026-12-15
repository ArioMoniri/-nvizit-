"""Simulation round 18 (rules only): what a story tells the rules-only reader. Each case replays a quoted
story turn or reply of the round-18 transcripts, against the real packs.

- M4: story cues the rules dropped: a headache worse in the morning or on bending; the nights a week an
  asthma wakes the patient; a stopped controller inhaler; an emergency visit; cortisone pills; no
  appetite; childhood eczema; a fever with its number. Each a pending told fact (P2); a red flag is never
  filled "no".
- M9: nausea told beside a headache is the headache set's nausea item.
- m5: a story written for someone else ("oğlum için yazıyorum 16 yaşında") is a proxy story: the age is
  taken, and the third-person clauses are the patient's.
- m1: "eldiven takıyom bazen ama hep değil": a contact used now and then is no new contact.
- m6/m7: filler ("onu da söyleyeyim") is no complaint; "ikidir söylüyorum", "dediler" are said-words.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r14_facts import _specs

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.narrative_fill import (
    age_from_narrative,
    complaint_from_narrative,
    cue_facts_from_narrative,
    proxy_story,
)
from onvizit_protocols.understand import strip_said_words, understand


def told(dept: str, turns: list[str], pediatric: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    before = ""
    for text in turns:
        for item, value, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric, before):
            out.setdefault(item, value)
        before = f"{before}\n{text}"
    return out


# ------------------------------------------------------------------ M4 headache (P2)

P2 = [
    "basim agriyo hocam 10 gundur gecmiyo",
    "sabah kalkinca daha cok oluyo, egilince de artiyo. gittikce kotulesiyo yani",
]


def test_m4_morning_and_bending_worse_headache() -> None:
    facts = told("noroloji", P2)
    assert facts.get("ha_morning_worse") == "yes", facts
    assert facts.get("ha_valsalva") == "yes", facts
    assert facts.get("ha_progressive") == "yes", facts


def test_m4_bending_without_a_headache_tells_nothing() -> None:
    facts = told("noroloji", ["belim agriyo, egilince de artiyo"])
    assert "ha_valsalva" not in facts, facts


def test_m9_nausea_beside_a_headache_is_the_headache_nausea() -> None:
    facts = told("noroloji", [P2[0], "sabahlari biraz midem bulaniyo ama kusmadim"])
    assert facts.get("ha_nausea") == "yes", facts


# ------------------------------------------------------------------ M4 asthma (P4)

P4 = [
    "merhaba, kucuklugumden beri astimim var. son zamanlarda cok kotu, geceleri hiriltiyla uyaniyorum "
    "haftada 3 gece falan oluyo",
    "ventolini cok kullaniyorum artik haftada 5 kere falan. turuncu olani biraktim bi ara, ilac olarak "
    "sadece ventolin var yani. yurtta oda arkadasimin kedisi var ondan da tetikleniyo bence",
    "bu sene acile bi kere gittim zaten, kortizon hap verdiler o zaman bi kac gun ictim",
]


def test_m4_asthma_story_details() -> None:
    facts = told("gogus_hastaliklari", P4)
    assert facts.get("night_waking_per_week") == 3, facts
    assert facts.get("controller_inhaler") == "no", facts
    assert facts.get("asthma_ed_visits_12m") == 1, facts
    assert facts.get("oral_steroid_12m") == "yes", facts
    assert facts.get("reliever_per_week") == 5, facts


@pytest.mark.parametrize(
    "text",
    [
        "sigarayi biraktim 2 sene once",  # no inhaler
        "ventolini biraktim artik",  # the reliever, not the controller
    ],
)
def test_m4_a_stopped_thing_that_is_no_controller_tells_nothing(text: str) -> None:
    facts = told("gogus_hastaliklari", [P4[0], text])
    assert "controller_inhaler" not in facts, facts


def test_m4_no_emergency_visit_is_never_one() -> None:
    facts = told("gogus_hastaliklari", [P4[0], "acile hic gitmedim"])
    assert "asthma_ed_visits_12m" not in facts, facts


# ------------------------------------------------------------------ M4 fever, appetite (P7), eczema (P8)

P7 = [
    "merhaba oglum icin yaziyorum 16 yasinda. dun aksamdan beri karni agriyor once gobek etrafindaydi "
    "simdi sag alt tarafa kaydi",
    "iki kere kusdu sabahtan beri hic birsey yemedi istahi yok. atesi de var biraz 37.8 olctuk. yururken "
    "de agriyor diyor",
]


def test_m5_a_story_written_for_a_son_is_a_proxy_story() -> None:
    assert proxy_story(P7[0])
    assert not proxy_story("merhaba oglum, karnim agriyor")  # a vocative: the patient's own story
    assert not proxy_story("dun aksamdan beri karnim agriyor")


def test_m5_the_age_after_ogl_um_icin_is_taken_in_a_proxy_story() -> None:
    found = age_from_narrative(P7[0], 0, 120, pediatric=proxy_story(P7[0]))
    assert found is not None and found[0] == 16, found


def test_m4_fever_number_and_no_appetite_in_a_proxy_story() -> None:
    facts = told("dahiliye", P7, pediatric=proxy_story(P7[0]))
    assert facts.get("fever_present") == "yes", facts
    assert facts.get("fever_max") == 37.8, facts
    assert facts.get("abd_anorexia") == "yes", facts
    assert facts.get("abd_vomiting") == "yes" or "abd_vomiting" not in facts, facts


@pytest.mark.parametrize(
    ("text", "value"),
    [("atesim cikti 38.5 olctum", 38.5), ("38 derece ates vardi", 38), ("ateşim 39,2 ye kadar çıktı", 39.2)],
)
def test_m4_a_fever_number_is_the_highest_fever(text: str, value: float) -> None:
    facts = told("dahiliye", ["karnim agriyor", text])
    assert facts.get("fever_present") == "yes", facts
    assert facts.get("fever_max") == value, facts


@pytest.mark.parametrize("text", ["ates yok, 36.5 olctum", "tansiyonum 38 diyor", "38 yasindayim atesim yok"])
def test_m4_no_fever_number_without_a_fever(text: str) -> None:
    facts = told("dahiliye", ["karnim agriyor", text])
    assert "fever_max" not in facts, facts
    assert facts.get("fever_present") != "yes", facts


def test_m4_childhood_eczema_is_atopy_history() -> None:
    facts = told(
        "dermatoloji",
        [
            "merhaba, ellerim cok kotu oldu. kuaforum ben, 2 aydir ellerim kizariyo catliyo, kasiniyo",
            "bi de cocukken egzama vardi bende, onu da soyliyim",
        ],
    )
    assert facts.get("atopy_history") == "yes", facts


# ------------------------------------------------------------------ m1 contact used now and then


def test_m1_gloves_worn_now_and_then_are_no_new_contact() -> None:
    facts = told(
        "dermatoloji",
        [
            "merhaba, ellerim cok kotu oldu. kuaforum ben, 2 aydir ellerim kizariyo catliyo, kasiniyo",
            "aksam isten cikinca daha beter oluyo. eldiven takiyom bazen ama hep degil. yikayinca yaniyo",
        ],
    )
    assert "eldiven" not in (facts.get("skin_new_contact") or []), facts


# ------------------------------------------------------------------ m6, m7 filler and said-words


def test_m6_filler_is_no_complaint() -> None:
    found = complaint_from_narrative(
        "bi de cocukken egzama vardi bende, onu da soyliyim", history_alone=False
    )
    assert found is None or "soyliyim" not in found[0], found


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("egzama. ikidir söylüyorum", "egzama"),
        ("egzama. ikidir soyluyorum", "egzama"),
        ("kalp. ritim bozuklugu dediler", "kalp. ritim bozuklugu"),
        ("seker diyorlar", "seker"),
    ],
)
def test_m7_frustration_and_hearsay_words_are_said_words(text: str, kept: str) -> None:
    assert strip_said_words(text) == kept


# ------------------------------------------------------------------ m1, m9 replies

_REPO = PackRegistry.load(REPO_PACKS)


def _read(dept: str, item: str, text: str) -> list[tuple[Any, str]]:
    return [(c.value, c.confidence) for c in understand(item_terms(_REPO.pack(dept), item), text).candidates]


@pytest.mark.parametrize(
    "text",
    [
        "yeni bisey yok, hep ayni boyalar ayni sampuanlar. eldiveni de bazen takiyom sadece",  # P8, live
        "yeni bir şey yok",
    ],
)
def test_m1_nothing_new_is_none_of_these(text: str) -> None:
    assert _read("dermatoloji", "skin_new_contact", text) == [("hicbiri", "needs_check")]


def test_m1_a_contact_worn_now_and_then_is_not_picked_as_new() -> None:
    got = [
        v
        for v, _ in _read("dermatoloji", "skin_new_contact", "yeni deterjan aldim, eldiveni de bazen takiyom")
    ]
    assert got == ["deterjan"], got


def test_m1_a_new_contact_is_still_read() -> None:
    assert [v for v, _ in _read("dermatoloji", "skin_new_contact", "yeni deterjan aldim")] == ["deterjan"]


@pytest.mark.parametrize("text", ["bugun sabahtan beri", "bu sabahtan beri"])
def test_m9_a_fever_since_this_morning_is_less_than_a_day(text: str) -> None:
    assert _read("dahiliye", "fever_days", text) == [(0, "needs_check")]
