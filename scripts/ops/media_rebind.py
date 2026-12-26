#!/usr/bin/env python3
"""Bind the media in place to the release it serves, when deltas left it bound to an older one.

A pack imported for clip manifest A and extended by deltas (A -> B -> C) is bound to {A, C}
(``MEDIA.json``: ``release_clip_manifest_sha256`` = A, ``clip_manifest_sha256`` = C). A release built for B
then finds "no media for this release", although the media holds every clip of B. This checks that it does,
entry for entry and file for file, and only then sets ``release_clip_manifest_sha256`` to B (and its line
in ``SHA256SUMS``), keeping a copy of both files. Standard library only; it changes nothing on any doubt.

    python3 scripts/ops/media_rebind.py MEDIA_DIR RELEASE_DIR [--yes]

MEDIA_DIR: the media in place (``onvizitctl media status`` prints it); RELEASE_DIR: the current release
(the folder holding BUNDLE.json and knowledge/). Without --yes it only reports.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import time
from pathlib import Path


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def fail(msg: str) -> int:
    print(f"media_rebind: refused: {msg}", file=sys.stderr)
    return 1


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    media, release = Path(args[0]), Path(args[1])
    yes = "--yes" in argv
    info_path, sums_path, man_path = media / "MEDIA.json", media / "SHA256SUMS", media / "clips-manifest.json"
    rel_man_path = release / "knowledge" / "content" / "clips" / "manifest.json"
    try:
        want = json.loads((release / "BUNDLE.json").read_text(encoding="utf-8"))["clip_manifest_sha256"]
        info = json.loads(info_path.read_text(encoding="utf-8"))
        sums = {}
        for line in sums_path.read_text(encoding="utf-8").splitlines():
            digest, _, rel = line.partition("  ")
            sums[rel] = digest
        pack = json.loads(man_path.read_text(encoding="utf-8"))
        rel_man = json.loads(rel_man_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError) as exc:
        return fail(f"cannot read the media or the release ({type(exc).__name__})")
    if sha_file(rel_man_path) != want:
        return fail("the release's clip manifest is not the one its BUNDLE.json names")
    if sums.get("clips-manifest.json") != sha_file(man_path) or sums.get("clips-manifest.json") != info.get(
        "clip_manifest_sha256"
    ):
        return fail("the media's clip manifest does not match SHA256SUMS / MEDIA.json")
    if sums.get("MEDIA.json") != sha_file(info_path):
        return fail("MEDIA.json does not match SHA256SUMS")
    bound = {info.get("clip_manifest_sha256"), info.get("release_clip_manifest_sha256")}
    print(
        f"media: {str(info.get('clip_manifest_sha256'))[:12]}, "
        f"bound to {sorted(str(b)[:12] for b in bound if b)}; release needs {want[:12]}"
    )
    if want in bound:
        print("media_rebind: already bound to this release; nothing to do")
        return 0
    missing = [k for k in rel_man if k not in pack]
    differ = [k for k in rel_man if k in pack and pack[k] != rel_man[k]]
    if missing or differ:
        return fail(
            f"the media lacks {len(missing)} and differs on {len(differ)} "
            f"of the release's {len(rel_man)} clips"
        )
    bad = []
    for k, entry in rel_man.items():
        clip = media / "clips" / f"{k}.mp3"
        if (
            not clip.is_file()
            or sums.get(f"clips/{k}.mp3") != entry.get("audio_sha256")
            or sha_file(clip) != entry.get("audio_sha256")
        ):
            bad.append(k)
    if bad:
        return fail(f"{len(bad)} of the release's clip files are missing or differ (first {bad[0][:12]})")
    print(
        f"media_rebind: the media holds all {len(rel_man)} clips of release manifest {want[:12]}, "
        "entries and files identical"
    )
    if not yes:
        print(
            "media_rebind: run again with --yes to bind it (MEDIA.json and its SHA256SUMS line; copies kept)"
        )
        return 0
    # The copies go beside the media folder, never in it: the folder must stay exactly its SHA256SUMS.
    stamp = time.strftime("%Y%m%dT%H%M%S")
    backup = media.parent / f"{media.name}-before-rebind-{stamp}"
    backup.mkdir()
    for p in (info_path, sums_path):
        shutil.copy2(p, backup / p.name)
    info["release_clip_manifest_sha256"] = want
    text = json.dumps(info, indent=1, sort_keys=True) + "\n"
    tmp = info_path.with_name("MEDIA.json.rebind-tmp")
    tmp.write_text(text, encoding="utf-8")
    sums["MEDIA.json"] = hashlib.sha256(text.encode("utf-8")).hexdigest()
    stmp = sums_path.with_name("SHA256SUMS.rebind-tmp")
    stmp.write_text("".join(f"{d}  {r}\n" for r, d in sorted(sums.items())), encoding="utf-8")
    tmp.replace(info_path)
    stmp.replace(sums_path)
    print(f"media_rebind: bound to {want[:12]}; the two files as they were: {backup.name}/")
    print("next: onvizitctl media status; onvizitctl restart")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
