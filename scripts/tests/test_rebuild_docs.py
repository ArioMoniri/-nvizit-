"""The on-prem rebuild documents: they exist, point to each other, and stay free of pod-specific data.

Run: uv run pytest -q -o addopts="" scripts/tests/test_rebuild_docs.py
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
REBUILD = DOCS / "roadmap" / "onprem-rebuild.md"
CHARTER = DOCS / "roadmap" / "team-charter.md"
PROPS_V1 = DOCS / "contracts" / "safety-properties.md"
PROPS_V2 = DOCS / "contracts" / "safety-properties-v2-draft.md"
NEW_DOCS = (REBUILD, CHARTER, PROPS_V2)

DECISION_MARK = "owner decision 2026-12-19"
STATUSES = ("holds", "changes", "retired")
# Issue keys of the rebuild. RB-25 (red alert desk page) was dropped by the owner and its key is not reused.
ISSUE_KEYS = [f"RB-{n:02d}" for n in range(1, 43) if n != 25] + ["RB-46"]

ROW = re.compile(r"^\|\s*(P\d+)\s*\|\s*([a-z]+)\s*\|(.*)\|\s*$", re.M)
IPV4 = re.compile(r"\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b")
LOOPBACK_EXAMPLE = "http://127.0.0.1:8790/v1/responses"


def _read(path: Path) -> str:
    assert path.is_file(), f"missing {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """Body of the `## <n>. <heading>` section, up to the next second-level heading."""
    m = re.search(rf"^## \d+\. {re.escape(heading)}\s*$", text, re.M)
    assert m, f"section '{heading}' not found"
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


@pytest.mark.parametrize(
    "heading",
    [
        "Goals and non-goals",
        "Owner decisions and the rules they change",
        "Target architecture on the pod",
        "Milestones",
        "Issue list",
        "Test-first strategy",
        "Agent team and review loop",
        "Simulator loop",
    ],
)
def test_rebuild_roadmap_has_every_required_section(heading: str) -> None:
    assert _section(_read(REBUILD), heading).strip()


def test_rebuild_roadmap_states_each_decision_with_one_risk() -> None:
    body = _section(_read(REBUILD), "Owner decisions and the rules they change")
    rows = [line for line in body.splitlines() if re.match(r"^\| D\d+ \|", line)]
    assert len(rows) >= 6, "one table row per rule-changing decision"
    for row in rows:
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        assert len(cells) == 5, row
        assert all(cells), f"empty cell in: {row}"
    assert body.count(DECISION_MARK) >= 1


def test_issue_table_lists_every_key_once_and_drops_the_alert_issue() -> None:
    body = _section(_read(REBUILD), "Issue list")
    table_keys = re.findall(r"^\| (RB-\d+) \|", body, re.M)
    assert table_keys == ISSUE_KEYS
    assert not re.search(r"^\| RB-25 \|", body, re.M)
    assert "RB-25" in body, "the dropped issue is named so nobody rebuilds it"
    table = "\n".join(line for line in body.splitlines() if line.startswith("| RB-"))
    unknown = set(re.findall(r"RB-\d+", table)) - set(ISSUE_KEYS)
    assert not unknown, f"table depends on unknown or dropped keys: {sorted(unknown)}"


@pytest.mark.parametrize("name", ["GOALS.md", "DEFINITION_OF_DONE.md", "ROADMAP.md"])
def test_standing_documents_point_to_the_rebuild(name: str) -> None:
    text = _read(DOCS / name)
    assert "roadmap/onprem-rebuild.md" in text
    assert "superseded" in text.lower()


def test_v2_draft_classifies_every_current_property() -> None:
    current = sorted(set(re.findall(r"^\| (P\d+) \|", _read(PROPS_V1), re.M)), key=lambda p: int(p[1:]))
    assert current == [f"P{n}" for n in range(1, 16)]
    rows = {m.group(1): (m.group(2), m.group(3)) for m in ROW.finditer(_read(PROPS_V2))}
    assert sorted(rows, key=lambda p: int(p[1:])) == current
    for pid, (status, rest) in rows.items():
        assert status in STATUSES, f"{pid}: status '{status}'"
        assert DECISION_MARK in rest, f"{pid}: not marked '{DECISION_MARK}'"
    assert {s for s, _ in rows.values()} == set(STATUSES), "the draft uses all three statuses"


def test_v1_properties_point_to_the_draft_and_are_otherwise_kept() -> None:
    text = _read(PROPS_V1)
    assert "safety-properties-v2-draft.md" in text
    assert "| P15 | Replay equality" in text


@pytest.mark.parametrize(
    "role",
    [
        "Orchestrator",
        "Watchdog",
        "Engineers",
        "Designers",
        "Motion",
        "Transition",
        "Gamification",
        "User testers",
        "Medical officer",
        "Full-stack developers",
        "ML developers",
    ],
)
def test_team_charter_names_every_role(role: str) -> None:
    assert role.lower() in _read(CHARTER).lower()


def test_team_charter_says_what_is_reviewed_and_how_disagreements_end() -> None:
    text = _read(CHARTER)
    assert re.search(r"^## .*[Rr]eview", text, re.M)
    assert re.search(r"^## .*[Dd]isagreement", text, re.M)
    assert "owner" in text.lower()


@pytest.mark.parametrize("path", NEW_DOCS, ids=lambda p: p.name)
def test_new_documents_carry_no_pod_address_or_raw_form(path: Path) -> None:
    text = _read(path)
    for m in IPV4.finditer(text):
        assert m.group(1) == "127", f"non-loopback address in {path.name}: {m.group(0)}"
    assert not re.search(r"\bform\.json\b", text), "the raw examination-form extract is never named"
    assert not re.search(r"\b\d{11}\b", text), "an 11-digit number looks like an identity number"


def test_endpoint_example_is_the_loopback_one() -> None:
    assert LOOPBACK_EXAMPLE in _read(REBUILD)
