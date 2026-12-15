"""Simulation round 17 (rules only): what the story told is kept, so it is not asked again. Each case is a
quoted story turn of the round-17 transcripts (anonymised, typed as the patient typed it), read against the
real packs.

- M5: story cues fill existing items as pending told facts (checked at the end, P2): getting up at night
  to pass urine (``nocturia``), a pressing chest pain (``cp_character``), the reliever puffs a week
  (``reliever_per_week``), stairs making the pain worse (``aggravating_activity``) and a start said as a
  range of months ("1-2 aydır artti" → ``onset``). The history list (``heart_history``) is left to a signed
  decision-table row; an objection's "var" tells no condition. Never a red flag; never from a denied or
  someone else's clause.
- m6: an itch-only story covers the generic "a pain now" question (``itch_covers``).
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r14_facts import _specs

from onvizit_protocols import PackRegistry
from onvizit_protocols.narrative_fill import (
    cue_facts_from_narrative,
    itch_only_story,
    onset_facts_from_narrative,
    reply_facts_from_text,
)
from onvizit_protocols.told_derivations import itch_covers

_REPO = PackRegistry.load(REPO_PACKS)


def _told(dept: str, text: str, before: str = "") -> dict[str, Any]:
    return {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(dept), False, before)}


# ------------------------------------------------------------------ M5 nocturia

P8_THIRST = "merhaba doktor. ben su cok icmek, yani iki ay. cok su icmek, hep susamak"
P8_NIGHT = "tuvalet cok gitmek, gece de kalkmak. iki uc defa. cok yorgun olmak, mafi guc"


@pytest.mark.parametrize("dept", ["dahiliye", "endokrinoloji"])
def test_m5_getting_up_at_night_tells_nocturia(dept: str) -> None:
    told = _told(dept, P8_NIGHT, P8_THIRST)
    assert told.get("nocturia") == "yes", told
    assert told.get("polyuria") == "yes", told  # unchanged


@pytest.mark.parametrize("said", ["gece 3 kere idrara kalkiyorum", "geceleri tuvalete kalkiyorum"])
def test_m5_night_urine_words_tell_nocturia(said: str) -> None:
    assert _told("dahiliye", said).get("nocturia") == "yes"


@pytest.mark.parametrize(
    "said, before",
    [
        ("gece uyaniyorum, nefesim daraliyor", ""),  # waking at night for breath is no nocturia
        ("gece kalkiyorum", ""),  # no urine word anywhere: nothing guessed
        ("gece tuvalete kalkmiyorum", "cok su iciyorum"),  # denied
        ("babam gece tuvalete kalkiyor", ""),  # someone else's
    ],
)
def test_m5_no_nocturia_without_a_night_urine_clause(said: str, before: str) -> None:
    assert "nocturia" not in _told("dahiliye", said, before)


# ------------------------------------------------------------------ M5 chest pain character

P1_STORY = (
    "merhaba. birkac aydur merdiven cikarken bogrum sikisiyi, tas gibi oturiyi. durunca geciyi. "
    "kardiyolojiye gel dediler geldum"
)


def test_m5_a_squeezing_chest_tells_the_pressure_character() -> None:
    told = _told("kardiyoloji", P1_STORY)
    assert told.get("cp_character") == ["pressure"], told


@pytest.mark.parametrize("said", ["gogsumde baski var", "gogsume tas gibi bir sey oturuyor"])
def test_m5_pressure_words_beside_the_chest(said: str) -> None:
    assert _told("kardiyoloji", said).get("cp_character") == ["pressure"]


@pytest.mark.parametrize(
    "said, before",
    [
        ("midem sikisiyor", ""),  # no chest
        ("astimim var, gogsum sikisiyor geceleri", ""),  # asthma tightness, not a chest pain
        ("gogsumde baski yok", ""),  # denied
        ("merdiven cikarken bogrum sikisiyi", ""),  # a bare squeeze is the chest pain word: asked
    ],
)
def test_m5_no_pressure_character_without_a_chest_pain(said: str, before: str) -> None:
    assert "cp_character" not in _told("kardiyoloji", said, before)


# ------------------------------------------------------------------ M5 reliever use

P6_ASTHMA = (
    "merhaba, kucuklukten beri astimim var. son zamanlar cok sıkıştırıyo ozellikle geceleri, nefesim "
    "daralıyo hırıltı oluyo uyanıyorum"
)
P6_RELIEVER = (
    "mavi fısfısı kullanıyom ventalin, eskiden ayda bir iki kere lazım olurdu simdi haftada 4 5 kere "
    "sıkıyorum. bi de babaannemin pisiği var ona gidince hemen tıkanıyorum, ev tozu da yapıyo"
)


def test_m5_the_weekly_inhaler_count_is_the_reliever_use() -> None:
    told = _told("gogus_hastaliklari", P6_RELIEVER, P6_ASTHMA)
    # A range is read on its safe side (more use is worse control); the patient checks it at the end.
    assert told.get("reliever_per_week") == 5, told


@pytest.mark.parametrize(
    "said, expected",
    [("ventolin spreyi haftada 3 kez kullaniyorum", 3), ("mavi spreyi gunde 2 kere sikiyorum", 14)],
)
def test_m5_inhaler_counts(said: str, expected: int) -> None:
    assert _told("gogus_hastaliklari", said).get("reliever_per_week") == expected


@pytest.mark.parametrize(
    "said, before",
    [
        ("eskiden ayda bir iki kere lazim olurdu", "mavi fisfisi kullaniyom"),  # past, per month
        ("haftada 3 kere oksuruk krizi oluyor", ""),  # no inhaler
        ("babam ventolini haftada 3 kere kullaniyor", ""),  # someone else's
    ],
)
def test_m5_no_reliever_count_without_an_own_weekly_inhaler_use(said: str, before: str) -> None:
    assert "reliever_per_week" not in _told("gogus_hastaliklari", said, before)


# ------------------------------------------------------------------ M5 aggravating activity


def test_m5_stairs_making_it_worse_is_the_aggravating_activity() -> None:
    told = _told("ortopedi", "sag dizim. 2 aydir. merdivende beter oluyo", "agrim var")
    assert told.get("aggravating_activity") == ["merdiven"], told


def test_m5_stairs_and_walking_both() -> None:
    told = _told("ortopedi", "merdiven cikarken artiyor, yururken de artiyor", "dizim agriyor")
    assert told.get("aggravating_activity") == ["merdiven", "yurume"], told


@pytest.mark.parametrize("said", ["merdivenden dustum", "merdivende sorun yok", "artik merdiven cikamiyorum"])
def test_m5_no_aggravating_activity_without_a_worse_verb(said: str) -> None:
    assert "aggravating_activity" not in _told("ortopedi", said, "dizim agriyor")


# ------------------------------------------------------------------ M5 known conditions in the history list


def test_m5_the_story_tells_the_condition_items_themselves() -> None:
    told = _told(
        "kardiyoloji",
        "tansiyonum var, hap iciyrum adini bilmiyrum. 40 senedir sigara iciyrum. "
        "nefesum da biraz daraliyi yokusta",
        P1_STORY,
    )
    assert told.get("hypertension") == "yes", told
    # The history list (``heart_history``) is not told from the story: a told condition implying it needs a
    # signed decision-table ``implies`` row (the exact-set tests of ``test_narrative_first`` hold).
    assert "heart_history" not in told


@pytest.mark.parametrize(
    "said",
    ["babam da seker hastasi", "tansiyonum yok", "tansiyonum yukseldi galiba", "ne alakasi var tansiyonla"],
)
def test_m5_no_condition_told_from_kin_a_denial_or_a_reading(said: str) -> None:
    told = _told("dahiliye", said)
    assert told.get("hypertension") != "yes" and told.get("diabetes") != "yes", told


# ------------------------------------------------------------------ M5 onset said as a range of months


def test_m5_a_range_of_months_tells_the_onset_bucket() -> None:
    found = {i: v for i, v, _, _ in onset_facts_from_narrative("bu böyle 1-2 aydır artti. gunduz merdiven")}
    assert found.get("onset") == "months", found
    # the range is never collapsed into one amount
    assert "onset_amount" not in found and "onset_months_count" not in found, found


@pytest.mark.parametrize("said", ["2 aydir artiyor", "birkac aydir artiyor"])
def test_m5_months_artiyor(said: str) -> None:
    assert {i: v for i, v, _, _ in onset_facts_from_narrative(said)}.get("onset") == "months"


@pytest.mark.parametrize("said", ["3-10 gundur", "bir iki haftadir", "5-6 haftadir"])
def test_m5_a_range_across_buckets_is_still_not_guessed(said: str) -> None:
    found = {i: v for i, v, _, _ in onset_facts_from_narrative(said)}
    # a day or week range that can fall in two buckets (or on a boundary) stays unread
    assert found.get("onset") in (None,), found


# ------------------------------------------------------------------ M5 red flags never filled


def test_m5_no_red_flag_item_is_filled_by_the_new_cues() -> None:
    red = {i for i, it in _REPO.pack("kardiyoloji").items.items() if it.red_flag}
    told = _told("kardiyoloji", P1_STORY)
    assert not red & set(told), told
    for dept, text, before in [
        ("dahiliye", P8_NIGHT, P8_THIRST),
        ("gogus_hastaliklari", P6_RELIEVER, P6_ASTHMA),
        ("ortopedi", "merdivende beter oluyo", "dizim agriyor"),
    ]:
        red = {i for i, it in _REPO.pack(dept).items.items() if it.red_flag}
        assert not red & set(_told(dept, text, before))


def test_m5_a_reply_beside_another_question_tells_the_stairs_too() -> None:
    specs = _specs("ortopedi", ("pain_frequency",))
    found = {
        i: v for i, v, _ in reply_facts_from_text("gelip gidiyo, merdivende artiyo", specs, False, "dizim")
    }
    assert found.get("aggravating_activity") == ["merdiven"], found


# ------------------------------------------------------------------ m6 itch only


P2_STORY = (
    "kizariklik var\n"
    "iki elimde de var parmak aralarinda, cok kasiniyo. 3 hafta oldu aşağı yukarı\n"
    "yeni deterjan ve yumusatici almistim ondan sonra basladi galiba"
)


def test_m6_an_itch_story_without_pain_is_itch_only() -> None:
    assert itch_only_story(P2_STORY)


@pytest.mark.parametrize(
    "story",
    [
        "elim kasiniyor ve agriyor",
        "kasinti var, bir de basim agriyor",
        "kizariklik var, yaniyor da",  # a burning is a pain word
        "basim agriyor",  # no itch
        "kasinti yok, elim agriyor",
    ],
)
def test_m6_not_itch_only(story: str) -> None:
    assert not itch_only_story(story)


def _state(told: dict[str, Any], active: list[str], answers: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "red": None,
        "final_check": False,
        "screen": "question",
        "answers": {k: {"value": v} for k, v in (answers or {}).items()},
        "pending_confirmations": [{"item_id": k, "value": v} for k, v in told.items()],
        "active_items": active,
        "skipped": [],
        "waived": {},
        "presented": [],
    }


def test_m6_itch_only_covers_the_pain_now_question() -> None:
    pack = _REPO.pack("dermatoloji")
    state = _state({"skin_itch": "var"}, list(pack.item_order))
    assert itch_covers(pack, state, True) == [("pain_present", ("skin_itch",))]


@pytest.mark.parametrize(
    "told, itch_only, answers",
    [
        ({"skin_itch": "var"}, False, None),  # the story named a pain
        ({}, True, None),  # no itch told or answered
        ({"skin_itch": "var", "pain_present": "yes"}, True, None),  # pain told
        ({"skin_itch": "var"}, True, {"pain_present": "no"}),  # already answered
    ],
)
def test_m6_pain_now_stays_asked(
    told: dict[str, Any], itch_only: bool, answers: dict[str, Any] | None
) -> None:
    pack = _REPO.pack("dermatoloji")
    assert itch_covers(pack, _state(told, list(pack.item_order), answers), itch_only) == []


def test_m6_not_in_another_department() -> None:
    pack = _REPO.pack("dahiliye")  # no itch item: nothing covers the pain question
    assert itch_covers(pack, _state({"skin_itch": "var"}, list(pack.item_order)), True) == []
