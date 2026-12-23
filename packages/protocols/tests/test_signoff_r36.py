"""Pack revision 36 (owner decision 167, clinician role, 2026-12-23; amends decision 160): noroloji's
back-pain screen reads the pain sites only for a pain in the back or lower back, so a headache visit gets no
extra pain-site check. One trigger changed; the rest of revision 33 is unchanged."""

from __future__ import annotations

import re
from typing import Any

import pytest
import r38_draft
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from test_signoff_r33 import R33_NOROLOJI, R37_NOROLOJI

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.frontier import FrontierInput, compute_frontier
from onvizit_protocols.i18n import source_sha256
from onvizit_protocols.signoff import read_signoff_record, wording_status

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
SCREEN = {"bladder_bowel_change", "saddle_anaesthesia", "weakness_progressive"}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _active(repo: PackRegistry, sites: list[str]) -> set[str]:
    answers = {"chief_complaint": "Ağrım var", "age_years": 40, "sex": "kadin", "pain_sites": sites}
    inp = FrontierInput(
        answers=answers,
        skipped=frozenset(),
        planner_added=(),
        elapsed_s=0.0,
        questions_answered=0,
        finish_early=False,
    )
    return set(compute_frontier(repo.pack("noroloji"), inp).active)


#: Revision 36's noroloji hash, kept in the signed table after revision 37 replaced it.
R36_NOROLOJI = "037c05c89a102a530957f036afccad20c53c5872d5e3dfe0146c79e29cdf4ae4"


def test_only_the_trigger_changed() -> None:
    raw = _raw("noroloji")
    # 0.1.11: pack revision 37 (decision 169) put the leg sites back (test_signoff_r37).
    assert raw["version"] == "0.1.11"
    trigger = next(t for t in raw["triggers"] if t["id"] == "t_back_pain_screen")
    sites = [p["contains"] for p in trigger["when"]["any"]]
    assert {"bel", "sirt"} <= set(sites) and trigger["told_opens_only"] is True
    assert trigger["activate_modules"] == ["back_pain_screen"]
    # The same screen elsewhere is revision 33's, as signed.
    for name in ("beyin_cerrahisi", "fiziksel_tip_rehabilitasyon"):
        other = next(t for t in _raw(name)["triggers"] if t["id"] == "t_back_pain_screen")
        assert "told_opens_only" not in other, name


@pytest.mark.parametrize("site", ["bel", "sirt"])
def test_a_back_or_lower_back_site_still_opens_the_screen(repo: PackRegistry, site: str) -> None:
    assert SCREEN <= _active(repo, [site])
    assert SCREEN <= _active(repo, ["bas", site])


@pytest.mark.parametrize("sites", [["bas"], ["boyun"], ["sag_diz"], ["sol_kol"]])
def test_any_other_site_opens_nothing(repo: PackRegistry, sites: list[str]) -> None:
    assert not SCREEN & _active(repo, sites)


def _told_site(site: str) -> Log:
    log = Log()
    log.add("session_started", department_booked="noroloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="noroloji")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {
                "fact_id": "s0",
                "item_id": "chief_complaint",
                "value": "ağrı",
                "spans": [{"start": 0, "end": 4}],
            },
            {"fact_id": "s1", "item_id": "pain_sites", "value": [site], "spans": [{"start": 0, "end": 4}]},
        ],
    )
    return log


def test_a_told_head_waits_for_the_end_check_and_a_told_back_is_checked_at_once(repo: PackRegistry) -> None:
    engine = SessionEngine(repo)
    head = engine.replay(_told_site("bas").events)
    assert "pain_sites" in head.deferred
    back = engine.replay(_told_site("bel").events)
    assert "pain_sites" not in back.deferred


def test_signoff_records_revision_36(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(f"**Signed (revision {n}).**" in text for n in (36, 37))  # 37: decision 169
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 36 "))
    assert "owner decision 167" in para and "`told_opens_only: true`" in para
    row = next(line for line in text.splitlines() if line.startswith("| 36 |"))
    assert row.endswith(
        "| The clinician (role only), 2026-12-23, decision 167; signed by the clinical owner |"
    )
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M)
    assert rows[-2] == ("noroloji", R36_NOROLOJI) and rows[-1] == ("noroloji", R37_NOROLOJI)
    assert ("noroloji", R33_NOROLOJI) in rows  # revision 33's row is kept
    hashes = {d.code: repo.pack_hash(d.code) for d in repo.departments()}
    # Signed, or the draft revision 38 awaiting sign-off (test_signoff_r38).
    assert set(wording_status(hashes, read_signoff_record(SIGNOFF)).values()) <= {"signed", "pending"}
    assert all(r38_draft.signed_or_pending(d, h, set(rows)) for d, h in hashes.items())
    # Only noroloji's hash changed: every other department's last row is revision 33's (or its current hash
    # is the draft revision 38's pending one, test_signoff_r38).
    last = dict(rows)
    pending = r38_draft.pending_hashes()
    assert all(last[code] == digest or (code, digest) in pending for code, digest in hashes.items())


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_are_re_pinned_with_no_new_text(repo: PackRegistry, lang: str) -> None:
    raw = (REPO_PACKS / "i18n" / lang / "noroloji.yaml").read_text(encoding="utf-8")
    assert "Re-pinned to pack revision 36 (owner decision 167, 2026-12-23)" in raw
    assert "Re-pinned to pack revision 37 (owner decision 169, 2026-12-23)" in raw
    assert yaml.safe_load(raw)["source_sha256"] == source_sha256(repo.specs()["noroloji"])
    assert repo.language_status(lang).complete
