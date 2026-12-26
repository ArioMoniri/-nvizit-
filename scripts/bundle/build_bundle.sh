#!/usr/bin/env bash
# Builds the one file that moves Önvizit to the hospital's server (RB-13). Run it on a build machine
# with network access to the package registries; the server itself needs none.
#
#   scripts/bundle/build_bundle.sh --clips DIR            a release bundle (DIR: a clip export, RUNBOOK-onprem.md)
#   scripts/bundle/build_bundle.sh --no-clips             a bundle without voice clips (the booth uses TTS)
#   ... --videos DIR                                       add the lip-synced line videos (DIR: <text sha>.mp4)
#
# Output in --out (default dist/):
#   onvizit-<version>-linux-x86_64.run          the bundle: a shell header and a tar.gz payload
#   onvizit-<version>-linux-x86_64.run.sha256   its checksum, to check after copying
#
# The payload holds: Python wheels for every service and their dependencies (manylinux, offline,
# hash-pinned), a relocatable Python 3.12 (python-build-standalone), a relocatable PostgreSQL 16 (postgres/,
# for a server without one: install.sh --local-db), both static web exports, the
# knowledge directory (signed packs, clip manifest, lexicons, ICD tables with their licence files, prompt
# index, eval datasets), the clips, the lip-synced line videos (media/mascot/lines, with --videos), the
# example bootstrap file, install.sh with its helper, the operator guides (README-install.md, docs/),
# BUNDLE.json / BUNDLE.env (version, minimum glibc, schema head), DEPENDENCY-SCAN.json and SHA256SUMS. Never: secrets, keys,
# hospital data, model weights, the raw examination form. A forbidden-content scan fails the build otherwise.
# Only what the server runs: no tests, fixtures, sourcemaps, TypeScript sources, development packages,
# cloud-only configuration or extra media; the contents check (bundle_tools.py contents) fails the build
# when such a path comes back.
#
# Options:
#   --version V             default: <date>-g<commit>
#   --out DIR               default: dist
#   --clips DIR | --no-clips
#   --videos DIR            lip-synced line videos listed in assets/mascot/line_videos.json (verified by hash);
#                           left out, the stage plays its generic speaking loop for every line
#   --python-runtime auto|none     auto: bundle python-build-standalone 3.12 (default); none: the server
#                                  must have python3.12 with venv (install.sh --python)
#   --with-postgres | --without-postgres
#                           carry PostgreSQL 16 for install.sh --local-db (default: with). Compiled once on
#                           this machine from the source pinned in scripts/bundle/postgres.toml
#                           (scripts/bundle/build_postgres.sh, a few minutes; kept in DIR/.cache, or in
#                           $ONVIZIT_POSTGRES_CACHE when set)
#   --glibc-ceiling X.Y     newest glibc baseline a wheel may need (default 2.28)
#   --web-from DIR          use DIR/web/patient and DIR/web/admin instead of building the exports
#   --wheels-from DIR       reuse the wheels of an earlier build (DIR/*.whl) instead of downloading
#   --with-stubs            add the stand-in servers (onvizit-devtools) for commissioning drills
#   --sign-cmd CMD          run `CMD SHA256SUMS` to make SHA256SUMS.sig (see docs/ops/install.md)
#   --keep-tree             keep the staging folder next to the .run file
#   --no-dep-scan           skip the dependency scan (DEPENDENCY-SCAN.json then says "not_run"). By default the
#                           kit's wheels and the workspace's production npm packages are scanned for known
#                           vulnerabilities (scripts/bundle/dep_scan.py: osv-scanner on PATH or $OSV_SCANNER,
#                           and pnpm audit --prod); critical or high with a fix fails the build unless
#                           scripts/bundle/dep-scan-allowlist.toml accepts it with a reason and an expiry
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

version="$(date -u +%Y.%m.%d)-g$(git rev-parse --short=10 HEAD)"
out="$root/dist"
clips_dir=""
no_clips=0
videos_dir=""
runtime=auto
ceiling=2.28
web_from=""
wheels_from=""
with_stubs=0
sign_cmd=""
keep_tree=0
with_postgres=1
dep_scan=1
python_series=3.12

