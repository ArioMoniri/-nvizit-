#!/usr/bin/env python3
"""No model name in the tracked files (owner rule: the repository is public).

The model the hospital serves, and any model this project serves or has considered serving, is named
only in configuration at install time (``ONVIZIT_LLM_MODEL``, ``ONVIZIT_GPU_CHECKPOINTS``, the pod's
settings), never in the source, the docs or the tests. This guard fails when a tracked text file
contains one of those names: a model family, a checkpoint's publisher or architecture tag, or a pinned
checkpoint revision.

The names are known here only as SHA-256 fingerprints of the lowercase token, so the guard does not
hold them either. Every line is lowercased and split into tokens (each run of letters and digits, and
each run of letters alone, so a family name followed by a version number is still caught); each token
is hashed and compared with the fingerprints. A finding prints the file, the line and the rule, never
the token.

    python3 scripts/ci/check_no_model_names.py              # the tracked files of the repository
    python3 scripts/ci/check_no_model_names.py --root DIR   # any directory, without git
    python3 scripts/ci/check_no_model_names.py --fingerprint TEXT   # the hash to add for a new name
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAX_BYTES = 8 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", ".venv", ".next", "__pycache__", ".pytest_cache", ".ruff_cache"}
_ALNUM = re.compile(r"[a-z0-9]+")
_LETTERS = re.compile(r"[a-z]+")

#: sha256 of each lowercase token: model families, a checkpoint publisher and architecture tag, and the
#: revisions (full, 12 and 8 characters) once pinned in code. To add one: --fingerprint TEXT.
SHIPPED: frozenset[str] = frozenset(
    {
        "25f5f02f8e57dde517fb2b69d5dcae21641d1c8a6ed32951c9d032209cecb085",
        "35e455291e5d3302f67da30de5ad56e7ded269209dd92e574156955880d46156",
        "3828e5e260ee5c16cb0d1c9df75435413431c710f1e1132a8de78a535c1f01c6",
        "3fb22a5597fb91ee4f9abbf30ea69d318be150e0fcf3ca1db8ca334b520d2894",
        "5867791166d91fb1ccc62569fa0cd8b133fe19e6c15c250f07b514a850ab5852",
        "67f2d22514622d1be30c14ee9f3cb104503a159a33a656ca91a1953aa9616429",
        "7e09f51e9c75427626996f057354231c857ebc331a6379fb0cbebde603855ac5",
        "99a7b9a70dfe46346f36b2d0265faf21415b659313c306959c0a3ec7554991d0",
        "9b8899cc19a6e7fe87f5cdf3f704db0ad22cfe04347c59f8f1786f3745793a9a",
        "c89744df203e2fffbbc052c7e4236cd0ae1ef87530ab20defb06f84822edfe6e",
        "fc5a1047f5919892fcdf8aa79ea5d6bb6531b5c176939ef0110906cb225941c1",
        "fd182062e654e7671bf731a605daa63b6171bba320a19a94909187c849e6090e",
    }
)


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str = "model-name"


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.lower().encode("utf-8")).hexdigest()


class _Matcher:
    """Each distinct token is hashed once for the whole run."""

    def __init__(self, prints: frozenset[str]) -> None:
        self.prints = prints
        self._memo: dict[str, bool] = {}

    def token(self, tok: str) -> bool:
        hit = self._memo.get(tok)
        if hit is None:
            hit = self._memo[tok] = fingerprint(tok) in self.prints
        return hit

    def line(self, line: str) -> bool:
        low = line.lower()
        return any(self.token(t) for t in _ALNUM.findall(low)) or any(
            self.token(t) for t in _LETTERS.findall(low)
        )


def _files(root: Path, use_git: bool) -> list[Path]:
    if use_git:
        out = subprocess.run(  # noqa: S603
            ["git", "ls-files", "-z"],  # noqa: S607
            cwd=root,
            capture_output=True,
            check=True,
        ).stdout
        return [root / name for name in out.decode("utf-8").split("\0") if name]
    return [
        p
        for p in sorted(root.rglob("*"))
        if p.is_file() and not SKIP_DIRS.intersection(p.relative_to(root).parts)
    ]


def scan(root: Path, prints: frozenset[str] = SHIPPED, *, use_git: bool = False) -> list[Finding]:
    matcher = _Matcher(prints)
    findings: list[Finding] = []
    for path in _files(root, use_git):
        rel = path.relative_to(root).as_posix()
        if matcher.line(rel):
            findings.append(Finding(rel, 0, "model-name-in-path"))
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            continue
        data = path.read_bytes()
        if b"\0" in data[:8192]:
            continue  # binary: only its path is checked
        text = data.decode("utf-8", "replace")
        findings.extend(
            Finding(rel, number)
            for number, line in enumerate(text.splitlines(), start=1)
            if matcher.line(line)
        )
    return findings


def report(findings: list[Finding]) -> int:
    if not findings:
        return 0
    for f in findings:
        print(f"{f.path}:{f.line}: {f.rule}" if f.line else f"{f.path}: {f.rule}")
    print(
        "check_no_model_names: FAIL. A model name is in a tracked file. The repository is public: write"
        ' "the designated on-prem model" in prose and read the identifier from configuration in code.'
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--root", type=Path, help="scan this directory instead of the repository")
    parser.add_argument("--fingerprint", metavar="TEXT", help="print the fingerprint of TEXT and exit")
    args = parser.parse_args(argv)
    if args.fingerprint is not None:
        print(fingerprint(args.fingerprint))
        return 0
    root = args.root.resolve() if args.root else ROOT
    if report(scan(root, SHIPPED, use_git=args.root is None)):
        return 1
    print("check_no_model_names: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
