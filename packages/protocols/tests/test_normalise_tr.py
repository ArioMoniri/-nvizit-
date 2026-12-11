"""normalise_tr: deterministic deasciification and spoken → written Turkish, for display only."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from onvizit_protocols.answer_support import fold
from onvizit_protocols.normalise_tr import LEXICON_FILE, build_lexicon, normalise_tr


def _repo() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "evals" / "datasets" / "normalise_tr.yaml").is_file():
            return parent
    raise FileNotFoundError("evals/datasets/normalise_tr.yaml not found")


REPO = _repo()
DATASET = REPO / "evals" / "datasets" / "normalise_tr.yaml"
TABLE = yaml.safe_load(DATASET.read_text(encoding="utf-8"))["cases"]


def test_the_table_has_at_least_60_rows_with_negative_rows():
    assert len(TABLE) >= 60
    assert sum(c["text"] == c["expected"] for c in TABLE) >= 15
    assert len({c["id"] for c in TABLE}) == len(TABLE)


@pytest.mark.parametrize("case", TABLE, ids=[c["id"] for c in TABLE])
def test_table(case):
    assert normalise_tr(case["text"]) == case["expected"]


def test_word_accuracy_on_the_table():
    right = total = 0
    for case in TABLE:
        got, want = normalise_tr(case["text"]).split(), case["expected"].split()
        total += len(want)
        right += sum(g == w for g, w in zip(got, want, strict=False)) if len(got) == len(want) else 0
    assert right / total >= 0.95


@pytest.mark.parametrize("case", TABLE, ids=[c["id"] for c in TABLE])
def test_idempotent_and_meaning_preserving(case):
    once = normalise_tr(case["text"])
    assert normalise_tr(once) == once
    # The value-vs-quote check is diacritic-insensitive: the normalised value shares a word with the quote.
    # nt-70: the Karadeniz "boğrum" is written "göğsüm" (sim review r3 M5), no word in common.
    assert any(w in fold(case["text"]) for w in fold(once).split()) or case["id"] in {
        "nt-44",
        "nt-59",
        "nt-70",
    }


@pytest.mark.parametrize(
    "text",
    ["", "   ", "123", "3 gün 4 saat", "38,5 ateş", "?", "hayır", "yok", "değil", "olmadı", "ağrımıyor"],
)
def test_numbers_and_negations_never_change(text):
    out = normalise_tr(text)
    assert [t for t in out.split() if any(c.isdigit() for c in t)] == [
        t for t in text.split() if any(c.isdigit() for c in t)
    ]
    assert out == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("agrimiyor", "ağrımıyor"),
        ("hic agrim yok", "hiç ağrım yok"),
        ("ates olmadi", "ateş olmadı"),
        ("degil", "değil"),
        ("kusmadim", "kusmadım"),
    ],
)
def test_negations_are_kept(text, expected):
    assert normalise_tr(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("gelcem", "geleceğim"),
        ("gidicem", "gideceğim"),
        ("yapcaz", "yapacağız"),
        ("olcak", "olacak"),
        ("gelcen", "geleceksin"),
        ("beklicem", "bekleyeceğim"),
        ("geliyolar", "geliyorlar"),
        ("geliyodu", "geliyordu"),
        ("napiyosun", "ne yapıyorsun"),
        ("noldu", "ne oldu"),
        ("varmi", "var mı"),
        ("geliyo mu", "geliyor mu"),
        ("iyi mi", "iyi mi"),
        ("gözüm mu", "gözüm mü"),
        ("uc gundur", "üç gündür"),
        ("uc", "uc"),
    ],
)
def test_spoken_forms(text, expected):
    assert normalise_tr(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "radyo",
        "mayo",
        "enfeksiyon",
        "pozisyon",
        "kocam",
        "alcak",
        "Ankara'dan",
        "3'ten beri",
        "covid19",
        "The pain started yesterday",
    ],
)
def test_lookalikes_stay(text):
    assert normalise_tr(text) == text


def test_punctuation_and_spacing_are_kept():
    assert normalise_tr("  basim agriyo,  ates var! ") == "  başım ağrıyor,  ateş var! "


def test_the_lexicon_comes_from_the_signed_text():
    built = build_lexicon(REPO)
    assert {"başım", "ağrıyor", "göğüs", "ateş"} & set(built)
    assert len(built) >= 400 and built == sorted(set(built))
    committed = LEXICON_FILE.read_text(encoding="utf-8").split()
    assert committed == sorted(set(committed)) and len(committed) >= 400
    assert build_lexicon(REPO / "missing") == []


# Sim review r2 m3: dialect words are mapped or left as typed, never given a wrong vowel.
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("nefesum", "nefesum"),
        ("dedum", "dedim"),
        ("sikisiyi", "sıkışıyor"),
        ("geciyi", "geçiyor"),
        ("iceyrum", "içiyorum"),
        ("bilmeyrum", "bilmiyorum"),
        ("olmadum", "olmadım"),
        ("tip", "tip"),
        ("bu tip agri", "bu tip ağrı"),
        ("tip fakultesi", "tıp fakultesi"),
        ("gozum", "gözüm"),  # rounding kept: still restored
        ("kolum agriyo", "kolum ağrıyor"),
    ],
)
def test_dialect_forms_are_mapped_or_left_as_typed(text, expected):
    assert normalise_tr(text) == expected
