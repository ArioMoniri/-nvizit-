"""The findings schema and the ledger check: a finding closes only when it names a merged regression test."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
SCHEMA = json.loads((REPO / "tests/sim/panel/finding.schema.json").read_text(encoding="utf-8"))
SCRIPT = REPO / "scripts/ci/check_findings.py"

spec = importlib.util.spec_from_file_location("check_findings", SCRIPT)
assert spec and spec.loader
check_findings = importlib.util.module_from_spec(spec)
sys.modules["check_findings"] = check_findings
spec.loader.exec_module(check_findings)


def finding(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "f2-r1-M1",
        "round": "f2-r1",
        "reviewer": "ml_reviewer",
        "severity": "Major",
        "kind": "harness",
        "title": "The stand-in answers in a shape the contract does not show",
        "evidence": {"file": "tools/devtools/README.md:1"},
        "needs_owner_signoff": False,
        "proposed_fix": "Align the stand-in with the contract.",
        "status": "open",
    }
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def errors(doc: dict[str, Any]) -> list[str]:
    return [e.message for e in jsonschema.Draft202012Validator(SCHEMA).iter_errors(doc)]


def test_schema_is_a_valid_schema_and_accepts_an_open_finding() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert errors(finding()) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"severity": "Critical"},
        {"reviewer": "challenger"},
        {"kind": "triage"},
        {"evidence": {}},
        {"evidence": {"log": "persona without an event"}},
        {"id": "M1"},
        {"proposed_fix": None},
        {"status": "done"},
    ],
)
def test_schema_refuses(changes: dict[str, Any]) -> None:
    assert errors(finding(**changes))


def test_a_closed_finding_needs_a_regression_test_and_where_it_merged() -> None:
    assert errors(finding(status="closed"))
    assert errors(finding(status="closed", regression_test="tests/sim/tests/test_sim_checks.py::test_x"))
    closed = finding(
        status="closed",
        regression_test="tests/sim/tests/test_sim_checks.py::test_the_oracle_is_the_signed_rule_set",
        merged_in="#201",
        retested_in="f2-r2",
    )
    assert errors(closed) == []


def write_round(tmp_path: Path, findings: list[dict[str, Any]], name: str = "f2-r1") -> Path:
    folder = tmp_path / "docs/review/findings"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.yaml").write_text(
        yaml.safe_dump({"round": name, "findings": findings}, allow_unicode=True), encoding="utf-8"
    )
    return folder


def test_checker_accepts_open_findings_and_refuses_a_closure_without_a_real_test(tmp_path: Path) -> None:
    folder = write_round(tmp_path, [finding()])
    assert check_findings.problems(folder, repo=REPO) == []

    closed = finding(
        status="closed",
        regression_test="tests/sim/tests/test_sim_checks.py::test_no_such_test",
        merged_in="#201",
        retested_in="f2-r2",
    )
    folder = write_round(tmp_path, [closed])
    assert any("test_no_such_test" in p for p in check_findings.problems(folder, repo=REPO))

    closed["regression_test"] = "tests/sim/tests/no_such_file.py::test_x"
    folder = write_round(tmp_path, [closed])
    assert any("no_such_file.py" in p for p in check_findings.problems(folder, repo=REPO))

    closed["regression_test"] = "tests/sim/tests/test_sim_checks.py::test_the_oracle_is_the_signed_rule_set"
    folder = write_round(tmp_path, [closed])
    assert check_findings.problems(folder, repo=REPO) == []


def test_checker_refuses_duplicate_ids_wrong_round_and_identity_numbers(tmp_path: Path) -> None:
    folder = write_round(tmp_path, [finding(), finding()])
    assert any("twice" in p for p in check_findings.problems(folder, repo=REPO))

    folder = write_round(tmp_path, [finding(id="f2-r9-M1")])
    assert any("round" in p for p in check_findings.problems(folder, repo=REPO))

    folder = write_round(tmp_path, [finding(evidence={"file": "no/such/file.py:3"})])
    assert any("does not exist" in p for p in check_findings.problems(folder, repo=REPO))

    digits = "".join(str(n % 10) for n in range(1, 12))
    folder = write_round(tmp_path, [finding(title=f"number {digits} in a title")])
    assert any("11-digit" in p for p in check_findings.problems(folder, repo=REPO))


def test_ledger_lists_every_finding_and_must_be_current(tmp_path: Path) -> None:
    folder = write_round(tmp_path, [finding(), finding(id="f2-r1-m2", severity="Minor")])
    text = check_findings.ledger(folder)
    assert "f2-r1-M1" in text and "f2-r1-m2" in text and "| open |" in text
    assert any("LEDGER.md" in p for p in check_findings.problems(folder, repo=REPO, ledger_required=True))
    (folder / "LEDGER.md").write_text(text, encoding="utf-8")
    assert check_findings.problems(folder, repo=REPO, ledger_required=True) == []


def test_the_committed_findings_and_ledger_pass() -> None:
    done = subprocess.run(  # noqa: S603 - our own script, fixed arguments
        [sys.executable, str(SCRIPT)], cwd=REPO, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stdout + done.stderr
