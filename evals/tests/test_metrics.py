from __future__ import annotations

from onvizit_evals.data import GoldFact
from onvizit_evals.metrics import PRF, item_counts, percentile, score_extraction, score_ranker, span_counts
from onvizit_inference.lanes.catalogue import CatalogueItem

CAT = [
    CatalogueItem(item_id="a", kind="yes_no"),
    CatalogueItem(item_id="b", kind="number"),
    CatalogueItem(item_id="c", kind="free_text"),
    CatalogueItem(item_id="d", kind="multi_choice"),
]
KINDS = {i.item_id: i.kind for i in CAT}
GOLD = [
    GoldFact("a", "no", "x", 0, 5),
    GoldFact("b", 14, "y", 10, 20),
    GoldFact("c", "baş ağrısı", "z", 30, 40),
]


def fact(item_id, value, start, end):
    return {"item_id": item_id, "value": value, "spans": [{"start": start, "end": end}]}


def test_item_counts_values_and_duplicates():
    pred = [
        fact("a", "no", 0, 5),
        fact("b", 14.0, 10, 20),
        fact("c", "anything", 30, 40),
        fact("a", "no", 0, 5),
    ]
    assert item_counts(GOLD, pred, KINDS) == (3, 1, 0)
    assert item_counts(GOLD, [fact("a", "yes", 0, 5), fact("b", "x", 0, 1)], KINDS) == (0, 2, 3)
    assert item_counts([GoldFact("d", "p,q", "", 0, 1)], [fact("d", ["q", "p"], 0, 1)], KINDS) == (1, 0, 0)


def test_span_exact_and_overlap():
    pred = [fact("a", "no", 0, 5), fact("b", 14, 12, 18), fact("c", "x", 50, 60)]
    assert span_counts(GOLD, pred, exact=True) == (1, 2, 2)
    assert span_counts(GOLD, pred, exact=False) == (2, 1, 1)


def test_prf_edges_and_percentiles():
    assert PRF.from_counts(0, 0, 0).f1 == 1.0
    assert PRF.from_counts(0, 1, 1).f1 == 0.0
    assert percentile([], 50) == 0.0
    assert percentile([10, 20, 30, 40], 50) == 20 and percentile([10, 20, 30, 40], 95) == 40


def test_score_extraction_and_ranker():
    score = score_extraction(
        [(GOLD, [fact("a", "no", 0, 5)], True, 100.0), ([], [fact("a", "yes", 0, 1)], False, 300.0)],
        {"x": CAT},
    )
    d = score.as_dict()
    assert d["n"] == 2 and d["invalid_rate"] == 0.5
    assert d["item"]["tp"] == 1 and d["item"]["fp"] == 1 and d["item"]["fn"] == 2
    assert d["latency_p95_ms"] == 300.0
    r = score_ranker([(("a",), "a", 10.0), (("a",), "b", 20.0), (("a",), None, 900.0)])
    assert r["accuracy"] == 0.3333 and r["invalid_or_timeout_rate"] == 0.3333
    assert score_ranker([])["accuracy"] == 0.0


def test_ranker_informative_rate_keeps_top1_and_counts_the_wider_set():
    rows = [
        (("a",), "a", 1.0, ("a", "b")),
        (("a",), "b", 1.0, ("a", "b")),
        (("a",), "c", 1.0, ("a", "b")),
        (("a",), None, 1.0, ("a", "b")),
    ]
    r = score_ranker(rows)
    assert r["accuracy"] == 0.25 and r["informative_rate"] == 0.5
    # Without an informative set it equals top-1.
    assert score_ranker([(("a",), "a", 1.0), (("a",), "b", 1.0)])["informative_rate"] == 0.5


def test_score_normalise_counts_words_cases_and_kept_text():
    from onvizit_evals.metrics import score_normalise

    r = score_normalise(
        [
            ("a", "basim agriyo", "başım ağrıyor", "başım ağrıyor"),
            ("b", "ates var", "ateş var", "ates var"),
            ("c", "bisey", "bir şey", "bisey"),
            ("d", "ok", "ok", "ok"),
            ("e", "su", "su", "şu"),
        ]
    )
    assert r["n"] == 5 and r["words"] == 8
    assert r["word_accuracy"] == 0.5  # a: 2, b: 1, c: 0 (word count differs), d: 1, e: 0
    assert r["exact"] == 0.4 and r["kept"] == 0.5 and r["wrong"] == ["b", "c", "e"]
    empty = {"n": 0, "words": 0, "word_accuracy": 0.0, "exact": 0.0, "kept": 1.0, "wrong": []}
    assert score_normalise([]) == empty


# --- the speech round trip: numbers are not errors of hearing ----------------------------------------


def test_transcript_wer_reads_numbers_both_ways():
    from onvizit_evals.metrics import transcript_wer

    misses = [
        ("Ağrınızı sıfır ile on arasında puanlar mısınız?", "Ağrınızı 0 ile 10 arasında puanlar mısınız?"),
        ("Ağrım yedi.", "ağrım 7"),
        ("Ateşim otuz dokuz derece.", "Ateşim 39 derece."),
    ]
    for said, heard in misses:
        assert transcript_wer(said, heard) == 0.0
        assert transcript_wer(said, heard, numbers=False) > 0.0
    # A real error still counts: a word heard wrong, and a number heard wrong.
    assert transcript_wer("Ateşim otuz dokuz derece.", "Ateşim 38 derece.") == 0.3333
    assert transcript_wer("başım ağrıyor", "başım ağır") == 0.5
    assert transcript_wer("", "") == 0.0
