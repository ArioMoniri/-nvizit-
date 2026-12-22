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
#                   install.sh inside: on the server `tar --no-same-owner -xf` it and run `sh install.sh`
#                   as root (offline; `sudo sh install.sh` where you are not root)
#   --offline       download nothing: check (and with --bundle pack) the files already in --out
#   --to DEST       then copy the files (with --bundle: the one kit file) to DEST:/var/tmp with scp
#
# Needs: gh (signed in, with access to the repository), unzip, sha256sum or shasum (macOS), scp for --to.
# Runs on Linux and macOS. On macOS the kit is packed without AppleDouble (._*) files and extended
# attributes, and every file in it is owned by root (uid and gid 0), whichever account packed it.
# The media pack comes from the branch media/pack: the one named after the install file's clip manifest
# (media/pack keeps the current pack and the one before, and media deltas). The installer refuses a pack
# that does not fit, so a wrong pair can never be installed.
set -euo pipefail
repo=ArioMoniri/-nvizit-
out=./onvizit-kit
release="" run="" dest="" bundle=0 offline=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release) release=$2; shift ;;
    --run) run=$2; shift ;;
    --out) out=$2; shift ;;
    --to) dest=$2; shift ;;
    --bundle) bundle=1 ;;
    --offline) offline=1 ;;
    -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "move-kit: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
mkdir -p "$out"
out="$(cd "$out" && pwd)"
# macOS: no AppleDouble (._*) copies of extended attributes in anything tar or cp writes.
export COPYFILE_DISABLE=1

# sha256sum where there is one (Linux, coreutils), else macOS's shasum.
sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$@"; else shasum -a 256 "$@"; fi
}

# A tar that writes no macOS metadata and makes every member root's (uid/gid 0, no account names).
pack() { # pack DIR NAME OUT.tar
  if [[ "$(tar --version 2>/dev/null)" == *bsdtar* ]]; then
    tar --no-mac-metadata --no-xattrs --uid 0 --gid 0 --uname root --gname root -C "$1" -cf "$3" "$2"
  else
    tar --owner=0 --group=0 --numeric-owner -C "$1" -cf "$3" "$2"
  fi
}

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
# 1. The install file (.run) and its .sha256 (REST calls only).
if [[ $offline -eq 1 ]]; then
  echo "move-kit: --offline, using the files in $out"
elif [[ -n "$release" ]]; then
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

cd "$out"
# The media pack for this release: media/pack keeps more than one (the current one and the one before),
# so the kit takes the one named after the clip manifest the install file was built from (BUNDLE.json).
bundle_manifest() {
  local lines
  lines=$(grep -a -m1 -oE '^lines=[0-9]+' "$1" | cut -d= -f2)
  [[ -n "$lines" ]] || return 0
  if tar --version 2>/dev/null | grep -q GNU; then
    tail -n +"$lines" "$1" | tar -xzOf - --wildcards '*BUNDLE.json' 2>/dev/null || true
  else
    tail -n +"$lines" "$1" | tar -xzOf - '*BUNDLE.json' 2>/dev/null || true
  fi | grep -oE '"clip_manifest_sha256": *"[0-9a-f]{64}"' | grep -oE '[0-9a-f]{64}' | head -1
}
run_file=$(ls onvizit-*-linux-x86_64.run | head -1)
want=$(bundle_manifest "$run_file")
[[ -n "$want" ]] || { echo "move-kit: $run_file does not name its clip manifest" >&2; exit 1; }
media_pack="onvizit-media-${want:0:12}.tar"
[[ $offline -eq 0 || -f "$media_pack" ]] || {
  echo "move-kit: no media pack for clip manifest ${want:0:12} (branch media/pack has: $(ls onvizit-media-*.tar 2>/dev/null | tr '\n' ' '))" >&2
  exit 1
}

