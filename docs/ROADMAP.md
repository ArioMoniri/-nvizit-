# Roadmap

Tracked as GitHub milestones and issues. This file is the short version.

## Current: on-prem rebuild

The plan in force is [`roadmap/onprem-rebuild.md`](roadmap/onprem-rebuild.md): goals, the owner decisions of
2026-12-19 and their risks, the architecture on the pod, the issue list (RB-01 to RB-42, without RB-25), the
test-first strategy and the simulator loop. The team is described in
[`roadmap/team-charter.md`](roadmap/team-charter.md); the property changes in
[`contracts/safety-properties-v2-draft.md`](contracts/safety-properties-v2-draft.md).

| Milestone | Scope | Exit criterion |
|---|---|---|
| M0 New rules on paper | Documents, contracts, content revision draft, clip store preserved, stubs, CI gates | Document, canary and guard tests green; draft handed to the owner |
| M1 Today's booth, offline | Bundle, installer with port assignment and printed links, gateway, local login, settings registry, model client and pool, speech adapters | A machine with no Docker, Node or network installs the bundle, prints both links and passes health against stubs |
| M2 TC onboarding and the row | TC lookup, verification, appointment and existing-row choice, plain pre-visit row with revisions, simulator in the repo | A stub-lookup visit reaches the story with no demographic question; two appointments never mix |
| M3 Story-first interview, boolean red, follow-ups | Open prompts, told facts skip questions, context ordering, latched `red`, guarded model-phrased follow-ups | v2 properties green; the first red-flag question within two turns in every simulator log |
| M4 Model-written results | Form JSON, HTML page, doctor note, patient story with approval, ICD suggestions, SQL contract | Zero ungrounded sentences and zero codes outside the tables on the eval sets |
| M5 Voice-first screen and mascot | Stage UI, voice turn, transcript, 1.2x speech, note-taking mascot with fallback | Personas finish by voice, tap and typing; the owner approves the mascot on the kiosk |
| M6 Research, admin panel, pod acceptance | Read-aloud capture, every setting in the panel, self-check, runbook | `onvizitctl selfcheck all` passes on the pod and the owner accepts |

Waiting on the owner for the rebuild: the STT, TTS and appointment-service endpoints; the pod's C-library version,
kiosk browser and whether a service manager is available; the choice of HTTPS or plain HTTP for the links; the
ICD-10 and ICD-11 tables and the right to ship them; approval and signature of the content revision draft and its
clip cost; a quote approval for the mascot lip-sync test; the legal basis for the research recordings.

## Before the rebuild: cloud MVP (superseded as the plan, kept as the record)

The milestones below built today's booth (flow 1). They are superseded as the forward plan by the rebuild above;
what they delivered stays in the repository and keeps its tests.

| Milestone | Scope | Exit criterion |
|---|---|---|
| M0 Foundations | Repo, CI gates, design system | Gates fail on planted violations; Storybook with axe and visual baselines |
| M1 Engine and safety | DSL v2, compiler, triage, CAF runtime | P1–P15 green, mutation suite kills a mutant per property |
| M2 Booth flow | Event store, MEDLOG, audit chain, consent ledger, booth P1–P10 typed | Typed end-to-end flow in Playwright with axe clean |
| M3 Clinician and ops | C1–C3, A1–A9, ops realm with WebAuthn, four-eyes | Every ops page live-only; four-eyes enforced in tests |
| M4 Voice | Clip pipeline, realtime STT, voice on P4/P5/P8, LLM lanes on on-demand GPU, GEPA | Clip coverage 100 % with hash match; ranker p95 < 800 ms warm |
| M5 Hardening and pilot | k6, chaos, restore drill, burn-rate alerts, pilot | Pilot DoD in DEFINITION_OF_DONE.md |

### Was waiting on the owner (cloud MVP; superseded)

- ROUND2 / ROUND3 documents, to reconcile P1–P15 and the MEDLOG fields.
- A physician to sign the content packs.
- Hospital domain (`onvizit.`, `klinik.`, `ops.`) and a Cloudflare account, or the AWS permissions in `infra/aws/iam-policy-recommended.json`.
- Decision on the LLM's location: Lambda Cloud (US) now, or Frankfurt after an AWS GPU quota increase.
- The clinician screen spec (section 5.2 of the brief was missing).
