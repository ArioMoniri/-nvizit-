"""Signed limits of the opening narrative (content/interview/narrative.yaml)."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import REPO_PACKS
from pydantic import ValidationError

from onvizit_protocols.narrative_policy import NarrativePolicy, load_narrative_policy, read_policy_signoff

REPO_POLICY = REPO_PACKS.parent / "interview" / "narrative.yaml"


def test_repo_policy_loads_and_is_awaiting_signoff() -> None:
    policy = load_narrative_policy(REPO_POLICY)
    assert policy.max_turns.value >= 1 and policy.time_cap_s.value >= 1
    assert isinstance(policy.max_turns.value, int) and isinstance(policy.time_cap_s.value, int)
    # New numbers: never signed on anyone's behalf; listed as pending in SIGNOFF.md.
    assert not policy.signed
    status = read_policy_signoff(REPO_POLICY.parent / "SIGNOFF.md")
    assert policy.hash in status.pending and policy.hash not in status.signed


def test_policy_limits_for_the_event() -> None:
    policy = NarrativePolicy.model_validate(
        {
            "max_turns": {"value": 3, "signoff": "requires clinical sign-off"},
            "time_cap_s": {"value": 120, "signoff": {"by": "a", "role": "clinician", "at": "2026-12-10"}},
        }
    )
    assert policy.limits() == {"max_turns": 3, "time_cap_s": 120}
    assert not policy.signed


@pytest.mark.parametrize("bad", [0, -1, 2.5])
def test_policy_rejects_bad_numbers(bad: float, tmp_path: Path) -> None:
    path = tmp_path / "narrative.yaml"
    path.write_text(
        f'max_turns: {{value: {bad}, signoff: "requires clinical sign-off"}}\n'
        'time_cap_s: {value: 60, signoff: "requires clinical sign-off"}\n',
        encoding="utf-8",
    )
    with pytest.raises((ValidationError, ValueError)):
        load_narrative_policy(path)
