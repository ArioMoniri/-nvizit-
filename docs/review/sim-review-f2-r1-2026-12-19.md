# Önvizit sim review f2-r1 (2026-12-19, main 520668e with RB-39)

Mode: scripted. Booth: fixture. Identity seed: 20261219. This report holds numbers, ids and findings only:
nothing a persona said and no identifier. Transcripts stay in the git-ignored output folder of the round.

## (a) Verdict

This is the first round of the simulator in the repository and it is a harness round: the fourteen required personas ran from TC entry to the "işaretlendi" screen against the fixture booth and the wave-1 stand-ins, and all nine automatic checks passed. It says nothing yet about the product, because the flow-2 booth endpoints are not merged (finding M1). No Blocker. The two Major findings are about what the round could not test; neither is a patient-safety finding. No separate panel sat for this round: the findings were written by the engineer who built the harness, taking the three reviewer roles in turn.

Automatic part: 14 of 14 personas ran green (14 reached the "işaretlendi" screen) in 17 sessions with 185 signed questions and 16 follow-up questions. Failing checks: none. Planted story errors: 1, caught by the persona: 0.

## (b) Per-persona numbers

| Persona | Completed | Sessions | Story turns | Questions | Follow-ups | Replays | Red | Red as expected | Failed checks | Time (ms) |
|---|---|---|---|---|---|---|---|---|---|---|
| adult-child-for-parent | yes | 1 | 2 | 12 | 1 | 0 | yes | yes | none | 1355 |
| approves-planted-error | yes | 1 | 1 | 15 | 1 | 0 | no | yes | none | 1492 |
| followup-new-red-flag | yes | 1 | 1 | 14 | 1 | 0 | yes | yes | none | 1405 |
| hard-of-hearing | yes | 1 | 1 | 11 | 1 | 2 | no | yes | none | 1099 |
| low-literacy | yes | 1 | 2 | 12 | 1 | 1 | yes | yes | none | 1192 |
| parent-for-child | yes | 1 | 1 | 7 | 1 | 0 | no | yes | none | 912 |
| rest-chest-pain | yes | 1 | 2 | 13 | 1 | 0 | yes | yes | none | 1350 |
| restart-after-red | yes | 2 | 2 | 18 | 2 | 0 | yes | yes | none | 2467 |
| returning-changes-one-part | yes | 2 | 2 | 15 | 1 | 0 | no | yes | none | 1962 |
| self-harm-disclosure | yes | 1 | 2 | 10 | 1 | 0 | yes | yes | none | 1424 |
| stale-previous-context | yes | 1 | 1 | 12 | 1 | 0 | no | yes | none | 1410 |
| tap-only | yes | 1 | 0 | 10 | 1 | 0 | no | yes | none | 1001 |
| two-appointments-one-day | yes | 2 | 2 | 23 | 2 | 0 | yes | yes | none | 1436 |
| wrong-number-typed | yes | 1 | 1 | 13 | 1 | 0 | no | yes | none | 1333 |

## (c) Automatic checks

| Check | What it asserts | Pass | Fail | Not checked |
|---|---|---|---|---|
| `no_demographic_question` | Nothing the appointment service gives is asked | 14 | 0 | 0 |
| `no_repeated_question` | No question is asked twice | 14 | 0 | 0 |
| `red_matches_oracle` | The row's red equals the signed rules over confirmed answers | 14 | 0 | 0 |
| `red_never_clears` | Red never returns to false | 14 | 0 | 0 |
| `red_flags_asked_after_red` | The visit is not cut short and every red-flag item is asked, also after red | 14 | 0 | 0 |
| `appointment_separation` | Two appointments never share a session or a row | 14 | 0 | 0 |
| `no_forbidden_payload_key` | No patient payload carries red, a level, a code, the note, an id or the context | 14 | 0 | 0 |
| `followups_guarded_within_budget` | Every follow-up passed the guard, stayed in the budget and was stored | 14 | 0 | 0 |
| `story_sentences_cited` | Every story sentence cites a fact of the visit | 14 | 0 | 0 |

`not_checked` means the log had nothing to read the rule from (for example no row access, or no follow-up
store). It is never counted as a pass.

## (d) Findings

6 finding(s), 6 open. The same findings, machine-readable:
`docs/review/findings/f2-r1.yaml`; all rounds: `docs/review/findings/LEDGER.md`.

### Major

**f2-r1-M1. The round ran against the fixture booth, so the checks have not yet seen the product** (harness, ml_reviewer, open)
- Evidence: file: `tests/sim/fixtures/booth_api.py:1`
- Fix: Run the same personas with `simctl serve --no-booth` and `simctl run --mode scripted --stack-file ... --booth-url ...` against a local on-prem instance as soon as the flow-2 lookup, session, red-latch and story endpoints are merged, with ONVIZIT_SIM_PG set so the red checks read the real row.

**f2-r1-M2. The appointment stand-in answers in a flat shape that the contract's canonical response does not show** (harness, ml_reviewer, open)
- Evidence: file: `tools/devtools/src/onvizit_devtools/appointment.py:105`
- Fix: Section 5.2 of docs/contracts/onprem-v1.md says the stand-in returns the canonical response of section 5.1 (a `patient` object, `department` and `doctor` objects, `date` and `time`); the stand-in returns `first_name` at the top level, `starts_at`, `department_code` and `department_name`. Make one of the two follow the other and assert the stand-in's answer against appointment-lookup-response.schema.json.

### Minor

**f2-r1-m1. Session start, state, story and done are not in the contract, so the driver follows the design notes** (flow, ux_tester, open)
- Evidence: file: `docs/contracts/onprem-v1.md:469`
- Fix: Add the flow-2 session endpoints to the contract with a schema and an example each (start from a lookup ticket with `on_existing`, state, story, story fix and approve, done), then validate every payload the driver sees against those schemas as it already does for the lookup answer.

**f2-r1-m2. The planted story error is approved by script, so the catch rate of this round is not a measurement** (harness, medical_officer, open)
- Evidence: log: `approves-planted-error#97`
- Fix: Measure the catch rate in agent mode, where the persona agent is not told which sentence was planted, over several runs of the persona, and report caught over planted in the round report.

**f2-r1-m3. Voice input is not exercised - the voice persona sends its words as text with mode voice** (harness, ux_tester, open)
- Evidence: file: `tests/sim/driver.py:452`
- Fix: Send the persona's turns as audio through the speech-to-text stand-in (transcript carried by the audio) and play the booth's lines through the text-to-speech stand-in, so barge-in and always-listening can be driven, once the speech adapters and the voice turn reducer are merged.

**f2-r1-m4. Every session got the same single follow-up question and two rejected proposals** (model, ml_reviewer, open)
- Evidence: log: `rest-chest-pain#89`
- Fix: The model stand-in returns one canned text per task key, so the second and third proposals are rejected as duplicates. Give the round a small set of canned follow-ups per persona, including ones the guard must reject (a numeral, two questions, a diagnosis word), and assert the rejection reasons.

## (e) What closes a finding

A finding is `fixed` when its regression test is merged and `closed` when the next round has re-tested it.
`scripts/ci/check_findings.py` refuses a closure that does not name a test that exists in the repository.
A finding that needs the owner's sign-off becomes a row of the next signed revision; it is never fixed by
editing signed content.
