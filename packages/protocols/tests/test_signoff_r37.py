"""Pack revision 37 (owner decision 169, clinician role, 2026-12-23; amends decision 167): noroloji's
back-pain screen opens on a right or left leg pain again, besides the back and lower back; a told head site
still waits for the end check (``told_opens_only``)."""

from __future__ import annotations

import re

import pytest
import yaml
from conftest import REPO_PACKS
from test_signoff_r36 import R37_NOROLOJI, SCREEN, _active, _told_site
from test_signoff_r38 import R38_HASHES

from onvizit_protocols import PackRegistry, SessionEngine

SIGNOFF = REPO_PACKS / "SIGNOFF.md"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def test_the_trigger_reads_the_back_and_the_legs() -> None:
    raw = yaml.safe_load((REPO_PACKS / "noroloji.yaml").read_text(encoding="utf-8"))
    assert raw["version"] == "0.1.11"
    trigger = next(t for t in raw["triggers"] if t["id"] == "t_back_pain_screen")
    assert [p["contains"] for p in trigger["when"]["any"]] == ["bel", "sirt", "sag_bacak", "sol_bacak"]
    assert trigger["told_opens_only"] is True


@pytest.mark.parametrize("sites", [["sag_bacak"], ["sol_bacak"], ["bas", "sol_bacak"], ["bel"], ["sirt"]])
def test_a_leg_or_back_site_opens_the_screen(repo: PackRegistry, sites: list[str]) -> None:
    assert SCREEN <= _active(repo, sites)


@pytest.mark.parametrize("sites", [["bas"], ["boyun"], ["sag_diz"]])
def test_a_head_site_opens_nothing(repo: PackRegistry, sites: list[str]) -> None:
    assert not SCREEN & _active(repo, sites)


def test_a_told_head_still_waits_and_a_told_leg_is_checked_at_once(repo: PackRegistry) -> None:
    engine = SessionEngine(repo)
    assert "pain_sites" in engine.replay(_told_site("bas").events).deferred
    assert "pain_sites" not in engine.replay(_told_site("sag_bacak").events).deferred


def test_signoff_records_revision_37(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text for n in (37, 38, 39, 40, 41)
    )  # 38: decision 201; 39: 195
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 37 "))
    assert "owner decision 169" in para and "`told_opens_only: true` stays" in para
    row = next(line for line in text.splitlines() if line.startswith("| 37 |"))
    assert row.endswith(
        "| The clinician (role only), 2026-12-23, decision 169; signed by the clinical owner |"
    )
    # Revision 37's noroloji row is followed by revision 38's, the current hash (decision 201;
    # test_signoff_r38).
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M)
    # Revision 41 (owner decision 214; test_signoff_r41) added the current row after revision 38's.
    noro = [h for code, h in rows if code == "noroloji"]
    at = noro.index(R37_NOROLOJI)
    assert noro[at + 1] == R38_HASHES["noroloji"] and noro[-1] == repo.pack_hash("noroloji")
    assert len(noro) - at in (2, 3)
