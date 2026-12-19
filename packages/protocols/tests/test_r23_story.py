"""Simulation round 23 (rules only): story extraction, the hypothesis cues and the medicine list. Each case
replays a quoted story turn or reply of the round-23 transcripts, typed as the patient typed it, against
the real packs, decision tables and lexicons.

- M3: "gece oksuruk tutuyo uyuyamiyorum" tells a night woken by the chest (``night_waking_per_week`` 1,
  the least the words say); the failing reliever stays told.
- M7: "hic basamiyorum" / "zor basiyorum" tell ``cannot_bear_weight``; "basabiliyorum" tells nothing.
- M11: "34 haftalik" in any reply of a pregnancy story is ``gestation_weeks``.
- m1: a hypothesis cue followed by a denied occurrence verb ("dalga dalga gelmiyo") is not said.
- m3: a past stone ("tas dusurmustum") is ``kidney_stone_history``; a sprained ankle names where the
  complaint is; a denied fever stays a told "no".
- m4: a class word beside the drug it describes is one medicine; "adını bilmiyorum" after a named list
  is no entry; a described inhaler ("mavi sprey") beside the one named inhaler is no second entry; "ve"
  between two supplements keeps both.
"""

from __future__ import annotations

from typing import Any

import pytest
from test_r14_facts import _specs
from test_r22_story import TABLES, reply_items, told_story

from onvizit_protocols.decision_model import match_cues
from onvizit_protocols.medicines import list_display_tr, load_lexicons, parse_medicines, unmatched_parts
from onvizit_protocols.narrative_fill import site_facts_from_text

LEX = load_lexicons()


# --------------------------------------------------------------------------- M3

P3 = [
    "astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum",
    "sprey pek ise yaramiyo artik. gece oksuruk tutuyo uyuyamiyorum",
]


def test_m3_the_r23_asthma_story_tells_the_failing_reliever_and_the_night() -> None:
    found = told_story("gogus_hastaliklari", P3)
    assert found.get("reliever_failing") == "yes", found
    assert found.get("night_waking_per_week") == 1, found


@pytest.mark.parametrize(
    "text",
    [
        "gece oksuruk tutuyo uyuyamiyorum",
        "geceleri nefes darligindan uyaniyorum",
        "dun gece hiriltidan uyuyamadim",
        "ventolin etki etmiyo, gece oksurukten uyandim",
    ],
)
def test_m3_a_night_lost_to_the_chest_is_a_night_waking(text: str) -> None:
    assert told_story("gogus_hastaliklari", [text], pediatric=False).get("night_waking_per_week") == 1


@pytest.mark.parametrize(
    "text",
    [
        "gece oksuruk yok rahat uyuyorum",
        "gece oksurukten uyanmiyorum",
        "eskiden gece oksurukten uyanirdim",
        "babam gece oksurukten uyuyamiyo",
        "gece uyuyamiyorum",  # no chest symptom named
        "oksuruk var uyuyamiyorum",  # no night named
    ],
)
def test_m3_no_night_waking_from_a_denial_the_past_or_someone_else(text: str) -> None:
    assert "night_waking_per_week" not in told_story("gogus_hastaliklari", [text], pediatric=False)


@pytest.mark.parametrize(
    "text",
    [
        "her gece oksurukten uyaniyorum",
        "gece oksurukten her gece uyaniyorum",
        "hergece oksurukten uyaniyorum",
        "her gece nefes darligindan uyuyamiyorum",
    ],
)
def test_m3_every_night_is_seven_nights_a_week(text: str) -> None:
    # Review of the branch: "her gece" is a stated frequency, never the least (1).
    assert told_story("gogus_hastaliklari", [text], pediatric=False).get("night_waking_per_week") == 7


@pytest.mark.parametrize(
    "text",
    [
        "gece nefesim tikanmiyor uyuyamiyorum sicaktan",  # the chest verb is denied
        "gece oksurmuyorum ama uyuyamiyorum",
        "gece hirilti olmuyor uyuyamiyorum",
    ],
)
def test_m3_no_night_waking_from_a_denied_chest_verb(text: str) -> None:
    assert "night_waking_per_week" not in told_story("gogus_hastaliklari", [text], pediatric=False)


