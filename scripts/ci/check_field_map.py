#!/usr/bin/env python3
"""Raw-form guard and field-map check (CI job "field-map").

The Muayene Formu was read from a raw extract of the hospital's form. Only the neutral field map
(field ids, labels, option values, fill rules) may be in this repository; the extract itself, the
name of the system it came from and any of its hosts may not. This script fails when:

* a file carries one of the extract's own structural markers or script fragments,
* a file carries the hospital system's name or host,
* the extract is present under its own file name,
* the fingerprint scan of scripts/ci/check_no_raw_form.py finds the extract or one of its strings,
* a field map does not load as a neutral map, or a map under content/forms is not marked signed (a draft
  awaiting sign-off is kept under content/forms-draft and checked the same way, unsigned),
* a department map does not fit the map it extends, a directory of maps does not hold exactly one
  general map, or two maps claim the same department,
* content/forms holds anything but field maps (a raw form, in any format, never belongs there).

Every marker, name and host is held here as a salted SHA-256 digest, never in clear, so this guard
does not itself publish them and is scanned like any other file. A marker also carries its shape (a
pattern of letter counts and punctuation), which is what lets a file be searched for it. A finding
names the file and the kind of match, never the matched text.

    uv run --no-sync python scripts/ci/check_field_map.py

To add a marker, put the pair that ``marker("the text")`` returns into ``MARKERS``.
"""

from __future__ import annotations

import functools
import hashlib
import importlib.util
import re
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]
MAX_BYTES = 5_000_000
MAX_TOKEN = 80

# Key names, script fragments and path fragments that exist only in the raw extract, each as
# (shape, salted digest). A piece of text is a match when it has the shape and the digest.
MARKERS: tuple[tuple[str, str], ...] = (
    ('"[A-Za-z]{8}"', "11611d401183ccbcbeace949ee678744eacc128813b465bb4c4d911bd71c3b4d"),
    ('"[A-Za-z]{13}"', "746abc7f992c4c53916df8070b731ac9626f9d961a3ab5c220de39797bc4a1fa"),
    ('"[A-Za-z]{20}"', "4d839e59b608abf3e2f3c165ab57e4df10fa1e569da10b4800f59730603dfde3"),
    ('"[A-Za-z]{20}"', "add97e78bd1db62865cfb35c3f83aabde82e499cf7ec3cfe2d5c0e879f7f846d"),
    ('"[A-Za-z]{22}"', "1d24088a15c29cff399d0b0ecc225cdc49940166ad89faed0d6c10380161b884"),
    ('"[A-Za-z]{10}"', "5bf9e7a120d7452e61efc27b0610515539c355f9280cd5cd95671cee80637eb7"),
    ('"[A-Za-z]{10}"', "5001678e8215900d7aad501614eb70149413e416ace9af4d2bc8b40cc3600286"),
    ('"[A-Za-z]{8}"', "76612728d012cb3d0318feacfd653fbce4deba272f9f0d9a5d35f802e30b4137"),
    (r"\.[A-Za-z]{6}\(", "750af948458a1ef0df8768136241a99a46a44fb7a9235f64a5138ed906864746"),
    (r"[A-Za-z]{10}\('[A-Za-z]{7}'", "08648191566bd39e13db3187d97141042adee6eebe92fb19e35dd0ae7234bc85"),
    ("/[A-Za-z]{2}/[A-Za-z]{11}/", "cf0487df1faedc66804a2e0fa166b69f5abd16afb02eaf902364605d2a998427"),
    ("/[A-Za-z]{2}/[A-Za-z]{11}/", "c59d71aecf5bfd119a42b87225d514d5b601c3506efc9140f628dbe660bab1af"),
    ("/[A-Za-z]{2}/[A-Za-z]{3}/", "1aaae903abeec074bef15a0c890ae45814c02c6c582016f47a653aeea7ec16f1"),
    ("[A-Za-z]{23}", "28a1b10182d231d45354ecfba5b5152fed08e9f6246def8327809c72a5ba4b5e"),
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
_FORMS = "content/forms"
# content/forms-draft: the next version of a map awaiting the owner's sign-off (never loaded by the booth).
_MAP_GLOBS = (
    f"{_FORMS}/*.yaml",
    "packages/protocols/tests/fixtures/muayene_map*.yaml",
    "content/forms-draft/*.yaml",
)
_PIECE = re.compile(r"[A-Za-z]+|[^A-Za-z]")
_RAW_GUARD = "check_no_raw_form"


def digest(token: str) -> str:
    return hashlib.sha256((_SALT + token).encode("utf-8")).hexdigest()


def marker(text: str) -> tuple[str, str]:
    """The (shape, digest) pair that stands for ``text`` in ``MARKERS``; matching is case-sensitive."""
    shape = "".join(
        f"[A-Za-z]{{{len(piece)}}}" if piece.isalpha() else re.escape(piece) for piece in _PIECE.findall(text)
    )
    return shape, digest(text)


@functools.cache
def _shape(shape: str) -> re.Pattern[str]:
    return re.compile(f"(?=({shape}))")  # a lookahead: a match may start inside another one


def _marker_findings(text: str, markers: Sequence[tuple[str, str]]) -> list[str]:
    seen: dict[str, set[str]] = {}
    findings = []
    for index, (shape, wanted) in enumerate(markers):
        if shape not in seen:
            seen[shape] = {digest(piece) for piece in set(_shape(shape).findall(text))}
        if wanted in seen[shape]:
            findings.append(f"raw-form marker #{index}")
    return findings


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
    markers: Sequence[tuple[str, str]] = MARKERS,
    host_labels: frozenset[str] = FORBIDDEN_HOST_LABELS,
) -> list[str]:
    findings = _marker_findings(text, markers)
    if _has_forbidden_name(text, digests):
        findings.append("hashed hospital-system name")
    if _has_forbidden_host(text, host_labels):
        findings.append("hashed hospital host")
    return findings


