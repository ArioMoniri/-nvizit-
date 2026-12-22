#!/usr/bin/env bash
# Re-encodes the lip-synced line videos for smooth playback in the booth, without a new render (no Higgsfield
# spend). The lips stay exactly as rendered; only the encoding changes:
#   H.264 Main, yuv420p, 25 fps constant, no B-frames (lower decode latency on kiosk hardware), a keyframe every
#   12 frames with the first one at 0 (a correction seek decodes at most half a second), +faststart (moov
#   first), no audio track (the voice clip is the clock: apps/patient-web/src/lib/voiceClock.ts).
#
#   scripts/bundle/remux_line_videos.sh --in LIPSYNC_DIR --out DIR [--index assets/mascot/line_videos.json]
#
# Writes DIR/<sha>.mp4 for every line of the index and DIR/line_videos.json: the index with each video's new
# video_sha256 and bytes (audio_sha256, masters and everything else kept). Build the next media pack with
#   scripts/bundle/media_pack.sh --clips ... --videos DIR   (after copying DIR/line_videos.json over the index)
# Needs ffmpeg and ffprobe.
set -euo pipefail
in="" out="" index=assets/mascot/line_videos.json
while [[ $# -gt 0 ]]; do
  case "$1" in
    --in) in=$2; shift ;;
    --out) out=$2; shift ;;
    --index) index=$2; shift ;;
    -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "remux_line_videos: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
[[ -n "$in" && -n "$out" ]] || { echo "remux_line_videos: give --in DIR and --out DIR" >&2; exit 2; }
mkdir -p "$out"
keys=$(python3 -c 'import json,sys; print("\n".join(json.load(open(sys.argv[1]))["lines"]))' "$index")
for key in $keys; do
  src="$in/$key.mp4"
  [[ -f "$src" ]] || { echo "remux_line_videos: $key.mp4 is missing from $in" >&2; exit 1; }
  ffmpeg -v error -y -i "$src" -an -c:v libx264 -profile:v main -level 3.1 -pix_fmt yuv420p -r 25 -fps_mode cfr \
    -g 12 -keyint_min 12 -sc_threshold 0 -bf 0 -crf 18 -preset slow -movflags +faststart "$out/$key.mp4.new"
  # The lips must keep their timing: same duration to the frame.
  a=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$src")
  b=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$out/$key.mp4.new")
  python3 -c 'import sys; sys.exit(abs(float(sys.argv[1]) - float(sys.argv[2])) > 0.041)' "$a" "$b" ||
    { echo "remux_line_videos: $key changed length ($a s -> $b s)" >&2; exit 1; }
  mv "$out/$key.mp4.new" "$out/$key.mp4"
done
python3 - "$index" "$out" <<'PY'
import hashlib, json, sys
from pathlib import Path
index, out = Path(sys.argv[1]), Path(sys.argv[2])
doc = json.loads(index.read_text(encoding="utf-8"))
for key, entry in doc["lines"].items():
    body = (out / f"{key}.mp4").read_bytes()
    entry["video_sha256"], entry["bytes"] = hashlib.sha256(body).hexdigest(), len(body)
(out / "line_videos.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"remux_line_videos: {len(doc['lines'])} videos in {out}")
PY
