# Handoff: continuing the Önvizit on-prem rebuild

Written 2026-12-20 so a new session can pick up where this one stopped. Read this file, then
`owner-decisions.md` (decisions 1–106, the owner's word; it overrides everything else), then the open PRs.

## Status board (updated 2026-12-20 13:10 UTC; keep this current)

**In progress**
- PR #223 `claude/integration-3`: all seven branches combined (dialogue, voice identity, revision 23, remaining,
  bundled PostgreSQL, configurable speech, inference fix) plus 37 clips (1,909 characters, rendered
  2026-12-20). CI running; merge with `scripts/ops/trymerge.sh 223` when green.
- PR #222 (this handoff): CI running.
- `claude/auto-bundle` done (74ca1db): `bundle.yml` builds and smoke-installs the `.run` on main pushes and `v*`
  tags (release on tags); shared `installer.yml` (check name now `installer / …`); media pack `media_pack.sh`,
  `install.sh --media`, `onvizitctl media import|status`; README move guide rewritten. Manifest `master` field shape:
  `{object_key, sha256}`.
- `claude/last-features` (done, da9be34, gates green): RB-22 follow prompts (up to two after the opening one, by
  `covers`, never red; `content/overlays/open_prompts_follow_tr.yaml` ships off, 2 lines / 257 chars await clinician
  sign-off and 2 voice clips); RB-40 `onvizitctl eval --lane`, `acceptance --evals`, `evals/thresholds.yaml`,
  migration 0018 `eval_run`, admin "Model değerlendirmesi" on Bağlantılar.