def test_m3_a_counted_week_keeps_its_count_beside_every_night() -> None:
    found = told_story("gogus_hastaliklari", ["haftada 4 gece oksurukten uyaniyorum"], pediatric=False)
    assert found.get("night_waking_per_week") == 4


def test_m3_a_counted_week_keeps_its_count() -> None:
    found = told_story("gogus_hastaliklari", ["bu hafta 3 kere gece nefessiz uyandim"], pediatric=False)
    assert found.get("night_waking_per_week") == 3


@pytest.mark.parametrize(
    "text", ["sprey ise yaramiyo artik", "ventolin etki etmiyo", "ventolin pek ise yaramiyo"]
)
def test_m3_a_reliever_that_does_not_help_is_told(text: str) -> None:
    assert told_story("gogus_hastaliklari", [text], pediatric=False).get("reliever_failing") == "yes"


# --------------------------------------------------------------------------- M7


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("sabah banyoda ayagim kaydi dustum sag kalcam cok agriyo ustune hic basamiyorum", "hic"),  # P2
        ("dustum, ayagimin ustune basamiyorum", "hic"),
        ("ayağıma basamıyorum", "hic"),
        ("ustune basamadim", "hic"),
        ("morardı da yan tarafı. ustune zor basiyorum, topallayarak geldim", "zor"),  # P6
        ("zor basabiliyorum", "zor"),
    ],
)
def test_m7_bearing_weight_is_told(text: str, code: str) -> None:
    assert told_story("ortopedi", [text], pediatric=False).get("cannot_bear_weight") == code


@pytest.mark.parametrize(
    "text",
    [
        "ayagim burkuldu ama basabiliyorum",
        "ustune basabiliyorum",
        "basamagi kacirdim sadece",  # a stair step, never the verb
        "basim agriyor",  # "başım", the head
        "annem ayagina basamiyo",
        "basamiyor muyum bilmiyorum",
        "dun basamiyordum simdi iyi",
        "sicak basiyor zor basiyor",  # a hot flush, never a step
        "ates basiyor zor basiyor",
        "ter basiyor zor basiyor geceleri",
    ],
)
def test_m7_no_weight_bearing_fact_from_other_words(text: str) -> None:
    assert "cannot_bear_weight" not in told_story("ortopedi", [text], pediatric=False)


def test_m7_a_hot_flush_beside_a_hard_step_keeps_the_step() -> None:
    found = told_story("ortopedi", ["ates basiyor, ayagima zor basiyorum"], pediatric=False)
    assert found.get("cannot_bear_weight") == "zor"
    found = told_story("ortopedi", ["sicak basiyor ayagima hic basamiyorum"], pediatric=False)
    assert found.get("cannot_bear_weight") == "hic"


# --------------------------------------------------------------------------- M11

P8_STORY = "hamileyim. sabahtan beri bebek kipirdamiyo. cok korkuyorum"


def test_m11_the_r23_week_said_in_a_reply_is_the_gestation() -> None:
    found = reply_items("kadin_dogum", P8_STORY, "pregnancy", "evet hamileyim dedim ya. 34 haftalik")
    assert found.get("gestation_weeks") == 34, found


@pytest.mark.parametrize(
    ("text", "weeks"),
    [
        ("gun mu? 34 haftalik hamileyim, gunu bilmiyorum", 34),  # P8, to "son adet kaç gün önce?"
        ("tabi ki 34 haftalik hamileyim doktora gidiyorum", 34),
        ("otuz dort haftalik gebeyim", 34),
        ("34 haftadayim", 34),
        ("34 haftalik", 34),
        ("hamileyim 34 haftalik", 34),
        ("34 haftalik gebelik", 34),
    ],
)
def test_m11_gestation_from_any_reply(text: str, weeks: int) -> None:
    assert reply_items("kadin_dogum", P8_STORY, "lmp_days_ago", text).get("gestation_weeks") == weeks


