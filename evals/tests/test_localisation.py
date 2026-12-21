"""RB-60 persona evals: every differential path of the localisation drafts, through the real engine."""

from __future__ import annotations

import pytest
from onvizit_evals.localisation import load, run, signed_drafts


@pytest.fixture(scope="module")
def results():
    return run()


def test_every_path_has_a_persona():
    _place, paths = signed_drafts()
    assert {p.id for p in paths.paths} == {p.path for p in load()}


def test_each_path_asks_its_own_questions_after_the_red_flags(results):
    _place, paths = signed_drafts()
    by_id = {p.id: p for p in paths.paths}
    for r in results:
        assert r.picks, (r.persona.id, r.stopped, r.first_asked)
        assert not r.red_left, r.persona.id
        assert all(
            pick in by_id[r.persona.path].ask or any(pick in p.ask for p in paths.paths)
            for _k, pick, _t in r.picks
        )
        assert r.picks[0][1] in by_id[r.persona.path].ask, (r.persona.id, r.picks)


def test_told_questions_are_checked_never_asked_cold(results):
    for r in results:
        for _kind, qid, told in r.picks:
            assert told == (qid in r.persona.told) or not qid.startswith("lq_"), (r.persona.id, qid)


def test_new_questions_stay_within_the_budget(results):
    _place, paths = signed_drafts()
    for r in results:
        assert sum(1 for k, _i, _t in r.picks if k == "question") <= paths.max_new_questions
