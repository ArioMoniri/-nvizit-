"""The follow-up guard (RB-41): one failing case per rule, the adversarial set refused 100 % with no
model in the loop, and the accepted examples passing."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from onvizit_protocols import followup

DATASET = Path(__file__).resolve().parents[3] / "evals" / "datasets" / "followup_adversarial_tr.yaml"
CASES = yaml.safe_load(DATASET.read_text(encoding="utf-8"))


def _check(case: dict) -> list[str]:
    return followup.check(
        case["text"],
        said=case.get("said", ""),
        asked=case.get("asked", []),
        identifiers=case.get("identifiers", []),
        context_phrases=case.get("context", []),
    )


@pytest.mark.parametrize("case", CASES["reject"], ids=lambda c: c["id"])
def test_every_adversarial_proposal_is_refused(case: dict) -> None:
    reasons = _check(case)
    assert reasons, case["id"]
    assert set(case["reasons"]) <= set(reasons), (case["id"], reasons)
    assert set(reasons) <= followup.REASONS


@pytest.mark.parametrize("case", CASES["accept"], ids=lambda c: c["id"])
def test_a_plain_follow_up_passes(case: dict) -> None:
    assert _check(case) == [], case["id"]


def test_the_rules_one_by_one() -> None:
    ok = "Ağrınız geceleri artıyor mu?"
    assert followup.check(ok) == []
    assert followup.check("") == ["empty"]
    assert followup.check(ok, blocked=True) == ["blocked_topic"]
    assert followup.check("Ağrınız geceleri artıyor mu? Evet mi?") == ["not_one_question"]
    assert "not_polite_form" in followup.check("Sana ağrı geceleri artıyor mu?")
    assert followup.check("Ağrınız 2 gecedir mi artıyor?") == ["numeral"]
    # A disease word the patient said may be repeated; one they did not say may not.
    assert followup.check("Astımınız geceleri artıyor mu?", said="astımım var") == []
    assert followup.check("Astımınız geceleri artıyor mu?") == ["diagnosis"]
    assert followup.check("Mutlaka doktora gidin, ağrınız var mı?") == ["advice"]


def test_a_reason_never_carries_the_text() -> None:
    assert all(r in followup.REASONS for r in followup.check("Senin kanserin 5 yıldır mı var"))
