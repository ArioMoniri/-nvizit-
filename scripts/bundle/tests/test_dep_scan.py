"""The kit's dependency scan (scripts/bundle/dep_scan.py, issue #401): findings, policy, allowlist, report.

The scanners' answers are canned here (the shapes of ``osv-scanner --format json`` and
``pnpm audit --prod --json``); the build runs the real tools.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

BUNDLE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("dep_scan", BUNDLE / "dep_scan.py")
assert spec is not None and spec.loader is not None
dep_scan = importlib.util.module_from_spec(spec)
sys.modules["dep_scan"] = dep_scan
spec.loader.exec_module(dep_scan)

TODAY = dt.date(2026, 12, 23)

OSV = {
    "results": [
        {
            "source": {"path": "/build/machine/requirements.txt", "type": "lockfile"},
            "packages": [
                {
                    "package": {"name": "Jinja2", "version": "2.10", "ecosystem": "PyPI"},
                    "vulnerabilities": [
                        {
                            "id": "GHSA-q2x7-8rv6-6q7h",
                            "aliases": ["CVE-2024-56201"],
                            "affected": [
                                {
                                    "package": {"name": "jinja2", "ecosystem": "PyPI"},
                                    "ranges": [
                                        {
                                            "type": "ECOSYSTEM",
                                            "events": [{"introduced": "0"}, {"fixed": "3.1.5"}],
                                        },
                                        {
                                            "type": "GIT",
                                            "repo": "https://example.invalid/x",
                                            "events": [{"fixed": "abc"}],
                                        },
                                    ],
                                }
                            ],
                        },
                        {
                            "id": "PYSEC-2019-217",
                            "aliases": ["CVE-2019-10906"],
                            "affected": [
                                {
                                    "package": {"name": "jinja2", "ecosystem": "PyPI"},
                                    "ranges": [
                                        {
                                            "type": "ECOSYSTEM",
                                            "events": [{"introduced": "0"}, {"fixed": "2.10.1"}],
                                        }
                                    ],
                                }
                            ],
                        },
                        {
                            "id": "GHSA-nofx-0000-0000",
                            "database_specific": {"severity": "CRITICAL"},
                            "affected": [
                                {
                                    "package": {"name": "jinja2", "ecosystem": "PyPI"},
                                    "ranges": [{"type": "ECOSYSTEM", "events": [{"introduced": "0"}]}],
                                }
                            ],
                        },
                        {
                            "id": "GHSA-low0-0000-0000",
                            "affected": [
                                {
                                    "package": {"name": "jinja2", "ecosystem": "PyPI"},
                                    "ranges": [
                                        {
                                            "type": "ECOSYSTEM",
                                            "events": [{"introduced": "0"}, {"fixed": "2.11"}],
                                        }
                                    ],
                                }
                            ],
                        },
                    ],
                    "groups": [
                        {
                            "ids": ["GHSA-q2x7-8rv6-6q7h"],
                            "aliases": ["CVE-2024-56201", "GHSA-q2x7-8rv6-6q7h"],
                            "max_severity": "8.8",
                        },
                        {
                            "ids": ["PYSEC-2019-217"],
                            "aliases": ["CVE-2019-10906", "PYSEC-2019-217"],
                            "max_severity": "9.8",
                        },
                        {"ids": ["GHSA-nofx-0000-0000"], "aliases": [], "max_severity": ""},
                        {"ids": ["GHSA-low0-0000-0000"], "aliases": [], "max_severity": "3.1"},
                    ],
                }
            ],
        }
    ],
}

AUDIT = {
    "advisories": {
        "1": {
            "id": 1,
            "module_name": "next",
            "severity": "high",
            "patched_versions": ">=15.5.9",
            "vulnerable_versions": "<15.5.9",
            "github_advisory_id": "GHSA-next-0000-0001",
            "cves": ["CVE-2026-1"],
            "findings": [{"version": "15.5.0", "paths": ["apps__patient-web>next"]}],
        },
        "2": {
            "id": 2,
            "module_name": "left-pad",
            "severity": "critical",
            "patched_versions": "<0.0.0",
            "github_advisory_id": "GHSA-lpad-0000-0002",
            "findings": [{"version": "1.0.0", "paths": ["x"]}],
        },
        "3": {
            "id": 3,
            "module_name": "tiny",
            "severity": "moderate",
            "patched_versions": ">=2.0.0",
            "github_advisory_id": "GHSA-tiny-0000-0003",
            "findings": [{"version": "1.0.0", "paths": ["y"]}],
        },
    },
    "metadata": {"dependencies": 124},
}


def allowlist(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "allow.toml"
    path.write_text(body, encoding="utf-8")
    return path


def test_python_findings_take_the_highest_score_and_the_ecosystem_s_fixed_versions() -> None:
    found = {f["id"]: f for f in dep_scan.python_findings(OSV)}
    assert found["GHSA-q2x7-8rv6-6q7h"] == {
        "ecosystem": "PyPI",
        "package": "jinja2",
        "version": "2.10",
        "id": "GHSA-q2x7-8rv6-6q7h",
        "aliases": ["CVE-2024-56201", "GHSA-q2x7-8rv6-6q7h"],
        "severity": "high",
        "score": 8.8,
        "fixed_versions": ["3.1.5"],
        "fix_available": True,
    }
    assert found["PYSEC-2019-217"]["severity"] == "critical"
    # No score: the advisory's own word; no fixed event: no fix.
    assert (found["GHSA-nofx-0000-0000"]["severity"], found["GHSA-nofx-0000-0000"]["fix_available"]) == (
        "critical",
        False,
    )
    assert found["GHSA-low0-0000-0000"]["severity"] == "low"


def test_npm_findings_from_pnpm_audit() -> None:
    found = {f["package"]: f for f in dep_scan.npm_findings(AUDIT)}
    assert found["next"]["severity"] == "high" and found["next"]["fixed_versions"] == [">=15.5.9"]
    assert found["next"]["aliases"] == ["CVE-2026-1", "GHSA-next-0000-0001"]
    assert found["left-pad"]["fix_available"] is False
    assert found["tiny"]["severity"] == "medium"
    with pytest.raises(dep_scan.ScanError):
        dep_scan.npm_findings({"error": {"code": "ERR_PNPM_AUDIT_BAD_RESPONSE"}})


def test_critical_or_high_with_a_fix_blocks_unless_accepted(tmp_path: Path) -> None:
    accepted = dep_scan.load_allowlist(
        allowlist(
            tmp_path,
            """
