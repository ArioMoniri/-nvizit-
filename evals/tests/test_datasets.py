from __future__ import annotations

from collections import Counter

import pytest
from onvizit_evals.data import (
    FixtureError,
    load_catalogues,
    load_extraction,
    load_ranker,
    load_summary,
    split,
)

from onvizit_inference.lanes.extract import normalise_value
from onvizit_inference.lanes.summarise import SummaryFact, template_summary, validate_sentences

DEPARTMENTS = {"kardiyoloji", "dahiliye", "noroloji", "gogus_hastaliklari", "ortopedi", "genel"}


def test_extraction_set_size_and_coverage():
    cases = load_extraction()
    assert len(cases) >= 60
    assert len({c.id for c in cases}) == len(cases)
    per_dept = Counter(c.department for c in cases)
    assert set(per_dept) == DEPARTMENTS and min(per_dept.values()) >= 10
    tags = Counter(t for c in cases for t in c.tags)
    assert tags["negation"] >= 8
    assert sum(v for k, v in tags.items() if k.startswith("hedge")) >= 4
    assert sum(v for k, v in tags.items() if k.startswith("numbers")) >= 8
    assert tags["typo"] >= 5 and tags["colloquial"] >= 6
    assert any(not c.expected for c in cases)
    values = [f.value for c in cases for f in c.expected]
    assert values.count("no") >= 15 and values.count("unknown") >= 5


def test_every_gold_fact_is_valid_against_its_catalogue():
    catalogues = load_catalogues()
    assert set(catalogues) == DEPARTMENTS
    for case in load_extraction():
        items = {i.item_id: i for i in catalogues[case.department]}
        for fact in case.expected:
            assert fact.item_id in items, (case.id, fact.item_id)
            assert case.text[fact.start : fact.end] == fact.quote
            assert normalise_value(items[fact.item_id], fact.value) is not None, (
                case.id,
                fact.item_id,
                fact.value,
            )
        assert len({f.item_id for f in case.expected}) == len(case.expected), case.id


def test_ranker_and_summary_sets():
    catalogues = load_catalogues()
    ranker = load_ranker()
    assert len(ranker) >= 15
    for case in ranker:
        ids = {i.item_id for i in catalogues[case.department]}
        assert set(case.eligible) <= ids and set(case.acceptable) <= set(case.eligible), case.id
        assert not set(case.context.get("answered", {})) & set(case.eligible), case.id
    for case in load_summary():
        facts = [SummaryFact(**f) for f in case.facts]
        # The deterministic template must always pass the validator line by line.
        for f in facts:
            line = f"{f.label_tr}: {f.value_tr}."
            assert validate_sentences([{"item_ids": [f.item_id], "text": line}], facts) == [], (case.id, line)
        assert template_summary(facts)


def test_bad_fixture_is_rejected(tmp_path):
    path = tmp_path / "x.yaml"
    path.write_text(
        "cases:\n"
        '  - {id: a, department: genel, text: "abc",\n'
        '     expected: [{item_id: fever, value: "yes", quote: "zzz"}]}\n'
    )
    with pytest.raises(FixtureError):
        load_extraction(path)


def test_split_is_deterministic_and_disjoint():
    ids = [c.id for c in load_extraction()]
    a = split(ids)
    assert a == split(ids)
    train, val = a
    assert not train & val and train | val == set(ids)
    assert 0.25 < len(val) / len(ids) < 0.55
