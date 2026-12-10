# Roadmap

Tracked as GitHub milestones and issues. This file is the short version.

| Milestone | Scope | Exit criterion |
|---|---|---|
| M0 Foundations | Repo, CI gates, design system | Gates fail on planted violations; Storybook with axe and visual baselines |
| M1 Engine and safety | DSL v2, compiler, triage, CAF runtime | P1–P15 green, mutation suite kills a mutant per property |
| M2 Booth flow | Event store, MEDLOG, audit chain, consent ledger, booth P1–P10 typed | Typed end-to-end flow in Playwright with axe clean |
| M3 Clinician and ops | C1–C3, A1–A9, ops realm with WebAuthn, four-eyes | Every ops page live-only; four-eyes enforced in tests |
| M4 Voice | Clip pipeline, realtime STT, voice on P4/P5/P8, LLM lanes on on-demand GPU, GEPA | Clip coverage 100 % with hash match; ranker p95 < 800 ms warm |
| M5 Hardening and pilot | k6, chaos, restore drill, burn-rate alerts, pilot | Pilot DoD in DEFINITION_OF_DONE.md |

## Waiting on the owner

- ROUND2 / ROUND3 documents, to reconcile P1–P15 and the MEDLOG fields.
- A physician to sign the content packs.
- Hospital domain (`onvizit.`, `klinik.`, `ops.`) and a Cloudflare account, or the AWS permissions in `infra/aws/iam-policy-recommended.json`.
- Decision on the LLM's location: Lambda Cloud (US) now, or Frankfurt after an AWS GPU quota increase.
- The clinician screen spec (section 5.2 of the brief was missing).
