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
#   --bundle        also pack everything into ONE file, onvizit-kit-<version>.tar (+ .sha256), with an
#                   install.sh inside: on the server `tar -xf` it and run `sudo sh install.sh` (offline)
#   --to DEST       then copy the files (with --bundle: the one kit file) to DEST:/var/tmp with scp
#
# Needs: gh (signed in, with access to the repository), unzip, sha256sum, scp for --to.
# The media pack comes from the branch media/pack and must fit the install file's clip manifest; the
# installer refuses one that does not, so a wrong pair can never be installed.
set -euo pipefail
repo=ArioMoniri/-nvizit-
out=./onvizit-kit
release="" run="" dest="" bundle=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release) release=$2; shift ;;
    --run) run=$2; shift ;;
    --out) out=$2; shift ;;
    --to) dest=$2; shift ;;
    --bundle) bundle=1 ;;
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
sha256sum -c ./onvizit-*.run.sha256 ./onvizit-media-*.tar.sha256
echo "move-kit: ready in $out"
ls -l "$out"

# 4. One file for the server: the install file, the media pack, their checksums and install.sh.
if [[ $bundle -eq 1 ]]; then
  run_file=$(ls onvizit-*-linux-x86_64.run | head -1)
  version=${run_file#onvizit-}
  version=${version%-linux-x86_64.run}
  kit="onvizit-kit-$version"
  rm -rf "$tmp/$kit" && mkdir "$tmp/$kit"
  cp ./onvizit-*.run ./onvizit-*.run.sha256 ./onvizit-media-*.tar ./onvizit-media-*.tar.sha256 "$tmp/$kit/"
  cat > "$tmp/$kit/install.sh" <<'KIT'
#!/bin/sh
# Install Önvizit from this kit on the hospital server, offline (no GitHub, no internet needed).
#   sudo sh install.sh              first install: bundled PostgreSQL, voices and videos
#   sudo sh install.sh --upgrade    a newer kit over an installed pod (keeps the previous version)
# Any other option is passed to the installer (docs/ops/install.md). After a container restart:
#   /opt/onvizit/bin/onvizitctl boot
set -eu
cd "$(dirname "$0")"
sha256sum -c ./*.sha256
run=$(ls onvizit-*-linux-x86_64.run | head -n 1)
media=$(ls onvizit-media-*.tar | head -n 1)
if [ "${1:-}" = "--upgrade" ]; then
  shift
  exec sh "./$run" --upgrade --media "./$media" "$@"
fi
exec sh "./$run" --local-db --media "./$media" "$@"
KIT
  chmod +x "$tmp/$kit/install.sh"
  tar -C "$tmp" -cf "$kit.tar" "$kit"
  sha256sum "$kit.tar" > "$kit.tar.sha256"
  echo "move-kit: one file for the server: $out/$kit.tar"
fi

# 5. Copy to the server.
if [[ -n "$dest" ]]; then
  if [[ $bundle -eq 1 ]]; then
    scp ./onvizit-kit-*.tar ./onvizit-kit-*.tar.sha256 "$dest:/var/tmp/"
  else
    scp ./onvizit-*.run ./onvizit-*.run.sha256 ./onvizit-media-*.tar ./onvizit-media-*.tar.sha256 "$dest:/var/tmp/"
  fi
  echo "move-kit: copied to $dest:/var/tmp"
fi
