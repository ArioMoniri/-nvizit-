# Önvizit on-prem rebuild

Status: in progress. Written on 2026-12-19, after the owner answered the open questions of the design round; the
first waves of issues are merged (see `CHANGELOG.md`). The pod's model, speech and appointment endpoints were not
reachable from the design environment, so their behaviour is an assumption until the self-check runs on the pod.

The owner's decisions of 2026-12-19 override every earlier rule in this repository where they differ, including
`docs/GOALS.md`, `docs/DEFINITION_OF_DONE.md` and `docs/contracts/safety-properties.md`. Those documents now point
here. What changes in the safety properties is listed in `docs/contracts/safety-properties-v2-draft.md`; who does
what is in `docs/roadmap/team-charter.md`.

## 1. Goals and non-goals

Goals

1. **One bundle that moves.** The whole product installs on a Linux x86-64 pod that has PostgreSQL, no Docker and
   no internet, from plain processes. After the move only small settings change (model, speech and appointment
   endpoints, database), and they change in the admin panel.
2. **Start with the TC number only.** The patient types the TC number. The appointment service returns the
   appointment and identifiers. One verification screen (name, sex, age, department, doctor) replaces the
   demographic questions. More than one appointment that day: all are shown and the patient picks one.
3. **One row per person and appointment.** The row holds the TC, the appointment id and the other identifiers, the
   pre-visit as JSON keyed to the examination form's parts, a themed HTML page, the previous-visit context, a
   boolean `red`, the appointment date and time, and the date and time of writing. Rows are kept. A filled row is
   found on the next visit to the booth and the patient chooses to change a part or restart.
4. **Story first.** The interview opens with open questions and lets the patient tell as much as possible. A
   question the story already answered is not asked again. The yes / no answer layout stays.
5. **Model-written results.** The pod's model writes the doctor note (Yakınma, Öykü and the other form parts), a
   first-person patient story that the patient reads and approves, parallel ICD-10 and ICD-11 suggestions for the
   doctor, and may phrase its own follow-up questions.
6. **Voice first.** The screen is built around speaking and listening, with a live transcript; typing and tapping
   stay available. Speech plays at 1.2x by default and can be made faster or slower.
7. **A host who takes the pre-visit.** A 3D-cartoon mascot in a video-call framing speaks the questions from cached
   lip-synced videos, writes notes while the patient talks, looks up to ask, and glances at her notes before a
   follow-up.
8. **Research read-aloud, optional.** With consent the patient reads the approved story aloud; voice and matching
   text are stored in dated folders on the pod, pseudonymised, and can be opened from the admin panel.
9. **Everything changeable from the admin panel.** Model, STT, TTS, appointment service, database, speaking rate,
   parallelism and feature switches, with no redeploy; model telemetry and health on the same panel.
10. **Access by address and port.** The installer picks free ports, starts the patient booth and the admin panel on
    them and prints the two links.
11. **The knowledge travels.** Signed packs, lexicons, prompts, validators, code tables, clips, mascot videos and
    evals are in the bundle, and one command checks them against the pod's model.
12. **A screen people want to finish.** Motion, transitions and a light game layer keep the patient going to the
    end of the questions and the research step. The round-control defect (a square around the circle) is fixed.

Non-goals

- No triage levels, no red screen, no staff alert. One boolean column.
- No diagnosis or treatment advice to the patient. Code suggestions are for the doctor only.
- No fine-tuning of the pod's model.
- No cloud dependency at run time on the pod, no Docker, no domain, no tunnel.
- No read API for the hospital side: the owner's service reads and writes the row with SQL.
- The booth does not fill physical-exam, vitals, measured height and weight, lab or plan fields.
- No fake document id at the end; the done screen only says the pre-visit is marked ("işaretlendi").
- Later work, not in this rebuild: mascot video in languages other than Turkish, and a job queue for generating
  new mascot videos on the pod (the generator adapter and the guide are in scope, the queue is not).

## 2. Owner decisions and the rules they change

Each row is an owner decision 2026-12-19 that reverses or weakens a rule this repository had. The risk is stated
once, here. The owner was shown the risk of D1 and D5 before deciding. "What still guards it" lists only what
this plan builds.