def test_m11_gestation_from_the_story() -> None:
    found = told_story("kadin_dogum", ["34 haftalik hamileyim. bebek kipirdamiyo"], pediatric=False)
    assert found.get("gestation_weeks") == 34


@pytest.mark.parametrize(
    ("story", "text"),
    [
        ("karnim agriyor", "3 haftalik agri"),  # no pregnancy told
        (P8_STORY, "bebegim 3 haftalik"),  # a baby's age
        (P8_STORY, "kac haftalik bilmiyorum"),
        (P8_STORY, "90 haftalik"),  # out of the item's bounds
        (P8_STORY, "ablam 20 haftalik hamile"),
        (P8_STORY, "8 aylik hamileyim"),  # months are never converted
        # Review of the branch: "N haftalık <another noun>" is that noun's weeks, never the pregnancy's.
        (P8_STORY, "2 haftalik gecikmem var"),
        (P8_STORY, "3 haftalik izin aldim"),
        (P8_STORY, "en son 2 haftalik kontrol vardi"),
        (P8_STORY, "evet 1 haftalik ilac verdiler"),
        (P8_STORY, "3 haftalik kanamam var"),
        (P8_STORY, "2 haftalik rapor verdiler"),
        (P8_STORY, "hamileyim 2 haftalik gecikmem var"),
        ("karnim agriyor", "2 haftalik gecikmem var hamilelik testi pozitif cikti"),
    ],
)
def test_m11_no_gestation_from_other_weeks(story: str, text: str) -> None:
    assert "gestation_weeks" not in reply_items("kadin_dogum", story, "pregnancy", text)


@pytest.mark.parametrize(
    "text",
    [
        "hamileyim 2 haftalik gecikmem var",
        "hamileyim 3 haftalik kanamam var",
        "2 haftalik gecikmem var hamilelik testi pozitif cikti",
        "hamileyim. 3 haftalik izin aldim",
    ],
)
def test_m11_no_gestation_from_other_weeks_in_the_story(text: str) -> None:
    assert "gestation_weeks" not in told_story("kadin_dogum", [text], pediatric=False)


@pytest.mark.parametrize("item", ["lmp_days_ago", "pregnancy"])
def test_m11_no_gestation_from_other_weeks_to_either_question(item: str) -> None:
    assert "gestation_weeks" not in reply_items("kadin_dogum", P8_STORY, item, "2 haftalik gecikmem var")


# --------------------------------------------------------------------------- m1


def test_m1_the_r23_denied_wave_names_no_stone() -> None:
    text = "künt bi agri, dalga dalga gelmiyo hep ayni, kasiga da vurmuyo. atesim yok"  # P5
    assert "urolithiasis" not in match_cues(TABLES["uroloji"], text)


@pytest.mark.parametrize("text", ["dalga dalga gelmiyor", "dalga dalga olmuyo", "sanci gelmedi hic"])
def test_m1_a_cue_with_a_denied_occurrence_verb_is_not_said(text: str) -> None:
    assert "urolithiasis" not in match_cues(TABLES["uroloji"], text)


@pytest.mark.parametrize(
    "text",
    [
        "dalga dalga geliyo agri",
        "sabahtan beri sag bogrum dalga dalga agriyo cok fena, kasiga vuruyo",  # P4
        "sanci gecmiyo",  # it does not go away: the finding itself
        "dalga dalga geliyo durmuyo",
    ],
)
def test_m1_a_cue_said_still_names_the_stone(text: str) -> None:
    assert "urolithiasis" in match_cues(TABLES["uroloji"], text)


# --------------------------------------------------------------------------- m3

P4 = [
    "sabahtan beri sag bogrum dalga dalga agriyo cok fena, kasiga vuruyo",
    "midem de bulanıyo bi kere kustum sabah. ates yok",
    "3 sene once bobregimden tas dusurmustum ona benziyo gibi",
]


