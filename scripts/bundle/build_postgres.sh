#!/usr/bin/env bash
# Builds the relocatable PostgreSQL that the bundle carries (build_bundle.sh --with-postgres). Build
# machine only: it downloads the pinned source and C compiler named in scripts/bundle/postgres.toml.
#
#   scripts/bundle/build_postgres.sh TARGET CACHE
#
# TARGET receives bin/ (postgres, initdb, pg_ctl, pg_isready, pg_dump, pg_restore, psql), lib/ (libpq and
# the server's loadable modules), share/ and the licence (COPYRIGHT, NOTICE). The programs find
# their libraries through $ORIGIN/../lib and their share folder relative to bin/, so TARGET can be moved
# anywhere. CACHE keeps the download and the finished build; a second call with the same pin copies it.
set -euo pipefail
[[ $# -eq 2 ]] || { echo "usage: build_postgres.sh TARGET CACHE" >&2; exit 2; }
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
target=$1
cache=$2
pin="$root/scripts/bundle/postgres.toml"
value() { sed -n "s/^$1 = \"\\([^\"]*\\)\".*/\\1/p" "$pin"; }
version=$(value version)
source_url=$(value source)
source_sha=$(value sha256)
glibc=$(value glibc)
zig_version=$(value zig)
zig_wheel=$(value zig_wheel)
zig_sha=$(value zig_sha256)
for setting in version source_url source_sha glibc zig_version zig_wheel zig_sha; do
  [[ -n "${!setting}" ]] || { echo "build_postgres: $setting is missing from $pin" >&2; exit 1; }
done
say() { printf '==> %s\n' "$*"; }
check_sha() { [[ "$(sha256sum "$1" | cut -d' ' -f1)" == "$2" ]]; }

mkdir -p "$cache"
cache="$(cd "$cache" && pwd)"
built="$cache/postgresql-$version-glibc$glibc"
if [[ ! -f "$built/.complete" ]]; then
  archive="$cache/postgresql-$version.tar.bz2"
  if [[ ! -f "$archive" ]] || ! check_sha "$archive" "$source_sha"; then
    say "postgres: downloading PostgreSQL $version source"
    curl -sSfL --retry 3 -o "$archive.part" "$source_url"
    mv "$archive.part" "$archive"
  fi
  check_sha "$archive" "$source_sha" || { echo "build_postgres: the source does not match its pinned sha256" >&2; exit 1; }

  zig_dir="$cache/zig-$zig_version"
  if [[ ! -x "$zig_dir/ziglang/zig" ]]; then
    say "postgres: fetching the C compiler (ziglang $zig_version)"
    rm -rf "$zig_dir" && mkdir -p "$zig_dir"
    printf 'ziglang==%s --hash=sha256:%s\n' "$zig_version" "$zig_sha" >"$zig_dir/requirements.txt"
    uv run --no-project --quiet --with pip -- python -m pip download --quiet --disable-pip-version-check \
      --no-deps --only-binary=:all: --require-hashes --platform manylinux_2_12_x86_64 \
      -r "$zig_dir/requirements.txt" -d "$zig_dir"
    check_sha "$zig_dir/$zig_wheel" "$zig_sha" || { echo "build_postgres: the compiler wheel does not match its hash" >&2; exit 1; }
    python3 -m zipfile -e "$zig_dir/$zig_wheel" "$zig_dir"
    chmod 0755 "$zig_dir/ziglang/zig"
  fi
  tools="$cache/zig-tools"
  mkdir -p "$tools"
  printf '#!/bin/sh\nexec "%s" cc -target x86_64-linux-gnu.%s "$@"\n' "$zig_dir/ziglang/zig" "$glibc" >"$tools/cc"
  for tool in ar ranlib; do printf '#!/bin/sh\nexec "%s" %s "$@"\n' "$zig_dir/ziglang/zig" "$tool" >"$tools/$tool"; done
  chmod 0755 "$tools"/*

  say "postgres: compiling PostgreSQL $version for glibc $glibc (a few minutes, once per pin)"
  work="$cache/postgres-work"
  rm -rf "$work" "$built"
  mkdir -p "$work"
  tar -xjf "$archive" -C "$work"
  src="$work/postgresql-$version"
  # No ICU, readline, zlib or OpenSSL: nothing outside glibc is linked, and the database only listens on
  # 127.0.0.1 (SCRAM-SHA-256 needs no OpenSSL). The prefix is a placeholder: paths are found from bin/.
  (cd "$src" && CC="$tools/cc" AR="$tools/ar" RANLIB="$tools/ranlib" ./configure --prefix=/onvizit-postgres \
    --without-icu --without-readline --without-zlib --without-openssl >"$work/configure.log" 2>&1) ||
    { tail -n 30 "$work/configure.log" >&2; exit 1; }
  # rpathdir: the run-time library path written into every program, relative to the program itself.
  make -C "$src" -j"$(nproc)" -s rpathdir="\$\$ORIGIN/../lib" >"$work/make.log" 2>&1 ||
    { tail -n 30 "$work/make.log" >&2; exit 1; }
  make -C "$src" -s install-strip rpathdir="\$\$ORIGIN/../lib" DESTDIR="$work/stage" >>"$work/make.log" 2>&1 ||
    { tail -n 30 "$work/make.log" >&2; exit 1; }
  staged="$work/stage/onvizit-postgres"
  mkdir -p "$built.new/bin" "$built.new/lib"
  for program in postgres initdb pg_ctl pg_isready pg_dump pg_restore psql; do
    cp -a "$staged/bin/$program" "$built.new/bin/"
  done
  # The prefix names postgres, so the server's modules sit directly in lib/ and its data files in share/.
  cp -a "$staged/lib/." "$built.new/lib/"
  rm -rf "$built.new/lib/pgxs" "$built.new/lib/pkgconfig" "$built.new"/lib/libecpg* "$built.new"/lib/libpgtypes*
  find "$built.new/lib" -name '*.a' -delete
  cp -a "$staged/share" "$built.new/share"
  cp "$src/COPYRIGHT" "$built.new/COPYRIGHT"
  cat >"$built.new/NOTICE" <<EOF
PostgreSQL $version, compiled from the official source ($source_url,
sha256 $source_sha) with Zig $zig_version's C compiler for glibc $glibc or newer, without ICU, readline,
zlib or OpenSSL. PostgreSQL is distributed under the PostgreSQL License: see COPYRIGHT in this folder.
EOF
  grep -qF "$version" <<<"$("$built.new/bin/postgres" --version)" || { echo "build_postgres: the build does not run" >&2; exit 1; }
  touch "$built.new/.complete"
  mv "$built.new" "$built"
  rm -rf "$work"
fi
rm -rf "$target"
mkdir -p "$(dirname "$target")"
cp -a "$built" "$target"
rm -f "$target/.complete"
"$target/bin/pg_isready" --version >/dev/null
say "postgres: PostgreSQL $version ($(du -sh "$target" | cut -f1))"
