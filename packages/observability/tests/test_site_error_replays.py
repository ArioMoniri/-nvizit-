"""Replays of six past site errors (made-up spans in the shape the services record, no patient data): each
surfaced far from its cause, and the trace must name the step it began at and the check that failed there.

The fixtures (tests/fixtures/site_errors/*.json) were recorded with the real tracer and fixed ids; the
services' own tests replay the same errors live (services/api/tests/test_step_trace.py,
services/inference/tests/test_step_trace.py).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from onvizit_obs import origin, steps
from onvizit_obs.verifiers import CHECKS

FIXTURES = sorted((Path(__file__).parent / "fixtures" / "site_errors").glob("*.json"))
#: Where each error surfaced without the tracer (the log line or status someone had to dig back from).
SURFACED = {
    "booth_url_404": "api.route",
    "tts_wrong_adapter": "lane.tts",
    "facts_extracted_rejected": "engine.merge",
    "late_read_safe_error": "engine.story",
    "tts_wire_extra_fields": "call.tts",
    "inference_log_silent": "log.write",
}


def _load(path: Path) -> tuple[dict, list[steps.SpanRecord]]:
    doc = json.loads(path.read_text())
    spans = [steps.SpanRecord.from_dict(s) for s in doc["spans"]]
    assert all(s is not None for s in spans), path.name
    return doc, [s for s in spans if s is not None]


def test_all_six_errors_have_a_fixture() -> None:
    assert {p.stem for p in FIXTURES} == set(SURFACED)


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_replay_names_the_origin_step(path: Path) -> None:
    doc, spans = _load(path)
    ex = origin.explain(spans[0].trace_id, spans)
    assert ex.origin_step == doc["expected_origin_step"]
    assert ex.origin is not None and ex.origin.check == doc["expected_check"]
    assert doc["expected_check"] in CHECKS
    assert ex.chain[-1] is ex.origin and ex.chain[0].step in ("api.route", doc["expected_origin_step"])
    text = origin.text(ex)
    assert (
        f"origin: {doc['expected_origin_step']}" in text
        and f"first failing check: {doc['expected_check']}" in text
    )
    # Every later error of the trace links back (directly or through the step it came from).
    by_id = {s.span_id: s for s in spans}
    for later in ex.downstream:
        seen, node = set(), later
        while node is not ex.origin and node.links and node.span_id not in seen:
            seen.add(node.span_id)
            node = by_id.get(node.links[0], ex.origin)
        assert node is ex.origin or later.check, (later.step, later.links)


def test_the_origin_is_not_where_the_error_surfaced() -> None:
    moved = 0
    for path in FIXTURES:
        doc, spans = _load(path)
        if SURFACED[path.stem] != doc["expected_origin_step"]:
            moved += 1
            assert any(s.step == SURFACED[path.stem] for s in spans) or path.stem == "booth_url_404"
    assert moved >= 4, "most of the six began somewhere other than where they showed"


def test_replays_group_into_one_group_each() -> None:
    origins = []
    for path in FIXTURES:
        _, spans = _load(path)
        origins += [s for s in spans if s.origin]
    groups = origin.group(origins)
    assert len(groups) == len(FIXTURES)
    assert {g["origin_step"] for g in groups} == {
        json.loads(p.read_text())["expected_origin_step"] for p in FIXTURES
    }
    twice = origin.group(origins + origins)
    assert all(g["count"] == 2 for g in twice)
