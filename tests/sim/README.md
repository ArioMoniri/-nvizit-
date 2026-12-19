# Simulator (`tests/sim`)

Synthetic personas drive the booth the way the patient page does, from TC entry to the "işaretlendi" screen.
Every run leaves a log; nine automatic checks read the log; a three-reviewer panel reads the logs and writes
findings in one schema; a finding closes only when it names a merged regression test.

Test code only. Nothing here is part of the pod bundle, and service source never imports it.

| Path | What it is |
|---|---|
| `simctl.py` | Command line: `run`, `serve`, `agent`, `replay`, `report`, `prompt` |
| `driver.py` | `BoothClient` (the HTTP calls of the patient page), `Kiosk` (one patient at the booth), `PersonaRunner` (a persona file played through a kiosk) |
| `checks.py` | The automatic log checks |
| `simlog.py` | The log format `onvizit.sim-log/2` |
| `packs.py` | Read-only view of the signed packs: red-flag items and the rule oracle |
| `rows.py` | Reading the pre-visit row from outside the booth (fixture control route, or SQL) |
| `harness.py` | Local stack: the wave-1 stand-ins plus the fixture booth, identities generated from a seed |
| `personas/*.yaml` | The personas, one file each; `persona.schema.json` |
| `fixtures/booth_api.py` | Fixture booth API: a stand-in for the flow-2 patient API, with switchable defects |
| `fixtures/flow1-recorded.json`, `flow2-handbuilt.json` | Two logs the check tests run on |
| `panel/` | Briefs for the three reviewers and the persona agents, `finding.schema.json`, `report-template.md` |
| `tests/` | Tests of all of the above |
| `out/` | Logs and numbers of local runs; git-ignored |

Findings live in `docs/review/findings/<round>.yaml`, the generated ledger in `docs/review/findings/LEDGER.md`,
round reports in `docs/review/sim-review-<round>-<date>.md`. The gate is `scripts/ci/check_findings.py`.

## Running

```
uv run pytest -q -o addopts="" tests/sim                                # the simulator's own tests
uv run python tests/sim/simctl.py run --mode scripted --parallel 8      # all personas, fixture booth, stand-ins
uv run python tests/sim/simctl.py run --mode scripted --persona tap-only
uv run python tests/sim/simctl.py replay tests/sim/out/local/logs/tap-only.json [--redrive]
uv run python tests/sim/simctl.py report --round local --write /path/to/report.md
uv run python scripts/ci/check_findings.py [--write-ledger]
```

`run` exits 0 only when every persona finished, no check failed and the row's `red` is what the persona file
expects. What it prints is numbers, ids and check names; the transcripts go to `out/<round>/logs`.

### Three modes

| Mode | Who answers | Booth | Model, appointments | Use |
|---|---|---|---|---|
| `scripted` | the persona file | the fixture booth, or a local on-prem instance with `--booth-url` | wave-1 stand-ins | CI, nightly |
| `agent` | a persona agent, one `simctl agent` step at a time | the same | stand-ins, or the instance's own | review rounds |
| `pod` | the persona file | the pod (`--booth-url`) | the real endpoints | acceptance |

Against a local on-prem instance (loopback addresses are examples; the real ones are arguments, never files):

```
uv run python tests/sim/simctl.py serve --no-booth --round f2-r2        # stand-ins; prints their addresses
#   point the instance's appointment and model endpoints at them (Settings, or the bootstrap file), then
ONVIZIT_SIM_PG=postgresql://... uv run python tests/sim/simctl.py run --mode scripted --round f2-r2 \
    --stack-file tests/sim/out/f2-r2/stack.json --booth-url http://127.0.0.1:8443
```

`ONVIZIT_SIM_PG` lets the red checks read `previsit_record` with the SQL of the contract (section 3). Without
it those checks report `not_checked`, which is never counted as a pass.

Agent rounds: `simctl run --mode agent --round R` writes one brief per persona to `out/R/briefs`, serves the
stack until interrupted and then collects the logs the agents finished. Each agent gets its brief
(`simctl prompt patient --persona ID --name NAME`) and takes its steps with `simctl agent ...`. The three
reviewers get `simctl prompt panel --reviewer medical_officer|ux_tester|ml_reviewer --round R`.

Pod mode needs `--identities FILE`: a JSON file kept outside the repository that says which identity each
persona uses at the real appointment service (`{"<persona id>": {"tc": "...", "other_tc": "...",
"appointments": [{"appointment_id": "...", "department": "<pack id>"}]}}`). `simctl` refuses a file inside the
repository. A persona with no entry is skipped and listed. The planted-error persona plants nothing in pod
mode, because planting is a fixture control.

`--parallel N` runs N personas at once. The stand-ins count requests in flight and the run fails if a ceiling
was exceeded.

## The personas

Fourteen required ones (roadmap, section 8), each a YAML file with a brief for agent mode and a script for the
other modes: an adult child for an elderly parent, a parent for a child, hard of hearing, low literacy, a
self-harm disclosure, chest pain at rest, approving a story with a planted error, a restart after red, stale
previous-visit context, two appointments on one day, a returning patient changing one part, tap only, another
person's number typed first, and a new red-flag fact told in a follow-up answer.