def scan_files(root: Path, paths: Iterable[str], markers: Sequence[tuple[str, str]] = MARKERS) -> list[str]:
    findings: list[str] = []
    for relative in paths:
        path = root / relative
        if not path.is_file():
            continue
        if _RAW_NAME.search(relative):
            findings.append(f"{relative}: the raw form extract must not be in the repository")
        data = path.read_bytes()
        if len(data) > MAX_BYTES or b"\x00" in data[:8192]:
            continue
        text = data.decode("utf-8", errors="replace")
        findings += [f"{relative}: {finding}" for finding in scan_text(text, markers=markers)]
    return findings


def raw_guard() -> ModuleType:
    """scripts/ci/check_no_raw_form.py, loaded from its file: the fingerprint scan is kept in one place."""
    if _RAW_GUARD not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            _RAW_GUARD, Path(__file__).with_name(f"{_RAW_GUARD}.py")
        )
        if spec is None or spec.loader is None:
            raise ImportError(_RAW_GUARD)
        module = importlib.util.module_from_spec(spec)
        sys.modules[_RAW_GUARD] = module  # its dataclasses look the module up while it loads
        try:
            spec.loader.exec_module(module)
        except BaseException:
            del sys.modules[_RAW_GUARD]
            raise
    return sys.modules[_RAW_GUARD]


def scan_fingerprints(root: Path, prints: object = None, *, use_git: bool = True) -> list[str]:
    """Findings of the fingerprint scan over ``root``; the file name rule is reported by scan_files."""
    guard = raw_guard()
    found = guard.scan(root, guard.SHIPPED if prints is None else prints, use_git=use_git)
    return [
        f"{f.path}:{f.line}: fingerprint {f.rule}" if f.line else f"{f.path}: fingerprint {f.rule}"
        for f in found
        if f.rule != "raw-file-name"
    ]


def _check_set(root: Path, paths: Sequence[Path], *, in_use: bool) -> list[str]:
    """One directory of maps: every file is a neutral map, a department file fits the map it extends,
    and together they are one general map and at most one map per department."""
    from onvizit_protocols import form_map, form_maps

    findings: list[str] = []
    whole: list[form_map.FieldMap] = []
    extensions: list[tuple[str, form_maps.Extension]] = []
    for path in paths:
        relative = path.relative_to(root).as_posix()
        try:
            found = form_maps.read(path.read_text(encoding="utf-8"))
        except form_map.FieldMapError:
            findings.append(f"{relative}: the map does not load as a neutral field map")
            continue
        if in_use and found.status != "signed":
            findings.append(f"{relative}: a map under content/forms must be signed")
        if isinstance(found, form_maps.Extension):
            extensions.append((relative, found))
        else:
            whole.append(found)
    maps = list(whole)
    bases = {one.version: one for one in whole}
    for relative, extension in extensions:
        try:
            maps.append(form_maps.compose(bases[extension.extends], extension))
        except (KeyError, form_map.FieldMapError):
            findings.append(f"{relative}: the department map does not fit the map it extends")
    if maps and not findings:
        try:
            form_maps.FormMapRegistry(maps)
        except form_map.FieldMapError as exc:
            findings.append(f"{paths[0].parent.relative_to(root).as_posix()}: {exc}")
    return findings


def check_maps(root: Path) -> list[str]:
    sets = [sorted(root.glob(pattern)) for pattern in _MAP_GLOBS]
    findings = [
        f"{path.relative_to(root).as_posix()}: only neutral field maps (.yaml) and a README belong here"
        for path in sorted(root.glob(f"{_FORMS}/*"))
        if path.suffix != ".yaml" and path.name != "README.md"
    ]
    for paths, pattern in zip(sets, _MAP_GLOBS, strict=True):
        findings += _check_set(root, paths, in_use=pattern.startswith(f"{_FORMS}/"))
    return findings if any(sets) else [*findings, "no field map found"]


def main(argv: Sequence[str]) -> int:
    root = Path(argv[0]).resolve() if argv else ROOT
    listed = subprocess.run(  # noqa: S603
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],  # noqa: S607
        cwd=root,
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    paths = [path for path in listed.split("\0") if path]
    findings = scan_files(root, paths) + scan_fingerprints(root) + check_maps(root)
    for finding in findings:
        print(finding)
    if findings:
        print("check_field_map: FAIL")
        return 1
    print(f"check_field_map: OK ({len(paths)} files scanned)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