[[accepted]]
id = "CVE-2024-56201"
package = "Jinja2"
ecosystem = "PyPI"
reason = "the sandboxed environment is never used by the kit"
expires = 2027-02-01

[[accepted]]
id = "GHSA-next-0000-0001"
package = "next"
ecosystem = "npm"
reason = "the upgrade waits for the static export check"
expires = 2026-12-01

[[accepted]]
id = "GHSA-gone-0000-0000"
package = "gone"
ecosystem = "npm"
reason = "a finding that no longer exists in the lockfile"
expires = 2027-01-01
""",
        ),
        TODAY,
    )
    judged = dep_scan.judge(dep_scan.python_findings(OSV) + dep_scan.npm_findings(AUDIT), accepted)
    status = {(f["package"], f["id"]): f["status"] for f in judged}
    assert status == {
        ("jinja2", "GHSA-q2x7-8rv6-6q7h"): "accepted",  # matched by its alias
        ("jinja2", "PYSEC-2019-217"): "blocking",
        ("jinja2", "GHSA-nofx-0000-0000"): "reported",  # critical, but no fix exists
        ("jinja2", "GHSA-low0-0000-0000"): "reported",
        ("next", "GHSA-next-0000-0001"): "blocking",  # its entry has expired
        ("left-pad", "GHSA-lpad-0000-0002"): "reported",
        ("tiny", "GHSA-tiny-0000-0003"): "reported",
    }
    by_id = {f["id"]: f for f in judged}
    assert by_id["GHSA-q2x7-8rv6-6q7h"]["reason"].startswith("the sandboxed")
    assert by_id["GHSA-next-0000-0001"]["allowlist"] == "expired 2026-12-01"
    doc = dep_scan.report(judged, accepted, {"python": {"packages": 1}}, {"osv-scanner": "2.2.2"})
    assert doc["status"] == "fail" and doc["counts"] == {"blocking": 2, "accepted": 1, "reported": 4}
    assert [e["used"] for e in doc["allowlist"]] == [True, True, False]
    text = dep_scan.summary(doc)
    assert "blocking  critical PyPI jinja2 2.10 PYSEC-2019-217 -> 2.10.1" in text
    assert "gone GHSA-gone-0000-0000 matched nothing" in text and "expired 2026-12-01" in text
    # The report names packages and advisories only: no path, no host of the scanned machine.
    dumped = json.dumps(doc)
    assert "/build/machine" not in dumped and "example.invalid" not in dumped and "apps__" not in dumped


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ('id = "CVE-2024-1"\npackage = "x"\necosystem = "PyPI"\nexpires = 2027-01-01', "missing reason"),
        (
            'id = "CVE-2024-1"\npackage = "x"\necosystem = "PyPI"\nreason = "because it is fine here ok"',
            "missing expires",
        ),
        (
            'id = "CVE-2024-1"\npackage = "x"\necosystem = "PyPI"\nreason = "because"\nexpires = 2027-01-01',
            "20 characters",
        ),
        (
            'id = "CVE-2024-1"\npackage = "x"\necosystem = "PyPI"\nreason = "because it is fine here ok"\n'
            "expires = 2028-06-01",
            "366 days",
        ),
        (
            'id = "CVE-2024-1"\npackage = "x"\necosystem = "PyPI"\nreason = "because it is fine here ok"\n'
            'expires = "2027-01-01"',
            "is a date",
        ),
        (
            'id = "CVE-2024-1"\npackage = "x"\necosystem = "Maven"\nreason = "because it is fine here ok"\n'
            "expires = 2027-01-01",
            "ecosystem",
        ),
    ],
)
def test_an_allowlist_entry_needs_its_reason_and_a_near_expiry(
    tmp_path: Path, entry: str, message: str
) -> None:
    with pytest.raises(dep_scan.ScanError, match=message):
        dep_scan.load_allowlist(allowlist(tmp_path, f"[[accepted]]\n{entry}\n"), TODAY)


def test_the_shipped_allowlist_is_valid() -> None:
    entries = dep_scan.load_allowlist(BUNDLE / "dep-scan-allowlist.toml", dt.datetime.now(dt.UTC).date())
    assert all(not e["expired"] for e in entries)


def test_the_kit_s_requirements_leave_our_own_wheels_out(tmp_path: Path) -> None:
    req = tmp_path / "requirements.txt"
    req.write_text(
        "onvizit-api==0.1.0 --hash=sha256:aa\nalembic==1.20.1 --hash=sha256:bb\n"
        "idna==3.10 \\\n    --hash=sha256:cc\n# comment\n",
        encoding="utf-8",
    )
    assert dep_scan.kit_requirements(req) == [("alembic", "1.20.1"), ("idna", "3.10")]


def _fake_tool(tmp_path: Path, name: str, output: dict, code: int) -> str:
    out = tmp_path / f"{name}.json"
    out.write_text(json.dumps(output), encoding="utf-8")
    tool = tmp_path / name
    script = f'case "$1" in --version) echo "{name} version: 9.9.9";; *) cat "{out}"; exit {code};; esac'
    tool.write_text(f"#!/bin/sh\n{script}\n")
    tool.chmod(0o755)
    return str(tool)


def test_run_writes_the_report_and_fails_the_build_on_a_blocking_finding(tmp_path: Path, capsys) -> None:
    req = tmp_path / "requirements.txt"
    req.write_text("jinja2==2.10 --hash=sha256:aa\n", encoding="utf-8")
    osv = _fake_tool(tmp_path, "osv-scanner", OSV, 1)
    clean = {"advisories": {}, "metadata": {"dependencies": 3}}
    pnpm = _fake_tool(tmp_path, "pnpm", clean, 0)
    report = tmp_path / "kit" / "DEPENDENCY-SCAN.json"
    args = [
        "run",
        "--requirements",
        str(req),
        "--repo",
        str(tmp_path),
        "--allowlist",
        str(tmp_path / "none.toml"),
        "--report",
        str(report),
        "--osv-scanner",
        osv,
        "--pnpm",
        pnpm,
    ]
    assert dep_scan.main(args) == 1
    doc = json.loads(report.read_text())
    assert doc["status"] == "fail" and doc["tools"] == {"osv-scanner": "9.9.9", "pnpm": "9.9.9"}
    assert doc["scopes"]["python"]["packages"] == 1 and doc["scopes"]["npm"]["packages"] == 3
    assert "blocking" in capsys.readouterr().out
    # Clean answers: the build goes on.
    assert (
        dep_scan.main(
            [*args[:-4], "--osv-scanner", _fake_tool(tmp_path, "osv2", {"results": []}, 0), "--pnpm", pnpm]
        )
        == 0
    )
    assert json.loads(report.read_text())["status"] == "pass"
    # A scanner that is missing or fails is no scan: the build stops (exit 2), the report is not faked.
    assert dep_scan.main([*args[:-4], "--osv-scanner", str(tmp_path / "missing"), "--pnpm", pnpm]) == 2
    broken = _fake_tool(tmp_path, "osv3", {}, 127)
    assert dep_scan.main([*args[:-4], "--osv-scanner", broken, "--pnpm", pnpm]) == 2


def test_not_run_says_so(tmp_path: Path) -> None:
    report = tmp_path / "DEPENDENCY-SCAN.json"
    assert (
        dep_scan.main(["not-run", "--report", str(report), "--why", "skipped: build_bundle.sh --no-dep-scan"])
        == 0
    )
    assert json.loads(report.read_text())["status"] == "not_run"
    assert os.access(report, os.R_OK)