while [[ $# -gt 0 ]]; do
  case "$1" in
    --version) version=$2; shift ;;
    --out) out=$2; shift ;;
    --clips) clips_dir=$2; shift ;;
    --no-clips) no_clips=1 ;;
    --videos) videos_dir=$2; shift ;;
    --python-runtime) runtime=$2; shift ;;
    --glibc-ceiling) ceiling=$2; shift ;;
    --web-from) web_from=$2; shift ;;
    --wheels-from) wheels_from=$2; shift ;;
    --with-stubs) with_stubs=1 ;;
    --sign-cmd) sign_cmd=$2; shift ;;
    --keep-tree) keep_tree=1 ;;
    --with-postgres) with_postgres=1 ;;
    --without-postgres) with_postgres=0 ;;
    --no-dep-scan) dep_scan=0 ;;
    -h | --help) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 0 ;;
    *) echo "build_bundle: unknown option $1" >&2; exit 2 ;;
  esac
  shift
done
[[ "$version" =~ ^[A-Za-z0-9._+-]+$ ]] || { echo "build_bundle: version: letters, digits, . _ + -" >&2; exit 2; }
if [[ -z "$clips_dir" && $no_clips -eq 0 ]]; then
  echo "build_bundle: give --clips DIR (a clip export made with scripts/bundle/collect_clips.py) or --no-clips" >&2
  exit 2
fi
[[ "$ceiling" =~ ^2\.[0-9]+$ ]] || { echo "build_bundle: --glibc-ceiling looks like 2.28" >&2; exit 2; }
case "$runtime" in auto | none) ;; *) echo "build_bundle: --python-runtime auto|none" >&2; exit 2 ;; esac

mkdir -p "$out"
out="$(cd "$out" && pwd)"
name="onvizit-$version"
tree="$out/$name"
cache="$out/.cache"
if [[ -n "$wheels_from" ]]; then
  wheels_from="$(cd "$wheels_from" && pwd)"
  [[ "$wheels_from/" != "$tree/"* ]] || { echo "build_bundle: --wheels-from must not be inside $tree" >&2; exit 2; }
fi
rm -rf "$tree"
mkdir -p "$tree"/{wheels,installer,config,web,knowledge,media/clips,media/mascot} "$cache"
say() { printf '==> %s\n' "$*"; }