- `claude/media-quality` done (28806ea, decision 110): masters kept; Settings › Ses ve video; regenerate at higher
  quality with a quote; stale lip-sync handling. Migration 0018 (clashes with last-features' 0018: renumber at combine);
  the install config must set `ONVIZIT_MEDIA_BOOTH_LINES_DIR` to the booth's lines folder.

**Media is stored in two places only**
- Lip-sync videos and mascot clips: the orphan branch `media/store` (no shared history with main; checksums inside).
- Voice clips (ElevenLabs, about 700): the cloud pod's clip store only. Export them into a media pack
  (`claude/auto-bundle`, README step 1) and keep that pack safe before the cloud pod is ever retired.

- #223's API job died at about 3 h (runner shutdown: one process runs out of memory). An agent is splitting the API
  job into parallel shards plus a coverage-combine job (`coverage_gates.sh api --shard K/N`, `--combine`); this
  also cuts CI time.

**Remaining, in order**
1. Merge #223; deploy main to the cloud pod (`scripts/ops/pod-deploy.ssm.json`).
   Then combine `claude/auto-bundle`, `claude/last-features` (RB-22 follow prompts signed, decision 111; RB-40 eval
   runner) and `claude/media-quality` on main, renumber the second 0018, open one PR, merge.
2. Voices still to render (dry run first, quote if above approvals): the 25 opening prompts (3,830 characters),
   the paediatric wordings (2,145), the RB-46 frames.
3. Simulator round 25 (pod mode); fix and repeat.
4. Build the install file (voices, videos, PostgreSQL) and send the owner the exact hospital-server install steps.
5. Close the delivered roadmap issues (`issue-audit.md`).
6. Issues 163, 183, 194, 199 closed (decision 112). Close the rest of the audit list once #223 and the next PR merge.
7. Higgsfield lip-sync in the admin panel (decision 112): model `sync_so` ("Sync Lipsync 3"; inputs `input_video`,
   `input_audio`; `sync_mode` bounce|loop|cut_off|silence|remap; optional `active_speaker_detection`, `segments`). The
   public REST docs (api.higgsfield.ai; `Authorization: Key id:secret`; `POST /<model path>`;
   `GET /requests/{id}/status`; result `video.url`) do not list its path, so make the model path and input field names
   editable with a probe (default `sync_mode` bounce); include it in the next combine.
8. Lip-sync videos for new Viva lines: only on the owner's request (the admin banner lists them and the cost).

**Waiting on the owner**
- At move time: three test patients entered on the admin panel's "Test hastaları" page.

**Done today** (2026-12-20): #220 merged (final wave); the inference image fix deployed to the cloud pod
(healthy); `remaining`, `bundle-postgres`, `pod-adapters`, `voice-identity`, `signoff-r23` built and pushed.

## Product in one paragraph

Önvizit is a pre-visit intake booth for one private hospital in Türkiye: Turkish first, with English, Arabic
(right to left) and Russian. Flow 1 (cloud) runs on one AWS pod. The main work is the on-prem rebuild
(flow 2, voice first) that moves to the hospital's own server. Only two panels exist: the booth and the admin
panel. There is no doctor page: the owner moves database rows to the doctor side himself. On the pod, red is
only "red or not red" in the database: no colour codes, no triage levels, no staff alert, and the interview
continues after red. Characters: Viva (host, lip-synced video), Vida (colleague), Vela (off-screen, the
server's own voice; decisions 103–104).

## Where things stand

### Merged on main
Revisions 20–22, the final wave (#220: admin integrations and telemetry, department forms and ICD, the pod
booth, acceptance, installer, research recording).

### Open PR
- **#222** `claude/handoff`: this file. (#221, the inference image fix, is merged.)

### Branches built and pushed, not yet in a PR (combine them into one integration branch, then PR)
| Branch | What | State |
| --- | --- | --- |
| `claude/remaining` | research keeps the original voice (decision 96), research batch download, RB-22 opening prompts signed and on, "Test hastaları" admin page (migration 0017), README step 1 | done, gates green |
| `claude/bundle-postgres` | PostgreSQL 16 built from source into the bundle, `--local-db`, `onvizitctl db backup/restore`, `onvizitctl boot`, cron `@reboot` hook | done, gates green |
| `claude/pod-adapters` | configurable STT/TTS HTTP adapters, probe with "Bunu kullan", secondary TTS, optional de-identification, 19 live settings | done, gates green |
| `claude/dialogue` (done) | dynamic replies: premise denial, why-asked for every item, side questions answered with a doctor-guidance line (no medical advice), off-topic redirect, pod model lane with guard; 11 signed lines (decision 105); yes-then-no confirm; decision 106 patient-questions section and Viva's closing question | done, gates green |
| `claude/voice-identity` | speaker on every clip (viva / vida / vela), Vela fallback, session-pinned voices, missing voice/video banner with credit check (decision 106) | in progress when written |
| `claude/signoff-r23` | revision 23 (history, family, siblings, children, pregnancy 18–60) plus the round-24 reader fixes | in progress when written |

Migrations: main ends at `0016_department_forms`; `claude/remaining` adds `0017`. Any other branch that adds a
migration must chain after the last one at combine time (rename to keep one linear chain, and add a row to the
migrations table in `docs/contracts/onprem-v1.md`).

### Next steps, in order
1. When the three in-progress branches are pushed and green, combine all six into one branch from main, resolve
   conflicts (CHANGELOG by union: `scripts/ops/changelog_union.py`), run the gates, open one PR, merge.
3. Voices: one ElevenLabs batch, dry run first. Approved: revision 23 (about 1,610 characters), paediatric
   wordings (2,145), the RB-46 frames, the 25 opening prompts, the 12 dialogue and closing lines. Quote the
   dry-run total to the owner before the real run if it exceeds what was approved.
4. Lip-sync for new Viva lines only when the owner asks (Higgsfield: same `sync_so` model, bounce mode, the same
   speaking plate; the public API path for it is unknown, see `docs/ops/question-catalogue.md`).
5. Deploy, run simulator round 25 (pod mode), fix, repeat.
6. Build the install file with voices and videos (`scripts/bundle/build_bundle.sh --clips … --videos …`), and
   send the owner the exact install steps for the hospital server (see below).
7. Close the delivered roadmap issues (the issue audit lists them: `issue-audit.md`). RB-22 and RB-40 are built on
   `claude/last-features` (merge it; RB-22's follow prompts need sign-off); owner-gated: 163, 194, the medical-officer
   reviews on 183 and 199.

## The hospital server (from the read-only probes in `scripts/ops/pod-probe*.sh`)

Ubuntu 22.04 inside a container (overlay root, PID 1 is sshd, no systemd, no running cron daemon seen),
glibc 2.35, root, 128 cores, 1 TB RAM, 571 GB free, ffmpeg 4.4, an H200 MIG slice that is nearly full, ports
8443/8444 free, outbound 443 open, no PostgreSQL. Local services already run there: a Turkish medical Whisper
(STT), two TTS services, two LLMs, a de-identification service. Önvizit uses them through the admin panel; the
model lane uses the owner's Qwen endpoint already in settings. Never write the server's address, ports, paths,
model names or any person's name into the repo. After a container restart the owner runs `/opt/onvizit/bin/onvizitctl boot` himself (decision 109).

## How to

- **Merge a PR:** `bash scripts/ops/trymerge.sh <n>` merges only when the state is clean and no check failed or
  runs. CI takes about 2¾ hours (the API job is the long pole). Re-run a failed job once at most; find the root
  cause first.
- **Deploy to the cloud pod (AWS, eu-central-1, instance i-0269f8a97b02b552b, SSM only):**
  `sed "s/42881fd7754d862ac3be08655bee1b1d285ce6e6/$SHA/g" scripts/ops/pod-deploy.ssm.json > /tmp/d.json`, then
  `aws ssm send-command --region eu-central-1 --instance-ids i-0269f8a97b02b552b --document-name AWS-RunShellScript --timeout-seconds 3600 --parameters file:///tmp/d.json`.
  Watch the EC2 tags `onvizit:git_sha` and `onvizit:status`; on failure read
  `journalctl -u onvizit-deploy-<n>.service` and `docker logs onvizit-inference-1` through SSM (filter keys,
  tokens and IPs out of any output).
- **Render clips:** edit the branch name in `scripts/ops/clip-render-dry.ssm.json`, run it, check
  "characters to send" against the approval, then the `-run` file. Fetch the manifest base64 in 20,000-character
  slices (`cut -c`) through SSM, decode, replace `content/clips/manifest.json`, run
  `services/inference/scripts/verify_manifest.py`, commit.
- **Gates:** protocols (`cd packages/protocols && uv run pytest -q -o addopts="" tests --ignore=tests/properties`),
  properties (`PYTHONPATH=../../scripts/ci uv run pytest -q -o addopts="" tests/properties -p hypothesis_ci_profile --hypothesis-profile=ci`),
  coverage (`scripts/ci/coverage_gates.sh <pkg>`), evals, API on Postgres in chunks of about 12 files (one
  process runs out of memory), both web apps (typecheck, lint, unit), ruff, `scripts/ci/no_placeholders.sh`,
  `check_egress.py`, the property index test, gitleaks.

## Rules that stay in force

- Push everything, always: commit and push after every meaningful step; nothing may live only on one machine.
- Never use `git stash`. Never commit secrets, the hospital's hosts or addresses, raw form JSON, the design PDF,
  person names or PHI. No model identifiers in commits, PRs, code or file names.
- Clinical text: never fabricate a sign-off. Sign by role only on the owner's explicit approval, recorded in
  `owner-decisions.md`. Do not edit `content/packs/**`, `content/decision/**`, lexicons or signed phrases except
  in a signed revision.
- Spend (ElevenLabs, Higgsfield, GPU): quote first; within an approved amount only.
- AWS: only the one pod above. Lambda: only `onvizit-llm*`. No global firewall rules.
- Ask the owner briefly (bottom line first), only what cannot be decided from the decisions file.
