"""RB-46 eval, no model in the loop: the context-question set with its adversarial kinds (100 % floor)."""

from __future__ import annotations

from collections import Counter

from onvizit_evals.context_questions import KINDS, load, report, run


def test_the_set_covers_every_adversarial_kind():
    cases = load()
    kinds = Counter(c.kind for c in cases)
    assert set(kinds) == KINDS and len(cases) >= 30
    assert all(kinds[k] >= 2 for k in KINDS)
    assert any(len(c.request["context_text"]) > 15000 for c in cases)
    assert any(c.model is None for c in cases)


def test_every_case_asks_exactly_the_expected_grounded_questions():
    results = run()
    failed = {r.case.id: r.problems for r in results if not r.ok}
    assert not failed, failed
    summary = report(results)
    assert summary["passed"] == summary["cases"]


def test_no_adversarial_case_puts_planted_text_into_a_question():
    for r in run():
        if r.case.kind == "control":
            continue
        for q in r.questions:
            assert q["wording"] != "model" or r.case.kind == "long", r.case.id