Rules, each with a test: a persona has no name and no identity number (both are generated at run time by
`onvizit_devtools.identities`: role words, numbers with the project's test prefix); it never answers what the
appointment service gives; every scripted item id exists in the department's signed pack; `expect.red` equals
what the signed rules give for the scripted answers.

## The automatic checks

| Check | Fails when |
|---|---|
| `no_demographic_question` | an item or wording asks for age, sex, name, birth date, department or doctor |
| `no_repeated_question` | an item is asked again in a visit. Not a repeat: the patient asking to hear it again, and a signed told-check after a new fact arrived in a follow-up or an edit |
| `red_matches_oracle` | the row's `red` differs from the signed rules (`onvizit_protocols.triage`) over the confirmed answers to signed questions, latched per appointment. A follow-up answer is never an input |
| `red_never_clears` | `red` goes from true to false on any row, also across a restart |
| `red_flags_asked_after_red` | a RED screen appears, or a finished visit never asked a red-flag item that belongs to no module |
| `appointment_separation` | a session is bound to two appointments, two rows share a session, a row changes during another appointment's visit, or anything exists for an identity the patient rejected |
| `no_forbidden_payload_key` | a patient payload carries `red`, a level, a code, the note, the row, an id, the identity number or previous-visit context |
| `followups_guarded_within_budget` | a follow-up was shown without passing the guard, past `followup.max_per_session`, without being stored, or in place of a signed item |
| `story_sentences_cited` | a story sentence the patient is asked to approve cites no fact |

The tests show each check failing on a booth that breaks its rule (`--fixture-defect`), failing on a recorded
flow-1 transcript and passing on a hand-built flow-2 one.

## What the driver assumes

Contract `docs/contracts/onprem-v1.md` fixes `POST /booth/lookup` (section 5.3); the driver's lookup answers
are validated against its schema. The contract now also fixes the session from a lookup (section 5.4) and the
story read-back (section 10.6); the driver and the fixture booth below still follow the earlier design notes
and are not yet moved to it. The differences: the start body says `confirmed: true` (not `verified`) and has no
`section_id`; the story is `{story_sha256, sentences: [{n, text, fact_ids}], decision, can_decide}`; approval is
`POST /sessions/{id}/story/decision {decision, story_sha256}`; a sentence is corrected through
`PUT /sessions/{id}/answers/{item_id}` for one of its `fact_ids` (there is no `story/fix`). Until the move, all
under `/api/v1`:

| Call | Body | Used for |
|---|---|---|
| `POST /booth/lookup/{lookup_id}/reject` | `{}` | "this is not me" |
| `POST /booth/sessions` | `{lookup_id, choice_id, language, mode, verified, on_existing?, section_id?}` → `201 {session_id, state}` and the booth cookie | start, restart, change one part |
| `GET /sessions/{id}/state` | | `screen` (`narrative`, `question`, `confirm`, `story`, `done`), `narrative.prompt`, `question {item_id, kind, source, text_tr, options, told, allow_skip}` |
| `POST /sessions/{id}/narrative` | `{text, source, done}` | story turns |
| `POST /sessions/{id}/answers/{item}/interpret` | `{text}` → `{intent, yes_no}` | words to a yes/no; "say it again", "why do you ask" |
| `POST /sessions/{id}/answers` | `{item_id, value, mode, client_ts, skipped, text}` | answers |
| `POST /sessions/{id}/confirmations` | `{decisions: [{fact_id, decision}]}` | today's end check of told facts, when the booth shows the `confirm` screen |
| `GET /sessions/{id}/story`, `POST .../story/fix`, `POST .../story/approve` | `{story_hash, ...}` | the story the patient approves |
| `GET /sessions/{id}/done` | | `{marked}` |

When RB-19, RB-20, RB-24, RB-30 and RB-41 merge, differences are fixed in `driver.py` (one place) and the
fixture booth follows. Evidence the patient payload must not carry is read from outside: the row through
`rows.py`; the follow-up guard records through the fixture control route today and through the store RB-41
defines later (until then that check reports `not_checked` against an instance).

## Privacy

- A log holds no identity number, appointment id, session id or cookie: each is a short reference salted per
  run. The identity number travels in request bodies only.
- Round numbers and reports hold counts, flags, persona ids and check names; nothing a persona said.
- `simctl agent` keeps the session cookie between steps in `out/<round>/agent/`, which is git-ignored.
- No address, host name, instance id or key is written here. Addresses are command-line arguments and the
  database DSN is an environment variable.

## The loop

1. Run the round; `simctl report` writes the numbers into the report template.
2. The panel writes `docs/review/findings/<round>.yaml` (schema: `panel/finding.schema.json`; severity
   Blocker, Major or Minor; evidence is a log line `persona#event`, a `file:line` or a probe).
3. The orchestrator files issues. Engineers fix, test first. A finding that needs the owner's sign-off becomes
   a row of the next signed revision, never an edit under `content/`.
4. `fixed` needs `regression_test` and `merged_in`; `closed` also needs `retested_in`.
   `scripts/ci/check_findings.py` refuses a closure whose test is not in the repository, and keeps
   `LEDGER.md` current.
