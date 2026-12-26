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
#   --media ID      the media pack onvizit-media-ID.tar (ID: the 12 characters the installer names, the
#                   first of the kit's clip manifest sha256) instead of the one the install file pins, from
#                   the tip of media/pack or, when the tip no longer holds it, the newest commit that does
#   --no-media      no media pack at all: none downloaded, checked, packed or copied. For a kit whose install
#                   needs none (a hotfix that pins the media pack the server already has): the kit's install.sh
#                   then runs only `--upgrade`, without --media, and the server keeps its installed pack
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
# Each media file is downloaded from the raw file host with curl (resumed, retried with growing waits) and
# checked against its sha256 before anything is joined; when the raw host keeps failing, that file comes from
# the git blob API instead (gh, files up to 100 MB: every part is smaller). MOVE_KIT_RETRY_DELAY sets the
# first wait in seconds (default 5; it doubles on each try).
set -euo pipefail
repo=ArioMoniri/-nvizit-
out=./onvizit-kit
release="" run="" dest="" bundle=0 offline=0 media=1 media_id=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --release) release=$2; shift ;;
    --run) run=$2; shift ;;
    --out) out=$2; shift ;;
    --to) dest=$2; shift ;;
    --bundle) bundle=1 ;;
    --offline) offline=1 ;;
    --media) media_id=$2; shift ;;
    --no-media) media=0 ;;
    -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "move-kit: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
[[ -z "$media_id" || "$media_id" =~ ^[0-9a-f]{12}$ ]] ||
  { echo "move-kit: --media takes the pack's 12-character id, e.g. --media 5f82d1007a8f" >&2; exit 2; }
[[ -z "$media_id" || $media -eq 1 ]] || { echo "move-kit: --media and --no-media exclude each other" >&2; exit 2; }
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
# The pack this kit carries: the one --media names, else the one the install file pins.
pick=${media_id:-${sha:0:12}}
if [[ -n "$media_id" && -n "$sha" && "$media_id" != "${sha:0:12}" ]]; then
  echo "move-kit: --media $media_id, but $run_file pins clip manifest ${sha:0:12}: the installer will refuse a pack that does not fit" >&2
fi
# 2. The media pack it pins, from the branch media/pack: only that one. It comes from the raw file host,
# resumed after a dropped connection and retried until it matches its sum, so a cut stream never reaches
# the kit. A pack over GitHub's 100 MB file limit is kept in parts (<pack>.parts: each part's sha256 and the
# whole file's): each part is checked, then they are joined and the whole file is checked.
# matches NAME SUMFILE: NAME is there and matches its own line in SUMFILE (that line only).
matches() {
  [[ -f "$1" ]] && awk -v n="$1" '$2 == n || $2 == "*" n' "$2" | grep -q . &&
    awk -v n="$1" '$2 == n || $2 == "*" n' "$2" | sha256 -c - >/dev/null 2>&1
}
# blob NAME: the git blob id of NAME at the media/pack commit (its tree read once).
blob() {
  [[ -s "$tmp/tree" ]] || gh api "repos/$repo/git/trees/$commit" --jq '.tree[] | "\(.sha) \(.path)"' > "$tmp/tree"
  awk -v n="$1" '$2 == n { print $1; exit }' "$tmp/tree"
}
# fetch NAME SUMFILE: one file, checked against its line in SUMFILE. From the raw file host first, resumed
# (curl -C -) and retried with growing waits; a file that arrived whole but differs is downloaded again from
# the start. When the raw host still fails, from the git blob API.
fetch() {
  local name=$1 sums=$2 attempt wait=${MOVE_KIT_RETRY_DELAY:-5} id
  if command -v curl >/dev/null 2>&1; then
    for attempt in 1 2 3 4; do
      if curl -fsSL -C - --retry 5 --retry-all-errors -o "$name" \
        "https://raw.githubusercontent.com/$repo/$commit/$name"; then
        matches "$name" "$sums" && return 0
        echo "move-kit: $name arrived damaged (try $attempt), downloading it again" >&2
        rm -f "$name"
      else
        echo "move-kit: $name cut off (try $attempt), resuming in ${wait}s" >&2
      fi
      [[ $attempt -eq 4 ]] || sleep "$wait"
      wait=$((wait * 2))
    done
    echo "move-kit: the raw file host keeps failing on $name: taking it from the git blob API" >&2
  fi
  rm -f "$name"
  id=$(blob "$name") || true
  [[ -n "$id" ]] || die "media/pack has no $name in its tree"
  for attempt in 1 2 3; do
    if gh api -H "Accept: application/vnd.github.raw" "repos/$repo/git/blobs/$id" > "$name.blob" &&
      mv "$name.blob" "$name" && matches "$name" "$sums"; then
      return 0
    fi
    echo "move-kit: $name from the blob API incomplete or damaged (try $attempt)" >&2
    rm -f "$name" "$name.blob"
    [[ $attempt -eq 3 ]] || sleep "$wait"
  done
  die "could not download $name intact"
}
raw() { gh api -H "Accept: application/vnd.github.raw" "repos/$repo/contents/$1?ref=$commit" 2>/dev/null; }
if [[ $media -eq 0 ]]; then
  echo "move-kit: --no-media: no media pack in this kit; the server keeps its installed one" \
    "(this install file pins clip manifest ${sha:0:12}; onvizitctl media status on the server shows its own)"
