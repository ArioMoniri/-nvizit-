#!/usr/bin/env python3
"""Egress allow-list gate.

Scans source (services/*/src, packages/*/src, apps/*/src, apps/*/next.config.*) for URLs
(http, https, ws, wss) and compares each host with infra/egress-allowlist.yaml:

  - `internal` hosts (service names, localhost, *.internal ...) are always allowed;
  - `identifiers` hosts are allowed anywhere (never fetched);
  - `egress` hosts are allowed only in the components listed for them;
  - `build_time` hosts likewise, for the build-machine scripts under scripts/bundle (they are scanned too,
    shell scripts included): the pod and the services never reach them.

Anything else fails the build: add it to the allow-list with a purpose and data basis (reviewed),
or move it to configuration (`configured`).
"""

from __future__ import annotations

import fnmatch
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
ALLOWLIST = ROOT / "infra" / "egress-allowlist.yaml"
URL = re.compile(r"\b(?:https?|wss?)://([A-Za-z0-9][A-Za-z0-9.\-_]*)(?::\d+)?", re.I)
TEXT_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".mjs",
    ".cjs",
    ".json",
    ".yaml",
    ".yml",
    ".toml",
    ".txt",
    ".css",
    ".html",
    ".md",
}
BUILD_SUFFIXES = TEXT_SUFFIXES | {".sh"}
EXCLUDE = re.compile(
    r"(^|/)(tests?|__tests__|node_modules|\.next|dist|build|coverage|__pycache__)(/|$)"
    r"|\.(test|spec|stories)\.[cm]?[jt]sx?$"
)


def component_of(rel: str) -> str:
    parts = rel.split("/")
    return "/".join(parts[:2])


def source_files() -> list[Path]:
    files: list[Path] = []
    for pattern in ("services/*/src", "packages/*/src", "apps/*/src"):
        for base in ROOT.glob(pattern):
            files += [p for p in base.rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES]
    files += list(ROOT.glob("apps/*/next.config.*"))
    files += [
        p for p in (ROOT / "scripts" / "bundle").rglob("*") if p.is_file() and p.suffix in BUILD_SUFFIXES
    ]
    return sorted(p for p in files if not EXCLUDE.search(p.relative_to(ROOT).as_posix()))


def main() -> int:
    allow = yaml.safe_load(ALLOWLIST.read_text())
    internal = [str(h) for h in allow.get("internal", [])]
    identifiers = {i["host"] for i in allow.get("identifiers", [])}
    egress = {e["host"]: set(e["components"]) for e in allow.get("egress", [])}
    for entry in allow.get("build_time", []):
        egress.setdefault(entry["host"], set()).update(entry["components"])

    problems = []
    seen: dict[str, set[str]] = {}
    for path in source_files():
        rel = path.relative_to(ROOT).as_posix()
        comp = component_of(rel)
        text = path.read_text(errors="ignore")
        for m in URL.finditer(text):
            host = m.group(1).lower().rstrip(".")
            seen.setdefault(host, set()).add(comp)
            if any(fnmatch.fnmatch(host, pat) for pat in internal) or host in identifiers:
                continue
            if host in egress and comp in egress[host]:
                continue
            line = text.count("\n", 0, m.start()) + 1
            why = f"allowed only for {sorted(egress[host])}" if host in egress else "not on the allow-list"
            problems.append(f"{rel}:{line}: {host} ({why})")

    unused = sorted(h for h in egress if h not in seen)
    for p in problems:
        print(f"check_egress: {p}")
    for h in unused:
        print(f"check_egress: note: allow-listed host {h} is not referenced in source (consider removing)")
    if problems:
        print(
            "check_egress: FAIL — add the host to infra/egress-allowlist.yaml "
            "(with purpose/data) or configure it"
        )
        return 1
    print(f"check_egress: OK ({len(seen)} hosts referenced)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
