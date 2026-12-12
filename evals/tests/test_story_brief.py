"""Story brief eval (no model): three departments, every language, the staff voice."""

from __future__ import annotations

import re

from onvizit_evals.data import load_story, run_story


def test_story_set_covers_three_departments_and_every_language():
    cases = load_story()
    assert len({c.department for c in cases}) >= 3
    assert all(set(c.expected) == {"tr", "en", "ar", "ru"} and c.expected_staff_tr for c in cases)
    assert len({c.id for c in cases}) == len(cases)


def test_story_briefs_hold():
    failures = {c.id: wrong for c, wrong in run_story() if wrong}
    assert not failures, failures


def test_story_brief_reads_every_free_text_answer_in_the_patients_words():
    """A list answer recorded with entries reads from the entries (their names and the patient's words),
    never from the reply's display text; one without entries reads the reply as it was given."""
    for c in load_story():
        for item_id, value in c.answers.items():
            if item_id in c.lists:
                for entry in c.lists[item_id]:
                    assert entry["name"] in c.expected["tr"] and entry["name"] in c.expected_staff_tr
                assert "Ne için" not in c.expected["tr"], c.id
            elif item_id in {"chief_complaint", "medicine_list", "allergy_list", "chronic_illness_list"}:
                assert value in c.expected["tr"] and value in c.expected_staff_tr, (c.id, item_id)


def test_story_brief_is_a_story_not_a_list():
    """The pinned briefs no longer read "<label>: Evet." / "Hayır." lines (the old list read-back did)."""
    for c in load_story():
        assert re.search(r": (Evet|Hayır)\.", c.before_tr)
        assert not re.search(r": (Evet|Hayır|Bilmiyorum)\.", c.expected["tr"]), c.id