elif [[ $offline -eq 0 ]]; then
  [[ -n "$pick" ]] || die "$run_file names no clip manifest (BUNDLE.env CLIP_MANIFEST_SHA256): which media pack is unknown (name it with --media ID)"
  want="onvizit-media-$pick.tar"
  commit=$(gh api "repos/$repo/branches/media/pack" --jq '.commit.sha')
  # --media: a pack no longer at the tip of media/pack comes from the newest commit that still holds it.
  holds() { gh api "repos/$repo/contents/$want.sha256?ref=$1" --jq .name >/dev/null 2>&1 ||
    gh api "repos/$repo/contents/$want.parts?ref=$1" --jq .name >/dev/null 2>&1; }
  if [[ -n "$media_id" ]] && ! holds "$commit"; then
    commit=""
    for older in $(gh api "repos/$repo/commits?sha=media/pack&per_page=100" --jq '.[].sha'); do
      if holds "$older"; then commit=$older; break; fi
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
    # Every part is checked against its sum in .parts as it arrives; only checked parts are joined.
    for part in $parts; do fetch "$part" "$want.parts"; done
    # shellcheck disable=SC2086 # part names have no spaces
    cat $parts > "$want"
    grep -E "  $want$" "$want.parts" > "$want.sha256"
    sha256 -c "$want.sha256" >/dev/null || die "the joined $want differs from its sum"
    # shellcheck disable=SC2086
    rm -f $parts "$want.parts"
  else
    rm -f "$want.sha256" "$want.parts"
    die "media/pack has no $want (the media pack of clip manifest $pick)"
  fi
fi

# 3. Both against their .sha256 (the pack the install file pins; any other pack in --out is left out).
# Full packs only: a media delta (onvizit-media-delta-*.tar) is never the pack.
packs=() found=0
for file in onvizit-media-*.tar; do
  [[ "$file" == onvizit-media-delta-* || ! -f "$file" ]] || { packs+=("$file"); found=$((found + 1)); }
done
[[ $found -gt 0 ]] || packs=("no-pack") # never empty (bash 3.2 on macOS: an empty array is unbound)
media_file=""
if [[ $media -eq 0 ]]; then
  for other in "${packs[@]}"; do
    [[ ! -f "$other" ]] || echo "move-kit: left out $other (--no-media)"
  done
elif [[ -n "$pick" ]]; then
  media_file="onvizit-media-$pick.tar"
  [[ -f "$media_file" ]] || die "no $media_file in $out: the install file needs the media pack of clip manifest $pick"
