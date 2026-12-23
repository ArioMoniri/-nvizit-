#!/usr/bin/env python3
"""The kit's dependency scan (issue #401): known vulnerabilities in what the bundle ships. Standard library.

Two scopes, both from the lockfiles, as the kit has them:

- **python**: the wheels of ``build_bundle.sh`` (``uv.lock``, no dev group; our own ``onvizit-*`` wheels left
  out), from the kit's ``wheels/requirements.txt``, scanned with ``osv-scanner`` (OSV database; the
  severity is the highest CVSS score of the advisory and its aliases).
- **npm**: the production dependencies of the pnpm workspace (``pnpm audit --prod``; the two static web
  exports are built from them). Development tools (vitest, eslint ...) never reach the kit.

Policy: a finding whose severity is **critical or high** and for which a **fixed version exists** fails the
build, unless an entry of the allowlist (``scripts/bundle/dep-scan-allowlist.toml``) accepts it with a
reason and an expiry date (at most :data:`MAX_ACCEPT_DAYS` ahead). An expired entry accepts nothing.
Every other finding is reported and does not stop the build.

The report (``DEPENDENCY-SCAN.json`` in the kit) holds package names, versions, advisory ids, severities,
fixed versions and the allowlist's reasons: never a path, a host or a secret.

    dep_scan.py run --requirements KIT/wheels/requirements.txt --repo . --allowlist FILE --report OUT
    dep_scan.py not-run --report OUT --why "--no-dep-scan"
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

SCHEMA = "onvizit.depscan/1"
BLOCKING = frozenset({"critical", "high"})
MAX_ACCEPT_DAYS = 366
ECOSYSTEMS = ("PyPI", "npm")
ALLOWLIST_FIELDS = ("id", "package", "ecosystem", "expires", "expired", "used", "reason")
_REQ = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9._+!-]+)")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{2,80}$")
_SEVERITY_WORDS = {"critical": "critical", "high": "high", "moderate": "medium", "medium": "medium",
                   "low": "low", "info": "low"}  # fmt: skip


class ScanError(Exception):
    """The scan could not be made (a tool missing or failing, an invalid allowlist)."""


def severity_of_score(score: float | None) -> str:
    if score is None:
        return "unknown"
    if score >= 9.0:
        return "critical"
    if score >= 7.0:
        return "high"
    if score >= 4.0:
        return "medium"
    return "low" if score > 0 else "unknown"


def _float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# ── the lockfiles' packages ───────────────────────────────────────────────────────────────────────────


def kit_requirements(requirements: Path) -> list[tuple[str, str]]:
    """(name, version) of every third-party wheel the kit installs."""
    out = []
    for line in requirements.read_text(encoding="utf-8").splitlines():
        match = _REQ.match(line.strip())
        if match and not match[1].lower().startswith("onvizit-"):
            out.append((match[1].lower(), match[2]))
    return sorted(set(out))


# ── findings ──────────────────────────────────────────────────────────────────────────────────────────


def python_findings(osv: dict[str, Any]) -> list[dict[str, Any]]:
    """One finding per advisory group of ``osv-scanner --format json`` (an advisory and its aliases)."""
    findings = []
    for result in osv.get("results") or []:
        for pkg in result.get("packages") or []:
            meta = pkg.get("package") or {}
            name, version = str(meta.get("name", "")).lower(), str(meta.get("version", ""))
            records = {str(v.get("id")): v for v in pkg.get("vulnerabilities") or []}
            for group in pkg.get("groups") or []:
                ids = [str(i) for i in group.get("ids") or []]
                aliases = sorted({str(a) for a in group.get("aliases") or []} | set(ids))
                score = _float(group.get("max_severity"))
                severity = severity_of_score(score)
                fixed: set[str] = set()
                for vid in ids:
                    record = records.get(vid) or {}
                    word = str((record.get("database_specific") or {}).get("severity", "")).lower()
                    if severity == "unknown" and word in _SEVERITY_WORDS:
                        severity = _SEVERITY_WORDS[word]
                    for affected in record.get("affected") or []:
                        if str((affected.get("package") or {}).get("name", "")).lower() != name:
                            continue
                        for rng in affected.get("ranges") or []:
                            if rng.get("type") != "ECOSYSTEM":
                                continue
                            fixed |= {str(e["fixed"]) for e in rng.get("events") or [] if e.get("fixed")}
                findings.append({
                    "ecosystem": "PyPI", "package": name, "version": version, "id": _primary(ids),
                    "aliases": aliases, "severity": severity, "score": score,
                    "fixed_versions": sorted(fixed), "fix_available": bool(fixed),
                })  # fmt: skip
    return findings


def npm_findings(audit: dict[str, Any]) -> list[dict[str, Any]]:
    """One finding per advisory and installed version of ``pnpm audit --prod --json``."""
    if "error" in audit:
        raise ScanError(f"pnpm audit: {str((audit['error'] or {}).get('code', 'error'))[:60]}")
    findings = []
    for advisory in (audit.get("advisories") or {}).values():
        patched = str(advisory.get("patched_versions") or "").strip()
        fix = bool(patched) and patched != "<0.0.0"
        ids = [str(advisory.get("github_advisory_id") or f"npm-{advisory.get('id')}")]
        aliases = sorted(set(ids) | {str(c) for c in advisory.get("cves") or []})
        score = _float((advisory.get("cvss") or {}).get("score"))
        severity = _SEVERITY_WORDS.get(str(advisory.get("severity", "")).lower(), severity_of_score(score))
        versions = sorted({str(f.get("version")) for f in advisory.get("findings") or [] if f.get("version")})
        for version in versions or [""]:
            findings.append({
                "ecosystem": "npm", "package": str(advisory.get("module_name", "")), "version": version,
                "id": ids[0], "aliases": aliases, "severity": severity, "score": score or None,
                "fixed_versions": [patched] if fix else [], "fix_available": fix,
            })  # fmt: skip
    return findings


def _primary(ids: list[str]) -> str:
    for prefix in ("GHSA-", "CVE-", "PYSEC-"):
        for i in ids:
            if i.startswith(prefix):
                return i
    return ids[0] if ids else "unknown"


# ── the allowlist ─────────────────────────────────────────────────────────────────────────────────────


def load_allowlist(path: Path, today: dt.date) -> list[dict[str, Any]]:
    """The accepted findings; raises :class:`ScanError` for an entry without its reason or expiry."""
    if not path.exists():
        return []
    try:
        doc = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ScanError(f"allowlist: not valid TOML ({exc})") from exc
    entries = []
    for n, entry in enumerate(doc.get("accepted") or [], start=1):
        where = f"allowlist entry {n}"
        missing = [k for k in ("id", "package", "ecosystem", "reason", "expires") if not entry.get(k)]
        if missing:
            raise ScanError(f"{where}: missing {', '.join(missing)}")
        if entry["ecosystem"] not in ECOSYSTEMS:
            raise ScanError(f"{where}: ecosystem is one of {', '.join(ECOSYSTEMS)}")
        if not _ID.match(str(entry["id"])):
            raise ScanError(f"{where}: id looks like GHSA-xxxx-xxxx-xxxx, CVE-YYYY-N or PYSEC-YYYY-N")
        expires = entry["expires"]
        if not isinstance(expires, dt.date) or isinstance(expires, dt.datetime):
            raise ScanError(f"{where}: expires is a date (2027-03-31, no quotes)")
        if (expires - today).days > MAX_ACCEPT_DAYS:
            raise ScanError(f"{where}: expires at most {MAX_ACCEPT_DAYS} days ahead")
        if len(str(entry["reason"]).strip()) < 20:
            raise ScanError(f"{where}: the reason says why the finding is accepted (20 characters or more)")
        entries.append({
            "id": str(entry["id"]), "package": str(entry["package"]).lower(), "ecosystem": entry["ecosystem"],
            "reason": " ".join(str(entry["reason"]).split())[:400], "expires": expires.isoformat(),
            "expired": expires < today,
        })  # fmt: skip
    return entries


def judge(findings: list[dict[str, Any]], accepted: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each finding's ``status``: ``blocking``, ``accepted`` (with the entry's reason and expiry) or
    ``reported``. Each allowlist entry is marked ``used`` when it matched a finding."""
    for entry in accepted:
        entry["used"] = False
    out = []
    for finding in sorted(findings, key=lambda f: (f["ecosystem"], f["package"], f["version"], f["id"])):
        finding = dict(finding)
        gating = finding["severity"] in BLOCKING and finding["fix_available"]
        match = next(
            (e for e in accepted
             if e["ecosystem"] == finding["ecosystem"] and e["package"] == finding["package"].lower()
             and (e["id"] == finding["id"] or e["id"] in finding["aliases"])),
            None,
        )  # fmt: skip
        if match is not None:
            match["used"] = True
        if match is not None and not match["expired"]:
            finding.update(status="accepted", reason=match["reason"], expires=match["expires"])
        elif gating:
            finding["status"] = "blocking"
            if match is not None:
                finding["allowlist"] = f"expired {match['expires']}"
        else:
            finding["status"] = "reported"
        out.append(finding)
    return out


