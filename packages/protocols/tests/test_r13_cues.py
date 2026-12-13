"""Sim round 13 smoke: the revision-13 headache questions told in the story.

"Üç haftadır başım ağrıyor, sabahları daha kötü, giderek artıyor, bazen kusuyorum" told three of the new
headache items, and the booth asked them again. The story cue stems (``item_vocab.CUE_STEMS``) now
read them; each told value is still confirmed by a yes/no told-check.
"""

from __future__ import annotations

import pytest
from test_r12_told import _cues

from onvizit_protocols.item_vocab import CUE_STEMS, ITEM_SYNONYMS, RED_FLAG_GUARDS

NEW = ("ha_morning_worse", "ha_progressive", "ha_vomiting", "ha_visual")
DEPTS = ("noroloji", "beyin_cerrahisi")


@pytest.mark.parametrize("dept", DEPTS)
def test_the_smoke_story_tells_three_headache_items(dept: str) -> None:
    found = _cues("Üç haftadır başım ağrıyor, sabahları daha kötü, giderek artıyor, bazen kusuyorum.", dept)
    assert {i: found.get(i) for i in NEW} == {
        "ha_morning_worse": "yes",
        "ha_progressive": "yes",
        "ha_vomiting": "yes",
        "ha_visual": None,
    }


@pytest.mark.parametrize(
    ("text", "item"),
    [
        ("başım ağrıyınca gözüm kararıyor", "ha_visual"),
        ("ağrı gelince çift görüyorum", "ha_visual"),
        ("her gün biraz daha artıyor", "ha_progressive"),
        ("gittikçe kötüleşiyor", "ha_progressive"),
        ("dün iki kere kustum", "ha_vomiting"),
        ("sabah uyanınca daha beter", "ha_morning_worse"),
    ],
)
def test_each_new_item_is_told(text: str, item: str) -> None:
    assert _cues(f"başım ağrıyor. {text}", "noroloji").get(item) == "yes", text


@pytest.mark.parametrize(
    "text",
    ["kusura bakmayın başım ağrıyor", "başım ağrıyor, artıyor azalıyor", "babam kustu, başım ağrıyor"],
)
def test_an_apology_a_bare_growth_or_someone_else_tells_nothing(text: str) -> None:
    found = _cues(text, "noroloji")
    assert not any(found.get(i) == "yes" for i in NEW), (text, found)


def test_a_plain_no_is_a_told_no() -> None:
    assert _cues("başım ağrıyor kusma yok", "noroloji").get("ha_vomiting") == "no"


def test_the_new_items_are_synonyms_and_guards() -> None:
    for item_id in NEW:
        assert item_id in CUE_STEMS and item_id in ITEM_SYNONYMS and item_id in RED_FLAG_GUARDS, item_id


@pytest.mark.parametrize(
    "text",
    ["nefesim son haftalarda giderek kötüleşti", "sabahları öksürük daha kötü", "dün kustum, karnım ağrıyor"],
)
def test_without_a_told_headache_no_headache_detail_is_told(text: str) -> None:
    for dept in ("gogus_hastaliklari", "noroloji", "dahiliye"):
        found = _cues(text, dept)
        assert not any(found.get(i) == "yes" for i in NEW), (dept, text, found)


def test_a_headache_told_earlier_anchors_the_detail() -> None:
    assert (
        _cues("giderek artıyor", "noroloji", before="üç haftadır başım ağrıyor").get("ha_progressive")
        == "yes"
    )