elif [[ $found -eq 1 ]]; then
  media_file=${packs[0]}
else
  die "the install file names no clip manifest and $out holds $found media packs: keep the one to install (or name it with --media ID)"
fi
if [[ -n "$media_file" ]]; then
  for other in "${packs[@]}"; do
    [[ "$other" == "$media_file" || ! -f "$other" ]] || echo "move-kit: left out $other (not the pack this kit carries)"
  done
fi
# The files this kit carries: the install file and, unless --no-media, the media pack (each with its .sha256).
files=("./$run_file" "./$run_file.sha256")
[[ -z "$media_file" ]] || files+=("./$media_file" "./$media_file.sha256")
sha256 -c "./$run_file.sha256" ${media_file:+"./$media_file.sha256"}
echo "move-kit: ready in $out ($run_file, ${media_file:-no media pack})"

# 4. One file for the server: the install file, the media pack, their checksums and install.sh.
if [[ $bundle -eq 1 ]]; then
  kit="onvizit-kit-$version"
  rm -rf "${tmp:?}/$kit" && mkdir "$tmp/$kit"
  cp "${files[@]}" "$tmp/$kit/"
  cat > "$tmp/$kit/install.sh" <<'KIT'
#!/bin/sh
# Install Önvizit from this kit on the hospital server, offline (no GitHub, no internet needed).
# Run it as root (logged in as root: no sudo needed; otherwise put sudo in front):
#   sh install.sh                   first install: bundled PostgreSQL, voices and videos
#   sh install.sh --upgrade         a newer kit over an installed pod (keeps the previous version)
#                                   a kit without a media pack (move-kit.sh --no-media): only --upgrade,
#                                   and the installed voices and videos are kept
# Any other option is passed to the installer (docs/ops/install.md), e.g. --prefix /data/onvizit.
# After a container restart: <prefix>/bin/onvizitctl boot (default prefix /opt/onvizit)
set -eu
cd "$(dirname "$0")"
sha256() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$@"; else shasum -a 256 "$@"; fi
}
run=$(ls onvizit-*-linux-x86_64.run | head -n 1)
media=$(ls onvizit-media-*.tar 2>/dev/null | grep -v -e "-delta-" | head -n 1 || true)
# Every checksum file of the kit; AppleDouble files (._*) a Mac may have added are not ours: skipped.
for sum in ./*.sha256; do
  name=${sum##*/}
  case "$name" in ._*) continue ;; esac
  [ -f "$sum" ] || continue
  sha256 -c "$sum"
done
for file in $run $media; do
  [ -f "./$file.sha256" ] || { echo "install.sh: the kit's .sha256 files are missing" >&2; exit 11; }
done
prefix=/opt/onvizit
prev=""
for arg in "$@"; do
  case "$arg" in --prefix=*) prefix=${arg#--prefix=} ;; esac
  [ "$prev" = "--prefix" ] && prefix=$arg
  prev=$arg
done
if [ -z "$media" ]; then
  if [ "${1:-}" != "--upgrade" ]; then
    echo "install.sh: this kit carries no media pack (made with --no-media): it only upgrades an installed pod: sh install.sh --upgrade" >&2
    exit 2
  fi
  shift
  echo "install.sh: this kit carries no media pack: the installed voices and videos are kept"
  sh "./$run" --upgrade "$@"
elif [ "${1:-}" = "--upgrade" ]; then
  shift
  sh "./$run" --upgrade --media "./$media" "$@"
else
  sh "./$run" --local-db --media "./$media" "$@"
fi
# #317: each media delta beside the kit adds the clips of a newer clip manifest to the pack, in the order they
# chain (from -> to); one already applied, or for another pack, changes nothing.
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
    scp "${files[@]}" "$dest:/var/tmp/"
  fi
  echo "move-kit: copied to $dest:/var/tmp"
fi
