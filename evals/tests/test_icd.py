"""ICD council eval (no model): scripted seats over the synthetic tables in knowledge/codes."""

from __future__ import annotations

import json

from onvizit_evals.icd import SYSTEMS, fixture_runtime, load_icd, run_scripted, stored


def test_the_set_covers_what_a_careless_model_does():
    cases = load_icd()
    tags = {t for c in cases for t in c.tags}
    assert len(cases) >= 10
    assert {"invented", "title", "diagnosis", "denied", "context", "told", "category", "side"} <= tags
    assert {"gate", "unavailable", "verify", "pair", "stated", "unpaired"} <= tags


def test_every_expected_code_of_the_set_is_in_the_tables():
    tables = fixture_runtime().usable()
    for case in load_icd():
        for system in SYSTEMS:
            for code in case.expected[system]:
                assert tables.lookup(system, code) is not None, (case.id, code)


def test_every_stored_code_is_in_the_tables_with_the_table_title():
    """The done-when of the lane: 100 % of the stored codes exist in the tables."""
    results = run_scripted()
    stored_codes = sum(len(stored(block, s)) for _, block, _, _ in results for s in SYSTEMS)
    assert stored_codes >= 15
    assert [s["id"] for _, _, s, _ in results if not s["in_table"]] == []


def test_the_council_stores_exactly_what_each_case_allows():
    wrong = {
        s["id"]: s
        for _, _, s, _ in run_scripted()
        if not s["status_ok"] or s["missing"] or s["extra"] or s["forbidden"] or s["wrong"]
    }
    assert wrong == {}


def test_forbidden_codes_appear_nowhere_not_even_in_the_audit_block():
    for case, block, _, _ in run_scripted():
        stored_or_verified = {t["code"] for t in block.get("council", {}).get("tally", []) if t["verified"]}
        text = json.dumps(block.get("items", []), ensure_ascii=False)
        for code in case.forbidden:
            assert f'"{code}"' not in text and code not in stored_or_verified, (case.id, code)


def test_a_case_that_must_not_reach_the_model_makes_no_call():
    for case, block, _, calls in run_scripted():
        if not case.model_calls:
            assert calls == 0 and block["items"] == [], case.id
        elif case.status == "ok":
            assert calls >= 3, case.id


def test_every_item_is_marked_a_suggestion_and_carries_no_score():
    for _, block, _, _ in run_scripted():
        assert block["kind"] == "suggestion"
        text = json.dumps(block)
        assert all(word not in text for word in ("confidence", "score", "band"))
