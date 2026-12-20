#!/usr/bin/env bash
# Per-package pytest + coverage gates (CI job "python"). Each package runs in the uv workspace venv.
#   scripts/ci/coverage_gates.sh            all packages
#   scripts/ci/coverage_gates.sh api        one package (key from the table below)
#   scripts/ci/coverage_gates.sh api --shard K/N
#       one shard of one package: its test files (tests/**/test_*.py, sorted in the C locale) are dealt
#       round-robin over N shards and shard K (1-based) runs file K, K+N, K+2N, ... Coverage data goes to
#       reports/.coverage.<key>.shard-K-of-N and JUnit to reports/junit-<key>-shard-K-of-N.xml; no gate is
#       checked here. CI runs the api suite this way (job "python (api shard K/N)"): in one process it grows
#       past the runner's memory.
#   scripts/ci/coverage_gates.sh api --combine
#       combine every reports/.coverage.<key>.shard-*-of-N file, then the same report, XML and gate as an
#       unsharded run. It fails if a shard of 1..N is missing (the report is still printed). CI job "python (api)".
#   Locally: --shard 1/40, --shard 2/40, then --combine computes the report (and fails the gate: 2 of 40 shards).
# Gates:
#   api ≥ 85 %, inference ≥ 85 %, metrics ≥ 85 %, gateway ≥ 85 %, observability ≥ 85 %, devtools ≥ 85 %, ctl ≥ 85 %, clinical-schemas ≥ 95 %,
#   protocols ≥ 95 % (line) and onvizit_protocols/triage.py and form_map.py = 100 % branch.
# The safety-property suite (tests/properties) runs in its own job with the Hypothesis "ci" profile.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
mkdir -p reports

declare -A DIR=(
  [api]=services/api [inference]=services/inference [metrics]=services/metrics
  [protocols]=packages/protocols [observability]=packages/observability [clinical-schemas]=packages/clinical-schemas
  [devtools]=tools/devtools [gateway]=services/gateway [ctl]=packages/ctl
)
declare -A MOD=(
  [api]=onvizit_api [inference]=onvizit_inference [metrics]=onvizit_metrics
  [protocols]=onvizit_protocols [observability]=onvizit_obs [clinical-schemas]=onvizit_schemas
  [devtools]=onvizit_devtools [gateway]=onvizit_gateway [ctl]=onvizit_ctl
)
declare -A GATE=(
  [api]=85 [inference]=85 [metrics]=85 [protocols]=95 [observability]=85 [clinical-schemas]=95
  [devtools]=85 [gateway]=85 [ctl]=85
)

# run_one is called as `run_one "$k" || ...`, where bash switches errexit off inside the function:
# every step must return its own failure, or a failing pytest run reads as a pass.
run_one() {
  local key="$1" dir="${DIR[$1]}" mod="${MOD[$1]}" gate="${GATE[$1]}"
  [[ -d "$dir/tests" ]] || { echo "coverage_gates: $key has no tests/ directory"; return 1; }
  echo "::group::pytest $key (gate ${gate} %)"
  local ignore=()
  [[ "$key" == protocols ]] && ignore=(--ignore=tests/properties)
  (cd "$dir" && uv run --no-sync pytest -q "${ignore[@]}" \
      --cov="$mod" --cov-branch --cov-report=term-missing:skip-covered \
      --cov-report="xml:$OLDPWD/reports/coverage-$key.xml" \
      --junitxml="$OLDPWD/reports/junit-$key.xml" \
      --cov-fail-under="$gate") || return 1
  if [[ "$key" == protocols ]]; then
    # Triage: 100 % branch coverage, measured from the same run.
    (cd "$dir" && uv run --no-sync coverage report --include='*/onvizit_protocols/triage.py' \
        --fail-under=100 --show-missing) || return 1
    # Form JSON builder and validator: 100 % branch coverage, from the same run.
    (cd "$dir" && uv run --no-sync coverage report --include='*/onvizit_protocols/form_map.py' \
        --fail-under=100 --show-missing) || return 1
  fi
  echo "::endgroup::"
}

