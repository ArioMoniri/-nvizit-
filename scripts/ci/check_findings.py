#!/usr/bin/env python3
"""Findings ledger gate: every finding follows the schema, and none closes without a merged regression test.

Reads ``docs/review/findings/*.yaml`` (one file per simulator round) and checks each finding against
``tests/sim/panel/finding.schema.json``. On top of the schema:

- ids are unique across rounds, start with their round id and carry the letter of their severity;
- a ``fixed`` or ``closed`` finding names a regression test that exists in the repository: the file is
  there and it defines that test;
- no file holds an 11-digit number (an identity number never belongs in a finding);
- ``LEDGER.md`` equals what ``--write-ledger`` would write.

Usage: ``python scripts/ci/check_findings.py [--write-ledger]``
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import jsonschema
import yaml

REPO = Path(__file__).resolve().parents[2]
FOLDER = REPO / "docs" / "review" / "findings"
SCHEMA_PATH = REPO / "tests" / "sim" / "panel" / "finding.schema.json"
LETTER = {"Blocker": "B", "Major": "M", "Minor": "m"}
ORDER = {"Blocker": 0, "Major": 1, "Minor": 2}
ROUND_KEYS = {"round", "date", "mode", "booth", "verdict", "findings"}
ELEVEN_DIGITS = re.compile(r"(?<!\d)\d{11}(?!\d)")


def load_rounds(folder: Path) -> list[tuple[Path, dict[str, Any]]]:
    rounds = []
    for path in sorted(folder.glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        rounds.append((path, doc if isinstance(doc, dict) else {}))
    return rounds


def test_exists(reference: str, repo: Path) -> str | None:
    """None when ``path::name`` names a test that is in the repository, else what is wrong."""
    path_text, _, name = reference.partition("::")
    path = repo / path_text
    if not path.is_file():
        return f"regression test file {path_text} does not exist"
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        found = re.search(rf"^\s*(async\s+)?def {re.escape(name)}\b", text, re.MULTILINE)
    else:
        found = name in text
    return None if found else f"{path_text} defines no test named {name}"


def problems(folder: Path = FOLDER, *, repo: Path = REPO, ledger_required: bool = False) -> list[str]:
    validator = jsonschema.Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")))
    found: list[str] = []
    seen: dict[str, str] = {}
    for path, doc in load_rounds(folder):
        name = path.name
        if ELEVEN_DIGITS.search(path.read_text(encoding="utf-8")):
            found.append(f"{name}: holds an 11-digit number")
        if doc.get("round") != path.stem:
            found.append(f"{name}: 'round' must equal the file name")
        extra = set(doc) - ROUND_KEYS
        if extra:
            found.append(f"{name}: unknown key(s) {sorted(extra)}")
        findings = doc.get("findings")
        if not isinstance(findings, list):
            found.append(f"{name}: 'findings' must be a list")
            continue
        for finding in findings:
            if not isinstance(finding, dict):
                found.append(f"{name}: a finding must be a mapping")
                continue
            label = f"{name}: {finding.get('id', '?')}"
            errors = sorted(e.message for e in validator.iter_errors(finding))
            found += [f"{label}: {message}" for message in errors]
            if errors:
                continue
            identity = finding["id"]
            if identity in seen:
                found.append(f"{label}: id used twice (also in {seen[identity]})")
            seen[identity] = name
            if finding["round"] != path.stem or not identity.startswith(path.stem + "-"):
                found.append(f"{label}: id and round must belong to round {path.stem}")
            letter = identity.rsplit("-", 1)[1][0]
            if letter != LETTER[finding["severity"]]:
                found.append(f"{label}: id letter {letter} does not match severity {finding['severity']}")
            cited = finding["evidence"].get("file")
            if cited and not (repo / cited.rsplit(":", 1)[0]).is_file():
                found.append(f"{label}: evidence file {cited.rsplit(':', 1)[0]} does not exist")
            if finding["status"] in {"fixed", "closed"}:
                wrong = test_exists(finding["regression_test"], repo)
                if wrong:
                    found.append(f"{label}: {wrong}")
    if ledger_required:
        target = folder / "LEDGER.md"
        if not target.is_file() or target.read_text(encoding="utf-8") != ledger(folder):
            found.append(
                "LEDGER.md is missing or out of date: run scripts/ci/check_findings.py --write-ledger"
            )
    return found


def ledger(folder: Path = FOLDER) -> str:
    """The ledger: every finding of every round, open ones first. Generated; do not edit by hand."""
    rows = []
    for _path, doc in load_rounds(folder):
        for finding in doc.get("findings") or []:
            if isinstance(finding, dict) and "id" in finding:
                rows.append(finding)
    state = {"open": 0, "fixed": 1, "closed": 2, "rejected": 3}
    rows.sort(key=lambda f: (state.get(f.get("status"), 9), ORDER.get(f.get("severity"), 9), f["id"]))
    counts = {name: sum(1 for f in rows if f.get("status") == name) for name in state}
    lines = [
        "# Findings ledger",
        "",
        "Generated by `scripts/ci/check_findings.py --write-ledger` from the round files in this folder.",
        "A finding is `open` until a fix with a regression test is merged (`fixed`), and `closed` only when",
        "the next round has re-tested it. Do not edit this file by hand.",
        "",
        ", ".join(f"{name} {counts[name]}" for name in state).capitalize() + ".",
        "",
        "| Id | Severity | Kind | Reviewer | Status | Regression test | Merged in | Re-tested in | Title |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for f in rows:
        test = f"`{f['regression_test']}`" if f.get("regression_test") else ""
        cells = [
            f["id"],
            f.get("severity", ""),
            f.get("kind", ""),
            f.get("reviewer", ""),
            f.get("status", ""),
            test,
            f.get("merged_in", ""),
            f.get("retested_in", ""),
            str(f.get("title", "")).replace("|", "/"),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--write-ledger", action="store_true", help="rewrite LEDGER.md, then check")
    parser.add_argument("--folder", type=Path, default=FOLDER)
    args = parser.parse_args(argv)
    if args.write_ledger:
        (args.folder / "LEDGER.md").write_text(ledger(args.folder), encoding="utf-8")
    found = problems(args.folder, ledger_required=True)
    for line in found:
        print(line)
    if found:
        print("check_findings: FAIL")
        return 1
    print(f"check_findings: OK ({len(load_rounds(args.folder))} round file(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
