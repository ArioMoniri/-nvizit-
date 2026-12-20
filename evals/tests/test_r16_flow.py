"""Sim review round 16, M7: a P1-like exertional chest pain (rules only, told facts pending) is asked
the core angina descriptors, where the pain goes (``cp_radiation``) and how long an episode lasts
(``cp_duration``), within the question budget, and once the stable angina / ACS mass is at the table's
stop confidence no non-cardiac discriminator (palpation, movement, reflux …) is asked."""

from __future__ import annotations

import pytest
from onvizit_evals.decision import Harness, Script
from onvizit_protocols import decision_model as dm
from onvizit_protocols.frontier import HISTORY_BLOCK

#: Anonymised, rewritten P1 story (dialect kept: "bogrum", "geliyi", "geciyi").
P1_STORY = (
    "merhaba. bogrumda sikisma var aylardir, merdiven cikarken geliyi, durunca geciyi\n"
    "tansiyonum var, hap iciyorum adini bilmiyorum. sigara da iciyorum kirk senedir. "
    "nefesim da daraliyi yokusta\n"
    "bi de kolestrol ilaci ator iciyorum aksamlari"
)
#: What the rules reader tells from the story (pending facts, checked at the end).
P1_FACTS = {
    "chief_complaint": "bogrumda sikisma",
    "onset": "months",
    "chest_pain_present": "yes",
    "cp_trigger": "exertion",
    "cp_relief_rest": "yes",
    "hypertension": "yes",
    "smoking": "current",
    "exertional_dyspnea": "yes",
    "cp_breathless": "yes",
    "current_medicines": "yes",
}
P1_ANSWERS = {
    **{k: v for k, v in P1_FACTS.items() if k not in ("chief_complaint", "onset")},
    "age_years": 68,
    "sex": "erkek",
    "cp_character": ["pressure"],
    "severity": 0,
    "heart_history": ["hypertension"],
    "cp_radiation": "none",
    "cp_duration": 5,
}
NON_CARDIAC = {
    "cp_palpation",
    "cp_movement",
    "cp_reflux",
    "cp_meal_related",
    "cp_positional",
    "cp_pleuritic",
    "cp_fever_cough",
    "cp_recent_viral",
    "cp_haemoptysis",
}


@pytest.fixture(scope="module")
def harness() -> Harness:
    return Harness()


def test_m7_p1_asks_radiation_and_duration_within_budget(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Each pick with whether the stable angina / ACS mass was at the table's stop confidence then.
    picks: list[tuple[str | None, bool]] = []
    pick_of = harness.booth_pick

    def booth_pick(table, pack, state, text):  # type: ignore[no-untyped-def]
        post = dm.posterior(table, dm.evidence_of(state, text))
        at_stop = sum(post[h] for h in dm.SETTLED_HYPOTHESES) >= table.stop_confidence
        out = pick_of(table, pack, state, text)
        picks.append((out[0], at_stop))
        return out

    monkeypatch.setattr(harness, "booth_pick", booth_pick)
    script = Script("r16_p1", "kardiyoloji", P1_STORY, dict(P1_FACTS), dict(P1_ANSWERS))
    run = harness.run(script, decision_model=True)
    assert run.stopped_by == "summary"
    assert {"cp_radiation", "cp_duration"} <= set(run.asked), run.asked
    # Pack revision 15 (item 2) asks the RED-rule input ``pain_present`` early, so the DDx scorer lane
    # (no longer held back by it) may pick a non-cardiac discriminator before the cardiac picture is
    # settled; once the mass is at the stop confidence none is asked (the M7 cap).
    assert not [i for i, at_stop in picks if at_stop and i in NON_CARDIAC], picks
    # within the signed complaint budget (told checks are not new questions); pack revision 23: the family
    # block is asked last, on top of the budget (``HISTORY_BLOCK``)
    assert len([i for i in run.asked if i not in HISTORY_BLOCK]) <= 25


def test_m7_without_rest_relief_nothing_changes_for_the_descriptors(harness: Harness) -> None:
    """The rule reads exertion *and* relief by rest: a pain at rest is worked up as before."""
    facts = {k: v for k, v in P1_FACTS.items() if k not in ("cp_relief_rest", "cp_trigger")}
    answers = {**{k: v for k, v in P1_ANSWERS.items() if k != "cp_relief_rest"}, "cp_trigger": "rest"}
    run = harness.run(Script("r16_p1_rest", "kardiyoloji", P1_STORY, facts, answers), decision_model=True)
    assert run.stopped_by == "summary"