# 2. The media pack for this release from the branch media/pack: only that one (not every pack there).
# Large files come from the raw file host, resumed after a dropped connection and retried until the pack
# matches its .sha256 (a cut stream never ends up in the kit).
# fetch NAME SUMFILE: one file from media/pack, resumed and retried until it matches its line in SUMFILE.
fetch() {
  local name=$1 sums=$2 attempt
  for attempt in 1 2 3 4; do
    if command -v curl >/dev/null 2>&1; then
      curl -fsSL --retry 8 --retry-delay 3 --retry-all-errors -C - -o "$name" \
        "https://raw.githubusercontent.com/$repo/$commit/$name" || true
    else
      gh api -H "Accept: application/vnd.github.raw" "repos/$repo/contents/$name?ref=$commit" > "$name" || true
    fi
    if grep -F "  $name" "$sums" | sha256 -c - >/dev/null 2>&1; then return 0; fi
    echo "move-kit: $name incomplete or damaged (attempt $attempt), downloading again" >&2
    rm -f "$name"
  done
  echo "move-kit: could not download $name intact" >&2
  return 1
}
raw() { gh api -H "Accept: application/vnd.github.raw" "repos/$repo/contents/$1?ref=$commit" 2>/dev/null; }
if [[ $offline -eq 0 ]]; then
  commit=$(gh api "repos/$repo/branches/media/pack" --jq '.commit.sha')
  if raw "$media_pack.sha256" > "$media_pack.sha256" && [[ -s "$media_pack.sha256" ]]; then
    fetch "$media_pack" "$media_pack.sha256" || exit 1
  elif raw "$media_pack.parts" > "$media_pack.parts" && [[ -s "$media_pack.parts" ]]; then
    # A pack over GitHub's 100 MB file limit is kept in parts: each part checked, then joined and checked whole.
    rm -f "$media_pack.sha256"
    parts=$(grep -oE "  $media_pack\.part-[0-9]+$" "$media_pack.parts" | sed 's/^  //' | LC_ALL=C sort)
    [[ -n "$parts" ]] || { echo "move-kit: $media_pack.parts lists no parts" >&2; exit 1; }
    for part in $parts; do fetch "$part" "$media_pack.parts" || exit 1; done
    # shellcheck disable=SC2086 # the part names have no spaces
    cat $parts > "$media_pack"
    grep -E "  $media_pack$" "$media_pack.parts" > "$media_pack.sha256"
    sha256 -c "$media_pack.sha256" >/dev/null || { echo "move-kit: joined $media_pack differs from its sum" >&2; exit 1; }
    # shellcheck disable=SC2086
    rm -f $parts "$media_pack.parts"
  else
    rm -f "$media_pack.sha256" "$media_pack.parts"
    echo "move-kit: media/pack has no $media_pack for clip manifest ${want:0:12}" >&2
    exit 1
  fi
fi
[[ -f "$media_pack" ]] || {
  echo "move-kit: no media pack for clip manifest ${want:0:12} in $out ($(ls onvizit-media-*.tar 2>/dev/null | tr '\n' ' '))" >&2
  exit 1
}

# 3. Check the install file and the media pack against their .sha256.
sha256 -c ./onvizit-*.run.sha256 "./$media_pack.sha256"
echo "move-kit: ready in $out (media pack $media_pack)"
ls -l "$out"

# 4. One file for the server: the install file, the media pack, their checksums and install.sh.
if [[ $bundle -eq 1 ]]; then
  run_file=$(ls onvizit-*-linux-x86_64.run | head -1)
  version=${run_file#onvizit-}
  version=${version%-linux-x86_64.run}
  kit="onvizit-kit-$version"
  rm -rf "${tmp:?}/$kit" && mkdir "$tmp/$kit"
  cp ./onvizit-*.run ./onvizit-*.run.sha256 "./$media_pack" "./$media_pack.sha256" "$tmp/$kit/"
  cat > "$tmp/$kit/install.sh" <<'KIT'
#!/bin/sh
# Install Önvizit from this kit on the hospital server, offline (no GitHub, no internet needed).
# Run it as root (logged in as root: no sudo needed; otherwise put sudo in front):
#   sh install.sh                   first install: bundled PostgreSQL, voices and videos
#   sh install.sh --upgrade         a newer kit over an installed pod (keeps the previous version)
# Any other option is passed to the installer (docs/ops/install.md), e.g. --prefix /data/onvizit.
# After a container restart: <prefix>/bin/onvizitctl boot (default prefix /opt/onvizit)
set -eu
cd "$(dirname "$0")"
sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$@"; else shasum -a 256 "$@"; fi
}
# Every checksum file of the kit; AppleDouble files (._*) a Mac may have added are not ours: skipped.
checked=0
for sum in ./*.sha256; do
  name=${sum##*/}
  case "$name" in ._*) continue ;; esac
  [ -f "$sum" ] || continue
  sha256 -c "$sum"
  checked=$((checked + 1))
done
[ "$checked" -ge 2 ] || { echo "install.sh: the kit's .sha256 files are missing" >&2; exit 11; }
run=$(ls onvizit-*-linux-x86_64.run | head -n 1)
media=$(ls onvizit-media-*.tar | head -n 1)
if [ "${1:-}" = "--upgrade" ]; then
  shift
  exec sh "./$run" --upgrade --media "./$media" "$@"
fi
exec sh "./$run" --local-db --media "./$media" "$@"
KIT
  chmod +x "$tmp/$kit/install.sh"
  find "$tmp/$kit" -name '._*' -exec rm -f {} +
  pack "$tmp" "$kit" "$kit.tar"
  sha256 "$kit.tar" > "$kit.tar.sha256"
  echo "move-kit: one file for the server: $out/$kit.tar"
fi

# 5. Copy to the server.
if [[ -n "$dest" ]]; then
  if [[ $bundle -eq 1 ]]; then
    scp ./onvizit-kit-*.tar ./onvizit-kit-*.tar.sha256 "$dest:/var/tmp/"
  else
    scp ./onvizit-*.run ./onvizit-*.run.sha256 "./$media_pack" "./$media_pack.sha256" "$dest:/var/tmp/"
  fi
  echo "move-kit: copied to $dest:/var/tmp"
fi
