#!/usr/bin/env python3
"""The raw examination-form extract and its vendor strings stay out of the tree.

The form the pod fills was read from the hospital's system once, into a working file that names that
system: its host, its product name, its endpoint paths. That file is never committed. What the code
needs from it lives in the neutral field map (ids, labels, option values and fill rules only).

This guard fails when a file of the tree

- is that extract, byte for byte                              (rule ``raw-file``),
- carries its file name                                       (rule ``raw-file-name``),
- names the system's host or a host under the same domain     (rule ``host``),
- contains the product or the organisation name, in any case  (rule ``vendor-name``),
- quotes one of the system's endpoint paths                   (rule ``endpoint``),
- has the extract's shape: several of its own key names       (rule ``raw-shape``).

The guard knows these strings only as SHA-256 fingerprints, so it does not hold them either, and a
finding prints the file, the line and the rule, never the string.

    python3 scripts/ci/check_no_raw_form.py              # the repository (tracked and untracked files)
    python3 scripts/ci/check_no_raw_form.py --root DIR   # any directory, without git
    python3 scripts/ci/check_no_raw_form.py --fingerprint TEXT   # the hash to add for a new string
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
SHAPE_THRESHOLD = 4  # this many different key names of the extract in one file
MAX_BYTES = 8 * 1024 * 1024
SKIP_DIRS = {".git", "node_modules", ".venv", ".next", "__pycache__", ".pytest_cache", ".ruff_cache"}

RAW_NAME = re.compile(r"muayene[-_ ]?form[^/]*\.json$", re.IGNORECASE)
_WORD = re.compile(r"[a-z0-9]+")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}")
_HOST = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_PATH = re.compile(r"(?:/[a-z]+){2,}")


@dataclass(frozen=True)
class Fingerprints:
    file_sha256: frozenset[str]
    stems: frozenset[tuple[int, str]]  # (length, hash): matched anywhere inside a word
    hosts: frozenset[str]  # a host name or a domain; matched on every dot-suffix of a host
    paths: frozenset[str]  # an endpoint path or its first two segments
    shape: frozenset[str]  # key names of the extract


@dataclass(frozen=True)
class Finding:
    path: str
    line: int  # 0: the whole file
    rule: str


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.lower().encode("utf-8")).hexdigest()


def file_fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Fingerprints of the one extract this project has seen. To add a string: --fingerprint TEXT.
SHIPPED = Fingerprints(
    file_sha256=frozenset(
        {
            "b732e138983cbcc073a9171d524e3b616ca4e86b3c54c2a5c60dba68261c20e1",
        }
    ),
    stems=frozenset(
        {
            (8, "93c84d8d8b974f3f93cf9ea7e9e2669d73838f200bd8d994f5914cc20fb5dff5"),
            (12, "bdf850d88f7e8ebb8cda93a401d791bc264835cd70bd0453c02bdbc87794c403"),
        }
    ),
    hosts=frozenset(
        {
            "5223ad5a9253e87d67c825e2f5023f33d0239c3bdfd0485a2e28c89d7ad434bf",
            "6e418ad53cab82d3a1309f73686f5c2ddfb963108338502e836ee4894f94dc02",
        }
    ),
    paths=frozenset(
        {
            "005344bc32505aafb5e1bcc8c55877b0fdc1340e502ba710a982483a20341bf5",
            "2097cf8a5965d737b2272950f49f6f41a57f898e35866bdde85aec00f35c3d59",
            "329bcbecf92b8226763805d7a2e355c8327b6ee7cf5ade858afb9395e99f75c7",
            "6987af57d8bf665b531ce0e35444bfdbe39d718ba2954a926058f768839259ac",
            "71542c901beb1c07cd509caf1f1e0208b09e8e73dc7783b16bea8d741e3b8d29",
            "8e25bcfcf411dcdcf77a998df2c70f47fd60f09f3af156bd917cab828e8f92a8",
            "8fb00053586fba6f8fb2ef5df789734a699ed77e2d58bb21bd61dd687213d78c",
            "a3a29f7e6c8d9e5e30be36f67ffc52ac9c2c901eea9ab40127e434660ac9b420",
            "ba1b39954b61314041991217e72553b22ec8b2c7e627d623d201ef54da233308",
            "be02c14bc160734ea8c5c630b1fe87baa0fd8809b51b7d48980eafa944e53904",
            "d0e732b1e1e2122dd6dc19b974d52261ec23223b1990b10e515cc8a107a3171c",
            "fad71c23f895fdc1ed27e913b37687efc1940b1c8f3e2891c336f1ed5f659345",
        }
    ),
    shape=frozenset(
        {
            "35fbe9f3935a482ae89b77da107dc8d184f7659348483622b6bb13a388e826e9",
            "66709baa470648791907e5482e1ecdf4cee5a17e57a26e5da54d46bda54ab421",
            "7be61847c52e93fb8a9960a88b7528e4d5aa78ba00ddcdcab56c2d0050927343",
            "8f907748247e5df069b543d9600ac6c404e87d5af96c4fda2a3f3c16414e920b",
            "916f0e304c1dbcc9e4f039241773b84d0d7ff4e8cbcd019621eea963b6778880",
            "92e86a480cb463e921c6fecbba12d27cbe9b5d71fdae09267137ea680ea2524d",
            "9b29d2633a30fec2b411456dad901a000810641be75d57a4689fd4b90e34c4aa",
            "9c1ddf4b85475020a6ac640796125cd5b1943af3005b33c9c44ae0ac13a9a32f",
            "b31de3a42ace17030308ed4e6372ed9c3e3b9b5aa2a9d5aae76543c938128d63",
            "b8f9237ef8620c2fea3f91baae1cb2052613ed15fcd094918e1921c2758630fc",
            "bce0dfea111eb82c58d8dff5c231da99f3569aa885df13e6171abf873a0986b2",
            "dd3126ffe8a984d57385148ee722b3a59502f2cc2eec9258d18a8eedb976f63c",
        }
    ),
)


class _Matcher:
    """Answers per word, host and path; each distinct token is hashed once for the whole run."""

    def __init__(self, prints: Fingerprints) -> None:
        self.prints = prints
        self.lengths = sorted({length for length, _ in prints.stems})
        self.stem_hashes = {h for _, h in prints.stems}
        self._memo: dict[tuple[str, str], bool] = {}

    def _cached(self, kind: str, token: str) -> bool:
        key = (kind, token)
        if key not in self._memo:
            self._memo[key] = getattr(self, f"_{kind}")(token)
        return self._memo[key]

    def _stem(self, word: str) -> bool:
        return any(
            fingerprint(word[i : i + length]) in self.stem_hashes
            for length in self.lengths
            for i in range(len(word) - length + 1)
        )

    def _host(self, host: str) -> bool:
        labels = host.split(".")
        return any(fingerprint(".".join(labels[i:])) in self.prints.hosts for i in range(len(labels) - 1))

    def _path(self, path: str) -> bool:
        parts = path.strip("/").split("/")
        return any(
            fingerprint("/" + "/".join(parts[i:j])) in self.prints.paths
            for i in range(len(parts))
            for j in range(i + 2, len(parts) + 1)
        )

    def _shape(self, ident: str) -> bool:
        return fingerprint(ident) in self.prints.shape

    def line_rules(self, line: str) -> set[str]:
        low = line.lower()
        rules = set()
        if self.lengths and any(
            self._cached("stem", w) for w in _WORD.findall(low) if len(w) >= self.lengths[0]
        ):
            rules.add("vendor-name")
        if self.prints.hosts and any(self._cached("host", h) for h in _HOST.findall(low)):
            rules.add("host")
        if self.prints.paths and any(self._cached("path", p) for p in _PATH.findall(low)):
            rules.add("endpoint")
        return rules

    def shape_keys(self, text: str) -> set[str]:
        if not self.prints.shape:
            return set()
        return {ident.lower() for ident in set(_IDENT.findall(text)) if self._cached("shape", ident.lower())}


def _files(root: Path, use_git: bool) -> list[Path]:
    if use_git:
        out = subprocess.run(  # noqa: S603
            ["git", "ls-files", "-co", "--exclude-standard", "-z"],  # noqa: S607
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


def scan(root: Path, prints: Fingerprints, *, use_git: bool = False) -> list[Finding]:
    matcher = _Matcher(prints)
    findings: list[Finding] = []
    for path in _files(root, use_git):
        rel = path.relative_to(root).as_posix()
        if RAW_NAME.search(rel):
            findings.append(Finding(rel, 0, "raw-file-name"))
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            continue
        data = path.read_bytes()
        if file_fingerprint(data) in prints.file_sha256:
            findings.append(Finding(rel, 0, "raw-file"))
        if b"\0" in data[:8192]:
            continue  # binary: only its name and its hash are checked
        text = data.decode("utf-8", "replace")
        for number, line in enumerate(text.splitlines(), start=1):
            findings.extend(Finding(rel, number, rule) for rule in sorted(matcher.line_rules(line)))
        if len(matcher.shape_keys(text)) >= SHAPE_THRESHOLD:
            findings.append(Finding(rel, 0, "raw-shape"))
    return findings


def report(findings: list[Finding]) -> int:
    if not findings:
        return 0
    for f in findings:
        where = f"{f.path}:{f.line}" if f.line else f.path
        print(f"{where}: {f.rule}")
    print(
        "check_no_raw_form: FAIL. The raw examination-form extract, or a string that names the hospital's"
        " system, is in the tree. Remove it; use the neutral field map instead."
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, help="scan this directory instead of the repository")
    parser.add_argument("--fingerprint", metavar="TEXT", help="print the fingerprint of TEXT and exit")
    args = parser.parse_args(argv)
    if args.fingerprint is not None:
        print(fingerprint(args.fingerprint))
        return 0
    root = args.root.resolve() if args.root else ROOT
    findings = scan(root, SHIPPED, use_git=args.root is None)
    if report(findings):
        return 1
    print("check_no_raw_form: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
