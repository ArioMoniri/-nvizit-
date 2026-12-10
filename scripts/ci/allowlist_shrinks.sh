#!/usr/bin/env bash
# The no_placeholders allow-list may only shrink: every line present in this branch must already be
# present on the base branch. New exceptions are not accepted through CI; fix the code instead.
#   BASE_REF=origin/main scripts/ci/allowlist_shrinks.sh
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

allow="scripts/ci/no_placeholders.allow"
base="${BASE_REF:-origin/${GITHUB_BASE_REF:-main}}"

if ! git rev-parse --verify --quiet "$base" > /dev/null; then
  git fetch --no-tags --depth=1 origin "${base#origin/}" > /dev/null 2>&1 || true
fi
if ! git rev-parse --verify --quiet "$base" > /dev/null; then
  echo "allowlist_shrinks: base $base not found; nothing to compare (first push?)"
  exit 0
fi

base_lines=$(git show "$base:$allow" 2>/dev/null | sed '/^\s*$/d' | sort -u || true)
head_lines=$( [[ -f "$allow" ]] && sed '/^\s*$/d' "$allow" | sort -u || true)

added=$(comm -13 <(printf '%s\n' "$base_lines") <(printf '%s\n' "$head_lines") | sed '/^$/d')
if [[ -n "$added" ]]; then
  echo "allowlist_shrinks: FAIL — new entries in $allow (the list may only shrink):"
  printf '  %s\n' "$added"
  exit 1
fi
removed=$(comm -23 <(printf '%s\n' "$base_lines") <(printf '%s\n' "$head_lines") | sed '/^$/d' | wc -l)
echo "allowlist_shrinks: OK ($(printf '%s\n' "$head_lines" | sed '/^$/d' | wc -l) entries, $removed removed vs $base)"