# One shard: the deterministic file subset, coverage data kept for --combine, no gate.
run_shard() {
  local key="$1" k="$2" n="$3" dir="${DIR[$1]}" mod="${MOD[$1]}" root="$PWD"
  local tag="shard-$k-of-$n" files=() i=0 f
  while IFS= read -r f; do
    (( i % n == k - 1 )) && files+=("$f")
    i=$((i + 1))
  done < <(cd "$dir" && find tests -name 'test_*.py' -not -path '*/__pycache__/*' | LC_ALL=C sort)
  [[ ${#files[@]} -gt 0 ]] || { echo "coverage_gates: $key $tag has no test files ($i in all)"; return 1; }
  echo "::group::pytest $key $tag (${#files[@]} of $i files)"
  rm -f "$root/reports/.coverage.$key.$tag"
  (cd "$dir" && COVERAGE_FILE="$root/reports/.coverage.$key.$tag" uv run --no-sync pytest -q \
      --cov="$mod" --cov-branch --cov-report= --cov-fail-under=0 \
      --junitxml="$root/reports/junit-$key-$tag.xml" "${files[@]}") || return 1
  [[ -s "$root/reports/.coverage.$key.$tag" ]] || { echo "coverage_gates: $key $tag wrote no coverage data"; return 1; }
  echo "::endgroup::"
}

# Combine the shards' data, then the same report, XML and gate as run_one.
run_combine() {
  local key="$1" dir="${DIR[$1]}" gate="${GATE[$1]}" root="$PWD" fail=0 n="" k f
  local data=("$root"/reports/.coverage."$key".shard-*-of-*)
  [[ -e "${data[0]}" ]] || { echo "coverage_gates: no reports/.coverage.$key.shard-* files to combine"; return 1; }
  for f in "${data[@]}"; do
    [[ "$f" =~ shard-[0-9]+-of-([0-9]+)$ ]] || { echo "coverage_gates: odd data file $f"; return 1; }
    [[ -z "$n" || "$n" == "${BASH_REMATCH[1]}" ]] || { echo "coverage_gates: shards of different N"; return 1; }
    n="${BASH_REMATCH[1]}"
  done
  for (( k = 1; k <= n; k++ )); do
    [[ -s "$root/reports/.coverage.$key.shard-$k-of-$n" ]] || { echo "coverage_gates: $key shard $k/$n missing"; fail=1; }
  done
  echo "::group::coverage combine $key (${#data[@]} of $n shards, gate ${gate} %)"
  # Not reports/.coverage.<key>: coverage treats <data file>.* as parallel data and would fold (and delete) the shards.
  rm -f "$root/reports/.coverage.$key-combined"
  (cd "$dir" && export COVERAGE_FILE="$root/reports/.coverage.$key-combined" \
    && uv run --no-sync coverage combine --keep "${data[@]}" \
    && uv run --no-sync coverage xml -o "$root/reports/coverage-$key.xml" \
    && uv run --no-sync coverage report --skip-covered --show-missing --fail-under="$gate") || fail=1
  echo "::endgroup::"
  return $fail
}

# Options: --shard K/N or --combine, with exactly one package key.
shard="" combine=0 keys=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --shard) shard="${2:-}"; shift 2 || { echo "coverage_gates: --shard needs K/N"; exit 2; } ;;
    --shard=*) shard="${1#--shard=}"; shift ;;
    --combine) combine=1; shift ;;
    -*) echo "coverage_gates: unknown option $1"; exit 2 ;;
    *) keys+=("$1"); shift ;;
  esac
done
if [[ -n "$shard" || $combine -eq 1 ]]; then
  [[ ${#keys[@]} -eq 1 && -n "${DIR[${keys[0]}]:-}" ]] || { echo "coverage_gates: --shard/--combine need exactly one package key"; exit 2; }
  [[ -n "$shard" && $combine -eq 1 ]] && { echo "coverage_gates: --shard and --combine are separate runs"; exit 2; }
  if [[ -n "$shard" ]]; then
    if ! [[ "$shard" =~ ^([0-9]+)/([0-9]+)$ ]] || (( BASH_REMATCH[1] < 1 || BASH_REMATCH[1] > BASH_REMATCH[2] )); then
      echo "coverage_gates: --shard wants K/N with 1 <= K <= N, got '$shard'"; exit 2
    fi
    run_shard "${keys[0]}" "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
  else
    run_combine "${keys[0]}"
  fi
  exit $?
fi

[[ ${#keys[@]} -eq 0 ]] && keys=(protocols clinical-schemas observability devtools api inference metrics gateway ctl)
fail=0
for k in "${keys[@]}"; do
  run_one "$k" || { echo "coverage_gates: $k FAILED"; fail=1; }
done
exit $fail
