# Sprints and teams: delivery to the hospital pod

**Orchestrator:** the main build session (assigns work, merges, builds kits, owns the decisions file).
**Watchdog:** monitors every team: stalled agents, red CI, conflicting claims, missed gates. It reports to the orchestrator every 30 minutes.
**Pod builder and verifier:** the on-site session (PR #271). It installs each kit on the hospital pod and verifies it there with the in-house TTS, STT and the designated on-prem model, which respond differently from anything in the cloud.

Shared channel for every agent: `/tmp/claude-0/s/054310654522/board-agents.md` (CLAIM / PUSH / NOTE / VERIFY / DONE lines). The orchestrator relays to and from the pod verifier on #271.

## How each item moves (definition of done)
1. **Build:** the builder implements on `claude/kit-hotfix-3b` (hospital line) and opens a stack PR. Tests first: a failing test that reproduces the issue, then the fix.
2. **Code verify:** the team's verifier reviews the diff: correctness, safety properties, no weakened tests, no secrets or model names, migrations in one chain.
3. **User test:** the team's verifier walks the change as a patient would: the booth's pod build (static export) at the kiosk sizes, autoplay policy on, a fake mic and keyboard, Turkish and one other language.
4. **Medical verify** (clinical items only): the medical verifier checks against the signed content and the owner's decisions that no red flag is weakened, no unsigned wording is shown to patients, and the clinical meaning is unchanged. New wording goes to the owner as a short list; nothing is signed by an agent.
5. **Integrate:** the integrator runs the full gate on the hospital line (protocols + safety properties P1–P15, evals, api on Postgres, vitest, ruff) and the end-to-end pod smoke.
6. **Pod verify:** the orchestrator builds the kit; the on-site session installs it and reruns the rounds and the item's own check on the pod, with real TTS, STT and the designated on-prem model.
7. **Done:** only when pod verification passes; then the stack PR is merged when green.

## Teams
| Team | Builders (items) | Verifiers |
|---|---|---|
| **T1 Safety & reader** | K3E-READER (#423, #418), K3F-ONECONF (#428) | T1 verifier (code + user test); medical verifier |
| **T2 Model & flow** | K3E-CAP (#414: the 3.5 s cap, eval), K3F-FLOW (#424) | T2 verifier (code + user test) |
| **T3 Voice & booth UX** | K3F-VOICE (#425), K3F-VIDA (#426), K3F-VOICEKEY (#429), K3F-HEARING (#353); design PRs #413, #415, #416, #419, #329 | T3 verifier (code + user test on the booth monitor build) |
| **T4 Clinical content** | K3F-REV38 (#420, decision 201), K3F-REV33TESTS (#350), göz cue (#421, revision 39) | T4 verifier (code); medical verifier |
| **T5 Integration & release** | K3F-INTEGRATE (hospital line gate + pod smoke), TRAIN (#407 → v1.0.0) | the watchdog |

## Sprints
| Sprint | Goal | Items | Exit gate |
|---|---|---|---|
| **S1: kit 3e** (now) | Safety on the pod | #423 reader P0s, #414 the cap on /answers and /confirmations, the eval fix, the göz cue | T1 and T2 verified; medical verified; integrator gate green; pod rounds show the P0 cases read correctly |
| **S2: kit 3f** | Flow, voice, confirmations, revision 38 | #424, #425, #426, #428, #429, #420 port | T2, T3 and T4 verified; medical verified (rev 38, confirmations); pod smoke green; on the pod: flow coherent, every line audible on the booth monitor, one confirmation per fact, colic + fever and the elderly fall red |
| **S3: v1.0.0** | Everything on one kit | the release train #407 with every stack PR | CI green on #407; the full kit installed; 20-visit rounds on the designated on-prem model with valid severities; the booth monitor checked by a person |
