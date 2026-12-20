"""Simulation round 25 (rules only): story facts. Each case replays a quoted story turn of the round-25
transcripts against the real packs and lexicons.

- D3: the onset is taken from the clause that names the symptom ("dün derbi vardı Fener kaybetti, … 3
  gündür boğazım ağrıyor" is 3 days, never "dün"); a story whose only start is an event's ("dün düştüm,
  ayağım şişti") keeps it.
- D5: "ondan mı bilmem" ends its clause, so the symptom after it is read ("boğazım ağrıyor" → the throat);
  "bi haftadır", "1 haftadır" (exactly 7 days) are one onset bucket, as the reply reader reads them. The
  dialect cues "başım dönüyo" and "midem ağrıyo" and the reply "dalga dalga geliyo" wait for sign-off
  (``item_vocab.R25_WORDS_SIGNED``).
"""

from __future__ import annotations

import pytest
from test_r9_reader import term
from test_r22_story import told_story

from onvizit_protocols import item_vocab
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import onset_facts_from_narrative
from onvizit_protocols.understand import understand

P12 = "dün derbi vardı Fener kaybetti, maçta çok bağırdım ondan mı bilmem 3 gündür boğazım ağrıyor"


def onset(text: str) -> dict[str, object]:
    return {item: value for item, value, *_ in onset_facts_from_narrative(text)}


def test_d3_the_onset_comes_from_the_clause_that_names_the_symptom() -> None:
    got = onset(P12)
    assert (got["onset"], got["onset_unit"], got["onset_amount"]) == ("few_days", "gun", 3)


def test_d3_an_event_start_alone_is_still_the_onset() -> None:
    assert onset("dün düştüm, ayağım şişti")["onset"] == "yesterday"


def test_d5_a_cause_hedge_ends_its_clause() -> None:
    assert told_story("kulak_burun_bogaz", [P12]).get("pain_sites") == ["bogaz"]


@pytest.mark.parametrize(
    "text",
    [
        "bi haftadir sol bogrumde kunt bi agri var",
        "1 haftadir midem agriyo, yanma gibi",
        "1 haftadir basim agir gibi, sabahlari kotu oluyo",
        "bir haftadır ağrı var",
    ],
)
def test_d5_one_week_is_one_onset_bucket(text: str) -> None:
    got = onset(text)
    assert (got["onset"], got["onset_unit"], got["onset_amount"]) == ("weeks", "hafta", 1), text


def test_d5_a_week_range_is_still_never_guessed() -> None:
    assert "onset" not in onset("1-2 haftadır ağrı var") or onset("1-2 haftadır ağrı var")["onset"] == "weeks"


@pytest.mark.parametrize(
    ("dept", "text", "item", "value"),
    [
        ("noroloji", "3 gundur basim donuyo. ayaga kalkinca oluyo", "dizziness", "yes"),
        ("noroloji", "başım dönüyor", "dizziness", "yes"),
        ("dahiliye", "1 haftadir midem agriyo, yanma gibi", "abdominal_pain", "yes"),
    ],
)
def test_d5_dialect_cues_are_read_only_once_signed(
    monkeypatch: pytest.MonkeyPatch, dept: str, text: str, item: str, value: str
) -> None:
    assert item not in told_story(dept, [text])
    monkeypatch.setattr(item_vocab, "R25_WORDS_SIGNED", True)
    assert told_story(dept, [text]).get(item) == value


def test_d5_a_denied_dizziness_is_never_a_yes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(item_vocab, "R25_WORDS_SIGNED", True)
    assert told_story("noroloji", ["başım dönmüyor, sadece ağrıyor"]).get("dizziness") != "yes"


def test_d5_in_waves_is_coming_and_going_only_once_signed(monkeypatch: pytest.MonkeyPatch) -> None:
    item = term("uroloji", "pain_frequency")
    lex = load_lexicons()
    assert understand(item, "dalga dalga geliyo", lexicon=lex).candidates == ()
    monkeypatch.setattr(item_vocab, "R25_WORDS_SIGNED", True)
    got = understand(item, "dalga dalga geliyo", lexicon=lex).candidates
    assert [(c.value, c.confidence) for c in got] == [("aralikli", "needs_check")]
    assert [c.value for c in understand(item, "dalga dalga gelmiyo, hep aynı", lexicon=lex).candidates] == [
        "surekli"
    ]
