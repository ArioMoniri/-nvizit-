"""Active prompt versions after the 2026-12-10 eval round, and rollback to the previous ones."""

from __future__ import annotations

import pytest
from onvizit_inference import prompts

ACTIVE = {"extraction": 3, "ranker": 2, "summary": 2, "note": 2}
PREVIOUS = {"extraction": 2, "ranker": 1, "summary": 1, "note": 1}


@pytest.fixture(autouse=True)
def _no_pins(monkeypatch):
    for lane in ACTIVE:
        monkeypatch.delenv(f"ONVIZIT_PROMPT_{lane.upper()}", raising=False)


@pytest.mark.parametrize(("lane", "version"), ACTIVE.items())
def test_newest_version_is_active(lane, version):
    assert prompts.load_prompt(lane).version == version


@pytest.mark.parametrize(("lane", "version"), PREVIOUS.items())
def test_previous_version_stays_available_for_rollback(lane, version, monkeypatch):
    monkeypatch.setenv(f"ONVIZIT_PROMPT_{lane.upper()}", f"v{version}")
    p = prompts.load_prompt(lane)
    assert p.version == version and p.tag.startswith(f"{lane}.v{version}:")


def test_extraction_v3_states_the_precision_rules():
    text = prompts.load_prompt("extraction").text
    for phrase in (
        "Hastanın söylemediği bir değeri asla",  # unchanged invented-value rule
        "Soru, varsayım ve koşul cümleleri bilgi değildir",
        "Başka birinin şikâyeti hastanın değildir",
        "pediatri",
        "Döküntü, kaşıntı, kızarıklık alerji değildir",
        "Kusma",
        'genel "Ağrı" maddesi',
        "Ana şikâyet",
        "hiç bahsetmediği maddeyi yazma",
    ):
        assert phrase in text, phrase


def test_ranker_v2_reasons_over_a_hidden_differential():
    text = prompts.load_prompt("ranker").text
    for phrase in (
        '"hypotheses"',
        '"discriminates"',
        '"pick"',
        "tehlikeli bir hipotezi doğrulayan veya dışlayan",
        "Daha önce cevaplanmış ya da sorulmuş bir soruyu seçme",
        "hastaya, özete ya da aciliyet kararına hiçbir zaman ulaşmaz",
        "eforla artma ve sol kola yayılma, sigaradan önce",
    ):
        assert phrase in text, phrase


def test_summary_v2_asks_for_cross_references_and_natural_unknowns():
    text = prompts.load_prompt("summary").text
    assert "item_ids" in text
    assert "Ateşiniz olup olmadığını bilmediğinizi belirttiniz." in text
