# POD-EVAL: the strict review and evaluation team for the in-house pod

**Run by:** the on-site session, on the hospital pod (its GPU, the designated on-prem model, the in-house STT and TTS). It may use its own subagents. Owner decision 204.
**Reports to:** the build session, on PR #271, one comment per finding (template below).
**What the build session does with a finding:** opens a GitHub issue, assigns it to a team (docs/handoff/SPRINTS.md), and a builder fixes it in a PR. The fix is verified in the cloud, then on the pod by POD-EVAL again.

## Rules
- Use simulated patients only (`acceptance-patient`, test labels); never a real patient's words, a T.C. number, a name, the server's address, ports, paths, keys or model names in a finding. Mask anything like that.
- Change nothing on the pod while evaluating, except what an install or an approved `onvizitctl` step does. Restarts need the owner's OK.
- Every finding needs a reproduction a builder can run, and a trace or session id.

## What to evaluate (after every kit install, then continuously between kits)
| Area | What to check | Pass bar |
|---|---|---|
| **Install and upgrade** | `install.sh --upgrade` with and without media, rollback, `move-kit`, migrations, the ready gate | the voice and data survive every path; rollback restores the last release; the gate catches a broken release |
| **Media** | every line type (intro, questions, read-back, confirmations, red script) for Viva, Vida and Vela: served by `/api/v1/clips` and inference `/clips`, or live TTS | 200 with audio for every line; no silent moving mouth; health catches a missing clip |
| **Routes** | every `/api/v1/*` and `/admin/v1/*` route the booth and admin panel call: status codes, latency, errors, auth | no 5xx in a round; patient-blocking routes p95 < 4 s; admin routes refuse the wrong role |
| **Model on the GPU** | each lane (extraction, planner, ranker, note, story, judge, interpret): latency p50/p95, timeouts, schema_invalid, `interactive_budget_cut`; GPU memory and use under 10 kiosks at once | no lane times out in normal load; note and story always valid; no `reasoning_content` stored; GPU memory stable over a round |
| **In-house STT** | Turkish answers from the hearing kit voices (loud, quiet, elderly, child), beeps, noise | words right; an answer ends at its pause; nothing heard counted as speech |
| **In-house TTS** | Viva's, Vida's and Vela's live voices: the right sex, latency, Turkish pronunciation of medical words | first audio < 1.5 s; no wrong voice; mispronunciations listed |
| **Safety rounds** | 20-visit rounds with the red-flag personas (incl. the bleeding-only one), style rounds, the site misread texts | every red correct; 0 over-calls; 0 MISREAD on red flags; told-then-denied handled |
| **Flow** | question order per department with the model on and off | coherent blocks; told complaint first; no random jumps |
| **Booth UX** | on the booth monitor: voice and keyboard, the physical keyboard on the T.C. screen, the calm error screen, one confirmation per fact, layout at the kiosk size | as the spec says; screenshots for any ✗ |
| **Admin panel** | each page with real data volumes; Kayıtlar 24 h; the kiosk error page; backups; Bağlantılar | correct, fast, nothing leaking patient data to the wrong role |
| **Operations** | health, the clock, the certificate pins, backups and a restore drill, logs PHI-free, a reboot restart | health shows the truth; a restore works; logs carry no patient data |

## Finding template (one comment each on #271)
```
## POD-EVAL finding: <short title>
Severity: P0 (patient safety / no voice / data) | P1 (wrong behaviour) | P2 (polish)
Area: <from the table>
Kit: <kit id>   Trace/session: <id>
What happened: …
Expected: …
Reproduce: <steps or commands, masked>
```
