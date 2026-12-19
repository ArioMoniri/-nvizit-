#!/usr/bin/env python3
"""Raw-form guard and field-map check (CI job "field-map").

The Muayene Formu was read from a raw extract of the hospital's form. Only the neutral field map
(field ids, labels, option values, fill rules) may be in this repository; the extract itself, the
name of the system it came from and any of its hosts may not. This script fails when:

* a file carries one of the extract's own structural markers or script fragments,
* a file carries the hospital system's name or host (held here as salted digests only, so that this
  guard does not itself publish them),
* the extract is present under its own file name,
* a field map does not load as a neutral map, or a map under content/forms is not marked signed.

A finding names the file and the kind of match, never the matched text.

    uv run --no-sync python scripts/ci/check_field_map.py
"""

from __future__ import annotations

import hashlib
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SELF = "scripts/ci/check_field_map.py"
MAX_BYTES = 5_000_000
MAX_TOKEN = 80

# Key names and script fragments that exist only in the raw extract.
MARKERS: tuple[str, ...] = (
    '"postedTo"',
    '"extractedFrom"',
    '"radioCheckboxLibrary"',
    '"idsStartingWithDigit"',
    '"selectedDiagnosesTable"',
    '"pluginHost"',
    '"visibleNow"',
    '"postedAs"',
    ".iCheck(",
    "datepicker('setDate'",
    "/cm/examination/",
    "/CM/examination/",
    "/CM/Ehr/",
    "SaveExaminationNoteForm",
)

_SALT = "onvizit-raw-form-guard:"
# Token length -> salted SHA-256 digests of names that must not appear anywhere (the system's name).
FORBIDDEN_DIGESTS: Mapping[int, frozenset[str]] = {
    12: frozenset({"aeb038f89dfa7795e42cd55151de178050ddc654a2aa86d8076928acee4cb3db"}),
}
# Salted digests of names that must not appear as part of a host name (a.b.c). In running prose the
# same word is an ordinary proper noun and is left alone.
FORBIDDEN_HOST_LABELS: frozenset[str] = frozenset(
    {"23e8dc0cb04e35d9d94f2729b33318157027667bba9ec978de2209ad923eec03"}
)

_TOKEN = re.compile(r"[a-z0-9]+")
_HOST = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
_RAW_NAME = re.compile(r"muayene[-_ ]?form[^/]*\.json$", re.IGNORECASE)
_MAP_GLOBS = ("content/forms/*.yaml", "packages/protocols/tests/fixtures/muayene_map*.yaml")


def digest(token: str) -> str:
    return hashlib.sha256((_SALT + token).encode("utf-8")).hexdigest()


def _fold(text: str) -> str:
    return text.lower().replace("ı", "i").replace("i̇", "i")


def _has_forbidden_host(text: str, labels: frozenset[str]) -> bool:
    hosts = set(_HOST.findall(_fold(text)))
    return any(digest(token) in labels for host in hosts for token in _TOKEN.findall(host))


def _has_forbidden_name(text: str, digests: Mapping[int, frozenset[str]]) -> bool:
    folded = _fold(text)
    tokens = {token for token in _TOKEN.findall(folded) if len(token) <= MAX_TOKEN}
    for length, wanted in digests.items():
        for token in tokens:
            for start in range(len(token) - length + 1):
                if digest(token[start : start + length]) in wanted:
                    return True
    return False


def scan_text(
    text: str,
    digests: Mapping[int, frozenset[str]] = FORBIDDEN_DIGESTS,
    markers: Sequence[str] = MARKERS,
    host_labels: frozenset[str] = FORBIDDEN_HOST_LABELS,
) -> list[str]:
    findings = [f"raw-form marker #{index}" for index, marker in enumerate(markers) if marker in text]
    if _has_forbidden_name(text, digests):
        findings.append("hashed hospital-system name")
    if _has_forbidden_host(text, host_labels):
        findings.append("hashed hospital host")
    return findings


def scan_files(root: Path, paths: Iterable[str]) -> list[str]:
    findings: list[str] = []
    for relative in paths:
        path = root / relative
        if relative == SELF or not path.is_file():
            continue
        if _RAW_NAME.search(relative):
            findings.append(f"{relative}: the raw form extract must not be in the repository")
        data = path.read_bytes()
        if len(data) > MAX_BYTES or b"\x00" in data[:8192]:
            continue
        findings += [
            f"{relative}: {finding}" for finding in scan_text(data.decode("utf-8", errors="replace"))
        ]
    return findings


def check_maps(root: Path) -> list[str]:
    from onvizit_protocols import form_map

    findings: list[str] = []
    paths = sorted(path for pattern in _MAP_GLOBS for path in root.glob(pattern))
    for path in paths:
        relative = path.relative_to(root).as_posix()
        try:
            loaded = form_map.load(path)
        except form_map.FieldMapError:
            findings.append(f"{relative}: the map does not load as a neutral field map")
            continue
        if relative.startswith("content/forms/") and loaded.status != "signed":
            findings.append(f"{relative}: a map under content/forms must be signed")
    return findings if paths else ["no field map found"]


def main(argv: Sequence[str]) -> int:
    root = Path(argv[0]).resolve() if argv else ROOT
    listed = subprocess.run(  # noqa: S603
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],  # noqa: S607
        cwd=root,
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    paths = [path for path in listed.split("\0") if path]
    findings = scan_files(root, paths) + check_maps(root)
    for finding in findings:
        print(finding)
    if findings:
        print("check_field_map: FAIL")
        return 1
    print(f"check_field_map: OK ({len(paths)} files scanned)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
