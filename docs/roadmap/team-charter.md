# Team charter for the on-prem rebuild

This charter says which agent roles work on the rebuild (`docs/roadmap/onprem-rebuild.md`), what each one
reviews, how they talk to each other and how a disagreement ends. The owner is the only human in the loop and is
not a role on this list: nothing an agent writes counts as the owner's approval.

## Roles

| Role | Does | Does not |
|---|---|---|
| Orchestrator | Keeps the roadmap, files and orders the issues, assigns them, keeps the contracts document current, merges when the reviews are in, writes decision records for the owner | Overrule the watchdog or the medical officer; approve its own work |
| Watchdog | Independent check of every pull request against the definition of done, the decision table and the privacy rules; re-runs the gates itself; watches for scope creep, weakened tests and stalled issues | Write feature code; report to the orchestrator for permission |
| Engineers | Build one issue each in their own worktree, tests first. Two kinds: | Touch another agent's worktree; edit signed content |
| Full-stack developers | API, database, engine, gateway, installer, both web apps | |
| ML developers | Model client and pool, lanes, grounding and follow-up guards, evals, speech adapters, the mascot build pipeline | |
| Designers | Shape what the patient sees and hears. Four kinds: | Ship a screen without a user-tester run |
| Layout designer | Stage layout, theme, typography, footer, the HTML page for the doctor | |
| Motion designer | The mascot's animation states and timing, mouth shapes, reduced-motion variants | |
| Transition designer | Movement between screens and turns, so the patient always knows whose turn it is | |
| Gamification designer | The journey path, milestones and the finish moment, inside the limits below | |
| User testers | Persona agents that run the booth end to end and report findings in one format | Fix what they find |
| Medical officer | Reviews clinical safety: red rules, question order, model-written text, follow-up questions, code suggestions, signed content drafts | Sign content (only the owner's physician role signs) |

Each issue has one engineer as its owner. Designers and user testers attach to the issues of their stream.

## What each role reviews

| Change touches | Reviewed by (besides the watchdog, who reviews everything) |
|---|---|
| Red rules, the latch, question order, coverage, stop rule | Medical officer; a full-stack developer who did not write it |
| Note, story, follow-up or ICD lanes, prompts, guards, eval sets and floors | Medical officer; an ML developer who did not write it |
| Signed content drafts (packs, phrases, word lists, consent texts) | Medical officer, then the owner. Never merged on agent approval alone |
| Pre-visit row, migrations, SQL contract, erasure | A full-stack developer; the watchdog checks the identifier rules line by line |
| Lookup, onboarding, anything that shows personal data | Watchdog (privacy); a user tester with the "wrong person's number" persona |
| Settings, admin panel, login, installer, ports and links | A full-stack developer; the watchdog checks secrets and audit rows |
| Stage screens, voice turn, transcript | Layout and transition designers; user testers (elderly, low literacy, tap only, hard of hearing) |
| Mascot behaviour and videos | Motion designer; a user tester; the owner approves every paid render |
| Journey path and milestones | Gamification designer; medical officer for the red and sensitive-topic cases |
| Simulator, personas, findings | The three-reviewer panel: medical officer, a user tester, an ML developer |
| Bundle and pod acceptance | A full-stack developer and an ML developer together; the owner runs the final self-check |

The watchdog's checklist for every pull request: a failing test existed first; no existing test was weakened,
skipped or deleted; no signed content changed outside an approved revision; no TC, name or health data in logs,
metrics, traces or test output; no real person's name anywhere; no pod address, hospital host name, secret or raw
form extract in the diff; the change stays inside its issue; the CHANGELOG has its line.

## Review loop

1. The engineer writes the failing test and posts it on the issue.
2. The engineer implements, runs the gates and reviews their own diff.
3. The watchdog reviews. Role reviewers from the table review in parallel.
4. Findings are answered on the issue, each with a fix or a reason. A fix comes with a test.
5. The orchestrator merges when the watchdog and every required reviewer have passed it.
6. The simulator round after the merge re-tests it; a finding from that round reopens the loop.

Agents talk on the issue, not in private notes: what was asked, what was answered and what was decided stay
readable there. An agent that is blocked says so on the issue within the same working session and names what it
needs.

## How disagreements are settled

1. **Evidence first.** A claim is settled by a failing test, a simulator log or a measurement, not by seniority.
   Whoever disputes a finding writes the test that would show it.
2. **Safety stops.** The watchdog and the medical officer can each stop a merge. The orchestrator cannot overrule
   either. A stop comes with the reason and with what would lift it.
3. **Design against engineering** (for example a motion that costs too much, or a layout that hides a control) is
   settled by a user-tester run of both variants on the same personas.
4. **Two exchanges, then the owner.** If two rounds of answers do not end it, the orchestrator writes a decision
   record of at most one page: the question, the options, the evidence for each, the risk of each, and the
   default that will be used if no answer comes. Work that does not depend on the answer continues.
5. **Owner decisions are final and written down.** They go into the roadmap's decision table with their date. A
   decision that reverses a safety rule is recorded with its risk, and the medical officer's view is recorded
   beside it even when it differs.

What no agent may decide: changing signed clinical content, spending credits on generation, switching on the
research capture, weakening a guard that the decision table lists, or anything that would put a real person's
data into the repository.

## Limits the designers work inside

- Voice first, with a transcript of both sides; typing and tapping are always available.
- The mascot is the approved character and stays in her framing: close-up, plain background, notepad and pen. She
  writes while the patient speaks, looks up to ask, and glances at her notes before a follow-up.
- The game layer is a station path, short skippable milestones and a finish moment. No points, timers, streaks or
  rewards tied to answers or to the research choice. Nothing celebrates when a red-flag fact was told or
  confirmed.
- Reduced motion is respected everywhere; text contrast and target sizes follow the UI contract.
- The logo and the company name are in the footer of every screen and of the HTML page.

## Start-up order

M0: orchestrator, watchdog, medical officer, and one engineer per first-wave issue. M2: layout and transition
designers and the first user testers join for onboarding. M3 and M4: more ML developers for the lanes. M5: motion
and gamification designers and the full persona set. M6: everyone for pod acceptance.
