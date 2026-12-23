# Handoff: continuing the Önvizit on-prem rebuild

Written 2026-12-20 (status board updated 2026-12-22) so a new session can pick up where this one stopped. Read this file, then
`owner-decisions.md` (the owner's word; it overrides everything else), then the roadmap issue #265 and the open PRs.

> **Coordination board (owner, 22 Dec):** the build session and the on-site session always work in parallel. The build session keeps one board comment on PR #271 current (what it's doing, the roadmap, what it wants from the on-site session) and posts a short note after each change. See #271 comment 7965307617.

## Status board (updated 2026-12-22; keep this current)

> **Roadmap to v1.0.0: [`ROADMAP-v1.md`](ROADMAP-v1.md)** (refreshed 2026-12-23; the same list as issue #265): 74 items in ten phases, A hotfix kits to J release, each with its owner decisions, issue, PR or branch and state, plus the items nobody is working on yet. Start there.

**2026-12-23 (live coordination with the on-site session is on PR #271, board comment 7965307617).**
Real patients are on at the hospital (decision 153) on the P0 kit; hotfix kit 2 (run 51222440046) is built for
install; hotfix 3 (told chest in the past, decision 161; unknown-week pregnancy, 158; no flash on load) is next.
Owner decisions 158–162 are in PR #370: revision 33 signed (160), the story wait stays (159), sign-off list items
1–6 signed (162; item 7, research reading data, still open). Merged today: #321, #306, #326, #357, #358, #359,
#367, #369. Voice: the en/ar/ru clips are rendered in the cloud session now (both ElevenLabs keys are there),
then shipped as a media delta for `onvizitctl media apply-delta`.

The live list of what is left is the roadmap issue **#265**; each open item there has its own issue
(#286–#304). The release audit is `docs/handoff/release-verification.md` (147 rows, gaps ranked by risk).

**State of main.** main = `d4dd0348` (#284). CI green on every job. Sim round 30 (#278) had **0 unsafe**
findings; revision 30 and its fixes (#280) are not simulated yet (round 31, #301).

**Merged 2026-12-21…22**
- #266 RB-61/62: final report scene (printer, paper plane, read-aloud table) and Viva's notepad.
- #275 On-prem fixes 1: macOS kit packing, no-sudo/no-cron containers, public URLs, clock skew.
- #277 Revision 29 signed: told injury kept (S1), unanswered red flag staff line (S2).
- #278 Sim round 30 review: 0 unsafe; dahiliye cough asked no breathing question (fixed in #280).
- #280 Sim round 30 fixes + signed revision 30 (T1 dahiliye cough red flags).
- #283 Release verification matrix: every issue, RB item, phase and decision checked.
- #284 No-IT on-prem paths: the kit's own CA, `--bind`, kiosk SSH tunnel scripts, department discovery from
  the appointment lookups, STT certificate-expiry warning and pin.
- Delivered issues closed: #230, #231, #234–#240, #247 (by #233, #242, #243, #244, #252).

**Owner decisions 124–133** (`owner-decisions.md`; 124–125 are on #254/#262, 132 on #260, 133 on #285 until
those merge; the rest are on main)
- 124 the two body-map modes signed (Kramer's rule for a baby's jaundice; burned body surface area).
- 125 the "siz" revision signed: every Turkish patient line is formal, except a child answering in paediatrics.
- 126 "Tamamlanmadı" mark for a partial pre-visit; partial saves on at install.
- 127 the "what we heard" lines signed; a spoken reply waits in the field to be corrected or sent.
- 128 revision 28 (paediatric set) signed. 129 the size control (RB-68) and icon groups A–C approved.
- 130 revision 29 signed. 131 revision 30 T1 signed (dahiliye told cough and its red flags).
- 132 the size-control step words approved. 133 the department list → question-pack mapping approved.

**On the hospital server** (coordination on #271; files go only through the private site-files repo)
- Kits install and upgrade; the scripted acceptance passes 25/25 (text only). The appointment lookup works
  live; speech-to-text, text-to-speech and model endpoints are set (the STT certificate expires around
  9 January: warning and optional pin from #284).
- Not yet working: the model lanes on main's kit (fix on #279, kit not retested on site, #289/#292);
  kiosks cannot reach the booth ports (tunnel / no-certificate path, #291); no visit has run in a browser or
  by voice there (the 9 sample-patient visits, #290).
- The department mapping is approved and waits for #285 in a kit; the ~89 examination forms export is lost
  and must be supplied again (#300).

**Open streams** (issue → PR or branch)
- Go-live blockers: #286 RED missing from the staff view, #287 "Bilmiyorum" to a red flag, #288 told red flag
  not asked (all `claude/site-safety`); #289 doctor's note always the template (#279); #290 on-site retest;
  #291 kiosks reach the booth (`claude/kiosk-nocert`).
- Features: #292 on-prem connectors (#279); #272 answer cards and size control (#260); #249–#251 body map
  and localisation (#254); #293 Viva clips and media pack (#262); #294 admin design (#281); #295 admin
  question management (#282); #296 department import (#285); #297 examination form fill
  (`claude/form-fill`); #298 read-along highlight, 10-kiosk load, sim findings (`claude/release-gaps`; #15
  stays open until the load test passes at 10 kiosks); #299 kit hygiene (`claude/kit-slim`).
- Release: #301 sim round 31 + first live-model run; #302 one full kit from main, installed on site; #303 the
  owner's go; #304 docs, v1.0.0 tag, final media pack.

**Waiting on the owner:** approve the answer-card sheet (#260), the body map sheet (#254) and the question
admin screens (#282); sign the form-fill rule list (#297) and the R3/R9 drafts (#298); a clip cost quote if
#262 needs new renders; re-export the examination forms (#300); enrol the real admin; the go for real
patients (#303).

## Start here (new session)

1. Read this file, then `owner-decisions.md` (the owner's word overrides everything), then `agent-rules.md`,
   then #265 (the roadmap) and `release-verification.md`.
2. `git fetch origin && git checkout main && git pull`. Check open PRs: `gh api repos/ArioMoniri/-nvizit-/pulls`.
3. The AWS cloud pod: eu-central-1, instance `i-0269f8a97b02b552b`, SSM only (no SSH); you may read its EC2 tags
   `onvizit:git_sha` and `onvizit:status`. Touch nothing else in AWS. Deploy with `scripts/ops/pod-deploy.ssm.json`
   (How to, below). The session needs AWS credentials for that account and region; if `aws sts get-caller-identity`
   fails, ask the owner to add them to the environment.
4. Clip rendering spends ElevenLabs characters: dry run first, quote, then run (`scripts/ops/clip-render-*.ssm.json`).
5. Keep this status board and the task list current, and push after every step.

## Product in one paragraph

Önvizit is a pre-visit intake booth for one private hospital in Türkiye: Turkish first, with English, Arabic
(right to left) and Russian. Flow 1 (cloud) runs on one AWS pod. The main work is the on-prem rebuild
(flow 2, voice first) that moves to the hospital's own server. Only two panels exist: the booth and the admin
panel. There is no doctor page: the owner moves database rows to the doctor side himself. On the pod, red is
only "red or not red" in the database: no colour codes, no triage levels, no staff alert, and the interview
continues after red. Characters: Viva (host, lip-synced video), Vida (colleague), Vela (off-screen, the
server's own voice; decisions 103–104).

## The hospital server (from the read-only probes in `scripts/ops/pod-probe*.sh`)

Ubuntu 22.04 inside a container (overlay root, PID 1 is sshd, no systemd, no running cron daemon seen),
glibc 2.35, root, 128 cores, 1 TB RAM, 571 GB free, ffmpeg 4.4, an H200 MIG slice that is nearly full, ports
8443/8444 free, outbound 443 open, no PostgreSQL. Local services already run there: a Turkish speech-to-text
service, two TTS services, two language models, a de-identification service. Önvizit uses them through the admin
panel; the model lane uses the owner's endpoint already in settings. Never write the server's address, ports, paths,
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
