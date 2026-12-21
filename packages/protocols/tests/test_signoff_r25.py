"""Clinical sign-off revision 25 (owner decision 117, 2026-12-21, clinician role; sim review r27 N11): the
uncontrolled-colic YELLOW rule ``y_uncontrolled_colic`` and its staff line ``d_uncontrolled_colic`` (uroloji)
also read a 0-10 pain score of 8 or more (``pain_score``). Escalation only: no rule was lowered or removed,
no other signed content changed, no patient-facing text changed (no clip)."""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.staff_lines import staff_lines_tr
from onvizit_protocols.triage import evaluate

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
SECTION = "## Packs — revision 25"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-21"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-19"}
COLIC_LINE = "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
#: The renal-colic persona's confirmed answers (sim review r27 P4, personas25.py "renal-colic-yellow"):
#: "sağ böğrüm dalga dalga ağrıyor", "midem bulanıyo bi kere kustum", the current severity "bilmiyorum"
#: (a harness artefact), the 0-10 pain score 9; the worst severity not asked.
PERSONA = {
    "pain_present": "yes",
    "pain_sites": ["sag_yan"],
    "uro_nausea": "yes",
    "severity": "unknown",
    "pain_score": 9,
    "kidney_stone_history": "yes",
    "fever_present": "no",
}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _fires(repo: PackRegistry, answers: dict[str, Any]) -> tuple[str, set[str]]:
    result = evaluate(repo.pack("uroloji"), answers)
    return result.level, set(result.rules_fired)


def _lines(repo: PackRegistry, answers: dict[str, Any]) -> list[str]:
    return staff_lines_tr(repo.pack("uroloji"), {k: {"value": v} for k, v in answers.items()})


def test_the_renal_colic_persona_is_yellow_with_the_colic_line(repo: PackRegistry) -> None:
    level, fired = _fires(repo, PERSONA)
    assert level == "YELLOW" and "y_uncontrolled_colic" in fired, fired
    assert COLIC_LINE in _lines(repo, PERSONA)


@pytest.mark.parametrize("score", [8, 9, 10])
def test_a_pain_score_of_8_or_more_with_nausea_fires_the_rule(repo: PackRegistry, score: int) -> None:
    answers = {"pain_score": score, "uro_nausea": "yes"}
    assert "y_uncontrolled_colic" in _fires(repo, answers)[1]
    # The staff line keeps its flank premise (revision 21, N3).
    assert COLIC_LINE not in _lines(repo, answers)
    assert COLIC_LINE in _lines(repo, {**answers, "pain_sites": ["sol_yan"]})


@pytest.mark.parametrize(
    "answers",
    [
        {"pain_score": 7, "uro_nausea": "yes", "pain_sites": ["sag_yan"]},
        {"pain_score": 9, "uro_nausea": "no", "pain_sites": ["sag_yan"]},
        {"pain_score": 9, "pain_sites": ["sag_yan"]},
        {"pain_score": "unknown", "uro_nausea": "yes", "pain_sites": ["sag_yan"]},
    ],
)
def test_not_without_both(repo: PackRegistry, answers: dict[str, Any]) -> None:
    assert "y_uncontrolled_colic" not in _fires(repo, answers)[1]
    assert COLIC_LINE not in _lines(repo, answers)


def test_the_rule_and_the_line_read_the_same_four_severities(repo: PackRegistry) -> None:
    pack = repo.pack("uroloji")
    rule = next(r for r in pack.yellow_rules if r.id == "y_uncontrolled_colic")
    line = next(r for r in pack.staff_lines if r.id == "d_uncontrolled_colic")
    for when in (rule.when, line.when):
        severities = when.all_[0]
        assert [(p.item, p.gte.value) for p in severities.any_] == [
            ("severity_peak", 8),
            ("severity_worst", 8),
            ("severity", 8),
            ("pain_score", 8),
        ]


def test_the_two_new_numbers_are_signed_by_role() -> None:
    def marks(node: Any) -> list[dict[str, Any]]:
        if isinstance(node, dict):
            if set(node) == {"value", "signoff"}:
                return [node] if node["signoff"].get("at") == "2026-12-21" else []
            return [m for v in node.values() for m in marks(v)]
        if isinstance(node, list):
            return [m for v in node for m in marks(v)]
        return []

    for path in sorted(REPO_PACKS.glob("*.yaml")):
        found = marks(yaml.safe_load(path.read_text(encoding="utf-8")))
        if path.stem == "uroloji":
            assert found == [{"value": 8, "signoff": NUMBER_SIGNOFF}] * 2
        else:
            assert not found, path.stem


def test_uroloji_carries_its_revision_25_version_translations_and_record(repo: PackRegistry) -> None:
    raw = (REPO_PACKS / "uroloji.yaml").read_text(encoding="utf-8")
    assert yaml.safe_load(raw)["version"] == "0.1.11" and "Pack revision 25" in raw
    text = SIGNOFF.read_text(encoding="utf-8")
    assert SECTION in text and "| 25 |" in text
    assert repo.pack_hash("uroloji") in text
    for lang in ("en", "ar", "ru"):
        doc = yaml.safe_load((REPO_PACKS / "i18n" / lang / "uroloji.yaml").read_text(encoding="utf-8"))
        assert doc["draft"] is False and doc["signoff"] == ROLE
        status = repo.language_status(lang)
        assert status.complete and status.reviewed, status.problems
    assert [p.stem for p in sorted(REPO_PACKS.glob("*.yaml")) if "Pack revision 25" in p.read_text("utf-8")] == [
        "uroloji"
    ]
