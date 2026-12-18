"""Simulation round 22 (rules only): cue matching and the story reader. Each case replays a quoted story
turn (or reply) of the round-22 transcripts, typed as the patient typed it, against the real packs and
decision tables.

- C1: the decision tables' alert and hypothesis cues are matched on the folded text and on the folded
  normalised text (``normalise_tr``: "sacmaliyo" → "sacmaliyor"), and a hypothesis cue written as a
  participle ("kasiga vuran") also matches its progressive ("kasiga vuruyo"). Deny cues are untouched.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r14_facts import _specs

from onvizit_protocols.decision_model import alert_cues, load_tables, match_alerts, match_cues
from onvizit_protocols.narrative_fill import (
    alert_fact_from_narrative,
    cue_facts_from_narrative,
    onset_facts_from_narrative,
    proxy_story,
    site_facts_from_text,
)

DECISION_DIR = REPO_PACKS.parent / "decision"
TABLES = load_tables(DECISION_DIR)


def story_alert(dept: str, text: str, item_id: str, pediatric: bool | None = None) -> Any:
    """As the API reads a story turn for a red flag the table's alerts name."""
    if pediatric is None:
        pediatric = proxy_story(text)
    return alert_fact_from_narrative(text, item_id, alert_cues(TABLES[dept], item_id), pediatric)


def told_story(dept: str, turns: list[str], pediatric: bool | None = None) -> dict[str, Any]:
    """As the API reads a story (``test_r21_story.told``): each turn's rules facts, first one kept."""
    if pediatric is None:
        pediatric = proxy_story("\n".join(turns))
    out: dict[str, Any] = {}
    before = ""
    for text in turns:
        for item, value, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric, before):
            out.setdefault(item, value)
        before = f"{before}\n{text}"
    return out


# --------------------------------------------------------------------------- C1

P8_TURN1 = (
    "annem icin yaziyorum, 88 yasinda. 2 gundur sacmaliyo, bizi tanimiyo gibi bazen, anlamsiz seyler konusuyo"
)


def test_c1_the_r22_confusion_told_in_dialect_is_the_red_flag() -> None:
    assert "drowsy_confused" in match_alerts(TABLES["dahiliye"], P8_TURN1)
    found = story_alert("dahiliye", P8_TURN1, "drowsy_confused")
    assert found is not None and found[:2] == ("drowsy_confused", "yes")
    assert "sacmaliyo" in P8_TURN1[found[2] : found[3]]


@pytest.mark.parametrize(
    "text",
    [
        "2 gundur sacmaliyo",
        "babam bizi tanimiyo artik",
        "annem dunden beri sacmaliyom diyo",
        "2 gündür saçmalıyor",
        "bizi tanımıyor",
    ],
)
def test_c1_confusion_wordings(text: str) -> None:
    assert "drowsy_confused" in match_alerts(TABLES["dahiliye"], text)


@pytest.mark.parametrize(
    "text",
    [
        "sacmalamiyo, gayet iyi",
        "bizi taniyo, sacmalama yok",
        "kafasi karisik degil",
    ],
)
def test_c1_no_confusion_from_a_denial_in_dialect(text: str) -> None:
    assert story_alert("dahiliye", text, "drowsy_confused", pediatric=True) is None


def test_c1_the_r22_colic_radiation_names_the_stone() -> None:
    assert "urolithiasis" in match_cues(TABLES["uroloji"], "yok orda degil, kasiga vuruyo")
    assert "urolithiasis" in match_cues(TABLES["uroloji"], "kasığa vuran bir ağrı")
    assert "urolithiasis" not in match_cues(TABLES["uroloji"], "kasiga vurmuyo")


def test_c1_the_dialect_breathlessness_is_the_red_flag() -> None:
    assert "breathless_at_rest" in match_alerts(TABLES["gogus_hastaliklari"], "nefes alamiyom")
    assert "breathless_at_rest" in match_alerts(TABLES["gogus_hastaliklari"], "boguluyom sanki")


# --------------------------------------------------------------------------- C6

P5 = [
    "astimim var 3 gundur cok kotu, nefes alamiyorum gibi. ventolin ise yaramiyo artik",
    "2 saatte bi sikiyorum ventolini gecmiyo. bu hafta 3 kere gece nefessiz uyandim",
    "bi de oksuruk var. kortizonlu bi spreyim vardi o bitti 2 hafta once",
]


def onset(text: str) -> dict[str, Any]:
    return {item: value for item, value, *_ in onset_facts_from_narrative(text)}


def test_c6_the_r22_asthma_story_starts_three_days_ago() -> None:
    # Live: "Başlangıç zamanı: Bugün" (the reliever every 2 hours of the next turn read as a start).
    assert onset(P5[0]) == {
        "onset": "few_days",
        "onset_unit": "gun",
        "onset_amount": 3,
        "onset_days_count": 3,
    }
    assert onset(P5[1]) == {}


@pytest.mark.parametrize(
    "text",
    [
        "2 saatte bi sikiyorum",
        "her 4 saatte bir aliyorum ilaci",
        "gunde 3 kere sikiyorum",
        "yarim saatte bir oksuruyorum",
    ],
)
def test_c6_a_rate_is_no_start(text: str) -> None:
    assert onset(text) == {}


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("astimim var 3 gundur cok kotu", "few_days"),
        ("sekerim var, 2 haftadir ayaklarim uyusuyor", "weeks"),
        ("tansiyonum var 2 gundur basim agriyor", "few_days"),
        ("merhaba hocam. astimim var, ben 2 haftadir cok kotuyum", "weeks"),
        ("merhaba hocam. astimim var 3 gundur cok kotu", "few_days"),
    ],
)
def test_c6_a_start_after_a_known_condition_is_the_complaints(text: str, code: str) -> None:
    assert onset(text).get("onset") == code


