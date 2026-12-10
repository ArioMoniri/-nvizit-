#!/usr/bin/env python3
"""Write build-info.json for the ops console (A4 "release / safety properties").

    python scripts/ci/build_info.py --junit reports/properties.xml [--junit more.xml] \
        --out build-info.json [--image api=ghcr.io/...@sha256:...]

P1–P15 status comes from the safety-property test run (packages/protocols/tests/properties, see
docs/contracts/safety-properties.md). A test counts for property Pn when its class or test name contains
a `p<n>` token, optionally zero-padded (test_p06_red_flag_coverage, TestP13Progress, ...).
Status per property:
  pass     every mapped test passed
  fail     at least one mapped test failed or errored
  missing  no test maps to the property (a release with any `missing` or `fail` is not clinical-ready)
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET  # noqa: S405  (CI-generated junit files only)
from pathlib import Path

PROPS = [f"P{i}" for i in range(1, 16)]
TOKEN = re.compile(r"(?i)(?:(?<![a-z0-9])|(?<=test))p0?(1[0-5]|[1-9])(?![0-9])")


def git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", *args], text=True).strip()  # noqa: S603, S607
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def property_status(junit_files: list[Path]) -> dict[str, dict]:
    tally = {p: {"passed": 0, "failed": 0, "skipped": 0} for p in PROPS}
    for f in junit_files:
        if not f.exists():
            continue
        root = ET.parse(f).getroot()  # noqa: S314
        for case in root.iter("testcase"):
            label = f"{case.get('classname', '')} {case.get('name', '')}"
            ids = {f"P{m}" for m in TOKEN.findall(label)}
            if not ids:
                continue
            if case.find("failure") is not None or case.find("error") is not None:
                outcome = "failed"
            elif case.find("skipped") is not None:
                outcome = "skipped"
            else:
                outcome = "passed"
            for pid in ids:
                tally[pid][outcome] += 1
    out = {}
    for pid, t in tally.items():
        if t["failed"]:
            status = "fail"
        elif t["passed"]:
            status = "pass"
        else:
            status = "missing"
        out[pid] = {"status": status, **t}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--junit", action="append", default=[], type=Path)
    ap.add_argument("--out", default="build-info.json", type=Path)
    ap.add_argument("--image", action="append", default=[], help="name=ref@digest")
    args = ap.parse_args()

    props = property_status(args.junit)
    info = {
        "schema": "onvizit.build-info/v1",
        "git_sha": os.environ.get("GITHUB_SHA") or git("rev-parse", "HEAD"),
        "git_ref": os.environ.get("GITHUB_REF_NAME") or git("rev-parse", "--abbrev-ref", "HEAD"),
        "built_at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "ci_run_url": (
            f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}/actions/runs/"
            f"{os.environ['GITHUB_RUN_ID']}"
        )
        if os.environ.get("GITHUB_RUN_ID")
        else None,
        "images": dict(i.split("=", 1) for i in args.image),
        "safety_properties": props,
        "safety_properties_all_pass": all(p["status"] == "pass" for p in props.values()),
    }
    args.out.write_text(json.dumps(info, indent=2) + "\n")
    summary = ", ".join(f"{k}={v['status']}" for k, v in props.items())
    print(f"build_info: wrote {args.out} ({summary})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
