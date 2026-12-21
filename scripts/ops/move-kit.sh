#!/usr/bin/env bash
# Offline move kit (RB-56): run on a computer that can reach GitHub (the hospital server cannot).
# It downloads the install file and the media pack, checks both, and with --to copies them to the server.
#
#   scripts/ops/move-kit.sh [--release vX.Y.Z | --run RUN_ID] [--out DIR] [--to USER@SERVER]
#
#   (default)       the install file of the newest successful `bundle` run on main (a workflow artifact,
#                   kept 90 days)
#   --release TAG   the install file of a GitHub Release instead (made by a v* tag)
#   --run RUN_ID    the artifact of that `bundle` run
#   --out DIR       where the files go (default ./onvizit-kit)
#   --to DEST       then copy the four files to DEST:/var/tmp with scp (DEST = user@server)
#
# Needs: gh (signed in, with access to the repository), unzip, sha256sum, scp for --to.
# The media pack comes from the branch media/pack and must fit the install file's clip manifest; the
# installer refuses one that does not, so a wrong pair can never be installed.
set -euo pipefail
repo=ArioMoniri/-nvizit-
out=./onvizit-kit
release="" run="" dest=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release) release=$2; shift ;;
    --run) run=$2; shift ;;
    --out) out=$2; shift ;;
    --to) dest=$2; shift ;;
    -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "move-kit: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
mkdir -p "$out"
out="$(cd "$out" && pwd)"

# 1. The install file (.run) and its .sha256 (REST calls only).
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
if [[ -n "$release" ]]; then
  gh api "repos/$repo/releases/tags/$release" --jq '.assets[] | select(.name | test("^onvizit-.*\\.run")) | "\(.id) \(.name)"' |
    while read -r id file; do
      gh api -H "Accept: application/octet-stream" "repos/$repo/releases/assets/$id" > "$out/$file"
    done
else
  if [[ -z "$run" ]]; then
    run=$(gh api "repos/$repo/actions/workflows/bundle.yml/runs?branch=main&status=success&per_page=1" \
      --jq '.workflow_runs[0].id')
  fi
  [[ -n "$run" && "$run" != null ]] || { echo "move-kit: no successful bundle run on main" >&2; exit 1; }
  artifact=$(gh api "repos/$repo/actions/runs/$run/artifacts" --jq '[.artifacts[] | select(.expired|not)][0].id')
  [[ -n "$artifact" && "$artifact" != null ]] || { echo "move-kit: run $run has no artifact left" >&2; exit 1; }
  gh api "repos/$repo/actions/artifacts/$artifact/zip" > "$tmp/bundle.zip"
  (cd "$out" && unzip -o -q "$tmp/bundle.zip")
fi

# 2. The media pack (voices and videos) from the branch media/pack.
for file in $(gh api "repos/$repo/contents?ref=media/pack" --jq '.[].name | select(startswith("onvizit-media-"))'); do
  gh api -H "Accept: application/vnd.github.raw" "repos/$repo/contents/$file?ref=media/pack" > "$out/$file"
done

# 3. Check every file against its .sha256.
cd "$out"
sha256sum -c ./*.sha256
echo "move-kit: ready in $out"
ls -l "$out"

# 4. Copy to the server.
if [[ -n "$dest" ]]; then
  scp ./onvizit-*.run ./onvizit-*.run.sha256 ./onvizit-media-*.tar ./onvizit-media-*.tar.sha256 "$dest:/var/tmp/"
  echo "move-kit: copied to $dest:/var/tmp"
fi
