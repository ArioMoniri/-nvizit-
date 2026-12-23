#!/usr/bin/env python3
"""Make a media delta: the clips one clip manifest adds to another, for `onvizitctl media apply-delta`.

    python3 scripts/bundle/media_delta.py --from OLD_MANIFEST --to NEW_MANIFEST --clips DIR \
        [--masters DIR] [--mouth DIR] [--out DIR]
    python3 scripts/bundle/media_delta.py --from MANIFEST --to MANIFEST --mouth DIR [--out DIR]

--from / --to   two clip manifests (content/clips/manifest.json at two commits); every entry of --from must
                be in --to unchanged, and --to must be exactly --from plus the new entries as the clip build
                writes them, so the delta reproduces the new manifest byte for byte on the pod
--clips DIR     where the new clips are, as <sha>.mp3 (a clip export or the clip store)
--masters DIR   where a master that is not the clip file itself is, by its file name (default: --clips)
--mouth DIR     mouth envelopes (<clip sha>.json, services/inference voice/mouth.py): with two manifests, one
                for every new clip; with the same manifest twice, a delta of envelopes only: every envelope
                of DIR whose clip is in the manifest (each must name its clip's audio_sha256)
--out DIR       default dist/

Output: onvizit-media-delta-<from12>-<to12>.tar (envelopes only: ...-<sha12>-<sha12>-mouth.tar) and its
.sha256. Nothing is written unless every clip, master and envelope matches its entry. A master that is the
clip file itself (same hash) travels once, as the clip.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_text(manifest: dict) -> str:
    """As onvizit_inference.clipbuild.save_manifest writes it."""
    return json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, indent=2) + "\n"


def _mouth(mouth: Path, key: str, entry: dict) -> bytes | None:
    """The envelope of clip ``key`` from ``mouth``, checked against the clip's audio; None if absent."""
    path = mouth / f"{key}.json"
    if not path.is_file():
        return None
    data = path.read_bytes()
    try:
        doc = json.loads(data)
    except ValueError:
        doc = None
    if (
        not isinstance(doc, dict)
        or doc.get("schema") != 1
        or doc.get("audio_sha256") != entry.get("audio_sha256")
    ):
        sys.exit(f"media_delta: the mouth envelope of {key[:12]} is not the one of its clip")
    return data


def build_mouth(manifest: bytes, mouth: Path) -> tuple[str, dict[str, bytes]]:
    """A delta of mouth envelopes only, within one clip manifest."""
    entries = json.loads(manifest)
    files: dict[str, bytes] = {}
    for key, entry in sorted(entries.items()):
        data = _mouth(mouth, key, entry)
        if data is not None:
            files[f"mascot/mouth/{key}.json"] = data
    if not files:
        sys.exit("media_delta: no mouth envelope in --mouth belongs to a clip of the manifest")
    sha = sha256(manifest)
    name = f"onvizit-media-delta-{sha[:12]}-{sha[:12]}-mouth"
    info = {"schema": 1, "from_clip_manifest_sha256": sha, "to_clip_manifest_sha256": sha, "clips": 0}
    info["mouth"] = len(files)
    files["DELTA.json"] = (json.dumps(info, indent=1) + "\n").encode()
    files["SHA256SUMS"] = "".join(f"{sha256(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    return name, files


def build(
    old: bytes, new: bytes, clips: Path, masters: Path, mouth: Path | None = None
) -> tuple[str, dict[str, bytes]]:
    if old == new and mouth is not None:
        return build_mouth(new, mouth)
    start, goal = json.loads(old), json.loads(new)
    changed = [k for k, v in start.items() if goal.get(k) != v]
    if changed:
        sys.exit(f"media_delta: {len(changed)} entries of --from are missing or changed in --to")
    entries = {k: v for k, v in goal.items() if k not in start}
    if not entries:
        sys.exit("media_delta: --to adds no clips to --from")
    if manifest_text({**start, **entries}).encode("utf-8") != new:
        sys.exit("media_delta: --to is not --from plus its new entries as the clip build writes them")
    name = f"onvizit-media-delta-{sha256(old)[:12]}-{sha256(new)[:12]}"
    # Each entry keeps its field order: the pod rebuilds the manifest from these exact entries.
    entries_text = json.dumps(dict(sorted(entries.items())), ensure_ascii=False, indent=1) + "\n"
    files: dict[str, bytes] = {"manifest-entries.json": entries_text.encode()}
    for key, entry in sorted(entries.items()):
        body = (clips / f"{key}.mp3").read_bytes() if (clips / f"{key}.mp3").is_file() else b""
        if sha256(body) != entry.get("audio_sha256"):
            sys.exit(f"media_delta: clip {key[:12]} is missing from {clips} or differs from its entry")
        files[f"clips/{key}.mp3"] = body
        master = entry.get("master")
        if isinstance(master, dict) and master.get("sha256") != entry.get("audio_sha256"):
            path = masters / str(master.get("object_key", ""))
            data = path.read_bytes() if path.is_file() else b""
            if sha256(data) != master.get("sha256"):
                sys.exit(f"media_delta: the master of {key[:12]} is missing from {masters} or differs")
            files[f"masters/clips/{path.name}"] = data
        if mouth is not None:
            envelope = _mouth(mouth, key, entry)
            if envelope is None:
                sys.exit(f"media_delta: clip {key[:12]} has no mouth envelope in {mouth}")
            files[f"mascot/mouth/{key}.json"] = envelope
    info = {
        "schema": 1,
        "from_clip_manifest_sha256": sha256(old),
        "to_clip_manifest_sha256": sha256(new),
        "clips": len(entries),
    }
    if mouth is not None:
        info["mouth"] = sum(1 for k in files if k.startswith("mascot/mouth/"))
    files["DELTA.json"] = (json.dumps(info, indent=1) + "\n").encode()
    files["SHA256SUMS"] = "".join(f"{sha256(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    return name, files


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--from", dest="old", type=Path, required=True)
    p.add_argument("--to", dest="new", type=Path, required=True)
    p.add_argument("--clips", type=Path)
    p.add_argument("--masters", type=Path)
    p.add_argument("--mouth", type=Path)
    p.add_argument("--out", type=Path, default=Path("dist"))
    a = p.parse_args()
    old, new = a.old.read_bytes(), a.new.read_bytes()
    if a.clips is None and not (old == new and a.mouth is not None):
        p.error(
            "--clips is required (except for a delta of mouth envelopes only: the same manifest, --mouth)"
        )
    clips = a.clips or Path(".")
    name, files = build(old, new, clips, a.masters or clips, a.mouth)
    a.out.mkdir(parents=True, exist_ok=True)
    tar_path = a.out / f"{name}.tar"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as archive:
        top = tarfile.TarInfo(name)
        top.type, top.mode, top.mtime = tarfile.DIRTYPE, 0o755, 0
        archive.addfile(top)
        for rel in sorted(files):
            member = tarfile.TarInfo(f"{name}/{rel}")
            member.size, member.mode, member.mtime = len(files[rel]), 0o644, 0
            archive.addfile(member, io.BytesIO(files[rel]))
    tar_path.write_bytes(buf.getvalue())
    (a.out / f"{name}.tar.sha256").write_text(f"{sha256(buf.getvalue())}  {name}.tar\n")
    count = sum(1 for k in files if k.startswith("clips/"))
    mouths = sum(1 for k in files if k.startswith("mascot/mouth/"))
    print(f"media_delta: {tar_path} ({count} clips, {mouths} mouth envelopes, {len(buf.getvalue())} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
