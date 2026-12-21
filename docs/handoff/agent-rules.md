> Copied from the session's scratch notes; `<scratch>` is any scratch folder of your own.

## Shared rules for the final-wave agents (read once)

- Base: `origin/claude/integration-2` (open as PR #218). Make your own worktree: `git -C /home/user/-nvizit- fetch origin claude/integration-2 && git -C /home/user/-nvizit- worktree add <scratch>/wt-<NAME> -b claude/<NAME> origin/claude/integration-2`. Work only there. NEVER git stash. No PR. Do not edit CHANGELOG.md (return ≤3 bullets).
- Owner decisions override everything: docs/handoff/owner-decisions.md (read all, especially 1, 4-9, 53-54, 76, 82, 86-94). Pod = on-prem profile; cloud product must not change.
- Token efficiency (decision 92): no exploration dumps, script your checks, keep the final report ≤ 20 lines. Leave no dead or stale code; remove anything you make obsolete.
- Never edit signed clinical content (content/packs, content/decision, lexicons, signed phrases). No person names, PHI, secrets, hospital-system names or internal addresses, model identifiers. The owner's raw files in scratchpad/pivot/owner-forms/ are NEVER committed (they name the hospital system's host); build importers + tests with small made-up fixtures in the same shape.
- TDD; never weaken a test. Migrations: next free id after 0014_question_catalogue; if two agents both need one, A takes 0015, B 0016, C 0017.
- Gates for what you touch, plus: uv run ruff check . && uv run ruff format --check .; scripts/ci/no_placeholders.sh; uv run --no-project --with pyyaml python scripts/ci/check_egress.py; scripts/tests/test_property_index.py; API tests with Postgres (pg_ctlcluster 16 main start; cd services/api && ONVIZIT_TEST_PG=postgresql://postgres:onvizit_test@127.0.0.1:5432/postgres uv run pytest -q -o addopts="" <files>; full suite in chunks of ~12 files); ops-web / patient-web typecheck, lint, unit, e2e for what you touched (Chromium/Playwright pre-installed: no install; --trace off); gitleaks `gitleaks git . --config .gitleaks.toml --redact --no-banner --exit-code 1`.
- Commits end with exactly:
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_011NAQ1oGzNsT8BQSkU5vAvi
- Push: git push -u origin claude/<NAME>. Report: head SHA, done/partly/not per item, tests/gates in one line each, changelog bullets, owner needs (one line each).
Rule: commit+push after every meaningful step (>=every 30 min); never leave work only on the machine.
Rule: after each finished step, update docs/handoff/HANDOFF.md status board on claude/handoff and push.
