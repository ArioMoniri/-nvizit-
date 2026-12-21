> Copied from the session's scratch notes; `<scratch>` is any scratch folder of your own.

## Shared rules for every round-24 fix agent

Repo: /home/user/-nvizit- (uv workspace, Python 3.12). Make your own git worktree from origin/main (a79da78: sign-off revision 20 and the dead-code cleanup are merged; this is what the pod runs minus the cleanup):
`git -C /home/user/-nvizit- worktree add <scratch>/wt-<NAME> -b claude/<NAME> origin/main`, work only there.

Inputs: the panel review <scratch>/sim/review-r24.md (read your findings in full), transcripts <scratch>/sim/runs-r24.json, the panel reproduced findings against /home/user/sim (older checkout); re-check each repro in your own worktree first.

Hard rules:
- TDD: write the failing test/eval first from the exact patient reply, then fix. Never weaken or delete an existing test or eval; if one conflicts, stop and explain in your report.
- Do NOT edit content/packs/**, content/decision/**, lexicons, phrases or any signed YAML (signed by clinical sign-off). Items marked [needs sign-off] or [decision-table draft] in the review: do not implement; list them in your report.
- The LLM never writes patient-facing text. No medical advice. Safety first: a change must never turn a yes/unsure into a confident no on a red-flag or time-window item.
- No PHI, no person names anywhere. No secrets. No model identifiers in commits.
- Add a CHANGELOG bullet under [Unreleased] → Fixed. Keep the edit small to ease merges.
- Gates before pushing (run all; report counts):
  - `cd packages/protocols && uv run pytest -q -o addopts="" tests --ignore=tests/properties`
  - properties: `cd packages/protocols && PYTHONPATH=../../scripts/ci uv run pytest -q -o addopts="" tests/properties -p hypothesis_ci_profile --hypothesis-profile=ci`
  - `uv run pytest evals/tests` (after `uv sync --all-packages --all-extras`)
  - API tests you touched plus related ones: `pg_ctlcluster 16 main start; cd services/api && ONVIZIT_TEST_PG=postgresql://postgres:onvizit_test@127.0.0.1:5432/postgres uv run pytest -q -o addopts="" <files>`
  - `uv run ruff check . && uv run ruff format --check .`, `scripts/ci/no_placeholders.sh`
- Commit with message ending in exactly:
  Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_011NAQ1oGzNsT8BQSkU5vAvi
- Push: `git push -u origin claude/<NAME>`. Do NOT open a PR; the parent does.
- Report: branch, head SHA, each finding → fixed/partly/not (with test names), sign-off items found, gate counts, anything you could not do.
- NEVER use `git stash` (refs/stash is shared by every worktree; it already swapped two agents' work). To set work aside, commit on your branch or `git diff > file`.
- Other agents work in parallel on other findings; stay inside your files where possible and never touch another worktree.