def test_m3_the_r23_colic_story_tells_the_past_stone_and_no_fever() -> None:
    found = told_story("uroloji", P4)
    assert found.get("kidney_stone_history") == "yes", found
    assert found.get("fever_present") == "no", found


@pytest.mark.parametrize(
    "text",
    [
        "2 sene once tas dusurdum",
        "bobrek tasi kirdirmistim",
        "daha once bobregimde tas vardi",
        "taş düşürdüm",
    ],
)
def test_m3_a_past_stone_is_told(text: str) -> None:
    assert told_story("uroloji", [text], pediatric=False).get("kidney_stone_history") == "yes"


@pytest.mark.parametrize(
    "text",
    [
        "hic tas dusurmedim",
        "babam tas dusurmustu",
        "tas mi var acaba",
        "tas gibi agir",
        "bobregimde tas yok",
        "esya tasidim belim agridi",
    ],
)
def test_m3_no_stone_history_from_a_denial_a_relative_or_a_question(text: str) -> None:
    assert "kidney_stone_history" not in told_story("uroloji", [text], pediatric=False)


@pytest.mark.parametrize("text", ["atesim yok", "ates yok", "yok dedim ya, atesim yok"])
def test_m3_a_denied_fever_is_a_told_no(text: str) -> None:
    assert told_story("uroloji", [text], pediatric=False).get("fever_present") == "no"


def _site(text: str) -> dict[str, Any]:
    return {f[0]: f[1] for f in site_facts_from_text(text, _specs("ortopedi")).facts}


@pytest.mark.parametrize(
    "text",
    [
        "dun merdivenden inerken sol ayak bilegimi burktum, sisti baya",  # P6
        "sol ayak bilegimi burktum",
        "ayagimi burktum",
    ],
)
def test_m3_a_sprained_ankle_is_where_the_complaint_is(text: str) -> None:
    found = _site(text)
    assert found.get("pain_location") == "foot_ankle", found
    assert "pain_sites" not in found  # no pain was said: only where the complaint is


def test_m3_a_site_said_with_its_pain_keeps_its_side() -> None:
    assert _site("sol ayak bilegim agriyo") == {"pain_location": "foot_ankle", "pain_sites": ["sol_ayak"]}


@pytest.mark.parametrize("text", ["ayagimi burkmadim", "kardesim ayagini burktu"])
def test_m3_no_site_from_a_denied_or_someone_elses_sprain(text: str) -> None:
    assert _site(text) == {}


# --------------------------------------------------------------------------- m4


def _entries(text: str) -> list[tuple[str | None, str | None]]:
    return [(e.name, e.reason) for e in parse_medicines(text, LEX)]


def _as_told(text: str) -> list[str]:
    return unmatched_parts(text, [e.as_dict() for e in parse_medicines(text, LEX)])


@pytest.mark.parametrize(
    "text",
    [
        "soyledim ya coumadin, kan sulandirici. baska yok",  # P2
        "coumadin, kan sulandirici",
        "kan sulandirici, coumadin",
        "coumadin kan sulandirici",
    ],
)
def test_m4_a_class_word_beside_its_drug_is_one_medicine(text: str) -> None:
    assert _entries(text) == [("Coumadin", None)]
    assert _as_told(text) == []


@pytest.mark.parametrize(
    "text",
    [
        # Review of the branch: a second medicine of the class, said as one ("iğne", "de var"), is its
        # own entry (as on main), never folded into the named drug before it.
        "coumadin. kan sulandirici igne de var",
        "coumadin, kan sulandirici igne de yapiyorum",
        "coumadin, kan sulandirici igne",
        "coumadin, kan sulandirici da var",
        "coumadin. kan sulandirici bir ilac daha var",
    ],
)
def test_m4_another_medicine_of_the_class_stays_its_own_entry(text: str) -> None:
    assert _entries(text) == [("Coumadin", None), (None, "class_only")]


