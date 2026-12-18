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

from onvizit_protocols.decision_model import alert_cues, load_tables, match_alerts, match_cues
from onvizit_protocols.narrative_fill import alert_fact_from_narrative, proxy_story

DECISION_DIR = REPO_PACKS.parent / "decision"
TABLES = load_tables(DECISION_DIR)


def story_alert(dept: str, text: str, item_id: str, pediatric: bool | None = None) -> Any:
    """As the API reads a story turn for a red flag the table's alerts name."""
    if pediatric is None:
        pediatric = proxy_story(text)
    return alert_fact_from_narrative(text, item_id, alert_cues(TABLES[dept], item_id), pediatric)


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
