#!/usr/bin/env bash
# Builds both frontends as plain files for a pod without a Node runtime, then checks them.
#
#   scripts/bundle/build_static.sh            # apps/patient-web/out, apps/ops-web/out
#   scripts/bundle/build_static.sh DEST       # also copies to DEST/web/patient and DEST/web/admin
#
# Each directory holds the pages, `runtime-config.json` (where the API is; same origin by default) and
# `csp.json` (hashes of the inline scripts for the gateway's Content-Security-Policy).
# The server build in `.next` is kept: it is moved aside while the export runs and put back afterwards.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
dest="${1:-}"

apps=(patient-web ops-web)
declare -A web=([patient-web]=patient [ops-web]=admin)

restore() {
  for app in "${apps[@]}"; do
    if [[ -d "apps/$app/.next.server" ]]; then
      rm -rf "apps/$app/.next"
      mv "apps/$app/.next.server" "apps/$app/.next"
    fi
  done
}
trap restore EXIT

for app in "${apps[@]}"; do
  if [[ -d "apps/$app/.next" && ! -d "apps/$app/.next.server" ]]; then mv "apps/$app/.next" "apps/$app/.next.server"; fi
  rm -rf "apps/$app/out"
  ONVIZIT_STATIC_EXPORT=1 NEXT_TELEMETRY_DISABLED=1 pnpm -C "apps/$app" exec next build
  rm -rf "apps/$app/.next"
done

# The console is never indexed; in server mode a route handler answers this path.
printf 'User-agent: *\nDisallow: /\n' > apps/ops-web/out/robots.txt

for app in "${apps[@]}"; do python3 scripts/bundle/csp_hashes.py "apps/$app/out"; done

node --test scripts/bundle/static_export.test.mjs

if [[ -n "$dest" ]]; then
  for app in "${apps[@]}"; do
    target="$dest/web/${web[$app]}"
    rm -rf "$target"
    mkdir -p "$target"
    cp -R "apps/$app/out/." "$target/"
    echo "$target"
  done
fi