| Id | Rule until now | Decided behaviour | Risk | What still guards it |
|---|---|---|---|---|
| D1 | RED / YELLOW / GREEN triage; on RED the interview stops and staff are called | No levels and no staff alert. Every patient gets the full interview. A red finding only sets the latched boolean column `red` on the row | A patient with a time-critical problem stays at the booth and nobody is told; the doctor learns of it only when their system reads the row | Signed deterministic rules set `red` in the same transaction as the answer; it never clears; red-flag questions are still asked first; the HTML page shows red at the top. Nothing else |
| D2 | The model never writes patient-facing text; every question is signed | The model writes the doctor note, the patient story the patient approves, ICD-10 / ICD-11 suggestions for the doctor, and may phrase follow-up questions live | Invented or dropped facts, flipped negatives, a leading or alarming question, a suggestion taken as a diagnosis, a patient approving without reading | Signed questions stay the base and are never reworded; grounding checks and template-only classes for negatives, red-flag items, medicines, allergies, pregnancy and numbers; a deterministic guard, budget and deadline on follow-ups; codes only from offline tables and never on a patient screen; each lane stays off until its eval passes on the pod |
| D3 | Staff start the session; the booth looks nobody up and shows no identity | The patient types only the TC number; the verification screen then shows name, sex, age, department and doctor. No second factor, nothing masked | Anyone who knows or guesses a TC number sees that person's name, department and doctor, and can open or change their pre-visit | Lookup limits per kiosk and a global ceiling, one audit row per lookup, short screen timeouts, the TC kept out of logs, events, URLs and metrics |
| D4 | Identifiers and content sealed per record; the hospital side reads through an API | Direct SQL on plain readable columns (TC, appointment id, identifiers, form JSON, HTML, previous-visit context, red, dates). The owner's side writes the context column with SQL | Anyone with database or disk access reads identity and health data together; a wrong SQL write can damage a row | Database roles (reader, context writer with column-level rights), disk encryption on the pod (the operator's task, reported by health), UNIQUE(tc, appointment), an append-only revision history, the latch trigger on `red` |
| D5 | Endpoints fixed at deploy time from an allow-list; secrets and database address outside the panel | Everything that can change is changed in the admin panel with no redeploy: endpoints, model name, keys, database, rate, parallelism, switches | A stolen admin login can point patient text and audio at another reachable host or switch a guard off | Local accounts with password and one-time code, throttling, probe before save, write-only secrets, every change in the audit log with history, automatic rollback of a failed database change; the pod has no internet |
| D6 | Panels behind a domain, TLS and an identity server | Both panels are reached by IP and port, no domain and no tunnel; the installer picks ports and prints the links | On plain HTTP the admin password and patient speech cross the network unencrypted, and the browser blocks the microphone; with a certificate made on the pod the browser warns until it is trusted | HTTPS with a generated or hospital certificate is the installer default; plain HTTP is a choice that prints the kiosk browser flag and shows a standing warning in the admin panel; optional address allow-lists |

Other decisions that shape the work without reversing a rule:

- **Target pod.** Linux x86-64 with PostgreSQL already installed; a database and a user are provided. No Docker, no
  internet. It is a GPU pod under the owner's control, so root and a service manager are there; the tool still runs
  without either. The database is handed over empty and our migrations create every object, so our login owns the
  tables. The C library is not known in advance and is detected at install time (`onvizitctl preflight`).
- **Mascot.** An original female 3D-cartoon host in a close-up, video-call framing (head and shoulders), plain
  background, face to the camera, with a notepad and pen. The owner approved the base frame on 2026-12-19. The
  animation set is: idle, speaking (lip-sync), listening and taking notes, looking up to ask, checking notes and
  then asking, plus the expression variants. A first 6-second note-taking test from the approved frame kept the
  character and the background. Lip-sync and further video spend need a quote and the owner's approval first.
- **Research wording.** A voice cannot be made anonymous. The recordings are altered and stored without
  identifiers; this plan calls them pseudonymised, and the switch stays off until the owner confirms the legal
  basis. They are kept for 10 years (`research.retention_days` is 3650 by default).

Two points the decisions leave open; the plan picks the safe default and the owner can change either:

1. Scheme of the printed links. Default HTTPS with a certificate generated on the pod (the microphone works after
   the certificate is trusted once on the kiosk). `--scheme http` gives plain `http://<pod-ip>:<port>` links and
   prints the kiosk flag.
2. Research step for a patient with a told or confirmed red-flag fact. Default: not offered, so that a red patient
   is not kept longer at a booth that alerts nobody.

## 3. Target architecture on the pod

