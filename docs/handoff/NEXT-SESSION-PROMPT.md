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

**Access the session needs:** GitHub access to `ArioMoniri/-nvizit-`. AWS credentials for eu-central-1 with SSM on
the one pod instance (check with `aws sts get-caller-identity`). If either is missing, ask the owner to add it to
the environment before step 1's deploy.
