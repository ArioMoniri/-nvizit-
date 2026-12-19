#!/bin/sh
# Runs the annotated targets in scripts/tests/semgrep against the Önvizit Semgrep rules.
# `semgrep --test` does not look inside a hidden directory, so the rule files are copied out of
# .semgrep/ first. Each target is named after its rule file (phi.py and phi.ts test phi.yml).
# Plain sh and no git: the CI job runs this inside the Semgrep image.
#   scripts/ci/semgrep_rule_tests.sh                                   # semgrep on PATH
#   SEMGREP="uvx --python 3.12 semgrep" scripts/ci/semgrep_rule_tests.sh
set -eu
cd "$(dirname "$0")/../.."

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/rules" "$work/targets"
for target in scripts/tests/semgrep/*; do
  name=$(basename "${target%.*}")
  if [ ! -f ".semgrep/$name.yml" ]; then
    echo "semgrep_rule_tests: no rule file .semgrep/$name.yml for $target"
    exit 1
  fi
  cp "$target" "$work/targets/"
  cp ".semgrep/$name.yml" "$work/rules/"
done

# SEMGREP may hold a command with arguments, so it is split on purpose.
# shellcheck disable=SC2086
if ! (cd "$work" && ${SEMGREP:-semgrep} --test --metrics=off --config rules/ targets/) >"$work/out" 2>&1; then
  cat "$work/out"
  echo "semgrep_rule_tests: FAIL"
  exit 1
fi
cat "$work/out"
# `--test` exits 0 when it finds nothing to run; that must not read as a pass.
if ! grep -q "All tests passed" "$work/out"; then
  echo "semgrep_rule_tests: no test ran"
  exit 1
fi
echo "semgrep_rule_tests: OK"
