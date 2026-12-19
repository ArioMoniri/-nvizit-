"""Simulation round 22 (rules only): cue matching and the story reader. Each case replays a quoted story
turn (or reply) of the round-22 transcripts, typed as the patient typed it, against the real packs and
decision tables.

- C1: the decision tables' alert and hypothesis cues are matched on the folded text and on the folded
  normalised text (``normalise_tr``: "sacmaliyo" → "sacmaliyor"), and a hypothesis cue written as a
  participle ("kasiga vuran") also matches its progressive ("kasiga vuruyo"). Deny cues are untouched.
- C6: the start told after a known condition ("astimim var 3 gundur cok kotu") is the complaint's; a rate
  ("2 saatte bi") is no start; the told illness list is the lexicon's name ("Astım").
- C8: a head swelling ("alninda sislik") is no joint swelling; "ayak bileği" is the foot, never a wrist.
- C9: own vomiting is ``uro_nausea``; a pink or red urine is ``abd_red_urine``.
- C10: orthopnoea in other words; an own past heart attack is ``heart_history`` ["heart_attack"].
- C11: a reply to the head-strike questions never tells the faint before the fall (``fall_fainted``).
- C14: the reliever every N hours and this week's night wakings are told numbers.
- C15: a medicine that ran out or was stopped is no current medicine.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r14_facts import _specs

from onvizit_protocols.decision_model import alert_cues, load_tables, match_alerts, match_cues
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import (
    alert_fact_from_narrative,
    cue_facts_from_narrative,
    medicine_facts_from_narrative,
    onset_facts_from_narrative,
    proxy_story,
    reply_facts_from_text,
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


def reply_items(dept: str, story: str, answered: str, text: str) -> dict[str, Any]:
    """What a question-phase reply volunteers for other items, as the API reads it."""
    specs = [s for s in _specs(dept) if s["item_id"] != answered and not s.get("red_flag")]
    found = reply_facts_from_text(text, specs, proxy_story(story), story, None, answered)
    return {item: value for item, value, _ in found}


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


# --------------------------------------------------------------------------- C10

P6 = [
    "3 haftadır bacaklarım şişti, biraz yürüyünce nefesim daralıyo",
    "geceleri yatamıyom, oturarak uyuyorum. bazen gece bogulur gibi uyaniyom, kalkıp pencereyi açıyom",
    "4 kilo aldim bu arada. 5 sene önce kalp krizi geçirdim, aspirin, lasix kullanıyom",
]


def test_c10_the_r22_heart_failure_story_tells_orthopnea_and_the_old_heart_attack() -> None:
    found = told_story("kardiyoloji", P6)
    # Live: orthopnea asked again ("dedim ya oturarak uyuyorum"), the heart attack asked again.
    assert found.get("orthopnea") == "yes", found
    assert found.get("pnd") == "yes"
    assert found.get("heart_history") == ["heart_attack"], found


def test_c10_the_heart_attack_keeps_its_timing_in_the_told_words() -> None:
    facts = {
        f[0]: f for f in cue_facts_from_narrative(P6[2], _specs("kardiyoloji"), False, "\n".join(P6[:2]))
    }
    _, value, start, end = facts["heart_history"]
    assert value == ["heart_attack"] and "5 sene önce" in P6[2][start:end]


@pytest.mark.parametrize(
    "text",
    ["oturarak uyuyorum artik", "geceleri yatamiyorum", "gece yatamiyom nefesim daraliyo", "oturarak uyuyom"],
)
def test_c10_orthopnea_wordings(text: str) -> None:
    assert told_story("kardiyoloji", [text], pediatric=False).get("orthopnea") == "yes"


@pytest.mark.parametrize(
    "text",
    [
        "oturarak calisiyorum",
        "gece uyuyamiyorum stresten",
        "yatamiyorum degil, rahat yatiyorum",
        "esim oturarak uyuyor",
    ],
)
def test_c10_no_orthopnea_without_its_words(text: str) -> None:
    assert told_story("kardiyoloji", [text], pediatric=False).get("orthopnea") is None


@pytest.mark.parametrize(
    "text",
    ["5 sene once kalp krizi gecirdim", "kalp krizi gecirmistim 2019da", "bir kere kalp krizim oldu"],
)
def test_c10_an_own_heart_attack_is_the_history(text: str) -> None:
    assert told_story("kardiyoloji", [text], pediatric=False).get("heart_history") == ["heart_attack"]


@pytest.mark.parametrize(
    "text",
    [
        "babam kalp krizi gecirdi",
        "kalp krizi geciriyorum galiba",
        "kalp krizi mi geciriyorum",
        "kalp krizi gecirmedim",
        "kalp krizi gecirmekten korkuyorum",
    ],
)
def test_c10_no_heart_attack_history_from_a_relative_a_fear_or_now(text: str) -> None:
    assert told_story("kardiyoloji", [text], pediatric=False).get("heart_history") is None


def test_c10_no_heart_history_outside_the_packs_that_have_it() -> None:
    assert "heart_history" not in told_story("ortopedi", ["5 sene once kalp krizi gecirdim"], pediatric=False)


# --------------------------------------------------------------------------- C11

P1_STORY = "\n".join(P1)


def test_c11_the_r22_loc_reply_tells_nothing_of_the_faint_before_the_fall() -> None:
    # Live: "hayir bayilmadi" to the head-strike LOC question became "Düşmeden önce bayılma: Hayır".
    assert "fall_fainted" not in reply_items("ortopedi", P1_STORY, "head_injury_loc", "hayir bayilmadi")
    assert "fall_fainted" not in reply_items("ortopedi", P1_STORY, "head_injury_loc", "hayir bayilmadim")


def test_c11_a_reply_tells_the_faint_before_the_fall_only_in_its_own_words() -> None:
    got = reply_items("ortopedi", P1_STORY, "pain_sites", "dusmeden once bayilmadi, ayagi takildi")
    assert got.get("fall_fainted") == "no", got
    assert "fall_fainted" not in reply_items("ortopedi", P1_STORY, "pain_sites", "bayilmadi ama agriyo")


def test_c11_the_story_still_tells_it() -> None:
    assert told_story("ortopedi", ["merdivenden dustum, bayilmadim ayagim kaydi"]).get("fall_fainted") == "no"


# --------------------------------------------------------------------------- C14


def test_c14_the_r22_reliever_and_night_counts_are_told() -> None:
    found = told_story("gogus_hastaliklari", P5)
    # Live: both asked again; the reliever read as "2 kez".
    assert found.get("night_waking_per_week") == 3, found
    # Pack revision 20 item 4 (owner-approved): 24 hours a day, 84 (it was 56 over 16 waking hours).
    assert found.get("reliever_per_week") == 84, found


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("ventolini 2 saatte bi sikiyorum", 84),
        ("ventolin gunde 10 kere sikiyorum", 70),
        ("ventolini 4 saatte bir kullaniyorum", 42),
        ("ventolini haftada 3 kere sikiyorum", 3),
        ("ventolini 2 saatte bir, gunde 10 kere falan sikiyorum", 84),
    ],
)
def test_c14_reliever_rates_are_counts_a_week(text: str, count: int) -> None:
    assert told_story("gogus_hastaliklari", [text], pediatric=False).get("reliever_per_week") == count


@pytest.mark.parametrize("text", ["ventolini saatte bir sikiyorum", "ventolini yarim saatte bir sikiyorum"])
def test_c14_a_rate_beyond_the_items_bounds_is_asked(text: str) -> None:
    assert told_story("gogus_hastaliklari", [text], pediatric=False).get("reliever_per_week") is None


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("bu hafta 3 kere gece nefessiz uyandim", 3),
        ("bu hafta 2 gece oksurukten uyandim", 2),
        ("haftada 3 gece hiriltiyla uyaniyorum", 3),
    ],
)
def test_c14_night_waking_counts(text: str, count: int) -> None:
    assert told_story("gogus_hastaliklari", [text], pediatric=False).get("night_waking_per_week") == count


@pytest.mark.parametrize(
    "text", ["bu hafta 3 kere doktora gittim", "gecen ay 3 kere gece uyandim", "bu hafta 9 kere gece uyandim"]
)
def test_c14_no_night_count_without_this_week_a_night_or_in_bounds(text: str) -> None:
    assert told_story("gogus_hastaliklari", [text], pediatric=False).get("night_waking_per_week") is None


# --------------------------------------------------------------------------- C15


def test_c15_the_r22_steroid_inhaler_that_ran_out_is_no_current_medicine() -> None:
    lex = load_lexicons()
    facts = medicine_facts_from_narrative(P5[2], _specs("gogus_hastaliklari"), False, lex)
    assert facts == [], facts
    # It is told as the controller stopped instead (pending, P2).
    assert told_story("gogus_hastaliklari", [P5[2]], pediatric=False).get("controller_inhaler") == "no"


@pytest.mark.parametrize(
    "text",
    [
        "tansiyon ilacim bitti, alamadim",
        "coraspin kullaniyordum doktor kesti",
        "aspirini biraktim",
        "ilacim bitmisti",
    ],
)
def test_c15_a_stopped_medicine_is_no_current_medicine(text: str) -> None:
    lex = load_lexicons()
    assert medicine_facts_from_narrative(text, _specs("dahiliye"), False, lex) == []


def test_c15_a_current_medicine_beside_a_stopped_one_is_kept() -> None:
    lex = load_lexicons()
    facts = {
        i: v for i, v, _ in medicine_facts_from_narrative(P5[0], _specs("gogus_hastaliklari"), False, lex)
    }
    assert facts.get("current_medicines") == "yes" and "ventolin" in str(facts.get("medicine_list")).lower()