```
   kiosk browser                                   admin browser
        |                                               |
        |  <scheme>://<pod-ip>:<booth-port>             |  <scheme>://<pod-ip>:<admin-port>
        v                                               v
 +-------------------------------+            +-------------------------------+
 | gateway (patient booth)       |            | gateway (admin panel)         |
 | static export, headers, CSP,  |            | static export, headers,       |
 | proxy /api/v1/**, STT relay   |            | proxy /admin/v1/**            |
 +---------------+---------------+            +---------------+---------------+
                 | loopback                                   | loopback
                 v                                            v
        +----------------------------------------------------------------+
        | api (FastAPI)                                                  |
        | TC lookup and ticket, booth flow 2, signed rules and red latch,|
        | pre-visit store, form builder, HTML page, story approval,      |
        | research capture, local login, settings registry, admin routes |
        +-------+----------------------+--------------------+------------+
                | loopback             | SQL                | files
                v                      v                    v
   +------------------------+   +----------------+   +--------------------------+
   | inference              |   | PostgreSQL     |   | on the pod's disk        |
   | model pool (1..256),   |   | (already on    |   | clips, mascot videos,    |
   | lanes: extract, red    |   | the pod)       |   | knowledge directory,     |
   | check, context, note,  |   |                |   | research/YYYY/MM/DD,     |
   | story, ICD, follow-up, |   | previsit_record|<--+-- owner's service:       |
   | grounding and guards,  |   | (plain columns)|   |   SELECT the row,        |
   | STT / TTS adapters     |   +----------------+   |   UPDATE previous_context|
   +---+--------+-------+---+                        +--------------------------+
       |        |       |
       v        v       v             api also calls: appointment lookup service
   on-prem     STT     TTS            (TC in, appointment and identifiers out)
   model     endpoint endpoint
```

- Four supervised processes: two gateways, api, inference. PostgreSQL is the one already on the pod.
- One bootstrap file `etc/onvizit.toml` (ports, database address, file paths), one command-line tool `onvizitctl`,
  one profile flag `deployment=onprem`. Everything else is a runtime setting in the admin panel.
- The model endpoint is configuration. The example in the repository is a loopback one:
  `POST http://127.0.0.1:8790/v1/responses` with a JSON body of `model`, `instructions` and `input`. The pod's real
  address and model name are typed in the admin panel after the move and are never committed.
- Up to 256 model calls run in parallel through one pool; patient-facing calls have reserved slots.
- Not on the pod: identity server, secrets server, reverse proxy, tunnel, cache, feature-flag server, error
  tracker, log, trace and metrics stores, object store, Node runtime. Telemetry comes from PostgreSQL usage rows
  and a live snapshot from the inference process.
