#!/usr/bin/env bash
# Fails if placeholder, mock, demo or unfinished-code markers appear outside tests/.
# The allow-list in scripts/ci/no_placeholders.allow may only shrink (checked by allowlist_shrinks.sh).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

allow_file="scripts/ci/no_placeholders.allow"
patterns=(
  '\bclass (Mock|Fake|Demo)[A-Z_]'
  '\b(Mock|Fake|Demo)[A-Z][A-Za-z]*\('
  '\bTODO\b' '\bFIXME\b' '\bXXX\b'
  'NotImplementedError'
  '[Ll]orem ipsum'
  '[öÖ]rnek veri'
  'sample data' 'dummy data' 'placeholder data'
)

mapfile -t files < <(git ls-files -co --exclude-standard \
  | grep -vE '(^|/)tests?/|(^|/)__tests__/|\.test\.|\.spec\.|\.stories\.|^docs/|^scripts/ci/|\.md$|^CHANGELOG|pnpm-lock|uv\.lock' \
  | grep -E '\.(py|ts|tsx|js|mjs|cjs|yaml|yml|json|css|sh|toml)$' || true)

fail=0
for p in "${patterns[@]}"; do
  hits=$(printf '%s\n' "${files[@]}" | xargs -r grep -nEH "$p" 2>/dev/null || true)
  # The only permitted TODO form: content packs marking values awaiting physician sign-off.
  hits=$(printf '%s\n' "$hits" | grep -vE '^content/packs/.*TODO: [^"]*requires clinical sign-off' || true)
  if [[ -f "$allow_file" ]]; then hits=$(printf '%s\n' "$hits" | grep -vFf "$allow_file" || true); fi
  if [[ -n "${hits//[$'\n ']/}" ]]; then echo "$hits"; fail=1; fi
done

# Bare `pass` as the only statement of a block in Python source.
py=$(printf '%s\n' "${files[@]}" | grep -E '\.py$' || true)
if [[ -n "$py" ]]; then
  bare=$(printf '%s\n' "$py" | xargs -r grep -nEH '^\s+pass\s*$' || true)
  if [[ -n "$bare" ]]; then echo "$bare"; fail=1; fi
fi

if [[ $fail -ne 0 ]]; then echo "no_placeholders: FAIL"; exit 1; fi
echo "no_placeholders: OK (${#files[@]} files scanned)"
