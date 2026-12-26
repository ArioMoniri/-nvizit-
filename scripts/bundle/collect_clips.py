#!/usr/bin/env python3
"""Preserve the pre-rendered voice clips for the move to the on-prem pod.

The clip audio is not in git: ``content/clips/manifest.json`` lists every clip with its size and
``audio_sha256``, and the bytes live only in the clip store of the running stack. This command works
on plain folders (no object store, no network, standard library only):

  verify  --clips DIR --manifest FILE [--index FILE]
      Check every manifest entry against the files in DIR (size and sha256). With --index, write
      the hash list of the verified clips.
  export  --clips DIR --manifest FILE --out DIR
      Verify, then copy the manifest clips to a portable folder::

          <out>/clips/<sha>.mp3     the audio, byte-identical
          <out>/clips/<sha>.voice   voice fingerprint sidecar, when the store has one
          <out>/clips/<sha>.align.json  the clip's letter timing (read-along), when the store has one
          <out>/manifest.json       the manifest the copy was verified against
          <out>/SHA256SUMS          hash index; ``sha256sum --check SHA256SUMS`` works in <out>

  import  --from DIR --clips DIR [--manifest FILE]
      Check an exported folder (index, manifest, every clip), then copy it into a filesystem clip
      store (``<clips>/<prefix><sha>.mp3``, the layout ``ONVIZIT_CLIP_FS_ROOT`` expects).

DIR for --clips is the clip store root (the files are under ``<DIR>/<prefix>``, prefix ``clips/`` by
default) or the folder that holds the ``.mp3`` files directly.

The source store is only ever read. Only clips named in the manifest are copied: clips rendered on
demand for a patient session (``.session`` mark) and any other file never leave the store. Nothing
is written unless every entry verifies. Output is counts and 12-character hash prefixes.

Exit 0 when every manifest clip is present with the right hash, 1 otherwise.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{64}$")
INDEX_NAME = "SHA256SUMS"
MANIFEST_NAME = "manifest.json"
EXPORT_CLIPS = "clips"
DEFAULT_PREFIX = "clips/"
#: The letter timing kept next to a clip (services/inference voice/alignment.py).
ALIGN_SUFFIX = ".align.json"
_CHUNK = 1 << 20


class ClipError(Exception):
    """A problem that stops the command; the message is safe to print."""


@dataclass(frozen=True)
class Entry:
    sha: str  # clip key: sha256 of the normalised spoken text
    size: int
    audio_sha256: str
    fingerprint: str | None  # voice settings fingerprint the clip was rendered with

    @property
    def short(self) -> str:
        return self.sha[:12]


def sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def load_entries(manifest: Path) -> list[Entry]:
    """Manifest entries sorted by key. Raises ClipError when the manifest is unusable."""
    try:
        raw = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ClipError(f"manifest cannot be read ({type(exc).__name__})") from exc
    if not isinstance(raw, dict) or not raw:
        raise ClipError("manifest has no entries")
    entries: list[Entry] = []
    problems: list[str] = []
    for sha in sorted(raw):
        item = raw[sha]
        if not isinstance(sha, str) or not SHA.match(sha):
            problems.append("a manifest key is not a sha256")
            continue
        if not isinstance(item, dict):
            problems.append(f"{sha[:12]}: entry is not an object")
            continue
        # The file name is derived from the key, so a manifest can never point outside the store.
        if item.get("object_key") != f"{sha}.mp3":
            problems.append(f"{sha[:12]}: object_key does not match its hash")
            continue
        size, audio = item.get("bytes"), item.get("audio_sha256")
        if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
            problems.append(f"{sha[:12]}: bad byte count")
            continue
        if not isinstance(audio, str) or not SHA.match(audio):
            problems.append(f"{sha[:12]}: bad audio_sha256")
            continue
        fingerprint = item.get("settings_sha")
        if not (isinstance(fingerprint, str) and re.fullmatch(r"[0-9A-Za-z_.-]{1,128}", fingerprint)):
            fingerprint = None
        entries.append(Entry(sha, size, audio, fingerprint))
    if problems:
        raise ClipError(
            "; ".join(problems[:5]) + (f" (+{len(problems) - 5} more)" if len(problems) > 5 else "")
        )
    return entries


def clip_folder(clips: Path, prefix: str) -> Path:
    """The folder holding ``<sha>.mp3``: ``<clips>/<prefix>`` when it exists, else ``clips`` itself."""
    nested = clips / prefix
    return nested if prefix and nested.is_dir() else clips


def check_folder(folder: Path, entries: list[Entry]) -> list[str]:
    """Problems for manifest entries whose file in ``folder`` is missing or differs. Read-only."""
    problems: list[str] = []
    for entry in entries:
        path = folder / f"{entry.sha}.mp3"
        if not path.is_file():
            problems.append(f"{entry.short}: clip missing")
            continue
        digest, size = sha256_file(path)
        if size != entry.size:
            problems.append(f"{entry.short}: size differs from the manifest")
        elif digest != entry.audio_sha256:
            problems.append(f"{entry.short}: audio hash differs from the manifest")
    return problems


def _report(problems: list[str], total: int, what: str) -> int:
    for problem in problems:
        print(f"FAIL {problem}", file=sys.stderr)
    bad = len({p.split(":", 1)[0] for p in problems})
    print(f"collect_clips: {total - bad}/{total} {what}: " + ("FAIL" if problems else "OK"))
    return 1 if problems else 0


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".part-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _copy_verified(src: Path, dst: Path, expected_sha: str) -> bool:
    """Copy ``src`` to ``dst`` and re-hash what was written. False when ``dst`` already matched."""
    if dst.is_file() and sha256_file(dst)[0] == expected_sha:
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dst.parent, prefix=".part-")
    os.close(fd)
    try:
        shutil.copyfile(src, tmp)
        if sha256_file(Path(tmp))[0] != expected_sha:
            raise ClipError(f"{dst.stem[:12]}: copy does not match its hash (source changed or disk error)")
        os.chmod(tmp, 0o644)
        os.replace(tmp, dst)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return True


def index_text(lines: dict[str, str]) -> str:
    """``sha256sum`` format (two spaces: text mode), sorted by path, so the file is reproducible."""
    return "".join(f"{digest}  {name}\n" for name, digest in sorted(lines.items()))


def read_index(path: Path) -> dict[str, str]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise ClipError(f"{INDEX_NAME} cannot be read ({type(exc).__name__})") from exc
    found: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([0-9a-f]{64}) [ *](.+)", line)
        if not match or match.group(2) in found:
            raise ClipError(f"{INDEX_NAME} has a malformed or repeated line")
        found[match.group(2)] = match.group(1)
    return found


def cmd_verify(args: argparse.Namespace) -> int:
    entries = load_entries(args.manifest)
    folder = clip_folder(args.clips, args.prefix)
    problems = check_folder(folder, entries)
    status = _report(problems, len(entries), "manifest clips present with matching hash")
    if status == 0 and args.index is not None:
        lines = {f"{EXPORT_CLIPS}/{e.sha}.mp3": e.audio_sha256 for e in entries}
        _write_atomic(args.index, index_text(lines).encode("utf-8"))
        print(f"collect_clips: hash index written ({len(lines)} lines)")
    return status


def cmd_export(args: argparse.Namespace) -> int:
    entries = load_entries(args.manifest)
    folder = clip_folder(args.clips, args.prefix)
    out: Path = args.out
    store, target = args.clips.resolve(), out.resolve()
    if target == store or store in target.parents:
        raise ClipError("--out is inside the clip store; choose a folder outside it")
    problems = check_folder(folder, entries)
    if problems:
        return _report(problems, len(entries), "manifest clips present with matching hash")
    manifest_bytes = args.manifest.read_bytes()
    lines = {MANIFEST_NAME: hashlib.sha256(manifest_bytes).hexdigest()}
    copied = 0
    for entry in entries:
        name = f"{EXPORT_CLIPS}/{entry.sha}.mp3"
        copied += _copy_verified(folder / f"{entry.sha}.mp3", out / name, entry.audio_sha256)
        lines[name] = entry.audio_sha256
        sidecar = folder / f"{entry.sha}.voice"
        if sidecar.is_file():
            digest = sha256_file(sidecar)[0]
            _copy_verified(sidecar, out / EXPORT_CLIPS / sidecar.name, digest)
            lines[f"{EXPORT_CLIPS}/{sidecar.name}"] = digest
        else:
            (out / EXPORT_CLIPS / sidecar.name).unlink(missing_ok=True)
        timing = folder / f"{entry.sha}{ALIGN_SUFFIX}"
        if timing.is_file():
            digest = sha256_file(timing)[0]
            _copy_verified(timing, out / EXPORT_CLIPS / timing.name, digest)
            lines[f"{EXPORT_CLIPS}/{timing.name}"] = digest
        else:
            (out / EXPORT_CLIPS / timing.name).unlink(missing_ok=True)
    _write_atomic(out / MANIFEST_NAME, manifest_bytes)
    _write_atomic(out / INDEX_NAME, index_text(lines).encode("utf-8"))
    print(f"collect_clips: {len(entries)}/{len(entries)} clips exported ({copied} copied): OK")
    return 0


def check_export(source: Path, entries: list[Entry]) -> list[str]:
    """Problems with an exported folder: index against the files, and the files against the manifest."""
    index = read_index(source / INDEX_NAME)
    allowed = {MANIFEST_NAME}
    for entry in entries:
        allowed.add(f"{EXPORT_CLIPS}/{entry.sha}.mp3")
        allowed.add(f"{EXPORT_CLIPS}/{entry.sha}.voice")
        allowed.add(f"{EXPORT_CLIPS}/{entry.sha}{ALIGN_SUFFIX}")
    problems: list[str] = []
    if any(name not in allowed for name in index):
        problems.append("index: lists a file that is not a manifest clip")
    manifest_file = source / MANIFEST_NAME
    if index.get(MANIFEST_NAME) != sha256_file(manifest_file)[0]:
        problems.append("manifest: does not match the index")
    for entry in entries:
        name = f"{EXPORT_CLIPS}/{entry.sha}.mp3"
        if index.get(name) != entry.audio_sha256:
            problems.append(f"{entry.short}: index does not match the manifest")
        for sidecar, what in (
            (f"{EXPORT_CLIPS}/{entry.sha}.voice", "voice sidecar"),
            (f"{EXPORT_CLIPS}/{entry.sha}{ALIGN_SUFFIX}", "letter timing"),
        ):
            if sidecar in index:
                path = source / sidecar
                if not path.is_file() or sha256_file(path)[0] != index[sidecar]:
                    problems.append(f"{entry.short}: {what} does not match the index")
    done = {p.split(":", 1)[0] for p in problems}
    problems += [p for p in check_folder(source / EXPORT_CLIPS, entries) if p.split(":", 1)[0] not in done]
    return problems


def cmd_import(args: argparse.Namespace) -> int:
    source: Path = args.source
    bundled = source / MANIFEST_NAME
    entries = load_entries(bundled)
    if args.manifest is not None:
        wanted = load_entries(args.manifest)
        if wanted != entries:
            raise ClipError("the export was made from a different manifest than --manifest")
    problems = check_export(source, entries)
    if problems:
        return _report(problems, len(entries), "exported clips match the manifest")
    index = read_index(source / INDEX_NAME)
    folder = args.clips / args.prefix
    copied = 0
    for entry in entries:
        clip = folder / f"{entry.sha}.mp3"
        copied += _copy_verified(source / EXPORT_CLIPS / clip.name, clip, entry.audio_sha256)
        sidecar = clip.with_suffix(".voice")
        if f"{EXPORT_CLIPS}/{sidecar.name}" in index:
            fingerprint = (source / EXPORT_CLIPS / sidecar.name).read_bytes()
        else:
            fingerprint = entry.fingerprint.encode("utf-8") if entry.fingerprint else b""
        if fingerprint and not (sidecar.is_file() and sidecar.read_bytes() == fingerprint):
            _write_atomic(sidecar, fingerprint)
        timing = f"{EXPORT_CLIPS}/{entry.sha}{ALIGN_SUFFIX}"
        if timing in index:
            _copy_verified(source / timing, folder / f"{entry.sha}{ALIGN_SUFFIX}", index[timing])
        # A manifest clip is static: it must not carry the mark that lets the retention job delete it.
        clip.with_suffix(".session").unlink(missing_ok=True)
    problems = check_folder(folder, entries)
    status = _report(problems, len(entries), "clips in the store with matching hash")
    if status == 0:
        print(f"collect_clips: {copied} copied, {len(entries) - copied} already there")
    return status


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Verify the clip store by hash and move it as plain folders (no network).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "--clips", type=Path, required=True, help="clip store root, or the folder with the .mp3 files"
        )
        p.add_argument(
            "--prefix", default=DEFAULT_PREFIX, help="folder under the store root (default: clips/)"
        )

    verify = sub.add_parser("verify", help="check every manifest clip by size and sha256")
    common(verify)
    verify.add_argument("--manifest", type=Path, required=True)
    verify.add_argument("--index", type=Path, help="write the sha256 list here when everything verifies")
    verify.set_defaults(run=cmd_verify)

    export = sub.add_parser("export", help="verify, then copy the manifest clips to a portable folder")
    common(export)
    export.add_argument("--manifest", type=Path, required=True)
    export.add_argument("--out", type=Path, required=True, help="destination folder, outside the store")
    export.set_defaults(run=cmd_export)

    imp = sub.add_parser("import", help="check an exported folder, then copy it into a filesystem clip store")
    common(imp)
    imp.add_argument("--from", dest="source", type=Path, required=True, help="folder written by export")
    imp.add_argument("--manifest", type=Path, help="also require the export to match this manifest")
    imp.set_defaults(run=cmd_import)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.run(args))
    except ClipError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        print("collect_clips: FAIL")
        return 1
    except OSError as exc:
        # The error text can carry a path; the class and errno name are enough to act on.
        print(f"FAIL file system error ({type(exc).__name__})", file=sys.stderr)
        print("collect_clips: FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
