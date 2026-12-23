"""Pack revision 32 (owner decision 140, docs/review/signoff-r31-forms.md P1 to P3): smoking, alcohol and the
fall-risk question asked of every adult, in their signed wording; none of them asked of children."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import r38_draft
import yaml
from conftest import REPO_PACKS
from test_signoff_r33 import CURRENT_VERSIONS as R33_VERSIONS

from onvizit_protocols import PackRegistry
from onvizit_protocols.frontier import FrontierInput, compute_frontier
from onvizit_protocols.i18n import source_sha256

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
ASKED = ("smoking", "alcohol_use", "fall_risk")
SIGNED_TEXT = {
    "smoking": "Sigara içiyor musunuz?",
    "alcohol_use": "Alkol kullanıyor musunuz?",
    "fall_risk": "Bunlardan sizin için geçerli olan var mı? Birden fazlasını seçebilirsiniz.",
}
#: The same items in the history topics the form map fills (muayene-2): never in the children's pack.
SENSITIVE = ("smoking", "smoking_years", "smoking_per_day", "alcohol_use", "fall_risk")


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _adults(repo: PackRegistry) -> list[str]:
    return [d.code for d in repo.departments() if d.code != "pediatri"]


def test_common_carries_revision_32_and_only_p1_to_p3_changed() -> None:
    raw = _raw("common")
    text = (REPO_PACKS / "common.yaml").read_text(encoding="utf-8")
    # Pack revision 33 (decision 160; test_signoff_r33) bumped common again.
    assert raw["version"] == R33_VERSIONS["common"] and "Pack revision 32" in text and "decision 140" in text
    items = {item["id"]: item for item in raw["items"]}
    for item_id in ASKED:
        assert items[item_id]["tier"] == "T1" and "doctor_completes" not in items[item_id], item_id
        assert items[item_id]["text_tr"] == SIGNED_TEXT[item_id], item_id
    # The pack-year details stay as they were.
    assert items["smoking_years"]["doctor_completes"] is True and items["smoking_years"]["tier"] == "T2"


def test_every_adult_department_has_them_as_required_core_questions(repo: PackRegistry) -> None:
    for dept in _adults(repo):
        pack = repo.pack(dept)
        for item_id in ASKED:
            item = pack.items[item_id]
            assert item.tier in ("T0", "T1") and not item.doctor_completes and item.module is None, (
                dept,
                item_id,
            )


@pytest.mark.parametrize("dept", ["dahiliye", "ortopedi", "dermatoloji", "goz_hastaliklari"])
def test_a_non_cardiology_adult_visit_asks_them_even_past_the_time_budget(
    repo: PackRegistry, dept: str
) -> None:
    pack = repo.pack(dept)
    answers = {"chief_complaint": "Başım ağrıyor", "age_years": 40, "sex": "kadin"}
    for elapsed in (0.0, 10_000.0):
        frontier = compute_frontier(
            pack,
            FrontierInput(
                answers=answers,
                skipped=frozenset(),
                planner_added=(),
                elapsed_s=elapsed,
                questions_answered=40,
                finish_early=False,
            ),
        )
        for item_id in ASKED:
            assert item_id in frontier.required_pending, (dept, elapsed, item_id)


def test_no_sensitive_question_is_asked_of_children(repo: PackRegistry) -> None:
    pack = repo.pack("pediatri")
    assert not [item_id for item_id in SENSITIVE if item_id in pack.items]
    assert "common_cocuk" in _raw("pediatri")["includes"] and "common" not in _raw("pediatri")["includes"]
    frontier = compute_frontier(
        pack,
        FrontierInput(
            answers={"chief_complaint": "Ateşi var", "age_years": 15, "sex": "erkek"},
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=0,
            finish_early=False,
        ),
    )
    assert not set(SENSITIVE) & set(frontier.active)
    child = (REPO_PACKS / "common_cocuk.yaml").read_text(encoding="utf-8")
    for word in ("Sigara", "Alkol", "sigara", "alkol", "fall_risk"):
        assert word not in child, word


def test_the_translations_are_re_pinned_with_no_new_text(repo: PackRegistry) -> None:
    want = source_sha256(repo._specs["common"])
    for lang in ("en", "ar", "ru"):
        raw = (REPO_PACKS / "i18n" / lang / "common.yaml").read_text(encoding="utf-8")
        assert f"source_sha256: {want}\n" in raw, lang
        assert "Re-pinned to pack revision 32 (owner decision 140, 2026-12-22)" in raw, lang
        assert repo.language_status(lang).complete, repo.language_status(lang).problems


def test_signoff_records_revision_32(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(f"**Signed (revision {n}).**" in text for n in (32, 33, 36, 37))  # 33: decision 160
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 32 "))
    assert "owner decision 140" in para and "`pediatri` is unchanged" in para
    row = next(line for line in text.splitlines() if line.startswith("| 32 |"))
    assert "decision 140" in row and "`pediatri` unchanged" in row
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    signed = set(re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M))
    for dept in (d.code for d in repo.departments()):
        # or the draft revision 38 awaiting sign-off (test_signoff_r38)
        assert r38_draft.signed_or_pending(dept, repo.pack_hash(dept), signed), dept
    # The revision-30 rows stay as history.
    assert ("dahiliye", "5e0fc07f6699d5df2790976d96cdac94005753242cf1596a95277d071ed674c4") in signed


def test_the_signed_list_and_decision_are_the_owners() -> None:
    root = Path(REPO_PACKS).parents[1]
    draft = (root / "docs" / "review" / "signoff-r31-forms.md").read_text(encoding="utf-8")
    assert "as revision 32" in draft and "owner decisions 140 and 141" in draft
    decisions = (root / "docs" / "handoff" / "owner-decisions.md").read_text(encoding="utf-8")
    assert "140. (owner, 2026-12-22, clinician role) Signed revision 32" in decisions


def test_decision_141_asks_the_three_last_and_outside_the_question_limit(repo: PackRegistry) -> None:
    from onvizit_protocols.frontier import HISTORY_BLOCK, order_last_items

    raw = {row["id"]: row for row in _raw("common")["order_last"]}
    assert raw["ol_habits_fall_risk"]["items"] == list(ASKED)
    assert set(ASKED) <= HISTORY_BLOCK
    for dept in _adults(repo):
        assert set(ASKED) <= order_last_items(repo.pack(dept), {"age_years": 40}), dept
    assert not set(ASKED) & order_last_items(repo.pack("pediatri"), {"age_years": 15})
    # Outside the limit: the department's optional questions keep their room while the three are open.
    frontier = compute_frontier(
        repo.pack("dahiliye"),
        FrontierInput(
            answers={"chief_complaint": "Karnım ağrıyor", "age_years": 40, "sex": "kadin"},
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=0,
            finish_early=False,
        ),
    )
    assert frontier.t2_allowed and not set(frontier.candidates[:1]) & set(ASKED)
    text = SIGNOFF.read_text(encoding="utf-8")
    assert "decisions 140 and 141" in next(line for line in text.splitlines() if line.startswith("| 32 |"))


def test_alcohol_still_counts_among_the_optional_questions_so_none_is_dropped(repo: PackRegistry) -> None:
    """Decision 141, "no question pushed out": alcohol_use left T2 only to be asked of everyone; it keeps its
    place in the T2 coverage target, so noroloji still reaches memory_change after three optional answers
    (the CI case test_interpret R2 memory_change)."""
    from onvizit_protocols.frontier import OPTIONAL_COVERAGE

    assert OPTIONAL_COVERAGE == {"alcohol_use"}
    pack = repo.pack("noroloji")
    answers: dict[str, Any] = {
        "sudden_one_side_weakness": "no",
        "sudden_speech_difficulty": "no",
        "headache_present": "no",
        "onset": "few_days",
        "age_years": 40,
        "severity": 3,
        "sex": "kadin",
        "allergies": "no",
        "current_medicines": "no",
        "seizure": "no",
        "dizziness": "no",
        "vision_change": "no",
        "severity_worst": 4,
        "numbness_tingling": "no",
    }
    frontier = compute_frontier(
        pack,
        FrontierInput(
            answers=answers,
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=len(answers),
            finish_early=False,
        ),
    )
    assert frontier.t2_allowed and "memory_change" in frontier.eligible