- The cloud compose stack stays as the development profile. Flow 1 (today's booth) keeps working and its tests
  keep running; the rebuild is flow 2.

Row written for each pre-visit (`previsit_record`, all columns plain and readable with SQL):

| Column | Content |
|---|---|
| `tc`, `appointment_id`, `identifiers` | The TC number, the appointment id and everything else the appointment service returned (JSONB) |
| `visit_date`, `appointment_time`, `department`, `doctor` | From the appointment service when it sends them |
| `content_json` | The pre-visit keyed to the examination form's parts (Yakınma, Öykü and the rest), with an `_onvizit` block: ICD-10 and ICD-11 suggestions, red details, model-phrased follow-up questions and answers, told-but-unconfirmed facts, respondent, approval state |
| `html` | A self-contained page in the app's theme with the logo and company name in the footer |
| `patient_story` | The first-person story the patient read and approved (a different text from the doctor note) |
| `previous_context` | Written by the owner's side. Empty: the interview runs as planned. Filled: it adds or reorders signed questions |
| `red` | Boolean, latched |
| `status`, `revision`, `created_at`, `updated_at`, `filled_at` | State, revision counter and the date and time of writing |

UNIQUE(`tc`, `appointment_id`) keeps two appointments of one person apart. Every write also appends a full
snapshot to `previsit_revision`.

How one visit runs:

1. TC entry, lookup (database first for an existing row that day, then the appointment service), appointment
   choice when there are several, verification screen, existing-row choice when one is filled.
2. Open questions; the story fills answers; told red-flag items are asked first in their signed wording.
3. Signed questions that are still open, in yes / no layout; model-phrased follow-ups within their budget.
4. One check of the told facts; signed rules latch `red` whenever an answer satisfies one. The interview continues.
5. Doctor note, patient story and code suggestions are generated and checked; the patient reads the story and
   approves, fixes a sentence, or finishes without approving.
6. The row is written (JSON, HTML, story, red, time). The screen says "işaretlendi".
7. Optional research read-aloud.

## 4. Milestones

Each milestone can be shipped on its own. Backend work for M2 to M4 may merge behind `flow = 2` before M1 exits;
only pod acceptance waits for the bundle.

| Id | Title | Outcome | Issues |
|---|---|---|---|
| M0 | New rules on paper | These documents, the canonical contracts, the content revision draft, the clip store preserved, stubs and CI gates | RB-01 to RB-06 |
| M1 | Today's booth, offline, by IP and port | The current booth installs from one bundle with no Docker, Node or network, talks to the pod's model through the new client, and the installer prints the two links | RB-07 to RB-16, RB-42 |
| M2 | TC onboarding and the row | TC entry, lookup, verification, appointment and existing-row choice; one plain row per person and appointment; the simulator drives it | RB-17 to RB-21, RB-39 |
| M3 | Story-first interview, boolean red, model follow-ups | Open prompts, told facts skip questions, context reorders questions, levels gone, red latched, guarded follow-up questions | RB-22 to RB-24, RB-41 |
| M4 | Model-written results | Form JSON, HTML page, doctor note, patient story with approval, ICD suggestions, the SQL contract | RB-26 to RB-30 |
| M5 | Voice-first screen and mascot | Stage UI, hold-to-talk, transcript, 1.2x speech, the note-taking mascot with cached videos and fallback | RB-31 to RB-36 |
| M6 | Research, admin panel, pod acceptance | Read-aloud capture, every setting in the panel, self-check and eval gate on the pod, runbook | RB-37, RB-38, RB-40 |

A milestone exits when its issues meet the definition of done (`docs/DEFINITION_OF_DONE.md`), one simulator round
with the live model has no open Blocker or Major finding, and the owner accepts it.

## 5. Issue list

This is the list after the owner decisions. Sizes: S about a day, M two to four days, L about a week for one
agent. Issues with the same group letter have no dependency on each other and can be built at the same time; a
group starts when the groups before it that it depends on are merged.

| Key | Title | M | Stream | Size | Group | Depends on |
|---|---|---|---|---|---|---|
| RB-01 | Rebuild documents: roadmap, goals, definition of done, safety properties v2 draft, team charter | M0 | qa | S | A | - |
| RB-02 | Canonical contracts document | M0 | architecture | M | A | - |
| RB-03 | Preserve the clip store and record its hashes | M0 | portable | S | A | - |
| RB-04 | Content revision draft and pre-move clip render (owner-gated) | M0 | content | L | B | RB-02 |
| RB-05 | Loopback stub servers, synthetic identities, adapter contract kits | M0 | qa | M | A | - |
| RB-06 | CI gates: PHI canary, raw-form guard, property index | M0 | qa | M | B | RB-05 |
| RB-07 | On-prem profile, key files, encrypted file storage | M1 | portable | M | A | - |
| RB-08 | Static export of both frontends | M1 | portable | L | A | - |
| RB-09 | Gateway: static files, headers, proxy, STT relay, HTTPS or plain-HTTP mode | M1 | portable | L | B | RB-08 |
| RB-10 | Local admin accounts, sessions, optional booth device tokens | M1 | admin | M | B | RB-07 |
| RB-11 | Runtime settings registry: every changeable setting from the admin panel | M1 | admin | L | C | RB-10 |
| RB-12 | onvizitctl: config rendering, supervisor, health, verify | M1 | portable | L | C | RB-07, RB-09 |
| RB-13 | Bundle build, install script, offline install test | M1 | portable | L | E | RB-03, RB-08, RB-12, RB-42 |
| RB-14 | Model client seam, Responses-style adapter, probe | M1 | llm | M | A | - |
| RB-15 | Model pool: up to 256 parallel, priorities, breaker, usage rows | M1 | llm | M | B | RB-14 |
| RB-16 | STT and TTS adapters with conformance suite and a live speech path | M1 | llm | M | B | RB-05 |
| RB-17 | Migration 0008: plain pre-visit row, revision history, lookup ticket, database roles | M2 | data | M | B | RB-02 |
| RB-18 | Pre-visit store: bind, write, revisions, context read, erasure | M2 | data | L | C | RB-17 |
| RB-19 | Appointment adapter and TC-only lookup endpoint with per-kiosk limits | M2 | flow | M | C | RB-05, RB-17 |
| RB-20 | Flow version 2: session from a ticket, prefill, respondent, existing row | M2 | flow | L | D | RB-18, RB-19 |
| RB-21 | Onboarding screens in the patient app | M2 | ui | L | D | RB-08, RB-19 |
| RB-22 | Open prompts, told red flags first, direct-ask list, context ordering | M3 | flow | M | E | RB-20, RB-23 |
| RB-23 | Inference lanes: extraction fan-out, TC scrub, red check, context flags | M3 | llm | M | C | RB-15 |
| RB-24 | Boolean red: levels removed, latched column, no alert | M3 | flow | L | E | RB-20 |
| RB-26 | Neutral field map, raw-form guard, form builder and validator | M4 | data | L | B | RB-02 |
| RB-27 | Grounding module, doctor-note lane, patient-story lane | M4 | llm | L | C | RB-15 |
| RB-28 | Offline ICD-10 and ICD-11 tables and suggestion council | M4 | llm | L | C | RB-15 |
| RB-29 | Placement, HTML page, write on finish, SQL read contract | M4 | data | L | D | RB-18, RB-26, RB-27 |
| RB-30 | Story approval flow and "marked" ending | M4 | flow | M | E | RB-20, RB-27 |
| RB-31 | Quick UI fixes: round control, patient-screen leaks, speaking rate | M5 | ui | M | A | - |
| RB-32 | Stage shell, theme, footer, journey path | M5 | ui | M | B | RB-08 |
| RB-33 | Voice turn, mic button, transcript rail, answer dock, assembly | M5 | ui | L | C | RB-32 |
| RB-34 | Mascot pipeline: animation states, expression rules, keys, index, generator adapter, build CLI | M5 | mascot | L | A | - |
| RB-35 | Mascot serving and the MascotStage component with the note-taking state machine | M5 | mascot | L | C | RB-32, RB-34 |
| RB-36 | Mascot motion test and stage-1 render from the approved base frame (owner-gated, paid) | M5 | mascot | M | D | RB-34, RB-35 |
| RB-37 | Research read-aloud of the story (16 kHz mono), local voice transform, dated folders, retention, admin listing and playback | M6 | research | L | F | RB-07, RB-16, RB-30 |
| RB-38 | Admin panel: API routes and pages for every setting, health, telemetry and access links | M6 | admin | L | E | RB-10, RB-11, RB-15, RB-18, RB-42 |
| RB-39 | Simulator in the repo, personas, review panel | M2 | qa | L | B | RB-05 |
| RB-40 | Pod acceptance: self-check, eval thresholds, runbook | M6 | qa | M | G | RB-13, RB-23, RB-27, RB-41 |
| RB-41 | Model-phrased follow-up questions: guardrails, live speech, mascot fallback, admin switch | M3 | llm | L | F | RB-16, RB-22, RB-23 |
| RB-42 | Installer port assignment, access links printed at the end of setup and shown in the admin panel | M1 | portable | M | D | RB-09, RB-12 |
| RB-46 | Previous-visit context questions asked by the colleague: lexicon medicine path, gated model proposals, confirmed answers written back | M3 | llm | L | F | RB-18, RB-23, RB-27 |

First wave (no dependency): RB-01, RB-02, RB-03, RB-05, RB-07, RB-08, RB-14, RB-31, RB-34.

What the decisions changed in the list:

- **Dropped: RB-25** (red alert adapter, desk page, acknowledgement, patient notice). Red is a latched boolean
  column only. The key is not reused. The alert stub, the alerts page in the admin panel, the notice texts and the
  "pause on urgent rule" class went with it (RB-04, RB-05, RB-09, RB-24, RB-38, RB-39, RB-40).
- **Removed: sealing, blind index, knowledge factor.** RB-17, RB-18 and RB-29 now write plain columns with
  UNIQUE(tc, appointment) and the revision history; the read API is replaced by a SQL contract. RB-19, RB-20 and
  RB-21 have no birth-year step and no masking; per-kiosk lookup limits stay. RB-07 keeps file encryption for
  research and run-time audio only.
- **Added: RB-41**, model-phrased follow-up questions with guardrails, live speech, mascot fallback and a switch in
  the admin panel. RB-16 gained the live speech path it needs; RB-33 and RB-35 accept a follow-up line.
- **Added: RB-42**, installer port assignment and printed links, with the note that the microphone needs HTTPS or a
  kiosk browser flag. RB-09 and RB-10 were adjusted for access by IP and port.
- **Widened: RB-11 and RB-38.** Every changeable setting, including endpoints, model name, keys and database, is in
  the admin panel; the panel is generated from one settings registry and a test fails when a setting has no
  control.
- **Updated: RB-34, RB-35, RB-36** for the approved base frame and the animation set (idle, speaking, listening and
  taking notes, looking up, checking notes and then asking). The concept and character gates are closed; the
  lip-sync test and the stage-1 render remain, each behind a quote and the owner's approval.
- **Known now: the pod** (RB-12, RB-13): Linux x86-64 with PostgreSQL present; no database server is bundled.

Short scope of each issue (the full bodies, with files, first tests and done criteria, are filed as issues):

- RB-01: these documents.
- RB-02: `docs/contracts/onprem-v1.md` and `docs/contracts/previsit-sql.md`: row, JSON layout, booth and admin API,
  follow-up contract, settings keys, adapters.
- RB-03: copy the audio clips out of the current clip store, record and verify their hashes. No spend.
- RB-04: one draft revision with every new signed text (TC and verification screens, open prompts, direct-ask
  list, context topics, consent texts, story templates, the two generic follow-up prompts and the follow-up word
  lists). Clip render only after the owner approves the cost, before the move.
- RB-05: loopback stubs for model, STT, TTS and appointment lookup; synthetic TC generator; adapter contract kits.
- RB-06: PHI canary with a closed list of places a TC may be, raw-form guard, property index test.
- RB-07: `deployment=onprem`, key-file mode checks, encrypted file store for audio.
- RB-08: static export of both frontends; no new server route handlers.
- RB-09: gateway per panel on the installer's port; HTTPS or plain HTTP; generic proxy and STT relay.
- RB-10: local admin login, sessions, optional booth device tokens.
- RB-11: settings registry and store; probe before save; write-only secrets; database change with rollback.
- RB-12: `onvizitctl` (config rendering, supervisor, health, verify, restart).
- RB-13: bundle for Linux x86-64, forbidden-content scan, `install.sh`, offline install test in CI.
- RB-14: model client seam and the Responses-style adapter with JSON repair; probe.
- RB-15: model pool up to 256 parallel with reserved interactive slots, breaker and usage rows.
- RB-16: STT and TTS adapters, conformance suite, live speech for lines with no clip.
- RB-17: migration 0008 with the plain row, revisions, lookup ticket, red latch trigger, optional roles script.
- RB-18: pre-visit store with the mixing guard, revisions, context read and erasure procedure.
- RB-19: appointment adapter and `POST /booth/lookup` (TC only), per-kiosk limits, audit row.
- RB-20: flow 2 in the engine: session from a ticket, prefill, respondent, existing-row choices.
- RB-21: onboarding screens (welcome, TC keypad, appointment choice, verification, existing record, mic check).
- RB-22: open prompts, told red flags first, direct-ask list, context ordering.
- RB-23: extraction fan-out, TC scrub before every model call, red-check and context-flag lanes.
- RB-24: boolean red in flow 2: no levels, no halt, no alert, latch, new property tests.
- RB-26: neutral field map, form builder and validator, never-fill fields.
- RB-27: grounding module, doctor-note lane, patient-story lane, template fallback.
- RB-28: offline ICD-10 and ICD-11 tables and the suggestion council.
- RB-29: placement into the form JSON, HTML page, write on finish, SQL read contract.
- RB-30: story approval, fix through answer edit, finish without approving, "işaretlendi" ending.
- RB-31: round-control shape fix, patient-screen leak test, speaking-rate store.
- RB-32: stage shell, theme, footer with logo and company name, journey path.
- RB-33: voice turn reducer, mic button, transcript rail, answer dock.
- RB-34: mascot states, expression rules, video keys and index, generator adapter, build CLI. No spend.
- RB-35: mascot serving and the `MascotStage` state machine with the fallback ladder.
- RB-36: lip-sync test and stage-1 render from the approved frame. Paid and owner-gated.
- RB-37: research read-aloud of the story sentence by sentence (16 kHz mono WAV, sent only after the research
  consent), voice transformed on the pod, dated folders with no link to the visit, retention loop, admin page with
  listing and playback (onprem-v1 section 4.3).
- RB-38: admin panel pages: access links, settings, database, health, model telemetry, pre-visit list, research,
  mascot.
- RB-39: simulator in the repo with personas, review panel and automatic log checks.
- RB-40: `onvizitctl selfcheck`, eval thresholds, runbook.
- RB-41: follow-up lane and guard, engine event, live speech hook, budget, deadline, switch.
- RB-42: `onvizitctl ports assign`, link printing, Access settings, microphone note.

## 6. Test-first strategy

The rule for every issue: write the failing test, see it fail, then implement. An existing test is never weakened
or deleted; where a decision conflicts with one, the old test keeps running on flow 1 and flow 2 gets its own.

| Layer | What is tested | Where |
|---|---|---|
| Protocol engine | Flow 2 state machine, red latch, full interview after red, follow-up events, replay; properties P and N of the v2 draft | `packages/protocols/tests`, Hypothesis machines |
| Form | Every mapping row, never-fill fields, empty diagnosis rows | `packages/protocols/tests/test_form_map.py` |
| Model text | Grounding reject codes; adversarial sets for note, story and follow-ups (invented symptom, flipped negation, changed number, added diagnosis or medicine, leaked name, leading question, advice) at a 100% floor with no model in the loop | `services/inference/tests`, `evals/datasets` |
| Adapters | One contract kit per adapter, run against stubs in CI and against the real endpoints by the self-check | beside each adapter |
| Database | One row per person and appointment, isolation between appointments, append-only revisions, red latch trigger, role rights, the SQL examples of the contract | `services/api/tests` on real PostgreSQL |
| Privacy | PHI canary: a planted TC, name and phrase appear only in the named row columns and nowhere in logs, metrics, traces, events, URL paths or file names | `services/api/tests/test_phi_canary.py`, CI job |
| Settings | Bounds, history, probe before save, secrets never returned, every setting has a panel control | `services/api/tests`, `apps/ops-web` tests |
| UI | Reducer tables, mascot state machine, component tests, Playwright in Chromium and WebKit, axe, corner-pixel shape test, persona runs | `apps/patient-web/tests`, `packages/ui` |
| Bundle and installer | Install in a sandbox with no network, port assignment, printed links, start, self-check, one scripted visit, no outbound attempt | CI job `bundle-offline` |
| Pod | Probe, self-check, eval thresholds per lane; a failing lane stays off | `onvizitctl selfcheck` |
| Documents | Sections, links, property classification, no pod address | `scripts/tests/test_rebuild_docs.py` |

Floors on the pod's model before a lane is switched on: zero flipped negations and zero invented findings on the
adversarial set; zero stored codes outside the tables; zero adversarial follow-ups passing the guard; a
told-red-flag recall floor set by the medical officer (start at 95%); the first red-flag question no later than
two turns after the first narrative turn in every simulator log.

Test data: synthetic identities only, generated at test time. No real person's name, TC number or health data in
tests, fixtures, logs or reports. The raw examination-form extract is never committed; tests use a neutral field
map.

## 7. Agent team and review loop

Roles, what each reviews and how disagreements are settled are in `docs/roadmap/team-charter.md`. In short:

- **Orchestrator** plans, files the issues, keeps the contracts document current and merges.
- **Watchdog** is independent of the orchestrator; it checks every pull request against the definition of done
  and the decision table in section 2.
- **Engineers** (full-stack developers and ML developers) build the issues, tests first, each in its own worktree.
- **Designers** (layout, motion, transition, gamification) shape the stage, the mascot behaviour and the journey.
- **User testers** are persona agents that run the booth and report in one findings format.
- **Medical officer** reviews anything that touches red, model-written text, follow-up questions, ICD suggestions
  or signed content.

Loop for each issue: failing test, implementation, self-review, watchdog review, role review where the charter
asks for one, merge. The agents talk on the issue and write the outcome there. A disagreement is settled by
evidence first (a failing test or a simulator log); the watchdog and the medical officer can stop a merge; after
two exchanges without agreement the question goes to the owner as a short decision record. No agent message
counts as the owner's approval, and no agent changes signed content or spends credits without it.

The team starts small: orchestrator, watchdog, medical officer and the first-wave engineers from M0; designers and
user testers join at M2 (onboarding) and M5 (stage and mascot). Before the stage theme is frozen the designers run
one pass over reference patterns from the two catalogues the owner named.

Limits of the game layer: a station path, short skippable milestones and a finish moment. No points, timers,
streaks or rewards tied to answers or to the research choice. Nothing celebrates when a red-flag fact was told or
confirmed.

## 8. Simulator loop

The simulator loop that ran the review rounds so far is kept and extended. It moves into the repository as
`tests/sim` with `simctl` (run, replay, report) and three modes: scripted (CI, stubs), agent (persona agents
against stubs or staging) and pod (against the real endpoints).

Each round:

1. Personas drive the booth from TC entry to the "işaretlendi" screen.
2. A three-reviewer panel (medical officer, UX tester, ML reviewer) writes findings in one schema: Blocker, Major,
   Minor, with the log line that shows it.
3. The orchestrator files or updates issues. Engineers fix, tests first.
4. A finding closes only when a regression test is merged and the next round re-tests it.

Personas required in every round: an adult child answering for an 80-year-old parent; a parent answering for a
child; a hard-of-hearing elderly patient; low literacy; a patient who discloses self-harm thoughts; chest pain at
rest; a patient who approves a story with a planted error (catch rate measured); a restart after red; stale or
wrong previous-visit context; two appointments on one day; a returning patient who changes one part; a patient
who never speaks (tap only); someone who types another person's TC number; a patient who answers a follow-up
question with a new red-flag fact.

Automatic checks on every log: no demographic question asked; no question repeated; `red` equals the rule oracle
and never clears; every red-flag item is still asked after red; two appointments never share a session or a row;
no patient payload carries a red, triage or code key; every follow-up passed the guard, stayed within the budget
and was stored; every model-written sentence in the story cites facts of that visit.

Each feature gets its own loop before it is switched on: follow-up questions, the patient story, the ICD
suggestions and the mascot each run a focused round with the personas that stress them, and the lane stays off on
the pod until its round has no open Blocker or Major finding.

## 9. Risks that remain

- A red patient is not escalated (D1). This is the largest clinical risk of the rebuild and it is accepted by the
  owner; the plan does not hide it behind a notice.
- A TC number is not proof of identity (D3).
- The pod's model may be slower or weaker in Turkish than assumed. Lanes that fail their eval stay off and the
  booth runs on signed questions and templates.
- Speech and appointment endpoints are not handed over yet; the owner will supply them. Until then the pod runs in
  commissioning mode with stubs and typing.
- The pod's C-library version is not known before the move. It is detected on the pod and compared with what the
  installed wheels need; a pod that is too old is refused with a clear message at the first installer step, not
  discovered at the first request. The kiosk browser and its version are still unknown; a wrong guess there breaks
  the microphone.
- New signed texts need clips in the current voice before the move; after it the pod cannot render them.
- Rows are kept without limit by the owner's choice; a retention period is a setting and is unset. Research
  recordings are kept for 10 years.
- The mascot's lip-sync method is not chosen and its cost is a range until the three-line test.
- The round-control defect was never reproduced; the fix is confirmed only on the owner's device.
- ICD-11 with Turkish titles and the ICD-10 to ICD-11 map are published under terms that allow their use. The
  national ICD-10 list is public but carries no licence, so it is not committed; the owner supplies the export and
  the permission, and lists are imported and replaced from the admin panel.

## 10. Open questions: answered, and what the owner still supplies

State after the owner's answers of 2026-12-19 that followed build waves 2 and 3. Section 2 holds the decisions that
reversed a rule; this section holds the rest.

Answered:

| Question | Answer | Where it is applied |
|---|---|---|
| Colleague's name; hand-over and return lines | The name is set and the approved lines are the defaults; both stay editable | `colleague.name`, `colleague.handover_line`, `colleague.return_line` |
| Every other open point of waves 2 and 3 | Decided and researched by the team; the owner is asked only for what nobody else can supply | The items below |
| Address of the hospital system inside the form JSON | The production address replaces the test one wherever the structure carries it. It is a setting and is never committed | Form builder, admin panel |
| Sign-off revision 21 and the closing question of the urgent set | Approved in the clinician role; the closing question may be a seventh question. On the pod there is no staff alert, only the `red` column | Signed content, revision 21 |
| ICD lists | Importing ICD-10 and ICD-11 lists, replacing a list, and the ICD-10 to ICD-11 map are done from the admin panel. Until the owner's lists arrive the work continues with the lists that are openly published | RB-28 |
| The pod | A GPU pod under the owner's control, root available. We create the database objects from scratch, so our login owns the tables. The C library is detected at install time | `onvizitctl preflight`, `onvizitctl migrate`, health checks `libc` and `database.owner` |
| Clinician and pharmacist sittings | Approved, recorded by role: the examination-form map, the closed word lists of the grounding check, and the ICD items | `docs/review/onprem-signoff-2026-12-19.md`; the ICD items with the ICD tables |
| How long research recordings are kept | 10 years | `research.retention_days` = 3650 |
| Merged branches | Head branches are deleted automatically on merge | Repository setting |

Still supplied by the owner or the hospital. Each line says what waits for it and what runs meanwhile:

1. **Speech services** (speech to text and text to speech): address, request and response shape, and whether
   speech to text takes audio while the patient is still speaking. Waits: real voice on the pod. Meanwhile: both
   known shapes are built, the pod runs in commissioning mode with typing and the built-in stand-ins.
2. **Appointment service**: address, key, field names, and one test identity per test persona plus one for the
   wrong-number case. Waits: real identity lookup and the acceptance round. Meanwhile: the stand-in adapter; a
   production start is refused while it is the stand-in.
3. **National ICD-10 list**: the export the hospital uses, which edition its diagnosis field checks against, and a
   written permission to carry the list on the pod. Waits: the ICD-10 half of the suggestion lane. Meanwhile: the
   ICD-11 half and the map are built from the openly published files, and the list can be imported from the admin
   panel the day it arrives.
4. **Legal basis for research recordings**, stated by the hospital as data controller, and its retention periods
   for pre-visit rows and backups. Waits: research capture. Meanwhile: capture stays off; rows are kept.
5. **Kiosk browser and its version.** Waits: the last check of the microphone and the session cookie on the real
   browser. Meanwhile: tested on a current Chromium build.
6. **Mascot**: the owner's OK on the second set of clips and the credits for the lip-sync render. Waits: the
   pre-move render. Meanwhile: no spend.
7. **One old remote branch** (`claude/rb-26-field-map`) still holds clear-text strings in its history and can
   only be deleted by the owner.