@pytest.mark.parametrize("text", ["10 yildir sekerim var", "sekerim var 10 senedir", "astimim var yillardir"])
def test_c6_the_age_of_a_known_condition_is_no_start(text: str) -> None:
    assert onset(text) == {}


def test_c6_the_told_illness_is_the_lexicon_name_not_the_sentence() -> None:
    found = told_story("gogus_hastaliklari", P5[:1])
    assert found["chronic_illness"] == "yes"
    assert found["chronic_illness_list"] == "Astım", found


# --------------------------------------------------------------------------- C8

P1 = [
    "merhaba annem icin yaziyorum, 78 yasinda. bu sabah halıya takilip dustu, bilegi agriyo sol bilegi",
    "bi de dusunce kafasini masaya carpti, alninda sislik var biraz. kan sulandirici kullaniyo coumadin",
]
P7 = [
    "dun basketbol oynarken sag bilegimi burktum, ayagim ters dondu sanki",
    "simdi baya sisti, biraz da morardi. basabiliyorum ama zor, topallayarak yuruyorum. dun aksam buz koydum",
]


def test_c8_the_r22_forehead_swelling_is_no_joint_swelling() -> None:
    found = told_story("ortopedi", P1)
    assert "joint_swelling" not in found, found
    assert found.get("fall_head_strike") == "yes"


@pytest.mark.parametrize(
    "text",
    ["alnimda sislik var", "kafasinda bir sislik olustu", "basimda sislik var vurunca", "alni sisti"],
)
def test_c8_a_head_swelling_is_no_joint_swelling(text: str) -> None:
    assert "joint_swelling" not in told_story("ortopedi", [text], pediatric=False)


@pytest.mark.parametrize(
    "text",
    [
        "simdi baya sisti, biraz da morardi",
        "dizim sisti",
        "basimi vurdum ama dizim de sisti",
        "bilegim sisiyo",
    ],
)
def test_c8_a_joint_or_unnamed_swelling_is_still_joint_swelling(text: str) -> None:
    assert told_story("ortopedi", [text], pediatric=False).get("joint_swelling") == "yes"


@pytest.mark.parametrize(
    ("text", "site"),
    [
        ("sag ayak bilegi cok agriyor", "sag_ayak"),
        ("sol ayak bilegim sisti agriyor", "sol_ayak"),
        ("Evet, sag ayak bileginde agri var", "sag_ayak"),
        ("sağ ayak bileğimde ağrı var", "sag_ayak"),
    ],
)
def test_c8_the_ankle_is_one_compound_never_a_wrist(text: str, site: str) -> None:
    for reply in (False, True):
        facts = {f[0]: f[1] for f in site_facts_from_text(text, _specs("ortopedi"), reply=reply).facts}
        assert facts.get("pain_sites") == [site], (text, facts)
        assert facts.get("pain_location") == "foot_ankle"


# --------------------------------------------------------------------------- C9

P4 = [
    "dunden beri sol bogrum cok agriyo, dalga dalga geliyo, durup durup tutuyo",
    "agri asagi kasiga dogru iniyo. iki kere de kustum",
    "bi de bu sabah cisim pembe gibiydi, ates yok",
]


def test_c9_the_r22_colic_story_tells_the_vomiting_and_the_red_urine() -> None:
    found = told_story("uroloji", P4)
    # Live: neither was taken; the summary showed both "Sorulmadı".
    assert found.get("uro_nausea") == "yes", found
    assert found.get("abd_red_urine") == "yes", found
    assert found.get("fever_present") == "no"


@pytest.mark.parametrize(
    "text", ["iki kere kustum", "sabahtan beri kusuyorum", "kusuyom durmadan", "bir kere kustuk"]
)
def test_c9_own_vomiting_is_the_nausea_item(text: str) -> None:
    assert told_story("uroloji", [text], pediatric=False).get("uro_nausea") == "yes"


@pytest.mark.parametrize("text", ["kusmadim ama agriyo", "esim kustu dun", "kusma yok"])
def test_c9_no_nausea_from_a_denied_or_someone_elses_vomiting(text: str) -> None:
    assert told_story("uroloji", [text], pediatric=False).get("uro_nausea") is None


@pytest.mark.parametrize(
    "text",
    [
        "cisim pembe gibiydi",
        "idrarim kirmizi geldi",
        "kanli idrar yaptim",
        "idrarimda kan gordum",
        "çişim kıpkırmızı",
        "idrarim pembe pembe",
    ],
)
def test_c9_red_urine_wordings(text: str) -> None:
    assert told_story("uroloji", [text], pediatric=False).get("abd_red_urine") == "yes"


@pytest.mark.parametrize(
    "text",
    [
        "idrarim kirmizi degil",
        "cisimde kan yok",
        "idrarimda kan gormedim",
        "yuzum kirmizi, idrar yaparken yaniyor",
        "esimin idrari kanli",
        "idrarim kirmizi mi bilmiyorum",
    ],
)
def test_c9_no_red_urine_when_denied_unsure_or_not_the_urine(text: str) -> None:
    assert told_story("uroloji", [text], pediatric=False).get("abd_red_urine") is None


def test_c9_no_red_urine_outside_the_packs_that_have_it() -> None:
    assert "abd_red_urine" not in told_story("pediatri", ["idrari kirmizi geldi"], pediatric=True)
