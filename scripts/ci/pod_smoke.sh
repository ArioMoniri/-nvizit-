#!/usr/bin/env bash
# Kit 3f gate: the end-to-end pod smoke (services/api/tests/test_pod_smoke_e2e.py).
#
#   scripts/ci/pod_smoke.sh             build the booth's static export, then walk the six visits through
#                                       the booth gateway, the api (on-prem profile) and the inference service
#   scripts/ci/pod_smoke.sh --no-build  use apps/patient-web/out as it is
#   ONVIZIT_SMOKE_VISITS=name,name      walk only these visits (to look into one failure)
#   ONVIZIT_SMOKE_REPORT=file.json      write what each visit asked, confirmed, waited and failed
#
# Needs a PostgreSQL for the api (ONVIZIT_TEST_PG, as the api suite). The model server answers after
# ONVIZIT_SMOKE_LANE_S seconds (default 20); every patient wait must stay under ONVIZIT_SMOKE_WAIT_CAP_S (4).
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"
out="apps/patient-web/out"
build=1
if [[ "${1:-}" == "--no-build" ]]; then build=""; shift; fi
if [[ -n "$build" ]]; then
  moved=""
  if [[ -d apps/patient-web/.next && ! -d apps/patient-web/.next.server ]]; then
    mv apps/patient-web/.next apps/patient-web/.next.server
    moved=1
  fi
  restore() {
    if [[ -n "$moved" ]]; then rm -rf apps/patient-web/.next; mv apps/patient-web/.next.server apps/patient-web/.next; fi
  }
  trap restore EXIT
  rm -rf "$out"
  ONVIZIT_STATIC_EXPORT=1 NEXT_TELEMETRY_DISABLED=1 pnpm -C apps/patient-web exec next build
  rm -rf apps/patient-web/.next
  python3 scripts/bundle/csp_hashes.py "$out"
fi
[[ -f "$out/index.html" ]] || { echo "pod_smoke: no static export in $out" >&2; exit 1; }
cd services/api
ONVIZIT_POD_SMOKE=1 ONVIZIT_SMOKE_WEB="$root/$out" uv run --no-sync pytest -q -o addopts="" tests/test_pod_smoke_e2e.py "$@"
