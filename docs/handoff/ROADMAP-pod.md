# Delivery roadmap: what reaches the hospital pod, and when

The hospital pod is managed by the on-site session (PR #271). Everything below is delivered to it as a kit built from a
branch, installed with `move-kit.sh`. Updated 2026-12-23.

## Now on the pod: kit 3c (`claude/kit-hotfix-3b` at c876cdd7)
- The designated on-prem model, thinking off, the allowed-models list, the 3.5 s cap on the planner (decision 174).
- The calm error screen (Turkish), kiosk error codes, one pre-visit per appointment, the safe test-data cleanup.
- **Known gaps on 3c:** the reader misses below (#423), the flow (#424), pre-visit voice (#425), and revision 33 isn't in.

## Kit 3e: next, a safety kit (issue #427), branch `claude/kit-hotfix-3b`
| Item | Issue / PR | State |
|---|---|---|
| Reader P0: explicit yes to a red flag never held back; side questions, number words, "bilmiyorum"; #418's P06/P11/r23 regressions; the 7 site texts | #423, #418 | agent working |
| The 3.5 s cap on every patient-blocking extraction (`/answers`, `/confirmations`) | #414 | agent working |
| `onvizitctl eval` reads `model.*` from the pod's settings | #414 | done (8bbde6e1, 893b1ae8) |
| Göz cue "görme kaybı" (decision 195, revision 39) | #421 | done |
| The 11 misread fixes (#418) and the en/ar/ru calm screen (decision 188) | #418, #408 | done, held until the reader fix passes |
| **Gate:** the full protocols suite and safety properties P1–P15 green on the branch | | |

## Kit 3f: right after 3e, flow and voice
| Item | Issue / PR | State |
|---|---|---|
| Flow: the model can't scramble the question order | #424 | agent investigating; waiting for the site trace |
| Pre-visit voice plays every time on the booth monitor | #425 | agent investigating; waiting for the site's console and network capture |
| Told confirmations spoken by Vida via the pod's TTS (decision 202) | #426 | agent working |
| Vida's 184 clips, the 26 child clips, Vela's cloud clips (cloud only), media deltas with mouth envelopes | #377, #411 | done; delta on `media/pack` |
| Viva's on-prem female voice for live lines (decision 183) | #377 | done on the stack, to port |

## Full kit (v1.0.0): the release train `claude/release-train` (#407) → main
Everything on the stack plus every open PR, built and installed as one kit:
- revision 33 + 38 (signed, decision 201) and revision 39;
- all four languages (#314) and the child forms (decision 191);
- the booth redesign: fluid layout (#329), the T.C. screen with the glass Ö (#413), the design pass (#415), the admin redesign (#419, #416);
- the hearing fixes (#353: beeps not counted as voice, an answer always ending at its pause);
- voices by sex (#375), voice and video sync (#377);
- backups with the off-box location setting (#347, #417), the production gaps (#412, merged);
- the kiosk errors (#408), one visit per appointment (#378), the model guard (#414), the reader fixes (#418);
- the release-train merge fixes: one migration chain, the semgrep rewrites (#319, #327), N8's wording.

**Gate:** CI green on #407; the full kit installed on the pod; 20-visit rounds on the designated on-prem model with valid severities (round 51 on); the booth monitor's sound and video checked by a person (decision 198).

## Deadline: 2026-12-24 09:00 UTC (owner decision 206)
| By (UTC) | Milestone |
|---|---|
| 2026-12-23 17:00 | **Kit 3e** on the pod: the reader P0s, the 3.5 s cap, the media fix (clips play), eval, the göz cue; pod-verified |
| 2026-12-23 23:00 | **Kit 3f** on the pod: flow, voice, Vida's confirmations, one confirmation per fact, voice and keyboard, revision 38; pod-verified |
| 2026-12-24 03:00 | **Release train green**: every stack PR merged into it; the full kit built |
| 2026-12-24 06:00 | **v1.0.0 full kit** on the pod; 20-visit rounds with valid severities; POD-EVAL pass |
| 2026-12-24 08:00 | the train merged to main; tag `v1.0.0`; every roadmap issue closed or moved, with a reason |
| 2026-12-24 09:00 UTC | **Deadline** |

## Waiting on the owner or the site
- **Owner:** the default GitHub branch to `main` (Settings).
- **Site:** certificate pins (decision 185), the restart policy (decision 187), clock sync (+634 s), the booth monitor check.

## Rules (from the decisions file)
- **Live-model testing:** only the designated on-prem model on the hospital pod, through the on-site session (decisions 192, 200). No outside model service, ever.
- **Signed content** changes only in a signed revision; new lines come to the owner as a short list.
