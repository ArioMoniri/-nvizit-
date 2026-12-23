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
#   --media ID      the media pack onvizit-media-ID.tar instead of the one the install file pins (ID: the 12
#                   characters the installer names, the first of the kit's clip manifest sha256), from the
#                   tip of media/pack or, when the tip no longer holds it, from the newest commit that does
#   --offline       download nothing: check (and with --bundle pack) the files already in --out
#   --to DEST       then copy the files (with --bundle: the one kit file) to DEST:/var/tmp with scp
#
# Needs: gh (signed in, with access to the repository), unzip, sha256sum or shasum (macOS), scp for --to.
# Runs on Linux and macOS. On macOS the kit is packed without AppleDouble (._*) files and extended
# attributes, and every file in it is owned by root (uid and gid 0), whichever account packed it.
# The media pack comes from the branch media/pack: only the one the install file pins (media/pack keeps the
# current pack, the next one and media deltas; a pack over 100 MB is kept in parts and joined here). The
# installer refuses a pack that does not fit, so a wrong pair can never be installed. Only the pack the install
# file pins (CLIP_MANIFEST_SHA256 in its BUNDLE.env) is checked, packed and copied: older packs and older
# install files never travel (a download first clears the ones an earlier run left in --out).
set -euo pipefail
repo=ArioMoniri/-nvizit-
out=./onvizit-kit
release="" run="" dest="" media="" bundle=0 offline=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release) release=$2; shift ;;
    --run) run=$2; shift ;;
    --out) out=$2; shift ;;
    --to) dest=$2; shift ;;
    --media) media=$2; shift ;;
    --bundle) bundle=1 ;;
    --offline) offline=1 ;;
    -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "move-kit: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
[[ -z "$media" || "$media" =~ ^[0-9a-f]{12}$ ]] ||
  { echo "move-kit: --media takes the pack's 12-character id, e.g. --media 5f82d1007a8f" >&2; exit 2; }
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
die() { echo "move-kit: $*" >&2; exit 1; }
# 1. The install file (.run) and its .sha256 (REST calls only).
if [[ $offline -eq 0 ]]; then # an earlier run's files are another version: never mixed into this kit
  rm -f "$out"/onvizit-*.run "$out"/onvizit-*.run.sha256 "$out"/onvizit-media-*.tar "$out"/onvizit-media-*.tar.sha256 \
    "$out"/onvizit-media-*.tar.parts "$out"/onvizit-media-*.tar.part-* "$out"/onvizit-kit-*.tar "$out"/onvizit-kit-*.tar.sha256
fi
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

