# Prompt for the next session

Paste the block below as the first message of a new Claude Code session on this repository
(`ArioMoniri/-nvizit-`).

---

You are continuing the Önvizit on-prem rebuild from an earlier session that ran out of room. Everything it did
is committed and pushed; nothing exists only on its machine.

**Read first, in this order:**
1. `docs/handoff/HANDOFF.md`: the status board (what is done, what is in progress, the remaining steps in order),
   the start-here checklist, the hospital-server facts, how to merge, deploy, render clips and run the gates, and
   the standing rules. It is on `main`, or on branch `claude/handoff` if that branch is newer.
2. `docs/handoff/owner-decisions.md`: the owner's decisions 1–114. They override everything, including this prompt.
3. `docs/handoff/agent-rules.md` and `docs/handoff/sim-method.md`.

**Then continue the remaining steps from the status board, in order:**
1. Finish branch `claude/r26-fixes` (all five round-26 fixes are done; see `docs/handoff/r26-fixes-status.md` on that
   branch). Merge `origin/claude/handoff` into it. Run the API test shards 2–6 and the combine
   (`scripts/ci/coverage_gates.sh api --shard K/6`, then `--combine`; Postgres per the file), fix anything red,
   open a draft PR, merge it with `bash scripts/ops/trymerge.sh <n>` when CI is green, deploy main to the cloud pod
   (`scripts/ops/pod-deploy.ssm.json`, see "How to"), and confirm the EC2 tag `onvizit:status` is `healthy`.
2. Run patient simulation round 27 with `scripts/ops/sim/` (round-26 personas plus regressions for N1–N4 and D1).
   Write the review in the round-26 format (`docs/handoff/sim-review-r26.md`) and commit it. Fix, merge, deploy and
   simulate again until two rounds running have no unsafe finding.
3. Make the media pack from the cloud pod (voices with the 69 studio masters, plus the videos on the orphan branch
   `media/store`), and keep it safe.
4. Tag `v1.0.0` so `bundle.yml` publishes the install file. Then give the owner the exact hospital-server install
   steps from the README, in short form.
5. Close the delivered roadmap issues from `docs/handoff/issue-audit.md`.

**Rules you must keep (the full list is in HANDOFF.md):**
- Commit and push after every meaningful step, and keep the HANDOFF.md status board and your task list current.
- Never use `git stash`.
- Never commit secrets, the hospital server's address, ports, paths, model names or any person's name, raw form
  JSON or PHI.
- AWS: only the one pod in HANDOFF.md, through SSM. Filter keys, tokens and IPs out of any pod output. No GPU spend.
- Clinical text: never fabricate a sign-off. New reading words or patient lines go to the owner as a short list.
  Sign by role (clinician) only after the owner approves in this session. Never edit signed packs, decision files,
  lexicons or phrases except in a signed revision.
- Spending (ElevenLabs, Higgsfield): dry run and quote first, within the owner's approval. If ElevenLabs credit runs
  out, tell the owner; he will switch accounts.
- Ask the owner only what you cannot decide from the decisions file, briefly and bottom line first.
- Keep agents few and their reports short (token efficiency, decision 92).
- PRs are drafts. You merge them yourself when green (the owner asked for this). End PR bodies with the session
  link and the Claude Code line, and comments with the Claude Code footer.

**Step 0: check access, and ask for what is missing (before anything else).**
Run these read-only checks and report the result in one short table (never print a key, token or IP):
- GitHub: `gh api repos/ArioMoniri/-nvizit- --jq .full_name` and that you can push a branch.
- AWS: `aws sts get-caller-identity --query Arn` and
  `aws ssm describe-instance-information --region eu-central-1 --filters Key=InstanceIds,Values=<pod id from HANDOFF.md> --query 'InstanceInformationList[].PingStatus'`
  (must be `Online`). Reading the pod's EC2 tags must also work.
- Postgres 16 for the API tests (`pg_ctlcluster 16 main start`); install it if missing.
- Connectors: whether the Higgsfield tools are available (only needed for lip-sync videos, on the owner's request).

For each missing access, ask the owner yourself; do not stop the other work while you wait:
- GitHub not connected or the repository not reachable: ask the owner to connect GitHub for this account and
  install the Claude GitHub App on `ArioMoniri/-nvizit-` (use your environment documentation tool for the exact
  page).
- AWS missing: AWS uses signed requests, so a proxy header cannot carry it. Ask the owner to add
  `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` and `AWS_DEFAULT_REGION=eu-central-1` to this cloud environment's
  settings (read the environment documentation and give them the button to that page), then restart or resume the
  session. The key needs only SSM send-command / get-command-invocation on the one pod and EC2 describe-tags.
  Never ask for a key in chat.
- An HTTP API key (for example ElevenLabs on api.elevenlabs.io or Higgsfield on api.higgsfield.ai, only if a step
  you are doing calls it from this session): use the credential request tool for that host, so the owner enters it
  in a secure form. Note: the pod already holds its own ElevenLabs key and the GPU key; clip rendering runs on the
  pod over SSM and needs no key here.
- Anything you cannot get: say what is blocked and carry on with the steps that do not need it (steps 2 and 5 need
  only GitHub; steps 1's deploy, 2's simulation and 3 need AWS).

**Where things stand right now (2026-12-21):** main is `a8d180e` and the pod runs it, healthy. PR #228
(`claude/handoff`: this handoff, the ops scripts, the simulation harness and a sample pre-visit output in
`docs/samples/`) is open as a draft: merge it with `trymerge.sh` once CI is green. `claude/r26-fixes`
(`e85034d`) has no PR yet.