def test_m4_a_list_of_described_pills_keeps_each() -> None:
    assert _entries("beloc, tansiyon hapi, seker hapi") == [
        ("Beloc", None),
        (None, "class_only"),
        (None, "class_only"),
    ]
    assert _entries("beloc, tansiyon hapi") == [("Beloc", None)]


def test_m4_a_class_word_of_another_class_stays_its_own_entry() -> None:
    assert _entries("coumadin, tansiyon hapi") == [("Coumadin", None), (None, "class_only")]
    assert _entries("coumadin, beloc, kan sulandirici") == [
        ("Coumadin", None),
        ("Beloc", None),
        (None, "class_only"),
    ]


@pytest.mark.parametrize(
    "text",
    [
        "ventolin dedim. mavi sprey. baska yok",  # P3
        "ventolin. mavi sprey",
        "ventolin, mavi fisfis",
    ],
)
def test_m4_a_described_inhaler_beside_the_named_one_is_no_second_entry(text: str) -> None:
    assert _entries(text) == [("Ventolin", None)]
    assert _as_told(text) == []


def test_m4_another_inhaler_stays_as_told() -> None:
    assert _as_told("ventolin. turuncu sprey de var") == ["turuncu sprey de var"]
    assert _as_told("aspirin. mavi sprey") == ["mavi sprey"]  # no inhaler named: the patient's words stay
    # Review of the branch: "de var" says one more spray; the words stay for staff (as on main).
    assert _as_told("ventolin. mavi sprey de var") == ["mavi sprey de var"]
    assert _entries("ventolin. mavi fisfis da var") == [("Ventolin", None), (None, "class_only")]


@pytest.mark.parametrize(
    "text",
    [
        "dedim ya, hamilelik vitamini ve demir hapi. adini bilmiyorum",  # P8
        "hamilelik vitamini bi de demir hapi iciyorum",
        "vitamin ve demir",
    ],
)
def test_m4_two_supplements_joined_are_two_entries(text: str) -> None:
    found = _entries(text)
    assert ("demir", None) in found and (None, "class_only") in found, found
    assert all(reason != "no_name" for _, reason in found), found


@pytest.mark.parametrize(
    "text",
    ["coumadin. adini bilmiyorum", "lasix, beloc. ama adini bilmiyom", "demir hapi. adini bilmiyorum"],
)
def test_m4_dont_know_the_name_after_a_named_list_is_no_entry(text: str) -> None:
    assert all(reason != "no_name" for _, reason in _entries(text)), _entries(text)


def test_m4_a_nameless_medicine_is_still_an_entry() -> None:
    assert _entries("bir ilac kullaniyorum adini bilmiyorum") == [(None, "no_name")]
    assert _entries("dedim ya seker hapi, adini bilmiyom") == [(None, "class_only")]  # P1
    found = _entries("aspirin. bir de mide icin bisey var adini bilmiyorum")
    assert ("Aspirin", None) in found and len(found) == 2, found


@pytest.mark.parametrize("text", ["lasix, beloc. baska yok", "aspirin, başka yok", "coumadin. baska yok"])
def test_m4_nothing_else_is_no_entry(text: str) -> None:
    assert all(name for name, _ in _entries(text))
    assert _as_told(text) == []


def test_m4_the_r23_supplement_list_reads_as_said() -> None:
    # P8, live: "demir (hamilelik vitamini ve hapı), adını bilmiyorum"
    shown = list_display_tr("medicines", "hamilelik vitamini ve demir hapı. adını bilmiyorum", LEX)
    assert shown == "hamilelik vitamini, demir (adını bilmiyorum)"
    assert list_display_tr("medicines", "hamilelik vitamini bi de demir hapi iciyorum", LEX).startswith(
        "hamilelik vitamini, demir"
    )


def test_m4_the_patients_word_for_the_drug_stays_in_the_display() -> None:
    assert list_display_tr("medicines", "coumadin, kan sulandirici. başka yok", LEX) == (
        "Coumadin (kan sulandirici)"
    )
    assert list_display_tr("medicines", "ventolin. mavi sprey. başka yok", LEX) == "Ventolin (mavi sprey)"