# The install file and the clip manifest it pins (BUNDLE.env), read before any media is fetched.
cd "$out"
runs=(onvizit-*-linux-x86_64.run)
[[ -f "${runs[0]}" ]] || die "no onvizit-<v>-linux-x86_64.run in $out"
[[ ${#runs[@]} -eq 1 ]] || die "more than one install file in $out (${runs[*]}): keep the one to install"
run_file=${runs[0]}
version=${run_file#onvizit-}
version=${version%-linux-x86_64.run}
# The clip manifest the install file was built for, read from its payload (selfextract.sh: lines=N).
pinned_sha() {
  local lines env
  lines=$(head -n 40 "$run_file" | sed -n 's/^lines=\([0-9][0-9]*\)$/\1/p' | head -n 1)
  [[ -n "$lines" ]] || return 0
  env=$({ tail -n +"$lines" "$run_file" | tar -xzOf - "onvizit-$version/BUNDLE.env"; } 2>/dev/null || true)
  sed -n 's/^CLIP_MANIFEST_SHA256=\([0-9a-f]\{64\}\)$/\1/p' <<<"$env" | head -n 1
}
sha=$(pinned_sha)
# --media ID names the pack instead (the id the installer names when a pack does not fit).
id=${media:-${sha:0:12}}
# 2. The media pack it pins, from the branch media/pack: only that one. It comes from the raw file host,
# resumed after a dropped connection and retried until it matches its sum, so a cut stream never reaches
# the kit. A pack over GitHub's 100 MB file limit is kept in parts (<pack>.parts: each part's sha256 and the
# whole file's): each part is checked, then they are joined and the whole file is checked.
# fetch NAME SUMFILE: one file, resumed and retried until it matches its line in SUMFILE.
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
  die "could not download $name intact"
}
raw() { gh api -H "Accept: application/vnd.github.raw" "repos/$repo/contents/$1?ref=$commit" 2>/dev/null; }
if [[ $offline -eq 0 ]]; then
  [[ -n "$id" ]] || die "$run_file names no clip manifest (BUNDLE.env CLIP_MANIFEST_SHA256): which media pack is unknown"
  want="onvizit-media-$id.tar"
  commit=$(gh api "repos/$repo/branches/media/pack" --jq '.commit.sha')
  # A pack named with --media that the tip no longer holds: the newest commit of media/pack that does.
  if [[ -n "$media" ]] && ! raw "$want.sha256" >/dev/null && ! raw "$want.parts" >/dev/null; then
    commit=""
    for older in $(gh api "repos/$repo/commits?sha=media/pack&per_page=100" --jq '.[].sha'); do
      if gh api "repos/$repo/contents/$want.sha256?ref=$older" --jq .name >/dev/null 2>&1 ||
        gh api "repos/$repo/contents/$want.parts?ref=$older" --jq .name >/dev/null 2>&1; then
        commit=$older
        break
      fi
    done
    [[ -n "$commit" ]] || die "$want is not on branch media/pack nor in its last 100 commits"
    echo "move-kit: $want is no longer at the tip of media/pack; taking it from commit ${commit:0:12}"
  fi
  if raw "$want.sha256" > "$want.sha256" && [[ -s "$want.sha256" ]]; then
    fetch "$want" "$want.sha256"
  elif raw "$want.parts" > "$want.parts" && [[ -s "$want.parts" ]]; then
    rm -f "$want.sha256"
    parts=$(grep -oE "  $want\.part-[0-9]+$" "$want.parts" | sed 's/^  //' | LC_ALL=C sort)
    [[ -n "$parts" ]] || die "$want.parts lists no parts"
    for part in $parts; do fetch "$part" "$want.parts"; done
    # shellcheck disable=SC2086 # part names have no spaces
    cat $parts > "$want"
    grep -E "  $want$" "$want.parts" > "$want.sha256"
    sha256 -c "$want.sha256" >/dev/null || die "the joined $want differs from its sum"
    # shellcheck disable=SC2086
    rm -f $parts "$want.parts"
  else
    rm -f "$want.sha256" "$want.parts"
    die "media/pack has no $want (the media pack of clip manifest $id)"
  fi
fi

# 3. Both against their .sha256 (the pack the install file pins, or the one --media names; any other pack
# in --out, a delta included, is left out).
packs=(onvizit-media-*.tar)
if [[ -n "$media" ]]; then
  media_file="onvizit-media-$media.tar"
  [[ -f "$media_file" ]] || die "no $media_file in $out (--media $media)"
elif [[ -n "$sha" ]]; then
  media_file="onvizit-media-${sha:0:12}.tar"
  [[ -f "$media_file" ]] || die "no $media_file in $out: the install file needs the media pack of clip manifest ${sha:0:12}"
elif [[ -f "${packs[0]}" && ${#packs[@]} -eq 1 ]]; then
  media_file=${packs[0]}
else
  die "the install file names no clip manifest and $out holds ${#packs[@]} media packs: keep the one to install"
fi
for other in "${packs[@]}"; do
  [[ "$other" == "$media_file" || ! -f "$other" ]] || echo "move-kit: left out $other (not the pack this kit carries)"
done
sha256 -c "./$run_file.sha256" "./$media_file.sha256"
echo "move-kit: ready in $out ($run_file, $media_file)"

# 4. One file for the server: the install file, the media pack, their checksums and install.sh.
if [[ $bundle -eq 1 ]]; then
  kit="onvizit-kit-$version"
  rm -rf "${tmp:?}/$kit" && mkdir "$tmp/$kit"
  cp "./$run_file" "./$run_file.sha256" "./$media_file" "./$media_file.sha256" "$tmp/$kit/"
  cat > "$tmp/$kit/install.sh" <<'KIT'
#!/bin/sh
# Install Önvizit from this kit on the hospital server, offline (no GitHub, no internet needed).
# Run it as root (logged in as root: no sudo needed; otherwise put sudo in front):
#   sh install.sh                   first install: bundled PostgreSQL, voices and videos
#   sh install.sh --upgrade         a newer kit over an installed pod (keeps the previous version)
#   sh install.sh --upgrade --remove-kit   ... and, once healthy, delete this kit folder and its .tar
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
# The full media pack; media deltas (onvizit-media-delta-*.tar) are applied after the install.
media=$(ls onvizit-media-*.tar | grep -v -- '-delta-' | head -n 1)
prefix=/opt/onvizit
prev=""
for arg in "$@"; do
  case "$arg" in --prefix=*) prefix=${arg#--prefix=} ;; esac
  [ "$prev" = "--prefix" ] && prefix=$arg
  prev=$arg
done
if [ "${1:-}" = "--upgrade" ]; then
  shift
  sh "./$run" --upgrade --media "./$media" "$@"
else
  sh "./$run" --local-db --media "./$media" "$@"
fi
# Each delta adds the clips of a newer clip manifest to the pack, in the order they chain (from -> to); one
# already applied, or for another pack, changes nothing.
pending=$(ls onvizit-media-delta-*.tar 2>/dev/null || true)
added=0
for _pass in 1 2 3 4 5 6 7 8; do
  [ -n "$pending" ] || break
  left=""
  for delta in $pending; do
    if "$prefix/bin/onvizitctl" media apply-delta "./$delta" 2>/dev/null; then added=1; else left="$left $delta"; fi
  done
  [ "$left" = "$pending" ] && break
  pending=$left
done
[ -z "$pending" ] || echo "install.sh: not applied (for another media pack):$pending" >&2
[ "$added" -eq 0 ] || "$prefix/bin/onvizitctl" restart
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
    scp "./$kit.tar" "./$kit.tar.sha256" "$dest:/var/tmp/"
  else
    scp "./$run_file" "./$run_file.sha256" "./$media_file" "./$media_file.sha256" "$dest:/var/tmp/"
  fi
  echo "move-kit: copied to $dest:/var/tmp"
fi
