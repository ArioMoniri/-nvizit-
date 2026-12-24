#!/usr/bin/env bash
# Medical Directorate reader gates (owner decision 205). Run from the repository root of the sha under review:
#   scripts/med/run_gates.sh            # gates + probe sets, printed to stdout
# Pass rule: offneg.py prints "inversions toward-no 0" and no new "toward-no" beyond the allowed
# on_blood_thinner case; every probe file compared with the last approved sha shows no reading moving to "no".
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$(git rev-parse --show-toplevel)/packages/protocols" || exit 1
for p in offneg reader2 dn obs dry bt probe_457 md vardi kan cis deficit2 ctrl baski; do
  echo "### $p"
  uv run python "$HERE/$p.py" 2>&1 | grep -v UV_NATIVE
done
echo "### reader_probe"
uv run python "$HERE/reader_probe.py" self_harm_thoughts sudden_one_side_weakness chest_pain_present coughing_blood 2>&1 | grep -v UV_NATIVE