# ── wheels ──────────────────────────────────────────────────────────────────────────────────────────
packages=(onvizit-schemas onvizit-protocols onvizit-obs onvizit-api onvizit-inference onvizit-gateway onvizit-ctl)
[[ $with_stubs -eq 1 ]] && packages+=(onvizit-devtools)
if [[ -n "$wheels_from" ]]; then
  say "wheels: copied from $wheels_from"
  cp "$wheels_from"/*.whl "$tree/wheels/"
  if [[ $with_stubs -eq 0 ]]; then rm -f "$tree"/wheels/onvizit_devtools-*.whl; fi
else
  say "wheels: our packages"
  for package in "${packages[@]}"; do
    uv build --quiet --wheel --package "$package" --out-dir "$tree/wheels" >/dev/null
  done
  say "wheels: dependencies from uv.lock (manylinux up to glibc $ceiling, CPython 3.12)"
  export_args=(--frozen --no-dev --no-emit-workspace --format requirements-txt --no-header --extra db)
  for package in "${packages[@]}"; do export_args+=(--package "$package"); done
  uv export "${export_args[@]}" >"$cache/requirements.lock" 2>/dev/null
  # Oldest baseline first: pip takes the first platform with a wheel, so each package gets the wheel
  # that runs on the oldest C library.
  platforms=(--platform manylinux2014_x86_64)
  for minor in $(seq 17 "${ceiling#2.}"); do platforms+=(--platform "manylinux_2_${minor}_x86_64"); done
  uv run --no-project --quiet --with pip -- python -m pip download --quiet --disable-pip-version-check \
    --only-binary=:all: --no-deps --require-hashes "${platforms[@]}" \
    --implementation cp --python-version "$python_series" --abi cp312 --abi abi3 --abi none \
    -r "$cache/requirements.lock" -d "$tree/wheels"
fi
rm -f "$tree/wheels/.gitignore" # written by uv build; nothing for the server
python3 scripts/bundle/bundle_tools.py reqs --wheels "$tree/wheels" --out "$tree/wheels/requirements.txt"
# ── dependency scan (#401) ──────────────────────────────────────────────────────────────────────────
if [[ $dep_scan -eq 1 ]]; then
  say "dependency scan: the kit's wheels (osv-scanner) and production npm packages (pnpm audit --prod)"
  python3 scripts/bundle/dep_scan.py run --requirements "$tree/wheels/requirements.txt" --repo "$root" \
    --allowlist scripts/bundle/dep-scan-allowlist.toml --report "$tree/DEPENDENCY-SCAN.json"
  cp "$tree/DEPENDENCY-SCAN.json" "$out/$name.dependency-scan.json"  # beside the .run file, for the CI log
else
  python3 scripts/bundle/dep_scan.py not-run --report "$tree/DEPENDENCY-SCAN.json" \
    --why "skipped: build_bundle.sh --no-dep-scan"
fi

# ── Python runtime ──────────────────────────────────────────────────────────────────────────────────
python_label="system python3.12"
if [[ "$runtime" == auto ]]; then
  say "runtime: python-build-standalone CPython $python_series"
  uv python install "$python_series" --install-dir "$cache/python" --no-bin --quiet
  source_dir=$(find "$cache/python" -maxdepth 1 -type d -name "cpython-$python_series.*-linux-x86_64-gnu" | sort -V | tail -n 1)
  [[ -n "$source_dir" ]] || { echo "build_bundle: the Python runtime was not found after the download" >&2; exit 1; }
  cp -a "$source_dir" "$tree/runtime"
  # What a server never runs: the test suite, the GUI toolkit (Tk, Tcl, IDLE, turtle), C headers and the
  # static library (no compiling on the server), the shared libpython (the interpreter is linked
  # statically), the runtime's own pip (each release's venv gets pip from ensurepip), 2to3, pydoc topics,
  # terminfo and manual pages. bundle_tools.py contents refuses a bundle in which any of these is back.
  rt="$tree/runtime"
  stdlib="$rt/lib/python$python_series"
  rm -rf "${stdlib:?}"/{test,idlelib,tkinter,turtledemo,lib2to3,pydoc_data,turtle.py} "${stdlib:?}"/config-"$python_series"-* \
    "${stdlib:?}"/site-packages/pip "${stdlib:?}"/site-packages/pip-*.dist-info \
    "${rt:?}"/include "${rt:?}"/share "${rt:?}"/lib/pkgconfig "${rt:?}"/lib/libpython3*.so* "${rt:?}"/lib/libtcl* \
    "${rt:?}"/lib/tcl[0-9]* "${rt:?}"/lib/tk[0-9]* "${rt:?}"/lib/itcl[0-9]* "${rt:?}"/lib/thread[0-9]* \
    "${rt:?}"/bin/2to3* "${rt:?}"/bin/idle3* "${rt:?}"/bin/pydoc3* "${rt:?}"/bin/pip* "${rt:?}"/bin/python3*-config
  rm -f "${stdlib:?}"/lib-dynload/{_tkinter,_test,_xxtestfuzz,_ctypes_test,xxlimited,xxsubtype}*.so
  python_label="CPython $("$tree/runtime/bin/python3" -B -I -c 'import platform; print(platform.python_version())') (python-build-standalone)"
  # Compiled caches are rewritten on the server; they are left out so that the checksums stay true.
  find "$tree/runtime" -name __pycache__ -type d -prune -exec rm -rf {} +
  cat >"$tree/runtime/NOTICE" <<'EOF'
This folder is a relocatable CPython build from the python-build-standalone project
(https://github.com/astral-sh/python-build-standalone), fetched with `uv python install`.
CPython is distributed under the Python Software Foundation License: lib/python3.12/LICENSE.txt.
The build links third-party libraries (among them OpenSSL under the Apache License 2.0, SQLite in the
public domain, zlib, libffi, XZ and bzip2 under their own permissive licences); the project lists them
with their licence texts for each release. Left out here because a server never runs them: the test
suite, Tcl/Tk and the GUI modules, C headers and libraries for building extensions, pip, 2to3 and pydoc
topics.
EOF
fi

# ── PostgreSQL ──────────────────────────────────────────────────────────────────────────────────────
postgres_version=none
if [[ $with_postgres -eq 1 ]]; then
  # ONVIZIT_POSTGRES_CACHE: keep the compiled PostgreSQL somewhere that outlives --out (tests, CI caches).
  scripts/bundle/build_postgres.sh "$tree/postgres" "${ONVIZIT_POSTGRES_CACHE:-$cache/postgres}"
  postgres_version=$(sed -n 's/^version = "\([^"]*\)".*/\1/p' scripts/bundle/postgres.toml)