def report(
    judged: list[dict[str, Any]],
    accepted: list[dict[str, Any]],
    scopes: dict[str, dict[str, Any]],
    tools: dict[str, str],
) -> dict[str, Any]:
    blocking = [f for f in judged if f["status"] == "blocking"]
    return {
        "schema": SCHEMA,
        "generated_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "status": "fail" if blocking else "pass",
        "policy": "critical or high with a fixed version fails the build unless accepted in the allowlist",
        "tools": tools,
        "scopes": scopes,
        "counts": {
            s: sum(1 for f in judged if f["status"] == s) for s in ("blocking", "accepted", "reported")
        },
        "findings": judged,
        "allowlist": [{k: e[k] for k in ALLOWLIST_FIELDS} for e in accepted],
    }


def write(path: Path, doc: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def summary(doc: dict[str, Any]) -> str:
    lines = [f"dependency scan: {doc['status']} " + ", ".join(f"{k} {v}" for k, v in doc["counts"].items())]
    for f in doc["findings"]:
        if f["status"] == "reported" and f["severity"] not in BLOCKING:
            continue
        fix = ", ".join(f["fixed_versions"]) or "no fix"
        extra = f" (accepted until {f['expires']})" if f["status"] == "accepted" else ""
        lines.append(f"  {f['status']:<9} {f['severity']:<8} {f['ecosystem']} {f['package']} {f['version']}"
                     f" {f['id']} -> {fix}{extra}")  # fmt: skip
    for e in doc["allowlist"]:
        if e["expired"]:
            lines.append(f"  allowlist: {e['ecosystem']} {e['package']} {e['id']} expired {e['expires']}")
        elif not e["used"]:
            lines.append(f"  allowlist: {e['ecosystem']} {e['package']} {e['id']} matched nothing; remove it")
    return "\n".join(lines)


# ── the tools ─────────────────────────────────────────────────────────────────────────────────────────


def _tool(name: str, given: str | None) -> str:
    found = given or shutil.which(name)
    if not found or not os.access(found, os.X_OK):
        raise ScanError(
            f"{name} not found: install it (see .github/workflows/bundle.yml) or pass --no-dep-scan"
        )
    return found


def _version(argv: list[str]) -> str:
    out = subprocess.run(argv, capture_output=True, text=True, timeout=60, check=False).stdout  # noqa: S603
    match = re.search(r"(\d+\.\d+\.\d+)", out)
    return match[1] if match else "unknown"


def scan_python(osv_scanner: str, packages: list[tuple[str, str]]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="depscan-") as tmp:
        req = Path(tmp) / "requirements.txt"
        req.write_text("".join(f"{n}=={v}\n" for n, v in packages), encoding="utf-8")
        try:
            done = subprocess.run(  # noqa: S603
                [osv_scanner, "scan", "source", "--format", "json", "--no-resolve",
                 "-L", f"requirements.txt:{req}"],
                capture_output=True, text=True, timeout=900, check=False,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ScanError(f"osv-scanner did not run: {type(exc).__name__}") from exc
    if done.returncode not in (0, 1):  # 1: vulnerabilities found
        raise ScanError(f"osv-scanner exited {done.returncode}: {done.stderr.strip()[-300:]}")
    try:
        doc = json.loads(done.stdout or "")
    except ValueError as exc:
        raise ScanError("osv-scanner gave no JSON report") from exc
    if not isinstance(doc, dict) or "results" not in doc:
        raise ScanError("osv-scanner's report has no results")
    return doc


def scan_npm(pnpm: str, repo: Path) -> dict[str, Any]:
    try:
        done = subprocess.run(  # noqa: S603
            [pnpm, "audit", "--prod", "--json"], cwd=repo, capture_output=True, text=True, timeout=900
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScanError(f"pnpm audit did not run: {type(exc).__name__}") from exc
    try:
        doc = dict(json.loads(done.stdout or "{}"))
    except ValueError as exc:
        raise ScanError(f"pnpm audit gave no JSON report (exit {done.returncode})") from exc
    if "metadata" not in doc and "error" not in doc:
        raise ScanError(f"pnpm audit: no answer from the advisory database (exit {done.returncode})")
    return doc


def run(args: argparse.Namespace) -> int:
    today = dt.datetime.now(dt.UTC).date()
    try:
        accepted = load_allowlist(args.allowlist, today)
        osv_bin, pnpm_bin = _tool("osv-scanner", args.osv_scanner), _tool("pnpm", args.pnpm)
        packages = kit_requirements(args.requirements)
        if not packages:
            raise ScanError("no third-party package in the kit's requirements")
        osv = scan_python(osv_bin, packages)
        audit = scan_npm(pnpm_bin, args.repo)
        findings = python_findings(osv) + npm_findings(audit)
    except ScanError as exc:
        print(f"dep_scan: {exc}", file=sys.stderr)
        return 2
    meta = (audit.get("metadata") or {}).get("dependencies")
    scopes = {
        "python": {"source": "uv.lock: the kit's wheels, no dev group", "packages": len(packages)},
        "npm": {"source": "pnpm-lock.yaml: production dependencies (pnpm audit --prod)",
                "packages": int(meta) if isinstance(meta, int) else None},
    }  # fmt: skip
    tools = {"osv-scanner": _version([osv_bin, "--version"]), "pnpm": _version([pnpm_bin, "--version"])}
    doc = report(judge(findings, accepted), accepted, scopes, tools)
    write(args.report, doc)
    print(summary(doc))
    return 1 if doc["status"] == "fail" else 0


def not_run(args: argparse.Namespace) -> int:
    doc = {"schema": SCHEMA, "generated_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "status": "not_run", "why": str(args.why)[:120], "findings": []}  # fmt: skip
    write(args.report, doc)
    print(f"dependency scan: not run ({doc['why']})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dep_scan", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="scan, write the report, exit 1 on a blocking finding (2: no scan)")
    p.add_argument("--requirements", type=Path, required=True, help="the kit's wheels/requirements.txt")
    p.add_argument("--repo", type=Path, default=Path.cwd(), help="the repository (pnpm-lock.yaml)")
    p.add_argument("--allowlist", type=Path, required=True)
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--osv-scanner", default=os.environ.get("OSV_SCANNER"))
    p.add_argument("--pnpm", default=None)
    p.set_defaults(func=run)
    p = sub.add_parser("not-run", help="write a report that says the scan was not made, and why")
    p.add_argument("--report", type=Path, required=True)
    p.add_argument("--why", required=True)
    p.set_defaults(func=not_run)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
