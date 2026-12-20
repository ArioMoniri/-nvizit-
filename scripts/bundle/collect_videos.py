#!/usr/bin/env python3
"""Put the lip-synced line videos of the mascot into a bundle (standard library only, no network).

The videos are not in git: ``assets/mascot/line_videos.json`` lists every one with its size and sha256,
keyed by the clip key of the line it was rendered for (sha256 of the spoken text, the key of
``content/clips/manifest.json``). The files come from the folder the render wrote (``<text sha>.mp4``).

    collect_videos.py install --videos DIR --out MEDIA_MASCOT_DIR [--index assets/mascot/line_videos.json]

Every listed video is checked by size and sha256 and copied to ``<out>/lines/<text sha>.mp4``; the booth's
index ``<out>/lines/index.json`` (``{"schema": 1, "lines": {"<text sha>": {"duration_ms": N, "audio_sha256":
"<hex>"}}}``) is written last. ``audio_sha256`` names the voice clip the video was lip-synced to: when the
pod regenerates that clip (a higher quality, owner decision 110) the speech service moves the line to
``"stale"`` and the booth shows the listening pose for it until the video is made again. The gateway serves ``<out>`` at ``/media/mascot``; the stage plays a line's video together
with its voice clip. A listed video whose voice clip is not in the clip manifest is refused: a video is
never played without the exact voice it was lip-synced to. Nothing is written unless everything verifies.

Exit 0 when every listed video is installed, 1 otherwise. Output is counts and hash prefixes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

SHA = re.compile(r"^[0-9a-f]{64}$")
REPO = Path(__file__).resolve().parents[2]
DEFAULT_INDEX = REPO / "assets" / "mascot" / "line_videos.json"
DEFAULT_CLIPS = REPO / "content" / "clips" / "manifest.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def problems(index: dict, clips: dict, videos: Path) -> list[str]:
    """What stops the install; empty when every listed video is present and matches."""
    if index.get("schema") != 1 or not isinstance(index.get("lines"), dict):
        return ["index: unsupported schema"]
    out: list[str] = []
    for sha, entry in sorted(index["lines"].items()):
        short = sha[:12]
        if not SHA.match(sha) or not isinstance(entry, dict):
            out.append(f"{short}: malformed entry")
            continue
        clip = clips.get(sha)
        if not isinstance(clip, dict) or clip.get("audio_sha256") != entry.get("audio_sha256"):
            out.append(f"{short}: its voice clip is not the one in the clip manifest")
        if not isinstance(entry.get("duration_ms"), int) or entry["duration_ms"] <= 0:
            out.append(f"{short}: bad duration_ms")
        path = videos / f"{sha}.mp4"
        if not path.is_file():
            out.append(f"{short}: video missing")
        elif path.stat().st_size != entry.get("bytes") or _sha256(path) != entry.get("video_sha256"):
            out.append(f"{short}: video differs from the index")
    return out


def install(index_path: Path, clips_path: Path, videos: Path, out: Path) -> int:
    index = json.loads(index_path.read_text(encoding="utf-8"))
    clips = json.loads(clips_path.read_text(encoding="utf-8"))
    found = problems(index, clips, videos)
    for p in found:
        print(f"FAIL {p}", file=sys.stderr)
    if found:
        print(f"collect_videos: {len(index.get('lines') or {})} listed: FAIL")
        return 1
    lines = out / "lines"
    lines.mkdir(parents=True, exist_ok=True)
    for sha in index["lines"]:
        shutil.copyfile(videos / f"{sha}.mp4", lines / f"{sha}.mp4")
    booth = {
        "schema": 1,
        "lines": {
            s: {"duration_ms": e["duration_ms"], "audio_sha256": e["audio_sha256"]}
            for s, e in sorted(index["lines"].items())
        },
    }
    (lines / "index.json").write_text(json.dumps(booth, indent=1) + "\n", encoding="utf-8")
    print(f"collect_videos: {len(index['lines'])} videos installed: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("install", help="verify the listed videos and copy them with the booth index")
    p.add_argument("--videos", type=Path, required=True, help="folder with <text sha>.mp4 files")
    p.add_argument("--out", type=Path, required=True, help="the bundle's media/mascot folder")
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    p.add_argument("--clip-manifest", type=Path, default=DEFAULT_CLIPS)
    args = parser.parse_args(argv)
    return install(args.index, args.clip_manifest, args.videos, args.out)


if __name__ == "__main__":
    sys.exit(main())