else
  say "postgres: none (--without-postgres); the server needs its own PostgreSQL"
fi

# ── minimum C library ───────────────────────────────────────────────────────────────────────────────
glibc_args=(--wheels "$tree/wheels")
[[ -d "$tree/runtime" ]] && glibc_args+=(--runtime "$tree/runtime")
[[ -d "$tree/postgres" ]] && glibc_args+=(--runtime "$tree/postgres")
min_glibc=$(python3 scripts/bundle/bundle_tools.py glibc "${glibc_args[@]}")
say "minimum glibc: $min_glibc"

# ── web exports ─────────────────────────────────────────────────────────────────────────────────────
if [[ -n "$web_from" ]]; then
  say "web: copied from $web_from"
  cp -R "$web_from/web/patient" "$tree/web/patient"
  cp -R "$web_from/web/admin" "$tree/web/admin"
else
  say "web: static export of both panels"
  scripts/bundle/build_static.sh "$tree" >/dev/null
fi
for panel in patient admin; do
  [[ -f "$tree/web/$panel/index.html" ]] || { echo "build_bundle: web/$panel has no index.html" >&2; exit 1; }
done

# ── knowledge and clips ─────────────────────────────────────────────────────────────────────────────
say "knowledge: signed content, ICD tables, prompt index, eval datasets"
cp -R content "$tree/knowledge/content"
cp -R knowledge/codes "$tree/knowledge/codes"
mkdir -p "$tree/knowledge/evals"
cp -R evals/datasets "$tree/knowledge/evals/datasets"
# RB-40: the per-lane eval runner and its floors (`onvizitctl eval --lane <lane>` runs them from here).
cp -R evals/onvizit_evals evals/thresholds.yaml "$tree/knowledge/evals/"
find "$tree/knowledge/evals" -name __pycache__ -type d -prune -exec rm -rf {} +
uv run --no-sync python -c '
import json, sys
from pathlib import Path
from onvizit_ctl import verify
index = verify.prompt_index(Path("services/inference/src/onvizit_inference/prompts"))
Path(sys.argv[1]).write_text(json.dumps(index, indent=1, sort_keys=True) + "\n", encoding="utf-8")
' "$tree/knowledge/prompts.json"
clip_count=0
if [[ -n "$clips_dir" ]]; then
  say "clips: from $clips_dir, checked against the signed clip manifest"
  python3 scripts/bundle/collect_clips.py import --from "$clips_dir" --clips "$cache/clip-store" \
    --manifest content/clips/manifest.json >/dev/null
  cp "$cache"/clip-store/clips/*.mp3 "$tree/media/clips/"
  clip_count=$(find "$tree/media/clips" -name '*.mp3' | wc -l)
else
  say "clips: none (--no-clips); the clip manifest of this bundle is empty"
  printf '{}\n' >"$tree/knowledge/content/clips/manifest.json"
fi
if [[ -n "$videos_dir" ]]; then
  say "videos: lip-synced line videos from $videos_dir, checked against assets/mascot/line_videos.json"
  python3 scripts/bundle/collect_videos.py install --videos "$videos_dir" --out "$tree/media/mascot" >/dev/null
else
  say "videos: none (no --videos); the stage uses its generic speaking loop"
fi
knowledge_hash=$(uv run --no-sync onvizitctl knowledge manifest "$tree/knowledge" --requires-app "$version")

# ── installer, configuration, description ───────────────────────────────────────────────────────────
cp scripts/bundle/install.sh "$tree/install.sh"
chmod 0755 "$tree/install.sh"
cp scripts/bundle/install_helper.py "$tree/installer/install_helper.py"
cp config/onvizit.example.toml "$tree/config/onvizit.example.toml"
cp docs/ops/install.md "$tree/README-install.md"
# The operator guides besides the install guide (bundle_tools.py contents allows exactly these).
mkdir -p "$tree/docs"
cp docs/RUNBOOK-onprem.md docs/handoff/kiosk-access.md docs/ops/admin-sign-in.md "$tree/docs/"
schema_head=$(uv run --no-sync python -c '
from alembic.script import ScriptDirectory
from onvizit_api.db import alembic_config
print(ScriptDirectory.from_config(alembic_config("postgresql://build@127.0.0.1/none")).get_current_head())
')
info_args=(--version "$version" --glibc "$min_glibc" --schema-head "$schema_head" --python "$python_label"
  --clips "$clip_count" --knowledge-hash "$knowledge_hash" --postgres "$postgres_version"
  --clip-manifest-sha256 "$(sha256sum content/clips/manifest.json | cut -d' ' -f1)"
  --line-videos-sha256 "$(sha256sum assets/mascot/line_videos.json | cut -d' ' -f1)")
[[ $with_stubs -eq 1 ]] && info_args+=(--with-stubs)
python3 scripts/bundle/bundle_tools.py info "$tree" "${info_args[@]}"

# ── checks, checksums, signature ────────────────────────────────────────────────────────────────────
say "patient languages: every pack translation and booth text of en, ar and ru is in the knowledge directory"
python3 scripts/bundle/bundle_tools.py languages "$tree" >/dev/null
say "forbidden-content scan"
python3 scripts/bundle/bundle_tools.py scan "$tree"
say "contents check (only what the server runs)"
python3 scripts/bundle/bundle_tools.py contents "$tree"
for part in knowledge web installer config; do
  python3 scripts/ci/check_no_raw_form.py --root "$tree/$part" >/dev/null
done
python3 scripts/bundle/bundle_tools.py sums "$tree" >/dev/null
if [[ -n "$sign_cmd" ]]; then
  say "signing SHA256SUMS"
  (cd "$tree" && $sign_cmd SHA256SUMS)
  [[ -f "$tree/SHA256SUMS.sig" ]] || { echo "build_bundle: --sign-cmd made no SHA256SUMS.sig" >&2; exit 1; }
fi

# ── the one file ────────────────────────────────────────────────────────────────────────────────────
say "packing"
run="$out/$name-linux-x86_64.run"
payload="$cache/$name.tar.gz"
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$(git log -1 --format=%ct)" \
  -C "$out" -cf - "$name" | gzip -6 -n >"$payload"
header_lines=$(($(wc -l <scripts/bundle/selfextract.sh) + 1))
sed -e "s/@VERSION@/$version/g" -e "s/@LINES@/$header_lines/" scripts/bundle/selfextract.sh >"$run"
cat "$payload" >>"$run"
chmod 0755 "$run"
rm -f "$payload"
(cd "$out" && sha256sum "$(basename "$run")" >"$(basename "$run").sha256")
[[ $keep_tree -eq 1 ]] || rm -rf "$tree"
say "$run ($(du -h "$run" | cut -f1)), glibc $min_glibc or newer"
