#!/usr/bin/env bash
# Makes the media pack: the voice clips and lip-synced line videos that are not in git, in one file that
# `install.sh --media FILE` (or `onvizitctl media import FILE`) adds to an installed pod.
#
#   scripts/bundle/media_pack.sh --clips DIR [--videos DIR] [--out DIR]
#
#   --clips DIR    a clip export (scripts/bundle/collect_clips.py export), checked against
#                  content/clips/manifest.json; each clip's letter timing (<sha>.align.json, made by
#                  `python -m onvizit_inference.voice.align_clips` before the export) travels beside it
#   --videos DIR   the render folder of the line videos (<text sha>.mp4), checked against
#                  assets/mascot/line_videos.json; left out, the pack carries clips only
#   --masters DIR  where the original masters are (owner decision 110: kept at the quality the provider
#                  returned). Every clip or video whose entry names one ("master": {"object_key", "sha256"})
#                  must have it here, as DIR/<file name>, and it travels in the pack beside the playback copy.
#                  Default: the clip export's masters/ folder. Masters are large: a pack with them is
#                  several times the size of one without
#   --out DIR      default dist/
#
# With --videos the pack also carries mascot/mouth/<sha>.json, each clip's mouth envelope, made here from the
# pack's own clips (needs ffmpeg).
#
# Output: onvizit-media-<first 12 of the clip manifest sha256>.tar and its .sha256. The pack fits every
# release built from the same clip manifest (BUNDLE.json clip_manifest_sha256). Nothing is written unless
# every clip and video verifies. Making one from the running cloud pod: docs/ops/install.md.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
clips_dir=""
videos_dir=""
masters_dir=""
out="$root/dist"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --clips) clips_dir=$2; shift ;;
    --videos) videos_dir=$2; shift ;;
    --masters) masters_dir=$2; shift ;;
    --out) out=$2; shift ;;
    -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "media_pack: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
[[ -n "$clips_dir" ]] || { echo "media_pack: give --clips DIR (a clip export)" >&2; exit 2; }

manifest=content/clips/manifest.json
index=assets/mascot/line_videos.json
manifest_sha=$(sha256sum "$manifest" | cut -d' ' -f1)
name="onvizit-media-${manifest_sha:0:12}"
mkdir -p "$out"
out="$(cd "$out" && pwd)"
work=$(mktemp -d "${TMPDIR:-/var/tmp}/onvizit-media.XXXXXX")
trap 'rm -rf "$work"' EXIT
pack="$work/$name"
mkdir -p "$pack/clips"

python3 scripts/bundle/collect_clips.py import --from "$clips_dir" --clips "$work/store" --manifest "$manifest" >/dev/null
cp "$work"/store/clips/*.mp3 "$pack/clips/"
# The clips' letter timing for the read-along, where the export has it (provider or forced alignment).
find "$work/store/clips" -maxdepth 1 -name '*.align.json' -exec cp {} "$pack/clips/" \;
cp "$manifest" "$pack/clips-manifest.json"
clips=$(find "$pack/clips" -name '*.mp3' | wc -l)
videos=0
videos_sha=""
if [[ -n "$videos_dir" ]]; then
  python3 scripts/bundle/collect_videos.py install --videos "$videos_dir" --out "$pack/mascot" \
    --index "$index" --clip-manifest "$manifest" >/dev/null
  cp "$index" "$pack/line_videos.json"
  videos=$(find "$pack/mascot/lines" -name '*.mp4' | wc -l)
  videos_sha=$(sha256sum "$index" | cut -d' ' -f1)
  # The mouth envelope of every clip (services/inference voice/mouth.py): the booth opens the character's
  # mouth with the voice of a line that has no lip-synced video, served at /media/mascot/mouth/<sha>.json.
  # Only beside the videos: a pack with a mascot folder is what the booth's gateway serves at /media/mascot.
  uv run --no-sync python -m onvizit_inference.voice.mouth --clips "$pack/clips" --out "$pack/mascot/mouth"
fi
# The original masters named in the manifest and the video index, each checked by hash.
masters=$(python3 - "$manifest" "${videos_dir:+$index}" "${masters_dir:-$clips_dir/masters}" "$pack" <<'PY'
import hashlib, json, shutil, sys
from pathlib import Path
manifest, index, source, pack = sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
entries = [("clips", e) for e in json.loads(Path(manifest).read_text()).values()]
if index:
    entries += [("videos", e) for e in json.loads(Path(index).read_text())["lines"].values()]
count = 0
for kind, entry in entries:
    master = entry.get("master") if isinstance(entry, dict) else None
    if not isinstance(master, dict):
        continue
    name, digest = str(master.get("object_key", "")), str(master.get("sha256", ""))
    path = source / name
    if Path(name).name != name or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        sys.exit(f"media_pack: master {name[:24]!r} is missing from {source} or differs from its entry")
    (pack / "masters" / kind).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, pack / "masters" / kind / name)
    count += 1
print(count)
PY
)
printf '{\n "schema": 1,\n "clip_manifest_sha256": "%s",\n "line_videos_sha256": "%s",\n "clips": %d,\n "videos": %d,\n "masters": %d\n}\n' \
  "$manifest_sha" "$videos_sha" "$clips" "$videos" "$masters" >"$pack/MEDIA.json"
(cd "$pack" && find . -type f | sed 's|^\./||' | LC_ALL=C sort | xargs -d '\n' sha256sum) >"$work/sums"
mv "$work/sums" "$pack/SHA256SUMS"

# The installer's own check, before anything is written to --out.
uv run --no-sync python -c 'import sys; from pathlib import Path; from onvizit_ctl import media; media.check(Path(sys.argv[1]))' "$pack"

tar --sort=name --owner=0 --group=0 --numeric-owner --mtime=@0 -C "$work" -cf "$out/$name.tar.new" "$name"
mv "$out/$name.tar.new" "$out/$name.tar"
(cd "$out" && sha256sum "$name.tar" >"$name.tar.sha256")
echo "media_pack: $out/$name.tar ($clips clips, $videos videos, $masters masters, $(du -h "$out/$name.tar" | cut -f1))"
