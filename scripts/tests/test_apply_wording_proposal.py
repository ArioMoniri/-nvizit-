"""scripts/apply_wording_proposal.py: dry run by default, exact in-place edits, pending sign-off on apply."""

from __future__ import annotations

import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
import yaml
from onvizit_protocols import PackRegistry
from onvizit_protocols.signoff import read_signoff_record, wording_status

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "apply_wording_proposal.py"
_spec = importlib.util.spec_from_file_location("apply_wording_proposal", SCRIPT)
assert _spec and _spec.loader
awp = importlib.util.module_from_spec(_spec)
sys.modules["apply_wording_proposal"] = awp
_spec.loader.exec_module(awp)

# Same patient-copy rules as packages/protocols/tests/test_content_packs.py.
FORBIDDEN = re.compile(
    r"\b(teşhis|tanı(nız|sı)?|tedavi|reçete|ilacınızı (alın|bırakın)"
    r"|hastalığınız var(dır)?\.|siz(de)? .* hastalığı var)\b",
    re.I,
)
INFORMAL = re.compile(r"\b(sen|senin|sana|musun|misin|mısın|müsün)\b", re.I)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A copy of the parts of the repository the script reads and writes."""
    root = tmp_path / "repo"
    shutil.copytree(ROOT / "content" / "packs", root / "content" / "packs")
    (root / "docs" / "review").mkdir(parents=True)
    shutil.copy(ROOT / awp.REVIEW_DOC, root / awp.REVIEW_DOC)
    return root


def write_proposal(path: Path, entries: list[dict]) -> Path:
    path.write_text(yaml.safe_dump({"entries": entries}, allow_unicode=True), encoding="utf-8")
    return path


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


SEVERITY = {
    "pack": "common",
    "item": "severity",
    "field": "text_tr",
    "current": "Şu anda ne kadar şiddetli? 0 hiç yok, 10 ise dayanılmaz demek.",
    "proposed": "Şikâyetiniz şu anda ne kadar şiddetli? Sıfır hiç yok, on ise dayanılmaz demek.",
}


# ------------------------------------------------------------------------- the shipped proposal
def test_shipped_proposal_matches_the_signed_packs_and_the_rules():
    entries = awp.load_proposal(awp.DEFAULT_PROPOSAL)
    assert len(entries) > 100
    docs = {
        p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in (ROOT / "content/packs").glob("*.yaml")
    }
    for e in entries:
        mapping, key = awp.target(docs[e.pack], e)
        assert mapping[key] == e.current, f"{e.where}: proposal is stale"
        assert e.proposed != e.current, e.where
        assert awp.wording_problems(e) == [], e.where
        assert not FORBIDDEN.search(e.proposed), e.where
        assert not INFORMAL.search(e.proposed), e.where
        assert e.risk in {"none", "low", "review"}, e.where


def test_shipped_proposal_keeps_every_red_flag_a_yes_no_with_its_safety_opening():
    raw = yaml.safe_load(awp.DEFAULT_PROPOSAL.read_text(encoding="utf-8"))
    for e in raw["entries"]:
        if e["field"] == "red_script":
            assert e["proposed"].startswith(awp.RED_OPENING)
        if e.get("red_flag") and e["field"] in {"text_tr", "clarify"}:
            assert e["proposed"].count("?") == 1, e  # still one yes/no question
    # The booth phrases are proposed only: the script never reads them.
    assert {p["id"] for p in raw["phrases"]} and "phrases" not in awp.Entry.__dataclass_fields__


def test_dry_run_of_the_shipped_proposal_compiles_and_writes_nothing(repo: Path):
    before = snapshot(repo)
    report = awp.run(repo, awp.DEFAULT_PROPOSAL)
    assert snapshot(repo) == before
    assert report.revision == 6
    # A common-pack change reaches every department; none of the new hashes is signed.
    assert set(report.pending) == set(report.hashes) and len(report.hashes) == 26
    assert "en/common.yaml" in report.stale_translations


def test_apply_of_the_shipped_proposal_leaves_the_packs_pending_re_signoff(repo: Path):
    report = awp.run(repo, awp.DEFAULT_PROPOSAL, apply=True)
    packs = repo / "content" / "packs"
    registry = PackRegistry.load(packs)
    hashes = {d.code: registry.pack_hash(d.code) for d in registry.departments()}
    assert hashes == report.hashes
    record = read_signoff_record(packs / "SIGNOFF.md")
    assert set(wording_status(hashes, record).values()) == {"pending"}
    signoff = (packs / "SIGNOFF.md").read_text(encoding="utf-8")
    assert "| 6 | " in signoff and "**pending, not signed** |" in signoff
    assert "**Pending re-signoff (revision 6).**" in signoff
    assert awp.PENDING_MARK in (repo / awp.REVIEW_DOC).read_text(encoding="utf-8")
    common = (packs / "common.yaml").read_text(encoding="utf-8")
    assert common.startswith("# Shared core questions")  # comments kept
    assert 'version: "0.1.1"' in common
    kardiyoloji = yaml.safe_load((packs / "kardiyoloji.yaml").read_text(encoding="utf-8"))
    item = next(i for i in kardiyoloji["items"] if i["id"] == "cp_rest_20min")
    assert item["text_tr"] == "Göğüs ağrınız dinlenirken başlayıp yirmi dakikadan uzun sürdü mü?"
    assert item["red_flag"] is True and item["kind"] == "yes_no"
    # Applying twice is refused: the current texts no longer match.
    with pytest.raises(awp.ProposalError, match="stale"):
        awp.run(repo, awp.DEFAULT_PROPOSAL, apply=True)


# ------------------------------------------------------------------------------- small cases
def test_apply_changes_only_the_addressed_string(repo: Path, tmp_path: Path):
    proposal = write_proposal(tmp_path / "p.yaml", [SEVERITY])
    path = repo / "content/packs/common.yaml"
    old = path.read_text(encoding="utf-8")
    awp.run(repo, proposal, apply=True)
    new = path.read_text(encoding="utf-8")
    changed = [(a, b) for a, b in zip(old.splitlines(), new.splitlines(), strict=True) if a != b]
    assert changed == [
        ('version: "0.1.0"', 'version: "0.1.1"'),
        (f'    text_tr: "{SEVERITY["current"]}"', f'    text_tr: "{SEVERITY["proposed"]}"'),
    ]
    # Departments built without common (pediatri) keep their signed hash.
    record = read_signoff_record(repo / "content/packs/SIGNOFF.md")
    assert "pediatri" not in record.pending and "kardiyoloji" in record.pending


def test_repeated_text_is_found_by_its_anchor(repo: Path, tmp_path: Path):
    # "Diğer" is an option of pain_sites and of pain_qualities; "Bilmiyorum" of both blood-group items.
    entries = [
        {"pack": "common", "item": "pain_qualities", "field": "option:diger", "current": "Diğer",
         "proposed": "Başka türlü"},
        {"pack": "common", "item": "father_blood_group", "field": "option:bilmiyorum",
         "current": "Bilmiyorum", "proposed": "Hiç bilmiyorum"},
        {"pack": "kardiyoloji", "item": "YELLOW", "field": "triage_text",
         "current": "Çok teşekkür ederiz, hepsi bu kadar. Lütfen sıranızı bekleyin, sizi çağıracağız.",
         "proposed": "Teşekkür ederiz. Lütfen sıranızı bekleyin."},
    ]  # fmt: skip
    awp.run(repo, write_proposal(tmp_path / "p.yaml", entries), apply=True)
    common = yaml.safe_load((repo / "content/packs/common.yaml").read_text(encoding="utf-8"))
    items = {i["id"]: i for i in common["items"]}
    opts = {k: {o["code"]: o["text_tr"] for o in items[k]["options"]} for k in items if "options" in items[k]}
    assert opts["pain_sites"]["diger"] == "Diğer" and opts["pain_qualities"]["diger"] == "Başka türlü"
    assert opts["blood_group"]["bilmiyorum"] == "Bilmiyorum"
    assert opts["father_blood_group"]["bilmiyorum"] == "Hiç bilmiyorum"
    triage = yaml.safe_load((repo / "content/packs/kardiyoloji.yaml").read_text(encoding="utf-8"))[
        "triage_texts"
    ]
    assert triage["GREEN"] != triage["YELLOW"] == "Teşekkür ederiz. Lütfen sıranızı bekleyin."


def test_stale_or_unknown_targets_are_refused(repo: Path, tmp_path: Path):
    before = snapshot(repo)
    cases = [
        ({**SEVERITY, "current": "Eski metin"}, "stale"),
        ({**SEVERITY, "item": "no_such_item"}, "not found"),
        ({**SEVERITY, "pack": "no_such_pack"}, "unknown packs"),
        ({**SEVERITY, "field": "options"}, "unknown field"),
    ]
    for entry, message in cases:
        with pytest.raises(awp.ProposalError, match=message):
            awp.run(repo, write_proposal(tmp_path / "p.yaml", [entry]), apply=True)
    with pytest.raises(awp.ProposalError, match="twice"):
        awp.run(repo, write_proposal(tmp_path / "p.yaml", [SEVERITY, SEVERITY]))
    assert snapshot(repo) == before


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"proposed": "Şu anda 0 ile 10 arasında ne kadar şiddetli?"}, "digits"),
        ({"proposed": "Ne kadar şiddetli? Çok mu?"}, "more than one question"),
        ({"proposed": "Ne kadar şiddetli (sıfır ile on)?"}, "parentheses"),
        ({"proposed": 'Ne kadar "şiddetli"?'}, "quote"),
        ({"field": "red_script", "item": "s_red_bleeding", "proposed": "Lütfen bekleyin."}, "must start"),
    ],
)
def test_unsafe_wording_is_refused_before_anything_runs(repo: Path, tmp_path: Path, change, message):
    with pytest.raises(awp.ProposalError, match=message):
        awp.run(repo, write_proposal(tmp_path / "p.yaml", [{**SEVERITY, **change}]), apply=True)


def test_rejected_and_review_entries_can_be_left_out(repo: Path, tmp_path: Path):
    entries = [{**SEVERITY, "status": "rejected"}, {**SEVERITY, "item": "age_years", "risk": "review"}]
    report = awp.run(repo, write_proposal(tmp_path / "p.yaml", entries), skip_review=True)
    assert report.changed == {} and len(report.skipped) == 2


def test_signoff_update_replaces_older_pending_rows_and_keeps_the_prose():
    text = (ROOT / "content/packs/SIGNOFF.md").read_text(encoding="utf-8")
    first = awp.update_signoff(text, {"genel": "a" * 64, "noroloji": "b" * 64}, 6, "Change")
    again = awp.update_signoff(first, {"genel": "c" * 64}, 6, "Change")
    record = read_signoff_record_from_text(again)
    assert record.pending == {"genel": frozenset({"c" * 64}), "noroloji": frozenset({"b" * 64})}
    assert again.count("| 6 | Change | **pending, not signed** |") == 1
    assert again.count("**Pending re-signoff (revision 6).**") == 1
    assert "Never add a signature on someone's behalf." in again and "\nNone.\n" not in again
    assert record.signed == read_signoff_record(ROOT / "content/packs/SIGNOFF.md").signed
    assert awp.next_revision(again) == 7


def read_signoff_record_from_text(text: str):
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "SIGNOFF.md"
        path.write_text(text, encoding="utf-8")
        return read_signoff_record(path)


def test_main_is_a_dry_run_by_default(repo: Path, tmp_path: Path, capsys):
    before = snapshot(repo)
    proposal = write_proposal(tmp_path / "p.yaml", [SEVERITY])
    assert awp.main(["--root", str(repo), "--proposal", str(proposal)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("DRY RUN") and "common.yaml: 1 text(s)" in out
    assert snapshot(repo) == before
    assert awp.main(["--root", str(repo), "--proposal", str(proposal), "--apply"]) == 0
    assert capsys.readouterr().out.startswith("APPLIED")
    assert snapshot(repo) != before
    bad = write_proposal(tmp_path / "bad.yaml", [{**SEVERITY, "current": "Eski"}])
    assert awp.main(["--root", str(repo), "--proposal", str(bad)]) == 1
    (tmp_path / "empty.yaml").write_text("entries: nope\n", encoding="utf-8")
    assert awp.main(["--root", str(repo), "--proposal", str(tmp_path / "empty.yaml")]) == 1
