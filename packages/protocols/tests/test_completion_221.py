"""Owner decision 221 (2026-12-26, as amended): unanswered items empty, one completion status, always filled.

The status (complete / ended_early / abandoned) is one row on the staff card and one field of the query
answer; the per-item ids are machine data, never rendered. Both the decision-221 block and RB-63's
``incomplete`` block are read.
"""

from __future__ import annotations

import copy

import pytest
from test_previsit import SHA, WRITTEN, run

from onvizit_protocols import completion, previsit, previsit_html


@pytest.mark.parametrize(
    ("block", "row", "want"),
    [
        ({"status": "complete"}, "complete", "complete"),
        ({"status": "ended_early", "reason": "finish_early"}, "incomplete", "ended_early"),
        ({"status": "abandoned", "reason": "timeout"}, "incomplete", "abandoned"),
        ({"status": "incomplete", "reason": "finish_early"}, "incomplete", "ended_early"),
        ({"status": "incomplete", "reason": "abandoned"}, "incomplete", "abandoned"),
        ({"status": "incomplete", "reason": "timeout"}, "incomplete", "abandoned"),
        ({"status": "incomplete"}, "incomplete", "abandoned"),
        (None, "complete", "complete"),
        (None, None, "complete"),
        (None, "incomplete", "abandoned"),
    ],
)
def test_the_status_is_always_one_of_three(block, row, want) -> None:
    extras = {} if block is None else {"completion": block}
    assert completion.status_of(extras, row) == want


def _content(block):
    out = run()
    content = previsit.content(out.build, pack=out.pack, language="tr", written_at=WRITTEN, completion=block)
    return out, content


def test_a_complete_visit_with_its_lists_is_valid_and_shows_one_plain_row_and_no_item() -> None:
    block = {
        "status": "complete",
        "presented_unanswered": [],
        "not_reached": [],
        "skipped_by_patient": [],
        "not_asked_by_design": ["pregnancy"],
        "covered_by": {"chest_pain_character": "chest_pain"},
    }
    out, content = _content(block)
    assert not [p for p in previsit.problems(content, out.map) if p.code == "bad_completion"]
    html = previsit_html.render(content, out.map, content_sha256=SHA)
    assert '<p class="cmp" data-completion="complete">Tamamlanma durumu: Tamamlandı</p>' in html
    for never in ("pregnancy", "chest_pain_character", "Sorulmadı", "Tamamlanmadı"):
        assert never not in html, never


def test_an_ended_early_visit_with_an_unanswered_red_flag_shows_only_the_status() -> None:
    block = {
        "status": "ended_early",
        "reason": "finish_early",
        "presented_unanswered": ["chest_pain_exertion"],
        "not_reached": ["syncope", "dyspnea"],
    }
    out, content = _content(block)
    assert not [p for p in previsit.problems(content, out.map) if p.code == "bad_completion"]
    html = previsit_html.render(content, out.map, content_sha256=SHA)
    assert 'data-completion="ended_early">Tamamlanma durumu: Erken bitirildi</p>' in html
    for never in ("chest_pain_exertion", "syncope", "dyspnea", "Yanıtlanmadı"):
        assert never not in html, never


@pytest.mark.parametrize(
    "broken",
    [
        {"status": "complete", "reason": "timeout"},
        {"status": "done"},
        {"status": "abandoned", "reason": "tired"},
        {"status": "abandoned", "not_reached": "syncope"},
        {"status": "abandoned", "not_reached": ["syncope", "syncope"]},
        {"status": "abandoned", "covered_by": {"a": ""}},
        {"reason": "timeout"},
    ],
)
def test_a_broken_block_is_a_problem(broken) -> None:
    out, content = _content({"status": "complete"})
    bad = copy.deepcopy(content)
    bad["_onvizit"]["completion"] = broken
    assert "bad_completion" in [p.code for p in previsit.problems(bad, out.map)], broken
