#!/usr/bin/env bash
# Per-package pytest + coverage gates (CI job "python"). Each package runs in the uv workspace venv.
#   scripts/ci/coverage_gates.sh            all packages
#   scripts/ci/coverage_gates.sh api        one package (key from the table below)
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

keys=("$@")
[[ ${#keys[@]} -eq 0 ]] && keys=(protocols clinical-schemas observability devtools api inference metrics gateway ctl)
fail=0
for k in "${keys[@]}"; do
  run_one "$k" || { echo "coverage_gates: $k FAILED"; fail=1; }
done
exit $fail
