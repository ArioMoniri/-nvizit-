# On-prem contracts v1

Status: canonical for the on-prem rebuild (issue RB-02). Every other rebuild issue links to a section here
instead of redefining a shape. The cloud contracts in `api.md`, `ui.md` and `safety-properties.md` stay in force
for flow 1; where this document and an older one disagree about the pod, this document wins.

The owner decisions of 2026-12-19 are applied throughout:

- Red is one boolean column. No triage levels, no staff alert, no patient notice; the interview is never cut short.
- There are two panels only, the booth and the admin panel. There is no doctor page and no read API for the
  doctor's side: the owner moves the row from the database to the doctor's side. The admin panel can check what
  was written, read only (section 12, "Pre-visit rows, read-only"). ICD-10 and ICD-11 suggestions are part of the row, in the form JSON and
  on the page.
- The on-prem model writes the doctor note, the patient story and ICD suggestions, and may phrase follow-up
  questions.
- The pod is Linux x86-64 with PostgreSQL already installed. No Docker, no internet. It is a GPU pod under the
  owner's control: root and a service manager are there, and nothing here needs either. The database is handed
  over empty; our migrations create every object, so the login the pod runs as owns the tables. The C library is
  not known in advance: `onvizitctl preflight` detects it and compares it with what the installed wheels need.
- The pre-visit row has plain readable columns. The owner's service reads it with SQL. Protection is database
  roles and disk encryption on the pod, not per-record sealing.
- Onboarding asks for the TC number only.
- Everything that can change after the move is changed from the admin panel with no redeploy.
- Both panels are reached by address and port. The installer picks free ports and prints the links.

Conventions: all bodies are JSON in UTF-8. Timestamps are ISO 8601 with an offset. Dates in our own fields are
`YYYY-MM-DD`; dates inside the form JSON are `DD.MM.YYYY` because the form expects that. Every address in this
document is a loopback example; real addresses are configuration on the pod and are never committed. Every person
in an example is invented, and the TC `00000000000` is deliberately not a valid number.

Each JSON example below is checked against a JSON Schema in `docs/contracts/schemas/` by
`packages/clinical-schemas/tests/test_onprem_contract_doc.py`. The comment line above an example names its schema.

| Section | Contract | Built by |
| --- | --- | --- |
| 2 | Ports and printed access links | RB-09, RB-12, RB-42, RB-38 |
| 3 | Pre-visit table, revision history, database roles, SQL for the owner's service | RB-17, RB-18, RB-29 |
| 4 | Documents stored in the row: identifiers, previous-visit context, research references | RB-18, RB-19, RB-37 |
| 5 | Appointment lookup adapter, its fake, the booth lookup endpoint, and the session started from a lookup | RB-05, RB-19, RB-20 |
| 6 | Model endpoint | RB-14, RB-15 |
| 7 | Speech to text, text to speech, speaking rate, spoken lines | RB-16, RB-31, RB-33, RB-35, RB-41 |
| 8 | Runtime settings keys | RB-11, RB-38 |
| 9 | Secrets | RB-07, RB-11 |
| 10 | Form JSON keyed by field ids, the page, when the row is written, the story read-back | RB-26, RB-29, RB-30 |
| 11 | ICD suggestion block | RB-28, RB-29 |
| 12 | Admin sign-in, accounts and the read-only records page with the checks of the written rows | RB-10, RB-38 |
| 13 | Previous-visit context questions asked by the colleague | RB-46 |
| 14 | Question catalogue: wording overlays, approval, media regeneration | RB-45 |
| 17 | Pre-visit query API for the hospital's systems (`GET /api/v1/previsit`, `onvizit.previsit/2`) | owner request 2026-12-22 |

## 1 Migration chain

| Revision | Adds | Issue |
| --- | --- | --- |
| `0008_previsit` | `previsit_record`, `previsit_revision`, `lookup_ticket`, the red latch and append-only triggers | RB-17 |
| `0009_onprem_runtime` | local admin accounts and sessions, booth devices, new `usage_event` columns | RB-10, RB-11, RB-15 |
| `0012_icd_tables` | `icd_table_versions`, `icd_table_files`, `icd_table_activations` (section 11.1) | owner decision 65 |
| `0013_context_questions` | `context_question`: the questions planned from a row's previous-visit context and their answers (section 13) | RB-46 |
| `0014_question_catalogue` | `question_overlay_draft`, `question_overlay_signoff` (write-once), `media_quote`, `media_job`, `media_asset` (section 14) | RB-45 |
| `0015_admin_runtime` | `runtime_secret` (section 9), `prompt_version` (section 9.2) | RB-38 |
| `0016_department_forms` | `department_form_imports`, `department_form_versions`, `department_form_activations`, `department_form_routes` | owner decisions 89, 91 |
| `0017_acceptance_patients` | `acceptance_patient` (section 5.5) and the `is_test` column of `previsit_record` (default false) | owner decision 99 |
| `0018_media_quality` | `media_asset` gains `quality`, `master` (the master kept beside the playback copy) and `audio_sha256`; `media_quote` and `media_job` record the quality asked for and whether the job is a higher-quality regeneration | owner decision 110 |
| `0019_eval_runs` | `eval_run`: the latest per-lane `onvizitctl eval` results for the admin panel (names and numbers only) | RB-40 |
| `0020_conversation_traces` | `conversation_trace`, `conversation_trace_event` (append-only): anonymised conversation traces for the admin panel, no link to the visit (section 16) | RB-50 |
| `0021_line_reports` | `line_report`: problems reported with a line at the booth (the line and the trace id only, a de-identified note, the admin's handled mark); `conversation_trace_event` gains the kind `timing` (section 16.1) | RB-57 |
| `0022_partial_saves` | `previsit_record` gains `completion` and `stopped_at`, `previsit_revision` gains `completion` (sections 3.1, 3.2, 10.6); `research_reading` and `research_word_timing`: how far a research record's story was read aloud and the word times of each take, by the research id alone (section 4.3) | RB-63, RB-64 |
| `0023_department_aliases` | `department_route_aliases`, `department_route_misses`: the admin's department aliases and the unmapped codes seen | department routing |
| `0024_department_discovery` | `department_discovered` and `department_route_aliases.source`: the departments seen in the service's answers and where an alias came from | department discovery |
| `0027_clinical_severity` | `previsit_record.clinical_severity` and `session_projection.clinical_severity` (`red` / `non_red`, default `non_red`, latched with `red`; existing red rows take `red`) | owner, site retest 2026-12-22 |
| `0027a_backfill_severity` | data only: the pod's sessions projected before `0027` get `clinical_severity` from their old level (RED → `red`, else `non_red`) and an empty `triage_level` (owner decision 145) | owner decision 145 |
| `0028_previsit_query` | `previsit_record` gains `patient_number`, `doctor_code`, `branch_code` and `link_cancelled_at`, and the index `previsit_by_patient_day` (sections 3.1, 17) | query API |
| `0029_line_report_detail` | `line_report` gains `reported_at` (the full time), `screen`, `app_version`, `kit_version` and `line_key` (repeated reports of one line counted together; backfilled for rows already kept), and the reasons of the booth's "Sorun bildir" sheet (section 16.1) | RB-57 |
| `0031_admin_search` | `onvizit_fold(text)` (immutable SQL folding: lower case, ı/İ/I→i, ş→s, ğ→g, ç→c, ö→o, ü→u), `pg_trgm` when the server has it, `search_doc` (questions and ICD codes, with a stored folded column) and `search_source_state`; full-text and trigram expression indexes on the searched tables; b-tree indexes on `previsit_record.session_id` and `.appointment_id` (section 17) | owner request 13 |

TODO (owner decision 145): drop `session_projection.triage_level` in a later migration once no reader is left; the
pod writes it empty since `0027`.

All are additive: no existing table changes except the new defaulted column `previsit_record.is_test` and the
new nullable columns `previsit_record.completion`, `previsit_record.stopped_at` and `previsit_revision.completion`
(NULL on a row or revision written before `0022`; no existing row or revision is updated), and the nullable
columns of `0028` (NULL on a row written before it; the query finds such a row by `identifiers`), and the new columns
of `line_report` (`0029`: `reported_at` and `line_key` are filled for the reports already kept). `scripts/sql/previsit_roles.sql` (section 3.4) is optional and is
run separately, because the database user handed over with the pod may not be allowed to create roles.

## 2 Ports and access links

| Listener | Bind | Preferred port | Setting | Reached by |
| --- | --- | --- | --- | --- |
| Patient booth gateway | pod network address | 8443 | `access.booth_port` | kiosk browser |
| Admin panel gateway | pod network address | 8444 | `access.admin_port` | staff browser |
| Patient booth, plain HTTP (kiosk SSH tunnel) | loopback only | 8080 | `access.booth_loopback_port`, bootstrap file only (0: off) | kiosk browser at `http://localhost:8080` through `ssh -L` |
| API | loopback | 8000 | bootstrap file only | gateways |
| Inference | loopback | 8001 | bootstrap file only | API |

Rules:

- `onvizitctl ports assign` tries each preferred port by binding it. A taken port is skipped and the next free
  one is used. The two gateways never share a port. The result is written to the bootstrap file, and a second run
  keeps the same ports unless one has since been taken. `--booth-port` and `--admin-port` force a port; a forced
  port that is taken fails with a clear message.
- The pod address is read from the network interfaces without sending a packet. `--public-host` overrides it,
  because the address seen from outside can differ. It is stored as `access.public_host`.
- `--scheme https|http` sets `access.scheme`. The default is `https` with a certificate generated on the pod or
  supplied by the hospital.
- The model, STT, TTS and appointment endpoints are not our listeners. They are settings (section 8).

At the end of setup the installer prints the two links and writes the same text to `var/access-links.txt`:

```text
Önvizit kurulumu tamamlandı.
Hasta kabini   : https://<pod-ip>:8443
Yönetim paneli : https://<pod-ip>:8444
Mikrofon       : sayfa güvenli (HTTPS). Kiosk tarayıcısında sertifikaya bir kez güvenin.
```

With `--scheme http` the last line is replaced by the kiosk command, because browsers allow the microphone only
on a secure page:

```text
Mikrofon       : HTTP üzerinde mikrofon kapalıdır. Kiosk tarayıcısını şu komutla başlatın:
chromium --kiosk --user-data-dir=<profile-dir> --unsafely-treat-insecure-origin-as-secure=http://<pod-ip>:8443 http://<pod-ip>:8443
```

Without HTTPS and without that flag the booth works by typing only.

The kiosk browser is Chrome (owner decision 86.6). The installer (`onvizitctl access links`) therefore
prints one more line for both schemes, the Chrome command with autoplay allowed so that the voice and video
play without a tap: `google-chrome --kiosk --autoplay-policy=no-user-gesture-required
--user-data-dir=<profile-dir> [--unsafely-treat-insecure-origin-as-secure=<booth link>] <booth link>`. With
several interface addresses and no `access.public_host`, the two link lines repeat for each address.

`GET /admin/v1/access` returns the same values and the admin panel's Access page shows them. Changing the port or
the scheme there restarts only the gateways.

<!-- example: access-links.schema.json -->
```json
{
  "scheme": "https",
  "public_host": "127.0.0.1",
  "booth_port": 8443,
  "admin_port": 8444,
  "booth_url": "https://127.0.0.1:8443",
  "admin_url": "https://127.0.0.1:8444",
  "microphone": "secure_context",
  "kiosk_command": null
}
```

`microphone` is `secure_context` for HTTPS and `kiosk_flag_required` for HTTP; `kiosk_command` is the command
line above when the flag is needed and null otherwise.

## 3 Pre-visit table

One row per person per appointment. The booth writes it; the owner's service reads it with SQL and writes one
column, `previous_context`. Rows are kept; nothing deletes them unless `previsit.retention_days` is set.

### 3.1 `previsit_record`

<!-- sql: ddl -->
```sql
CREATE TABLE previsit_record (
  id                        uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
  tc                        text        NOT NULL CHECK (tc ~ '^[0-9]{11}$'),
  appointment_id            text        NOT NULL CHECK (appointment_id <> ''),
  identifiers               jsonb       NOT NULL DEFAULT '{}'::jsonb,
  visit_date                date        NOT NULL,
  appointment_time          time,
  department                text,
  department_code           text,
  doctor                    text,
  previous_context          jsonb,
  previous_context_at       timestamptz,
  status                    text        NOT NULL DEFAULT 'empty'
                            CHECK (status IN ('empty', 'in_progress', 'filled')),
  revision                  integer     NOT NULL DEFAULT 0,
  session_id                uuid,
  content_json              jsonb,
  html                      text,
  patient_story             text,
  patient_story_approved_at timestamptz,
  red                       boolean     NOT NULL DEFAULT false,
  red_at                    timestamptz,
  clinical_severity         text        NOT NULL DEFAULT 'non_red'
                            CHECK (clinical_severity IN ('red', 'non_red')),
  research_refs             jsonb,
  is_test                   boolean     NOT NULL DEFAULT false,
  created_at                timestamptz NOT NULL DEFAULT now(),
  updated_at                timestamptz NOT NULL DEFAULT now(),
  written_on                date,
  written_at                timestamptz,
  completion                text        CHECK (completion IN ('complete', 'incomplete')),
  stopped_at                jsonb,
  patient_number            text,
  doctor_code               text,
  branch_code               text,
  link_cancelled_at         timestamptz,
  CONSTRAINT previsit_one_per_appointment UNIQUE (tc, appointment_id),
  CONSTRAINT previsit_filled_has_content CHECK (
    status <> 'filled'
    OR (content_json IS NOT NULL AND html IS NOT NULL AND revision >= 1
        AND written_on IS NOT NULL AND written_at IS NOT NULL)
  ),
  CONSTRAINT previsit_red_has_time CHECK (NOT red OR red_at IS NOT NULL)
);
CREATE INDEX previsit_by_person_day ON previsit_record (tc, visit_date);
CREATE INDEX previsit_by_day ON previsit_record (visit_date, department_code);
CREATE INDEX previsit_by_patient_day ON previsit_record (patient_number, visit_date);
```

| Column | Written by | Meaning |
| --- | --- | --- |
| `id` | database | Row id. Never sent to the booth. |
| `tc` | booth, or the owner's side when it creates the row first | TC number, 11 digits, plain text. |
| `appointment_id` | same | Appointment id exactly as the appointment service returns it. |
| `identifiers` | booth | Everything the appointment service returned for this appointment (section 4.1). `{}` until the booth has looked the person up. |
| `visit_date` | same as `tc` | Date of the appointment. |
| `appointment_time` | booth | Time of the appointment when the service gives one. |
| `department`, `doctor` | booth | Display names as returned by the service; copies of values in `identifiers`. |
| `department_code` | booth | The question pack the department maps to. A department with no pack of its own uses the general pack; the code the appointment gave is then kept in `content_json` (`_onvizit.pack.requested`), so the fallback is on record. |
| `previous_context` | owner's side, with SQL | Previous-visit context (section 4.2). NULL or `{}` means the interview runs as planned. The booth only reads it. |
| `previous_context_at` | owner's side | When the context was written. |
| `status` | booth | `empty` (identifiers or context only), `in_progress` (a session is bound), `filled` (at least one revision). |
| `revision` | booth | Current revision number; 0 means no content. |
| `session_id` | booth | The one session bound to the row. Every write locks the row and checks it. |
| `content_json` | booth | The form JSON (section 10). |
| `html` | booth | One self-contained page: inline CSS, no script, no external URL (section 10.4). It is rendered from two things only: this row's `content_json` and the field map that content names in `form_map_version`. It is the doctor's brief hover card (owner decision 115): why the patient came today (the chief complaint with its onset) and the red alert, then the patient's questions and one chip per must-know kind (owner decision 119), with no identity (what the appointment service passes is in the EHR already, owner decision 118; never the TC); the rest, ICD suggestions included, stays in `content_json`. It carries the hash of the content it was rendered from. |
| `patient_story` | booth | The patient's own-words story that the patient approved, in the language the session ran in (`content_json._onvizit.language`). Different text from the doctor's note inside `content_json`, which is always Turkish. |
| `patient_story_approved_at` | booth | When the patient approved it; NULL if not approved. |
| `red` | booth | True when a signed red rule was satisfied. Latched: it never returns to false (section 3.3). |
| `red_at` | booth | When `red` first became true. |
| `clinical_severity` | booth (a trigger keeps it with `red`) | The visit's clinical severity, two values only (owner, site retest 2026-12-22): `red` when `red` is true, `non_red` otherwise; green and yellow are no levels. Latched like `red`. A red flag left unknown is `non_red` unless the runtime setting `triage.unknown_red_flag` is `red` (then it makes the row red, with an `unknown_red_flag` source). Migration `0027`. |
| `research_refs` | booth | Reserved (section 4.3). The pod leaves it NULL: research recordings are not linked to the visit. |
| `is_test` | booth | True for an acceptance test patient's row (section 5.5): not real data. Readers leave these rows out (`AND NOT is_test`); the admin panel lists them only under its test filter and never offers them research. |
| `created_at`, `updated_at` | database | Row creation and last change. |
| `written_on` | booth | Local date (Europe/Istanbul) of the last content write. |
| `written_at` | booth | Time of the last content write. |
| `completion` | booth | RB-63: `complete` when the content is a whole pre-visit, `incomplete` when it stopped before its end (section 10.6); NULL on a row written before migration `0022`. |
| `patient_number`, `doctor_code`, `branch_code` | booth; the query API follows a moved appointment | The hospital's patient number (Cerebral), the doctor's staff code and the branch (şube) code as the appointment service sent them (migration `0028`); NULL when it sent none. Copies of values in `identifiers`. |
| `link_cancelled_at` | the query API | When a query found the appointment no longer in the service's answer (section 17): the row is not answered again; cleared when the service lists it again. |
| `stopped_at` | booth | RB-63: where an `incomplete` pre-visit stopped, NULL otherwise: `{"reason": "finish_early" \| "abandoned" \| "timeout", "screen", "item_id", "minute", "asked", "answered"}` (the last screen, the question on it, minutes since the consent, how many questions were put and answered until then). Ids and counts only. |

The existing-row check at onboarding is `WHERE tc = $1 AND visit_date = $2`, run before the appointment service
is called. A `filled` row is shown as already filled with `written_at` and its parts, and the patient chooses to
change a part, restart or leave. Several appointments on one day are several rows; a session is bound to exactly
one of them, so they cannot mix.

An appointment service may give the same `appointment_id` to one patient's visits on several days (12-24 review).
A row written for an earlier `visit_date` is then never the new visit's row: at the bind it moves aside, its
`appointment_id` becoming `<id>@visit:<its visit_date>` (content, revisions and red unchanged, no session bound),
with one audit row `previsit.previous_visit_set_aside`, and the new visit gets a row of its own. A doctor never
reads an earlier visit's report as today's.

Earlier drafts used `filled_at`; the column is `written_at`, with `written_on` beside it, because the owner asked
for the date and the time of writing on every row.

### 3.2 `previsit_revision`

Every content write inserts a full snapshot and then updates the head row, in one transaction.

<!-- sql: ddl -->
```sql
CREATE TABLE previsit_revision (
  previsit_id    uuid        NOT NULL REFERENCES previsit_record (id),
  revision       integer     NOT NULL CHECK (revision >= 1),
  session_id     uuid        NOT NULL,
  change_kind    text        NOT NULL CHECK (change_kind IN ('initial', 'part', 'restart')),
  changed_parts  text[]      NOT NULL DEFAULT '{}',
  content_json   jsonb       NOT NULL,
  html           text        NOT NULL,
  patient_story  text,
  red            boolean     NOT NULL,
  content_sha256 char(64)    NOT NULL,
  written_on     date        NOT NULL,
  written_at     timestamptz NOT NULL,
  completion     text        CHECK (completion IN ('complete', 'incomplete')),
  PRIMARY KEY (previsit_id, revision)
);
```

`completion` (migration `0022`, RB-63) is the completion of the content the revision holds, as on the head row.

`changed_parts` lists the form parts that differ from the previous revision, so the already-filled screen and the
admin panel can say what changed without showing content. `content_sha256` is the SHA-256 of the canonical JSON
(sorted keys, no extra whitespace, UTF-8).

### 3.3 Triggers and `lookup_ticket`

- **Red latch.** A `BEFORE UPDATE` trigger on `previsit_record` raises when `OLD.red` is true and `NEW.red` is
  false, and keeps `red_at` once set. Edits, reopening and restart cannot clear red.
- **Append-only history.** `UPDATE` and `DELETE` on `previsit_revision` raise. Erasure for one person is a
  documented privileged procedure (RB-18), not an application path.
- **`updated_at`.** Set to `now()` on every update of `previsit_record`.

<!-- sql: ddl -->
```sql
CREATE TABLE lookup_ticket (
  id         uuid        PRIMARY KEY,
  kiosk_id   text        NOT NULL,
  tc         text        NOT NULL,
  result     jsonb       NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
);
CREATE INDEX lookup_ticket_expiry ON lookup_ticket (expires_at);
```

A ticket holds one lookup result for `lookup.ticket_ttl_s` seconds and is swept after it expires. The sweep is
`SELECT onvizit_sweep_lookup_tickets();`: it deletes the expired tickets, returns how many, and touches no other
table; only the booth's own database user may run it. The TC and the
identifiers exist only in `previsit_record` and `lookup_ticket`: never in events, the vault, logs, metrics,
traces or URL paths.

### 3.4 Roles for the owner's service

<!-- sql: roles -->
```sql
CREATE ROLE onvizit_previsit_reader NOLOGIN;
GRANT SELECT ON previsit_record, previsit_revision TO onvizit_previsit_reader;

CREATE ROLE onvizit_context_writer NOLOGIN;
GRANT SELECT (id, tc, appointment_id, visit_date, status, previous_context, previous_context_at)
  ON previsit_record TO onvizit_context_writer;
GRANT INSERT (tc, appointment_id, visit_date, previous_context, previous_context_at)
  ON previsit_record TO onvizit_context_writer;
GRANT UPDATE (previous_context, previous_context_at)
  ON previsit_record TO onvizit_context_writer;
```

The reader cannot write. The context writer cannot change `content_json`, `html`, `red` or any other booth
column. The owner grants these roles to the login the service uses.

### 3.5 SQL for the owner's service

The hospital's systems read a pre-visit either with the query API (section 17, `GET /api/v1/previsit`, the
approved record of one patient, doctor and day, with `clinicalSeverity`) or with SQL on this table (the column
`clinical_severity`). Both carry the same two values, `red` and `non_red`; neither has a yellow or a green level.
The API also follows a moved or cancelled appointment and answers only approved stories; with SQL that is the
reader's own filter (`patient_story_approved_at IS NOT NULL AND link_cancelled_at IS NULL`).

Read today's rows for one department:

<!-- sql: reader -->
```sql
SELECT tc, appointment_id, identifiers, visit_date, appointment_time, department, doctor,
       content_json, html, previous_context, red, red_at, clinical_severity, revision, written_on, written_at,
       research_refs
FROM previsit_record
WHERE visit_date = CURRENT_DATE AND department_code = 'kardiyoloji' AND status = 'filled' AND NOT is_test
ORDER BY appointment_time;
```

Read one appointment, and one part of the form JSON:

<!-- sql: reader -->
```sql
SELECT red,
       content_json -> 'frmnewcomplaint' ->> 'complaintdefination' AS yakinma,
       content_json -> 'frmnewcomplaint' ->> '9900_TC'             AS oyku,
       content_json -> '_onvizit' -> 'icd_suggestions' -> 'items'  AS icd_onerileri,
       html
FROM previsit_record
WHERE tc = '00000000000' AND appointment_id = 'RV-0000000001';
```

The complaint part and the general examination part are in every row, whatever the department. A department
whose examination form has fields of its own adds parts of its own (section 10.5): read
`content_json ->> 'form_map_version'` to know which parts a row holds.

Read the history of one row:

<!-- sql: reader -->
```sql
SELECT r.revision, r.change_kind, r.changed_parts, r.red, r.written_at
FROM previsit_revision r
JOIN previsit_record p ON p.id = r.previsit_id
WHERE p.tc = '00000000000' AND p.appointment_id = 'RV-0000000001'
ORDER BY r.revision;
```

Write the previous-visit context before the patient arrives. The statement creates an `empty` row when the booth
has not seen the appointment yet and otherwise touches only the context columns:

<!-- sql: context-writer -->
```sql
INSERT INTO previsit_record (tc, appointment_id, visit_date, previous_context, previous_context_at)
VALUES (
  '00000000000', 'RV-0000000001', DATE '2026-12-19',
  '{"schema": "onvizit.prev-context/1", "free_text": "Son ziyarette tansiyon ilacı değiştirildi."}'::jsonb,
  now()
)
ON CONFLICT (tc, appointment_id) DO UPDATE
SET previous_context = EXCLUDED.previous_context,
    previous_context_at = EXCLUDED.previous_context_at;
```

The booth reads the context when the session starts. A context written after that does not change a running
interview.

## 4 Documents stored in the row

### 4.1 `identifiers`

What the appointment service returned for this appointment, in canonical form. Fields the service sends that
this contract does not name are kept under `extra`, so nothing is lost.

<!-- example: previsit-identifiers.schema.json -->
```json
{
  "schema": "onvizit.identifiers/1",
  "appointment_id": "RV-0000000001",
  "patient": {
    "first_name": "Deneme",
    "last_name": "Hasta",
    "sex": "F",
    "age_years": 47,
    "birth_date": null,
    "patient_id": "P-000001"
  },
  "department": {"name": "Kardiyoloji", "code": "kardiyoloji"},
  "doctor": {"name": "Dr. Deneme Hekim", "id": "D-0001"},
  "appointment": {"date": "2026-12-19", "time": "10:30"},
  "extra": {"protocol_no": "PR-000001"}
}
```

`appointment` also holds `slot` (the service's own slot value, such as its `start_time`, as text), `branch_code`
and `facility` when the service sends them (null otherwise). Never kept, whatever the field map says: a field
whose name is an identity number (`tc`, `tckn`, `tckimlik_no`, `kimlik_no`, …) or a phone (`phone`, `telefon`,
`gsm`, `cep`, …), and any value equal to the number looked up; the number lives in the `tc` column only.

Age and sex come from here and are not asked again. The verification screen shows name, sex, age, department and
doctor once before the interview starts.

### 4.2 `previous_context`

Written by the owner's side. Every key is optional; the smallest useful document is `{"free_text": "..."}`.

<!-- example: previous-context.schema.json -->
```json
{
  "schema": "onvizit.prev-context/1",
  "visits": [{"date": "2026-09-02", "department": "Kardiyoloji", "note": "Efor testi normal."}],
  "known": {
    "conditions": ["hipertansiyon"],
    "medicines": ["ramipril"],
    "allergies": ["penisilin"]
  },
  "vulnerabilities": ["dusme", "kan_sulandirici"],
  "free_text": "Son ziyarette tansiyon ilacı değiştirildi."
}
```

How the booth uses it: known conditions, medicines and allergies become items to confirm instead of asking from
scratch; listed vulnerabilities move their signed questions to the front; `free_text` is read by the on-prem
model to find which signed topics to bring forward. By owner decision 73 the booth also asks patient-specific
questions from the context (section 13): whether a medicine named there is still used, a follow-up on something
noted there, whether an earlier health problem is still there. Such a question names only a span that is found
verbatim in the context, inside a fixed frame. Apart from that the context never supplies wording, never sets
red by itself, is never shown on the screen as text, and is never the basis of an ICD suggestion.

### 4.3 `research_refs` and the research read-aloud

The pod keeps research read-aloud recordings with no link to the visit (RB-37), so the booth leaves
`research_refs` NULL in every row it writes. The shape below stays reserved for the column; nothing on the pod
fills it, and the erasure procedure only acts on a value it finds there.

<!-- example: research-refs.schema.json -->
```json
{
  "consent": true,
  "terms_version": "research-tr-3",
  "research_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0b",
  "folder": "research/2026/12/19/0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0b",
  "chunks": 7,
  "duration_ms": 93000,
  "stored_at": "2026-12-19T09:44:02+03:00"
}
```

**What is recorded.** Only while `research.enabled` is on (section 8) and the patient ticked the research line
on the consent screen, the story screen (section 10.6) offers to read the story aloud, one sentence a take. The
booth records 16 kHz mono 16-bit PCM WAV and holds the takes in the page's memory. The research consent comes
after the story (screen `research`): when the patient joins, the booth sends each take with the withdrawal code
it was just shown, then drops it; when they decline, the takes are dropped unsent. A corrected story drops the
takes of the old one.

`POST /api/v1/sessions/{id}/research/story-chunks` (pod only), multipart: `audio` (`audio/wav`), `withdrawal_code`,
`story_sha256`, `n` (the sentence number, 1–200), and optionally (RB-64) `stt_words` (JSON, at most 400: the STT
relay's word times the booth received while the sentence was read, `[{"w", "start_ms", "end_ms"}]` from the
start of the take) and `words_read` (how many of the sentence's words were read, when the patient stopped
mid-sentence). `202 {"accepted": true}`; the take is stored after the answer.

| Status | Code | When |
| --- | --- | --- |
| `404` | `research_disabled` | `research.enabled` is off. |
| `404` | `withdrawal_code_unknown` | The code is not this session's research consent. |
| `403` | `consent_required` | The research consent was withdrawn. |
| `415` | `unsupported_media_type` | Not `audio/wav`. |
| `422` | `invalid_audio` | Not 16 kHz mono 16-bit PCM, empty, or larger than the audio limit. |
| `409` | `story_changed` | `story_sha256` is no longer the story. |
| `422` | `chunk_unknown` | The story has no sentence `n`. |
| `409` | `chunk_already_recorded` | Sentence `n` of this record is already kept. |
| `422` | `invalid_words` | `stt_words` is not a JSON list of at most 400 entries. |

**Word times (RB-64).** A sentence's words are its text split on white space (`word_index` counts from 0);
`GET /sessions/{id}/story` gives them as `sentences[].words`. With each kept take the api stores, in
`research_word_timing`, the start and end of each word read (ms in the take): from `stt_words` matched to the
sentence's words by their letters (`source: "stt"`; a word the STT missed is placed between its matched
neighbours by its weight), else the take's length shared out over the words by their weight
(`"proportional"`). A word's weight is its syllables (one per vowel, two per digit, at least one) and the pause
after it (a comma one, the end of a sentence two). For the booth's reading guide while a sentence is read
(RB-64b: `duration_ms` is the time the sentence takes at the patient's voice speed),
`POST /api/v1/sessions/{id}/research/story-align` `{"story_sha256", "n", "duration_ms", "stt_words"?, "words_read"?}`
answers `{"n", "source", "words_read", "words": [{"word_index", "start_ms", "end_ms"}]}` by the same rule and
stores nothing; it needs `research.enabled` and the research line ticked on the consent screen
(`403 consent_required` otherwise), `409 story_changed`, `422 chunk_unknown`. While the story is read back to
the patient, the booth lights the word the voice has reached by the clip's own position, the words shared out
over the clip by the same weights (the speech service of section 7.1 answers with audio only, no word times).

**Letter timing and reading data (read-along).** A clip may have its letter timing next to it,
`GET /api/v1/clips/{sha256}.align.json` (`404` when it has none): `{"format": "onvizit.char-alignment",
"version": 1, "source", "model", "text", "starts_ms", "ends_ms", "duration_ms"}`, one start and end (ms of media
time) per character of the spoken text. `source` is `provider` (the cloud voice's own alignment, asked for with
every clip), `forced` (computed in the bundle build over the audio by a CTC aligner and shipped in the media
pack) or, in the booth only, `estimated` (the hospital voice of section 7.1 has no timestamps: the clip's length
shared out over the letters, a vowel weighing 1.6, a consonant 1, a space 0.4, a comma 3, a full stop 5, with
3 % of the clip (at most 120 ms) before the first letter and 5 % (at most 250 ms) after the last).
`POST /api/v1/sessions/{id}/research/readalong` `{"withdrawal_code", "readings": [...]}` stores, after the patient
joined the research, how each line read aloud was listened to (`readalong_events`, research id only: the
wording id, the text's sha256 except for the patient's own read-back and story, the timing source, playback
start and end, pauses, replays, "read again from here" taps, scrolling ahead); `202 {"stored"}`,
`403 research_consent_required` without this visit's active `research` consent and its own code, `422` for any
field outside the closed schema. The rows go with the record (withdrawal, retention).

**Partial readings (RB-63).** A reading stopped mid-way keeps the takes sent so far. `research_reading` counts,
per record: the story's sentences and words, the sentences and words read, the time taken, the pack code it
was read in, `completion` (`complete` when every sentence was read to its end) and `stopped_at_word` (the story
word, counted from 0, at which the reading stopped: the words of the sentences read in order up to the first
missing or partly read one). Both tables hold the research id only and go with the record: a withdrawal
deletes everything (owner decision 96), as does the record's retention.

<!-- sql: ddl -->
```sql
CREATE TABLE research_reading (
  research_id               uuid        PRIMARY KEY REFERENCES research_records (research_id) ON DELETE CASCADE,
  read_on                   date        NOT NULL,
  department                varchar(64),
  language                  varchar(8)  NOT NULL DEFAULT 'tr',
  sentences_total           integer     NOT NULL CHECK (sentences_total >= 0),
  words_total               integer     NOT NULL CHECK (words_total >= 0),
  sentences_read            integer     NOT NULL DEFAULT 0 CHECK (sentences_read >= 0),
  words_read                integer     NOT NULL DEFAULT 0 CHECK (words_read >= 0),
  duration_ms               integer     NOT NULL DEFAULT 0 CHECK (duration_ms >= 0),
  completion                text        NOT NULL DEFAULT 'incomplete' CHECK (completion IN ('complete', 'incomplete')),
  stopped_at_word           integer     CHECK (stopped_at_word >= 0)
);
```

<!-- sql: ddl -->
```sql
CREATE TABLE research_word_timing (
  research_id               uuid        NOT NULL REFERENCES research_records (research_id) ON DELETE CASCADE,
  n                         integer     NOT NULL CHECK (n >= 1),
  source                    varchar(16) NOT NULL CHECK (source IN ('stt', 'proportional')),
  duration_ms               integer     NOT NULL CHECK (duration_ms >= 0),
  words_total               integer     NOT NULL CHECK (words_total >= 0),
  words_read                integer     NOT NULL CHECK (words_read >= 0),
  words                     jsonb       NOT NULL DEFAULT '[]'::jsonb,
  PRIMARY KEY (research_id, n)
);
```

**The original voice is kept, on the pod.** No voice disguise runs on the pod: the owner holds its security and
permissions (owner decision 96), so the api stores the take exactly as the booth recorded it and calls no voice
lane; nothing leaves the pod. A take that cannot be stored keeps nothing and frees the sentence.

**Intake speech in the record.** The raw speech the booth uploads during the interview
(`/recordings/intake`, WebM or Ogg) is copied into the research record in that same format when the patient joins:
`research/<research id>/audio/NNN.webm` (or `.ogg`), listed in `record.json` `audio`, with
`anonymisation.voice = "original"`; the temporary intake copy is deleted in every case, as in the cloud. The
read-aloud passage, if any, is kept the same way (`research/<research id>/passage/audio.webm`). The cloud keeps
converting every voice through ElevenLabs and stores MP3 only.

**Where it is kept.** On the pod's own store, in a folder dated by the record's day and named by its random
research id: `research/YYYY/MM/DD/<research id>/chunks/NNN.wav` (the patient's own voice) and `NNN.txt` (the
sentence, through the anonymiser with the row's identifiers). No path or file holds a session id, TC, name,
appointment id, red value or code. The record's row (`research_records`) lists the files; the withdrawal code is
the only way from a person to it (`POST /api/v1/research/withdraw` deletes every file).

**Retention.** The api deletes records older than `research.retention_days` (default 3650) with every file they
name, then any dated folder older than that: when the api starts and every 6 hours after.

**Admin panel.** Page "Araştırma" (`/arastirma/`), role `platform_operator` only. `GET /admin/v1/research` lists the
records with chunks, newest first (`research_id`, `created_at`, `language`, `chunks`, `delete_after`, and RB-63's
`completion`, `stopped_at_word`, `words_total`, `words_read`, null for a record from before the count;
`offset`, `limit` up to 200); `GET /admin/v1/research/{research_id}` gives the same counts and each sentence,
whether it has audio and its `timing` (`{source, duration_ms, words_total, words_read, words}`, RB-64);
`GET /admin/v1/research/{research_id}/chunks/{n}` answers the WAV (`Cache-Control: no-store`).
`POST /admin/v1/research/download` (owner decision 55) takes `{"research_ids": [...]}` (1–500) or
`{"from": "YYYY-MM-DD", "to": "YYYY-MM-DD"}` (both days inclusive), never both, and answers one
`application/zip` (`Cache-Control: no-store`): every file of each selected record under
`YYYY/MM/DD/<research id>/…` (chunk audio and sentence texts, `record.json`, intake audio, passage) and a
`manifest.json` (`schema` `onvizit.research_batch.v1`; per record its id, date, language, `files` and any
`missing`). `422 invalid_filter` for a bad selection, `422 too_many_records` past 500, `422 batch_too_large`
past 2 GiB, `404 not_found` when nothing matches. Opening a record (`research.chunks_viewed`), playing a chunk
(`research.chunk_played`) and each batch download (`research.batch_downloaded`, with the research ids, record
count and bytes) are audited. Metric:
`onvizit_api_research_story_chunks_total{outcome}` (`stored`, `omitted_audio`, `omitted_text`,
`withdrawn`, `failed`).

## 5 Appointment lookup

### 5.1 Adapter contract

`AppointmentLookup.find(tc, on)` in `services/api/src/onvizit_api/appointments.py`. `appointments.adapter`
selects `http` or `fake`.

The `http` adapter sends `POST {appointments.url}` with `Content-Type: application/json`, a timeout of
`appointments.timeout_ms`, and `Authorization: Bearer <appointments.api_key>` when that secret is set (the
canonical shape; "Services of another shape" below changes each part by settings):

<!-- example: appointment-lookup-request.schema.json -->
```json
{"tc": "00000000000", "date": "2026-12-19"}
```

Canonical `200` response, with one or several appointments for that date:

<!-- example: appointment-lookup-response.schema.json -->
```json
{
  "patient": {
    "first_name": "Deneme",
    "last_name": "Hasta",
    "sex": "F",
    "age_years": 47,
    "patient_id": "P-000001"
  },
  "appointments": [
    {
      "appointment_id": "RV-0000000001",
      "date": "2026-12-19",
      "time": "10:30",
      "department": {"name": "Kardiyoloji", "code": "kardiyoloji"},
      "doctor": {"name": "Dr. Deneme Hekim", "id": "D-0001"},
      "identifiers": {"protocol_no": "PR-000001"}
    },
    {
      "appointment_id": "RV-0000000002",
      "date": "2026-12-19",
      "time": "14:00",
      "department": {"name": "Kadın Hastalıkları ve Doğum", "code": "kadin_dogum"},
      "doctor": {"name": "Dr. Örnek Hekim", "id": "D-0002"},
      "identifiers": {}
    }
  ]
}
```

- `appointment_id` is required for every appointment; a response without one is `bad_response`, unless
  `appointments.synthesize_id` is on (below).
- One of `age_years` and `birth_date` is expected. `sex` is `F`, `M` or null.
- The real service's field names are not known yet. `appointments.field_map` maps canonical field paths to the
  service's paths (for example `{"patient.first_name": "hasta.ad"}`), so wiring the real service is a settings
  change and at most one mapping function. Unmapped fields are kept under `identifiers.extra`.
- The service does not carry the previous-visit context. The owner's side writes that with SQL (section 3.5).

Field map keys (`onvizit_api.appointments.CANONICAL_FIELDS`): `patient.first_name`, `patient.last_name`,
`patient.sex`, `patient.age_years`, `patient.birth_date`, `patient.patient_id`, `appointments` (where the list
is), and inside each list element `appointments[].appointment_id`, `appointments[].date`, `appointments[].time`,
`appointments[].starts_at` (one ISO date-time, for a service that sends date and time together),
`appointments[].department.name`, `appointments[].department.code`, `appointments[].department.id` (the
service's numeric department id, when it sends one beside or in place of the service code; it is kept apart
from the code because the two overlap, section 10.5), `appointments[].doctor.name`, `appointments[].doctor.id`,
`appointments[].identifiers`, `appointments[].branch_code` (şube kodu), `appointments[].facility`,
`appointments[].slot` and `appointments[].cancelled` (an appointment whose value is true, `1`, `E`, `evet`, `Y`,
`yes` or `iptal` is left out, as if the service had not listed it; all left out is `no_match`). The appointment
number (PAS no) is `appointments[].appointment_id`. A value is the service's dotted path; a key that is
left out is read at its canonical path. `sex` values `K`/`E` are read as `F`/`M`; a date may be `YYYY-MM-DD` or
`DD.MM.YYYY`; an age is worked out from the birth date when the service sends none. The stand-in server of
`onvizit_devtools` answers with flat names; its map is `onvizit_api.appointments.STUB_FIELD_MAP`.

#### Services of another shape

A service whose gateway, body or answer differ from the canonical shape is bridged by settings of
section 8, all on *Ayarlar → Randevu servisi* and in `onvizitctl settings set`. Every default is the
canonical behaviour above, so a canonical service needs none of them.

| Setting | What it changes |
| --- | --- |
| `appointments.method` | `POST` (default) or `GET`. The body is sent with either; the TC never goes in the address or the query. |
| `appointments.auth_header`, `appointments.auth_prefix` | The header that carries `appointments.api_key` (default `Authorization`) and the word put before the key with one space (default `Bearer`; empty: the key alone). The key itself stays the write-only secret of section 9. |
| `appointments.request_template` | The JSON body. In its strings `{tc}` is the number, `{date}` the day as `YYYY-MM-DD` and `{date_fmt:<strftime>}` the day in that form (`{date_fmt:%d.%m.%Y}`); every value put in is a string. `{tc}` must appear; no other brace is accepted. Empty (default): `{"tc": "{tc}", "date": "{date}"}`. |
| `appointments.patient_scope` | `root` (default): the patient fields are read at the root. `appointment`: they are read inside each appointment, the `patient.*` paths of the field map taken relative to the element, and at the root where no element has the field; elements that name the person differently (first name, last name or patient id) are `bad_response`. |
| `appointments.date_formats` | The formats a date (`date`, `birth_date`, and `starts_at` when it is not ISO) is read in, tried in order: `iso` (`YYYY-MM-DD`), `iso_datetime` (an ISO date and time), or a `strptime` format with a day, a month and a year (`%d.%m.%Y`, `%Y%m%d`, `%d.%m.%Y %H:%M`). A format with a time also gives the appointment's time when the service sends no `time`. Empty (default): `iso`, `%d.%m.%Y`. A number such as `20261219` is read as its digits. |
| `appointments.doctor_optional` | Off (default): an appointment without `doctor.name` is `bad_response`. On: it is taken with no doctor (`doctor` null on the verification screen and in `identifiers`). |
| `appointments.synthesize_id` | Off (default): an appointment without `appointment_id` is `bad_response`. On: a missing id is made as below. |

A synthesised appointment id is stable, namespaced and carries no TC in clear:

```text
"OV1-" + first 32 hex digits of SHA-256(UTF-8 of
  "onvizit.appointment-id/1|" + tc + "|" + date (YYYY-MM-DD) + "|" + time (HH:MM, or empty) + "|" + department)
```

`department` is the appointment's department code as sent (trimmed), or its name when the service sends
no code. The same person, day, time and department give the same id at every lookup, so the rule of one
row per appointment (`previsit_one_per_appointment`, section 3.1) holds, and the owner's side can compute
the same id in SQL (`'OV1-' || left(encode(sha256(convert_to('onvizit.appointment-id/1|' || tc || '|' ||
to_char(visit_date, 'YYYY-MM-DD') || '|' || coalesce(to_char(t, 'HH24:MI'), '') || '|' || department,
'UTF8')), 'hex'), 32)`). The id is not a secret: it only keeps the number out of the id in clear. Two
appointments of one answer with the same id are one appointment. Such an appointment's `identifiers.extra`
holds `onvizit_synthesized_id: true`.

A service that answers a `data` list with the patient in each element, a doctor staff code and no doctor name,
no appointment number and no branch code (the owner's example of 2026-12-22, values made up:
`{"count": 1, "data": [{"patient_number": "TEST-0001", "tckimlik_no": "…", "cell_phone": null, "patient_name":
"Test", "patient_surname": "Hasta", "app_date": "22-12-2026", "start_time": 126, "doctor_id": 123,
"facility_name": "Örnek Hastane", "specialty_name": "Kadın Hastalıkları ve Doğum", "randevu_saati": "10:30",
"cinsiyet": "K", "yas": 29}]}`) is read with `appointments.patient_scope = appointment`,
`appointments.date_formats = ["%d-%m-%Y", "iso"]`, `appointments.doctor_optional` and
`appointments.synthesize_id` on, and this field map (the test `services/api/tests/test_previsit_query.py`
keeps it with the example as its fixture):

```text
appointments=data  patient.patient_id=patient_number  patient.first_name=patient_name
patient.last_name=patient_surname  patient.sex=cinsiyet  patient.age_years=yas
appointments[].date=app_date  appointments[].time=randevu_saati  appointments[].slot=start_time
appointments[].department.name=specialty_name  appointments[].doctor.id=doctor_id
appointments[].facility=facility_name
```

There is no department code: the department reaches its question pack by name (section 5.4, the name folding
of `department_routes`; a code, when one is sent, is matched first). The hospital should add the appointment
number (`appointments[].appointment_id`) and the branch code (`appointments[].branch_code`): until it does, the
records carry the synthesised `OV1-` id and an empty branch, a moved appointment is followed by department and
slot only (section 17), and the health profile and the panel show the warning "PAS no gelmiyor".

| Outcome | Condition | Adapter result |
| --- | --- | --- |
| found | `200` with one or more appointments | `LookupResult` |
| `no_match` | `404`, or `200` with an empty `appointments` list | `LookupNoMatch` |
| `unavailable` | connect error, timeout, `429`, `5xx` | `LookupUnavailable` |
| `unauthorized` | `401`, `403` | `LookupUnavailable`, health shows the configuration fault `auth` |
| `request_rejected` | `400`, `405`, `415`, `422`: the body, method or media type is not what the service takes | `LookupUnavailable`, health shows the configuration fault `request` |
| `bad_response` | not JSON, a required field missing, a date that is not the requested one | `LookupUnavailable`, health shows the configuration fault `response` |

One retry on a connect error only. The TC is passed in memory and in the request body; it is never logged,
traced or used as a metric label, and never placed in a URL.

### 5.2 Fake and stub

- `FakeAppointmentLookup` (in process, tests only) and the loopback stub server in `onvizit_devtools` (RB-05)
  return the canonical response above.
- Cases: one appointment, several appointments on one day, no match, unavailable, slow, malformed, unauthorized.
- Synthetic TC numbers are generated at test time from a seed. No TC literal is committed, and a generated TC is
  never paired with a realistic name.
- `appointments.adapter = fake` is refused at start-up when the deployment is on-prem in production mode. Until
  the real service is handed over the pod runs against the stub and the health check shows `fake`.

### 5.3 Booth lookup endpoint

`POST /booth/lookup`, TC only. No second factor and nothing masked.

<!-- example: booth-lookup-request.schema.json -->
```json
{"tc": "00000000000"}
```

<!-- example: booth-lookup-response.schema.json -->
```json
{
  "lookup_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  "expires_at": "2026-12-19T09:40:00+03:00",
  "appointments": [
    {
      "choice_id": "c1",
      "display_name": "Deneme Hasta",
      "sex": "F",
      "age_years": 47,
      "department": "Kardiyoloji",
      "doctor": "Dr. Deneme Hekim",
      "date": "2026-12-19",
      "time": "10:30",
      "existing": {
        "status": "filled",
        "written_at": "2026-12-19T09:12:44+03:00",
        "revision": 1,
        "parts": ["complaint", "story", "onset", "pain", "diabetes", "fall_risk"]
      }
    },
    {
      "choice_id": "c2",
      "display_name": "Deneme Hasta",
      "sex": "F",
      "age_years": 47,
      "department": "Kadın Hastalıkları ve Doğum",
      "doctor": "Dr. Örnek Hekim",
      "date": "2026-12-19",
      "time": "14:00",
      "existing": null
    }
  ]
}
```

- The database is checked for existing rows for that TC and date before the service is called.
- All appointments of the day are returned. With more than one the patient picks; `choice_id` binds the session
  to that appointment only.
- The response never echoes the TC and never carries a row id.
- `existing` is null when no row exists or the row is `empty`.

| Status | `error.code` | When |
| --- | --- | --- |
| `422` | `tc_invalid` | Not 11 digits or the checksum fails. Checked before any query. |
| `404` | `lookup_no_result` | No match and service unavailable give the same status and body; the audit row records which. |
| `429` | `lookup_rate_limited` | A per-kiosk or global limit from section 8 is reached. |

<!-- example: error.schema.json -->
```json
{"error": {"code": "lookup_no_result", "message_tr": "Randevunuzu bulamadık. Lütfen danışmaya başvurun.", "retryable": false}}
```

Each lookup writes one `data_access` audit row (`appointment.lookup`) with the kiosk and the outcome (`found`,
`no_match`, `unavailable`, `unauthorized`, `request_rejected`, `bad_response`, `not_configured`), never the TC. Staff-started
sessions stay as the fallback when the service is down.

The routes sit under the API prefix: `POST /api/v1/booth/lookup`. Every attempt of a kiosk counts towards its
limits, a refused number included; an attempt answered `429` (with `Retry-After`) does not, reaches neither
the service nor the audit, and is counted in the `onvizit_api_appointment_lookups` metric only. A kiosk is the
enrolled device when device tokens are on, else the source address.

`POST /api/v1/booth/lookup/{lookup_id}/reject` is "this is not me" on the verification screen: the ticket is
deleted, nothing else is created, and one `appointment.lookup_rejected` audit row is written. The answer is
`204` whether or not that kiosk had such a ticket.

### 5.4 Session from a lookup

`POST /api/v1/booth/sessions` starts the interview once the patient has confirmed the verification screen. The
kiosk that made the lookup is the credential: no staff sign-in is needed. On the pod a body with `lookup_id` is
the body below; a body without it is the staff-started session of the cloud contract, with its staff token,
which stays the fallback when the appointment service is down. In the cloud profile the path, its body and its
staff token are unchanged, a ticket body is refused there (`422`), and the story routes of section 10.6 do not
exist.

<!-- example: booth-session-request.schema.json -->
```json
{
  "lookup_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c",
  "choice_id": "c1",
  "confirmed": true,
  "on_existing": null,
  "language": "tr",
  "mode": "voice"
}
```

The answer is `201` with `{session_id, resume_until, state, resumed}` and the booth cookie; `state` is the
session state every later call returns (`screen` is `consent` first). `confirmed` must be `true`.

- The session is bound to the row of that appointment and to no other (`previsit_store.create_or_bind`): the row
  is created when the owner's side has not created it, `identifiers`, `department`, `doctor` and
  `appointment_time` are filled from the ticket, `status` becomes `in_progress`.
- The department of the appointment is resolved to its question pack by code, then by name; a department with no
  pack uses the general pack and the code the appointment gave is kept (`_onvizit.pack.requested`).
- Name, sex, age, department and doctor are never asked. Right after the consent the department is set and age
  and sex are recorded as answered (`identity_verified`), so their questions are not eligible. An age outside
  what a pack takes is passed over, not asked. A sex the service did not give is the one thing still asked.
- The session's events hold no TC, no name and no appointment id: the start event carries the row id, the pack
  code and the kiosk. Nothing of the identity goes to the vault; the scrubbers read the names from the row.
- The owner's rules of 24 Dec 2026 replace "one pre-visit per appointment, refuse when done" (on-site request
  2026-12-23). A second request for an appointment whose session is still live: the same kiosk gets that
  session back (`resumed: true`, a fresh cookie), and so does another kiosk (the patient verified their T.C.
  number there and goes on there; audited `session.resumed` with `after: "other_booth"`). Never
  `previsit_busy`.
- An open, unfinished pre-visit (`in_progress`, or written as `incomplete` when it timed out) whose session is
  open is given back (`resumed: true`, a fresh cookie) on any kiosk, after a booth reset, a new cookie or its
  resume window having passed: the same session, its answers, the next unanswered item, a red already raised
  still raised; one whose questions are done but whose row is not written yet comes back at its story. One
  whose session was closed before its end is followed at once by a new interview on the row (a `restart`
  revision). The key is the row of (T.C., appointment, visit date) the session is bound to; nothing new holds
  the number. `consent_sha256` (optional) gives the hashes of the consent texts the booth shows now: when a
  text the session was given consent to differs, or the field is left out, the session's `screen` is
  `consent` until the patient consents again (other steps answer `409 consent_renewal_required`); a scope not
  ticked again is withdrawn. Audited as `session.resumed`.
- A completed pre-visit (`status = filled`, `completion` not `incomplete`) is answered `previsit_done` unless
  `on_existing` is `redo` (`restart` is the same; `resume` changes nothing). The booth shows it as an info
  screen, not an error: "Bu randevu için ön görüşmeniz tamamlandı." (owner decision 168) with «Tamam» (finish)
  and «Yeniden doldur» (redo). A redo is a new interview whose write is the row's newest revision (`restart`):
  staff, the summary board and the exports read the row, so the newest replaces the old, which stays only as
  an earlier revision (audit `previsit.redo` with `superseded_revision`; the admin row marks it
  `superseded`). The lookup's `existing.state` is `open` or `complete`, so the booth knows which it is. An
  admin (`platform_operator` or `clinical_approver`) can still reopen a completed row once:
  `POST /admin/v1/previsit/{id}/reopen` `{"reason": "patient_request" | "wrong_answers" | "clinical_request"
  | "technical_problem" | "other"}`, one admin audit row `previsit.reopened`; the next request then starts a
  new interview without asking. The next complete write closes the row again.
- `onvizitctl test-data purge [--before DATE] [--label PREFIX] [--dry-run]` deletes the `is_test` rows, their
  revisions and the sessions tied to them (events, projection, cookies, consent ledger, vault texts); it
  refuses, changing nothing, when a real row or a non-test session would be touched, keeps the hash skeleton
  of what it deletes (`purged_event`, `purged_revision`) so earlier checkpoints still verify, and writes one
  audit row with counts only. The append-only triggers stay on and no DDL runs: since migration 0035 they let
  through only a DELETE inside a transaction that set `onvizit.purge_test_data = on`, of a test visit's row as
  the database sees it (start event `test`, an `is_test` row, no real row tied to the session); under that
  setting `previsit_record` refuses a real row. `onvizitctl acceptance-patient remove` deletes that patient's test rows too.

| Status | `error.code` | When |
| --- | --- | --- |
| `410` | `lookup_expired` | The ticket is unknown, expired or another kiosk's. |
| `422` | `choice_unknown` | The ticket holds no such `choice_id`. |
| `422` | `department_unavailable` | No pack and no general pack. |
| `409` | `previsit_done` | The row holds a completed pre-visit that was not reopened, and `on_existing` is not `redo`/`restart` (an info screen at the booth). |

The interview then runs on the same routes as before (`/api/v1/sessions/{id}/consent`, `/narrative`,
`/answers`, `/confirmations`). What differs on the pod, and only there (`flow: 2` in the start event; a session
started by staff is flow 1 and is unchanged):

- no department screen, no RED screen, no RED core questions, no summary approval, no signature;
- after the questions and the end check the screen is `story` (section 10.6), then `research` when the patient
  asked for it, then `done`; the research answer is taken once the story is decided (there is no signature);
- the state never carries a red value, a level or a rule.

`GET /healthz/profile` shows `appointments` (`http`; `fake` once the address has been answered by the stand-in
server; `not_configured`), `appointments_last`, the outcome of the latest call, and `appointments_fault`, the
configuration fault that outcome shows (`auth`, `request`, `response`, or `none`), and `appointments_warning`:
`pas_missing` when every appointment seen since the start came without the service's own number, else `none`
(the panel's *Bağlantılar* page shows it as "PAS no gelmiyor"; `GET /admin/v1/telemetry/endpoints` carries it
in `warnings`). The in-process double lives
with the tests and no setting selects it in a running service: `appointments.adapter = fake` there means
`not_configured`, and every lookup answers `lookup_no_result`. In the cloud profile with no service set the
routes answer the same way without reading or writing anything, so today's deployment is unchanged.

### 5.5 Acceptance test patients (owner decision 99)

The admin panel's page "Test hastaları" (`/test-hastalari/`, `platform_operator` only) keeps the go-live test
identities the owner creates at move time: `GET /admin/v1/acceptance-patients` lists them (the T.C. number as
its last two digits, `tc_masked`), `POST` creates one (`label` `[a-z0-9-]`, up to 32; `tc`, which must pass the
checksum; `first_name`, `last_name`, `department_code`, `department_name`, `doctor_name`; optional `sex` `F`/`M`,
`age_years`, `appointment_time` `HH:MM`), `PUT /{id}` changes any of these and `DELETE /{id}` removes one. At
most 50. `422 invalid_field` (with `ids.field`), `409 acceptance_patient_exists` for a label or number already
kept. Every change is audited (`acceptance_patient.created|updated|deleted`, with the label and the field names,
never the number); the number is never logged.

The booth's lookup (section 5.3) answers such a number from this table, without calling the appointment
service: one appointment on that day, id `TEST-<label>`, with `identifiers.extra.onvizit_test = true` (metric
outcome `test`). The pre-visit row it leads to has `is_test = true`, and its session is never offered research.
`onvizitctl acceptance` takes these identities from the database (`onvizit-admin acceptance identities`);
`--identities FILE` still overrides them.

## 6 Model endpoint

One endpoint on the pod, Responses style. The address and the model name are settings (`model.base_url`,
`model.name`); the request path is `/v1/responses`. The key (`model.api_key`, a secret) goes in
`model.auth_header`: `Authorization: Bearer <key>`, or the bare key in any other header; no key, no header.

```text
POST http://127.0.0.1:8790/v1/responses
Content-Type: application/json
```

<!-- example: model-request.schema.json -->
```json
{
  "model": "<model-name>",
  "instructions": "Yalnızca verilen bilgilerden kısa bir yakınma cümlesi yaz. Yanıtı JSON olarak ver.",
  "input": "{\"facts\": [{\"id\": \"main_complaint\", \"value\": \"göğsümde ağrı var\"}]}",
  "chat_template_kwargs": {"enable_thinking": false}
}
```

`model` is `model.name`. With no name no request is sent at all; when `model.allowed_names` is set (it is
optional, empty by default), a name not on it is refused the same way. `chat_template_kwargs.enable_thinking` is `false` unless `model.thinking` (or the lane's
entry in `model.thinking_lanes`) is `on`; the fields of `model.extra_body` (empty by default) are merged in too.
A `400` that names one of these fields drops them for that endpoint and the request is sent once more without
them. `model`, `instructions` and `input` are the only fields always sent. `max_output_tokens`, `temperature` and
`text.format` (a JSON schema) are sent only after the probe has shown the endpoint accepts them; a `400` on a
request that used one of them drops that field once and retries without it.

Either response shape is accepted:

<!-- example: model-response.schema.json -->
```json
{"output_text": "{\"yakinma\": \"Göğüs ağrısı\"}", "usage": {"input_tokens": 212, "output_tokens": 14}}
```

<!-- example: model-response.schema.json -->
```json
{
  "output": [
    {"type": "reasoning", "content": []},
    {"type": "message", "content": [{"type": "output_text", "text": "{\"yakinma\": \"Göğüs ağrısı\"}"}]}
  ]
}
```

Reading the response: top-level `output_text` first; otherwise the joined `text` of every `output[].content[]`
part whose type is `output_text`. Reasoning items are skipped and a `<think>` block is stripped. `usage` is read
when present; otherwise token counts are recorded as unknown, never estimated.

Structured output is always checked on our side, whatever the endpoint supports: the first balanced JSON object
is taken from the text and validated against the lane's schema; one repair call follows a failure; a second
failure makes the lane take its fallback (a template, or no suggestion for ICD).

What is sent: confirmed and told facts of this visit with neutral ids. Never a name, TC, appointment id or doctor
name. Request and response bodies are never logged.

### 6.1 Timeouts and retries

| Class | Lanes | Timeout | Retries | Retried on |
| --- | --- | --- | --- | --- |
| interactive | extraction, interpretation, planner, context flags | `model.timeout_ms.interactive` | `model.retries.interactive` | connect error, `429`, `502`, `503` |
| interactive | follow-up question | `followup.deadline_ms` for the whole lane | 0 | never; a late proposal is dropped |
| background | doctor note, patient story, judge, ICD seats and verify, context questions | `model.timeout_ms.background` | `model.retries.background` | the above, plus one retry on timeout |

Backoff is 200 ms × 2^attempt with full jitter. `Retry-After` is honoured up to 2 s.

### 6.2 Concurrency

- One pool per endpoint. `model.max_parallel` requests are in flight at most: default 64, hard ceiling 256. A
  change applies on the next acquire with no restart.
- Two classes share the limit. Background work may hold at most `model.max_parallel` minus
  `model.background_reserve` slots, so a patient waiting on an answer is never starved by report writing.
- A wait longer than `model.queue_timeout_ms.*` ends with `queue_timeout` and the lane takes its fallback.
- Circuit breaker: `model.breaker.failures` consecutive transport, `5xx` or timeout failures open it for
  `model.breaker.open_s` seconds; while open every call fails at once with `breaker_open`. One trial call
  half-opens it.
- Closed error codes: `unreachable`, `timeout`, `http_4xx`, `http_5xx`, `bad_response`, `schema_invalid`,
  `queue_timeout`, `breaker_open`, and the model guard's `model_not_configured` and `model_not_allowed` (no
  request was sent). Codes only; never text.
- One usage row per call: lane, queue time, upstream time, tokens when reported, error code. No text.
  The row goes to `usage_event` with `line = 'model'`, the job in `purpose` (a closed set; an unknown job
  is `other`), the upstream time in `latency_ms`, plus `queue_ms`, `tokens_in`, `tokens_out` (NULL when the
  endpoint reported none) and the code in `outcome` (`ok` or one of the codes above).
- `GET /internal/models/live` on the inference service answers
  `{"in_flight", "queue": {"interactive", "background"}, "breaker": "closed|half|open", "max_parallel"}`,
  summed over endpoints, with the worst breaker state.

### 6.3 Probe

`POST /admin/v1/probe/{target}` with target `model`, `stt`, `tts`, `appointments` or `database` sends a fixed
request with no patient-like text. The admin panel runs it before and after a settings change; a failed probe
blocks the save unless the administrator forces it, and the force is audited.

<!-- example: probe-result.schema.json -->
```json
{
  "target": "model",
  "ok": true,
  "latency_ms": 412,
  "code": null,
  "checked_at": "2026-12-19T09:00:00+03:00",
  "capabilities": {"structured": "prompt", "usage_reported": true, "max_output_tokens": false}
}
```

## 7 Speech

### 7.1 Adapters

```python
class TtsAdapter(Protocol):
    name: str

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio: ...
    async def health(self) -> AdapterHealth: ...


class SttAdapter(Protocol):
    name: str

    def session(self, *, language: str, sample_rate: int = 16000) -> SttSession: ...


class SttSession(Protocol):
    async def send(self, pcm16: bytes) -> None: ...
    async def commit(self) -> None: ...
    async def close(self) -> None: ...
    def events(self) -> AsyncIterator[SttEvent]: ...  # partial | final, text, words
```

Errors are `AdapterError(code)` with a closed set: `unreachable`, `timeout`, `http_4xx`, `http_5xx`, `not_audio`,
`bad_response`, `language_unavailable`, `quota`. `stt.adapter` and `tts.adapter` select `http` or `fake`. The
real endpoints are handed over later; wiring one is a settings change and at most one adapter file, and it must
pass the conformance suite (RB-16). Required of any endpoint: no retention and no request-body logging.

Default wire shape of the `http` text-to-speech adapter: `POST {tts.url}`, JSON body, response `200` with the
audio bytes and `Content-Type: audio/mpeg` or `audio/wav`.

<!-- example: tts-request.schema.json -->
```json
{"text": "Şikâyetiniz ne zaman başladı?", "language": "tr", "voice": "default", "format": "mp3"}
```

Default wire shape of the `http` speech-to-text adapter in `buffered` mode: `POST {stt.url}?language=tr` with a
`audio/wav` body (PCM 16-bit, 16 kHz, mono), response:

<!-- example: stt-response.schema.json -->
```json
{
  "text": "üç gündür göğsümde ağrı var",
  "words": [
    {"w": "üç", "start_ms": 120, "end_ms": 310, "p": 0.97},
    {"w": "gündür", "start_ms": 320, "end_ms": 700, "p": 0.95}
  ]
}
```

- Booth to server, the STT protocol is unchanged: `WS /api/v1/sessions/{id}/stt`, binary PCM16 16 kHz frames,
  `{"type": "commit"}` and `{"type": "end"}`, events `partial` and `final`.
- With `stt.mode = buffered` the relay buffers audio, commits on the client's `commit` or `end` or after
  `stt.silence_commit_ms` of silence, and emits one `final`. No partials is a supported mode. Its gate opens
  `stt.gate_margin_db` over the room's noise floor (between −60 and −36 dBFS); a voice under it, ended by a
  pause, gives a hearing booth a `hearing` event with `utterance` −1 and no `final`.
- Hearing: a booth that sends `{"type": "hearing", "on": true}` also gets `{"type": "hearing", "stt_run_id",
  "utterance", "rms_dbfs", "noise_dbfs", "snr_db", "clipping_pct", "speech_ratio", "speech_ms", "confidence",
  "quality", "distance", "reason"}` right after each utterance's `final`: the utterance's level, the room's
  floor, SNR, clipping, speech ratio and the endpoint's confidence (null when it gives none), and the verdict
  under the `hearing.*` thresholds (`quality` `good`|`poor`, `distance` `far`|`good`|`close`, `reason` one of
  `ok`, `clipped`, `loud`, `quiet`, `noisy`, `choppy`, `low_confidence`). A booth that does not ask gets the
  protocol above unchanged. Numbers and words only.
- With `hearing.interim_ms` > 0 (off by default) a request/response endpoint is also posted the utterance so far
  every `hearing.interim_ms` while the patient speaks; the answers arrive as `partial`, replaced by the `final`.
- Text is normalised with the existing no-numeral rule before any adapter sees it.
- Lines with no pre-rendered clip (model-phrased follow-up questions, the patient story) use the live path:
  synthesised on request within `tts.live_deadline_ms`, kept for that visit only, removed when the visit closes.
  A missed deadline or an unset endpoint returns a closed code and the line is shown as text.

### 7.2 Speaking rate

- The default rate is 1.2 (`voice.rate_default`). The patient can go slower or faster in steps of
  `voice.rate_step` between `voice.rate_min` (0.8) and `voice.rate_max` (1.6).
- Rate is a playback property: clips, live speech and mascot videos are produced at natural speed and played
  with `playbackRate = rate` and pitch preserved. Rate is never a synthesis parameter and is not in the TTS
  request, so changing it invalidates no clip and needs no render.
- The booth reads the four values from its context endpoint at session start. The patient's choice is recorded
  as a number only.

### 7.3 Spoken line

What the API sends the booth for each line the host speaks:

<!-- example: utterance.schema.json -->
```json
{
  "id": "q-onset",
  "source": "signed",
  "text": "Şikâyetiniz ne zaman başladı?",
  "audio": {"kind": "clip", "url": "/api/v1/clips/3f9a1c0de2b44a7f8c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3.mp3"},
  "mascot": {"state": "speaking", "video_url": "/media/mascot/speaking/q-onset.mp4", "expression": "neutral"},
  "interruptible": true
}
```

<!-- example: utterance.schema.json -->
```json
{
  "id": "fu-1",
  "source": "followup",
  "text": "Kullandığınız tansiyon ilacının adını söyleyebilir misiniz?",
  "audio": {"kind": "live", "url": "/api/v1/sessions/0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d/speech/fu-1"},
  "mascot": {"state": "checking_notes", "video_url": null},
  "interruptible": true
}
```

<!-- example: utterance.schema.json -->
```json
{
  "id": "cq-1",
  "source": "followup",
  "text": "ramipril kullanmaya devam ediyor musunuz?",
  "audio": {"kind": "live", "url": "/api/v1/sessions/0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d/tts"},
  "mascot": {"state": "checking_notes", "video_url": null},
  "interruptible": true,
  "speaker": "vela",
  "origin": "previous_context"
}
```

- `source`: `signed` (a signed pack or phrase text), `followup` (phrased by the model, section 10.3, or asked
  from the previous-visit context, section 13), `story` (the patient story).
- `speaker` (optional; absent means `viva`): who says the line (owner decisions 103, 104, section 7.6): `viva`
  (the host, on screen, only with a clip of her own cloud voice or her own live cloud voice), `vida` (the
  colleague, only with a clip of his own cloud voice) or `vela` (off screen, never animated, the on-prem voice).
  `origin` (optional): `previous_context` for a question of section 13, `settings` for a hand-over or return line.
- `audio.kind`: `clip` (pre-rendered), `live` (synthesised now), `none` (text only).
- `audience` (optional; absent means `patient`): who the line is worded for, `patient`, `parent` or `child`
  (a paediatric visit, owner decision 75). Clips stay keyed by the hash of the spoken text, so a parent or child
  wording has its own clip once one is rendered and is spoken live (or shown as text) until then. For
  `audience: child` the booth plays at `child.voice_rate` (1.0) instead of `voice.rate_default`, pitch kept,
  unless the patient picked a rate.
- `mascot.state`: `idle`, `speaking`, `listening_notes`, `checking_notes`. A `followup` or `story` line never
  has a lip-synced video; the booth plays the generic loop for the state.
- Barge-in (`voice.barge_in`): when the patient starts to speak or taps, audio and video stop at once with a
  short fade, the mascot goes to `listening_notes`, and the interrupted line is not replayed unless asked. This
  holds for clips, live speech and video alike. Mascot videos carry no audio track; the only sound is the voice
  line.

### 7.4 The hospital's own speech services

A hospital's speech services each speak their own shape. The `http` adapters take every part of it from the
admin panel (Settings › Speech to text, Settings › Text to speech), live, and find the common shapes by
themselves; the probe shows what it found and offers to keep it. Defaults ship generic: the administrator
enters the addresses.

Speech to text (`stt.url`), one POST per utterance:

| `stt.wire` | Request |
| --- | --- |
| `contract` | section 7.1: the audio as the body, `?language=tr` |
| `multipart` | a form: the audio under `stt.file_field` (`file`), `language`, and `stt.form_fields` |
| `raw` | the audio as the body with `stt.content_type` (empty: that of the format), `stt.form_fields` as query |

The audio is 16 kHz mono 16-bit WAV (`stt.audio_format = wav16k`); `wav44k`, `flac`, `mp3` or `ogg` are
converted with ffmpeg. `stt.model` and `stt.response_format`, when set, are sent as `model` and
`response_format` (form fields, or query parameters for `contract` and `raw`), over a field of the same name
in `stt.form_fields`; `stt.language`, when set, is sent for visits in its own language (`tr-TR` for a Turkish visit), `stt.languages` names the code per booth language (`{"en": "en-GB"}`), and any other visit sends its own language: an Arabic visit is never transcribed as Turkish. The key
(`stt.api_key`) goes in `stt.auth_header`: `Authorization: Bearer <key>`, or
the bare key in any other header. The transcript is read from `stt.text_path`, a dotted path (`result.text`;
`segments[].text` joins the texts of a list; a number picks an item); empty, from the first of `text`,
`transcript`, `transcription`, `result.text`, `result.transcript`, `data.text`, `output.text`,
`segments[].text`, `result.segments[].text`, `chunks[].text`. A `text/plain` answer is the transcript.

Text to speech (`tts.url`), one POST per line, the body by `tts.wire`: `contract` (section 7.1),
`audio_speech` or `template`: `tts.body_template`, a JSON object
of up to 16 text, number or boolean fields whose text values may hold `{text}` (required somewhere),
`{voice}`, `{language}`, `{format}`, `{model}`, e.g. `{"text": "{text}", "speaker": "{voice}", "speed": 1.0}`.
With `contract` or `audio_speech`, `tts.model` (when set) is sent as `model` and `tts.speed` (when not `0`) as
`speed`; `tts.language` and `tts.languages` choose the code a line is sent with as `stt.language` and `stt.languages` do, and `tts.voices` the voice per booth language (a language not listed uses `tts.voice`; the text-to-speech probe lists the voice and code of every booth language under `languages` and a note for each language with no voice of its own under `notes`). Either changes a clip's Either changes a clip's
fingerprint only when set. `audio_speech` with `tts.strict_fields` on (the default) sends `{input,
response_format}`, `model` when set, `voice` only when `tts.voice` names a voice other than `default`,
`language` only when `tts.language` is set and `speed` only when `tts.speed` is: an OpenAI-style service
refuses a field it does not know with 400. Off, it sends `{input, language, voice, response_format}` as
before. A template stays the way to send anything else. The answer
(`tts.response`; `auto` tries them in this order):

| Kind | Recognised by | Read |
| --- | --- | --- |
| `audio` | an `audio/*` or octet-stream type, or WAV/MP3/OGG/FLAC magic bytes | the body |
| `base64` | JSON `audio`, `audio_base64`, `wav`, `data`, `b64` (also under `result`, `data`, `output`); a `data:` URI too | decoded |
| `url` | JSON `url`, `audio_url`, `file_url` | fetched only from the endpoint's own scheme, host and port |
| `file` | JSON `path`, `file`, `audio_path`, `file_path`, `output_path` | read only under `tts.file_root`, links resolved first; empty folder: refused |

`tts.audio_path` names the field exactly. Whatever arrives is returned as the format asked (`tts.format`; MP3
for the clip store), converted with ffmpeg when it is not already. `tts.secondary_url` is a second endpoint
tried when the first fails, with the same shape except `tts.secondary_body_template` (empty: the first's) and
`tts.secondary_audio_path`; a clip it rendered has its own fingerprint, so it is never taken for the first
endpoint's. Every call is recorded in the endpoint telemetry under `stt`, `tts` or `tts_secondary` even when the
services share one loopback host. Answers larger than 50 MB are refused.

**Probe.** `POST /admin/v1/probe/stt` sends one second of generated silence; when the endpoint refuses the
configured shape with a `4xx` (not a refused key), it tries `multipart` with `file`, then with `audio`, then
`raw`, then `contract`, and reports the first it took. `tts` and `tts_secondary` send "Merhaba". The answer
adds `detail` (field names, kinds and paths; never a key, an address or content):

<!-- example: probe-result.schema.json -->
```json
{
  "target": "stt", "ok": true, "latency_ms": 640, "code": null, "checked_at": "2026-12-20T09:00:00+03:00",
  "detail": {
    "request": {"wire": "multipart", "audio_format": "wav16k", "file_field": "file"},
    "configured": false,
    "response": {"status": 200, "content_type": "application/json", "keys": ["text", "segments"], "text_path": "text"}
  }
}
```

For text to speech `detail` holds `request` (`wire`, `fields`), `response` (`status`, `content_type`, `kind`,
`audio_path`, `keys`) and `audio` (`format` received, `bytes`, `duration_ms`, `output` format). The panel's
"Bunu kullan" saves what was found (`stt.wire`, `stt.file_field`, `stt.text_path`; `tts.response`,
`tts.audio_path`; `tts.secondary_audio_path`), each change one audited settings write.

### 7.5 De-identification service (optional)

`research.deid_mode` is `off` by default. With `json` the API posts each research text to `research.deid_url`
as `{"text": …}` and reads the answer's `text`, `deidentified_text`, `deidentified`, `anonymized_text`,
`anonymized`, `redacted_text`, `redacted`, `result.text`, `output.text` or `output`; with `text` it posts
`text/plain` and keeps the body. It runs after the built-in anonymiser, on the read-aloud sentences (section
4.3) and on the research record's texts. A failure never keeps a text as it was: the sentence is not stored
(`omitted_text`), and a record keeps no texts and says `anonymisation.service = "failed"` (`"applied"` when it
ran). `POST /admin/v1/probe/deid` sends "Merhaba" and reports `detail.request.mode` and
`detail.response.text_path`; calls are recorded under the API's endpoint `deid`.

### 7.6 Who speaks a line (owner decisions 103, 104, 177, 178)

A character only ever speaks in her own voice. Viva (the host, on screen) and Vida (the colleague) speak only
clips made with their own cloud voices, and Viva's lip-sync videos are played only with the Viva clip they were
made from (hash match). Every other line is said by **Vela**, a third character: off screen, never animated,
voiced by the on-prem text-to-speech (`tts.url`, `tts.voice`; her name is `vela.name`). An on-prem voice never
speaks as Viva or Vida.

- **Provenance.** Every clip records `speaker` (`viva`, `vida`, `vela`) and `provider` (`cloud`, `on_prem`)
  with its voice: `content/clips/manifest.json` entries carry `speaker`, `provider`, `voice_id` and
  `settings_sha`; a catalogue asset carries `provider` and `fingerprint` (a pod-rendered clip is Vela's, a
  cloud-rendered one Viva's). `verify_manifest.py` fails when a cloud-voiced speaker has an `on_prem` clip or
  Vela a `cloud` one, when a character has two cloud voices and when two characters share one.
- **Voices by sex** (owner decision 164). Each character has a sex and is never given a voice of the other
  sex: Viva is female, Vida is male, Vela is female (decision 172; `onvizit_protocols.voices.CHARACTER_SEX`).
  Each character's voice is a setting of *Settings › Voice*: `voices.viva.cloud_voice_id`,
  `voices.vida.cloud_voice_id` (cloud voice ids) and `voices.vela.on_prem_voice` (an on-prem voice name; empty:
  `tts.voice`). The sex of a voice comes from the voice catalogue
  (`packages/protocols/src/onvizit_protocols/voice_catalogue.json`: cloud voice ids and on-prem voice names), to
  which `voices.on_prem_sexes` adds the voices installed on this pod (the on-prem endpoint's API reports no
  sex). A voice known to be of the other sex is refused when it is saved (422 `out_of_bounds`, with the
  reason in `message_tr`), by both voice generators when they render (the cloud clip build and the catalogue's
  cloud renders for Viva, the on-prem endpoint for Vela; the line is then shown as text), by
  `verify_manifest.py` and `onvizitctl verify` on the clip manifest (`vida_voice_is_female_not_male`), and by
  `onvizitctl acceptance` (row `voices by sex`, from `onvizit-admin voices check`). A voice of unknown sex is
  a warning (`voice_sex_unknown`), never a pass: add it to the catalogue.
- **Pin.** `session_started.voices` fixes, for the whole session, each character's provider and voice
  fingerprint and `live`: who says lines that have no clip (`viva` where live speech is her own cloud voice,
  the cloud profile; `vela` on the pod). A clip made with another voice than the pinned one is not that
  character's: the line is said live by Vela.
- **Resolution** (`onvizit_protocols.voices.Pin.resolve`, the single rule): the intended character's own clip
  → that character; else Vela, with her clip when it was made with her pinned voice, else live. Lines the
  model phrased (follow-ups, side replies, previous-context questions) are always Vela's unless a cloud clip of
  that exact text exists.
- **Who asks a signed question** (owner decision 177, `onvizit_protocols.voices.asker`, the single rule;
  `question.speaker`). Viva asks the main questions. Vida, after the hand-over line ("Meslektaşımın size bir
  sorusu var."), asks the department's **prepared follow-up questions**: an item written in the department
  pack itself (`CompiledPack.own_items`: not one of the common or differential packs it includes), in its
  `details` section, of tier T2 or T3, and not a red flag. Every other signed question (red flags, T0 and T1,
  the complaint, history, medicines and warning-sign sections, and every item of `common*` and `ddx_*`) is
  Viva's. Vela asks only the questions the model writes on the spot (follow-ups, previous-context questions).
  Vida's question is then resolved like any line: his own cloud clip of exactly that text (voice
  `voices.vida.cloud_voice_id`, decision 176), under a key of its own so that Viva's clip of the same text
  stays (`onvizit_protocols.compiler.speaker_clip_sha256`: sha256 of `"vida:"` + the usual data, i.e.
  `sha256("vida:" + spoken)` in Turkish, `sha256("vida:<lang>:" + spoken)` otherwise) → Vida, his figure shown (`colleague.mode: video`) or his card
  (`voice_only`) only while he speaks; otherwise Vela says it, voice only, until his clip is rendered. On the
  cloud profile, and with `colleague.mode: off`, every signed question is Viva's.
- **Dialogue lines** (owner decisions 105, 106) use the same rule (`voice_identity.session_line`): the side
  replies, the off-topic redirect and the check of an earlier yes are written for Vela (`source: side`,
  `dialogue.VELA_PHRASES`; never rendered as the host's cloud clips, and `verify_manifest.py` fails on a
  shipped clip of one as another speaker's); the closing question is Viva's with her own cloud clip, else
  Vela's (`question.speaker`, and an utterance of its own when Vela says it).
- **Where it shows.** `question.speaker`, `utterance.speaker` (section 7.3), and the session speech endpoint
  (`POST /sessions/{id}/tts`, `/summary/tts`) answers `{clip_url, speaker}`: Viva's own clip of the exact
  text when there is one, else live speech by the pinned live speaker. When Viva's cloud voice fails
  mid-session the line goes to Vela (services/inference `POST /tts` with `speaker: vela`: the on-prem provider
  only, under a key of her own); when no voice answers, 503 and the text stays on screen.
- **Viva's live voice on the pod** (owner decision 183): `voices.viva.on_prem_voice` names a female voice of
  the on-prem text-to-speech. A host line with no clip of hers (the summary read-back, a live line of hers)
  is asked of `POST /tts` with no speaker; on the pod the speech service answers with her shipped clip, else
  her own on-prem voice (`speaker: viva`, a visit clip under its own key), else Vela; the api's session speech
  takes the speaker the service names. Empty: those lines are Vela's, as before.
- **Vela's cloud clips** (owner decision 181): her fixed lines (side replies, the off-topic redirect, the check
  of an earlier yes, `vela_intro`) may ship as cloud clips in her own voice, under her own key
  (`speaker_clip_sha256(spoken, lang, "vela")` = sha256(`"vela:"` + the usual data)), `speaker: vela`,
  `provider: cloud`. They are played on the **cloud profile only** (the api's session speech and
  services/inference `POST /tts` with `speaker: vela`); on the pod Vela stays the on-prem live voice
  (decision 103) and her cloud clips are never played. `verify_manifest.py` refuses a cloud clip of hers
  under the host's key of the text.
- **Mouths.** A line said by Viva (or Vida) with no lip-sync video moves the mouth from the voice itself
  (the clip's mouth envelope on the audio clock, `mascot/mouth/<clip sha>.json`, else decoded in the booth),
  only while it sounds; "Dinle" on the summary (the read-back of the patient's story) does the same
  (decision 178) when the read-back is Viva's; Vela's voice moves no mouth.
- **Told confirmations: Vida, live on the pod (owner decision 202).** The check of what the story already
  told (the signed templates `told_confirm` and `told_confirm_absent`, the told-list check, and a pack item's
  own told line `text_told_tr` / `text_told_proxy_tr`, "…söylediniz. Doğru anladım mı?") is in no clip list.
  The session speech endpoint (`/sessions/{id}/tts`, and the pod's `POST /api/v1/tts` where it exists) recognises it by its text and, in the on-prem profile with
  `colleague.mode` not `off`, ask the speech service with `speaker: vida`: the on-prem provider says it in
  Vida's own male voice (`voices.vida.on_prem_voice`; empty, not listed by the service or listed as female:
  the first voice the service lists as male at `…/voices`, `/v1/audio/voices` or `/voices`). The clip is kept
  on the pod as a visit clip under `speaker_clip_sha256(spoken, language, "vida")` with the voice's
  fingerprint, so the same text, language and voice plays again at once. The answer is `{clip_url,
  speaker: "vida"}`; with no male voice the line is Vela's, as before. The booth shows Vida speaking (his
  figure with his mouth on the live audio's envelope on video, his card by voice) while Viva listens.
  `GET /voice/vida` of the speech service and the health row `voice.vida_on_prem` say `set`, `default` or
  `missing` (a warning), never a voice name. `verify_manifest.py --profile onprem` needs no clip of a told
  line (it prints "N told lines live via Vida"); every other line still needs its clip.
- **The booth.** While Vela speaks: no lip-sync; Viva in the listening / note-taking pose, turned toward the
  off-screen voice; a caption chip "Vela soruyor" (signed phrase `offscreen_asks`, `{name} soruyor`) with the
  audio-wave icon; the text bubble is attributed to Vela. Child mode the same.

## 8 Runtime settings

Every value below lives in `runtime_settings`, is edited from the admin panel and takes effect with no redeploy.
The four `access.*` and four `database.*` keys are also mirrored into the bootstrap file, because the gateways
and the database connection are needed before the table can be read.

| Key | Type | Bounds | Default | Admin page | Takes effect |
| --- | --- | --- | --- | --- | --- |
| `access.public_host` | string | IPv4 address or host name, ≤ 253 chars; empty = address detected at install | `""` | Access | gateway restart |
| `access.scheme` | enum | one of `https`, `http` | `"https"` | Access | gateway restart |
| `access.booth_port` | integer | 1024–65535, differs from `access.admin_port` | `8443` | Access | gateway restart |
| `access.admin_port` | integer | 1024–65535, differs from `access.booth_port` | `8444` | Access | gateway restart |
| `database.host` | string | host name or address, 1–253 chars | `"127.0.0.1"` | Database | api restart, automatic rollback |
| `database.port` | integer | 1–65535 | `5432` | Database | api restart, automatic rollback |
| `database.name` | string | PostgreSQL identifier, ≤ 63 chars | `"onvizit"` | Database | api restart, automatic rollback |
| `database.user` | string | PostgreSQL identifier, ≤ 63 chars | `"onvizit"` | Database | api restart, automatic rollback |
| `model.base_url` | string | `http(s)` URL without path, loopback or private address; ≤ 2048 chars | `"http://127.0.0.1:8790"` | Settings › Model | live |
| `model.tls_pin_sha256` | string | empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires | `""` | Settings › Model | live |
| `model.api_style` | enum | one of `responses`, `chat_completions` | `"responses"` | Settings › Model | live |
| `model.name` | string | ≤ 128 chars, no spaces, sent as `model`; one of `model.allowed_names` when that is set; empty = no model call | `""` | Settings › Model | live |
| `model.allowed_names` | list | ≤ 16 names, each 1–128 chars, no spaces; empty = no limit on `model.name` | `[]` | Settings › Model | live |
| `model.thinking` | enum | one of `off`, `on`; sent as `chat_template_kwargs.enable_thinking` | `"off"` | Settings › Model | live |
| `model.thinking_lanes` | object | lane name → `off` or `on`, ahead of `model.thinking` | `{}` | Settings › Model | live |
| `model.extra_body` | object | JSON object ≤ 4096 bytes merged into every model request; not `model`, `messages`, `instructions`, `input`, `stream`, `prompt` | `{}` | Settings › Model | live |
| `model.max_output` | object | lane name → 8–16384, the `max_tokens` its calls are sent with (a lane not named keeps its own) | `{}` | Settings › Model | live |
| `model.interactive_budget_ms` | integer | 1000–30000; the longest a patient waits for a model call between answers | `3500` | Settings › Model | live |
| `model.summary_budget_ms` | integer | 1000–60000; the longest the end of the confirmations waits for the model's note and story (owner decision 207) | `6000` | Settings › Model | live |
| `model.max_parallel` | integer | 1–256 | `64` | Settings › Model | live |
| `model.background_reserve` | integer | 0–64, below `model.max_parallel` | `16` | Settings › Model | live |
| `model.timeout_ms.interactive` | integer | 500–60000 | `8000` | Settings › Model | live |
| `model.timeout_ms.background` | integer | 1000–120000 | `20000` | Settings › Model | live |
| `model.timeout_ms.planner` | integer | 1000–120000 | `20000` | Settings › Model | live |
| `model.timeout_ms.extraction` | integer | 1000–120000 | `25000` | Settings › Model | live |
| `model.timeout_ms.summary` | integer | 1000–120000 | `45000` | Settings › Model | live |
| `model.json_mode` | enum | one of `json_schema`, `json_object`, `off` | `"json_schema"` | Settings › Model | live |
| `model.max_output.extraction` | integer | 64–4096 | `256` | Settings › Model | live |
| `model.max_output.summary` | integer | 64–4096 | `1500` | Settings › Model | live |
| `model.note.model_text` | enum | one of `on`, `off`, `auto` | `"auto"` | Settings › Model | live |
| `model.story_reading` | enum | one of `wait`, `background` | `"wait"` | Settings › Model | live |
| `model.retries.interactive` | integer | 0–3 | `1` | Settings › Model | live |
| `model.retries.background` | integer | 0–3 | `2` | Settings › Model | live |
| `model.queue_timeout_ms.interactive` | integer | 100–60000 | `1500` | Settings › Model | live |
| `model.queue_timeout_ms.background` | integer | 100–60000 | `30000` | Settings › Model | live |
| `model.breaker.failures` | integer | 1–50 | `5` | Settings › Model | live |
| `model.breaker.open_s` | integer | 1–300 | `15` | Settings › Model | live |
| `stt.adapter` | enum | one of `fake`, `http` | `"fake"` | Settings › Speech to text | live |
| `stt.url` | string | `http(s)` URL, loopback or private address; empty = not set | `""` | Settings › Speech to text | live |
| `stt.tls_pin_sha256` | string | empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires | `""` | Settings › Speech to text | live |
| `stt.mode` | enum | one of `buffered`, `streaming` | `"buffered"` | Settings › Speech to text | live |
| `stt.timeout_ms` | integer | 500–30000 | `8000` | Settings › Speech to text | live |
| `stt.silence_commit_ms` | integer | 300–2000 | `700` | Settings › Speech to text | live |
| `stt.gate_margin_db` | number | 3–30 dB over the room's noise floor; the gate stays between −60 and −36 dBFS | `9` | Settings › Speech to text | live |
| `hearing.quiet_dbfs` | number | −70 to −20 dBFS; speech under it is too quiet (too far) | `-34` | Settings › Speech to text | live |
| `hearing.loud_dbfs` | number | −20 to 0 dBFS; speech over it is too loud (too close) | `-8` | Settings › Speech to text | live |
| `hearing.min_snr_db` | number | 0–40 dB; speech less far over the room is heard poorly | `12` | Settings › Speech to text | live |
| `hearing.max_clipping_pct` | number | 0–20 %; more clipped samples is too close | `1` | Settings › Speech to text | live |
| `hearing.min_speech_ratio` | number | 0–1; a voice that is speech for less of its span keeps dropping out | `0.35` | Settings › Speech to text | live |
| `hearing.min_confidence` | number | 0–1; a transcript the endpoint is less sure of is checked | `0.55` | Settings › Speech to text | live |
| `hearing.interim_ms` | integer | 0–10000; 0 = no interim transcripts | `0` | Settings › Speech to text | live |
| `hearing.prompts` | boolean | true or false; the hearing hint and lines (signed, owner decision 162) | `true` | Settings › Voice | live |
| `stt.wire` | enum | one of `contract`, `multipart`, `raw` | `"contract"` | Settings › Speech to text | live |
| `stt.file_field` | string | form field name, 1–64 chars; `multipart` only | `"file"` | Settings › Speech to text | live |
| `stt.form_fields` | object | ≤ 16 extra fields, text values ≤ 256 chars; form fields (`multipart`) or query parameters | `{}` | Settings › Speech to text | live |
| `stt.content_type` | string | MIME type, ≤ 128 chars; `raw` only; empty = that of `stt.audio_format` | `""` | Settings › Speech to text | live |
| `stt.audio_format` | enum | one of `wav16k`, `wav44k`, `flac`, `mp3`, `ogg` | `"wav16k"` | Settings › Speech to text | live |
| `stt.auth_header` | string | HTTP header name, 1–64 chars; carries `stt.api_key` | `"Authorization"` | Settings › Speech to text | live |
| `stt.text_path` | string | dotted path, ≤ 128 chars; empty = found among the common keys | `""` | Settings › Speech to text | live |
| `tts.adapter` | enum | one of `fake`, `http` | `"fake"` | Settings › Text to speech | live |
| `tts.url` | string | `http(s)` URL, loopback or private address; empty = not set | `""` | Settings › Text to speech | live |
| `tts.tls_pin_sha256` | string | empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires | `""` | Settings › Text to speech | live |
| `tts.voice` | string | 1–64 chars, sent as `voice` | `"default"` | Settings › Text to speech | live |
| `voices.viva.on_prem_voice` | string | an on-prem voice name, ≤ 64 chars, of a female voice (Viva is female); empty = none (her live lines are Vela's) | `""` | Settings › Voice | live |
| `voices.vida.on_prem_voice` | string | 0–64 chars, a male voice of the text-to-speech, sent as `voice`; empty = the service's default male voice | `""` | Settings › Voice | live |
| `tts.format` | enum | one of `mp3`, `wav` | `"mp3"` | Settings › Text to speech | live |
| `tts.timeout_ms` | integer | 500–30000 | `4000` | Settings › Text to speech | live |
| `tts.live_deadline_ms` | integer | 300–10000 | `2500` | Settings › Text to speech | live |
| `tts.wire` | enum | one of `contract`, `audio_speech`, `template` | `"contract"` | Settings › Text to speech | live |
| `tts.strict_fields` | boolean | true or false; with `audio_speech`, only `input`, `response_format` and the fields that are set | `true` | Settings › Text to speech | live |
| `tts.body_template` | object | JSON object, ≤ 16 fields of text, number or true/false; a text value holds `{text}` | `{"text": "{text}"}` | Settings › Text to speech | live |
| `tts.response` | enum | one of `auto`, `audio`, `base64`, `url`, `file` | `"auto"` | Settings › Text to speech | live |
| `tts.audio_path` | string | dotted path, ≤ 128 chars; empty = found among the common keys | `""` | Settings › Text to speech | live |
| `tts.file_root` | string | absolute folder, ≤ 512 chars; empty = a file path answer is refused | `""` | Settings › Text to speech | live |
| `tts.auth_header` | string | HTTP header name, 1–64 chars; carries `tts.api_key` | `"Authorization"` | Settings › Text to speech | live |
| `tts.secondary_url` | string | `http(s)` URL, loopback or private address; empty = no second endpoint | `""` | Settings › Text to speech | live |
| `tts.secondary_body_template` | object | as `tts.body_template`, or empty = the same as the first endpoint | `{}` | Settings › Text to speech | live |
| `tts.secondary_audio_path` | string | dotted path, ≤ 128 chars; empty = found among the common keys | `""` | Settings › Text to speech | live |
| `voice.rate_default` | number | 0.5–2.0, between `voice.rate_min` and `voice.rate_max` | `1.2` | Settings › Voice | live |
| `voice.rate_min` | number | 0.5–2.0, not above `voice.rate_default` | `0.8` | Settings › Voice | live |
| `voice.rate_max` | number | 0.5–2.0, not below `voice.rate_default` | `1.6` | Settings › Voice | live |
| `voice.rate_step` | number | 0.05–0.25 | `0.1` | Settings › Voice | live |
| `voice.barge_in` | boolean | true or false | `true` | Settings › Voice | live |
| `vela.name` | string | 1–40 chars, one line | `"Vela"` | Settings › Voice | live |
| `voices.viva.cloud_voice_id` | string | cloud voice id, ≤ 64 chars of `A-Za-z0-9`, a female voice (Viva is female); empty = the build's | `"NNn9dv8zq2kUo7d3JSGG"` | Settings › Voice | live |
| `voices.vida.cloud_voice_id` | string | cloud voice id, ≤ 64 chars of `A-Za-z0-9`, a male voice (Vida is male); empty = none (Vela speaks) | `""` | Settings › Voice | live |
| `voices.vela.on_prem_voice` | string | an on-prem voice name, ≤ 64 chars, of a female voice (Vela is female); empty = `tts.voice` | `""` | Settings › Voice | live |
| `voices.on_prem_sexes` | object | ≤ 16 on-prem voice names (as sent as `voice`), each `female` or `male`; adds to the voice catalogue | `{}` | Settings › Voice | live |
| `appointments.adapter` | enum | one of `fake`, `http` | `"fake"` | Settings › Appointment service | live |
| `appointments.url` | string | `http(s)` URL, loopback or private address; empty = not set | `""` | Settings › Appointment service | live |
| `appointments.tls_pin_sha256` | string | empty, or the SHA-256 (64 hex chars) of the key to keep using once the certificate expires | `""` | Settings › Appointment service | live |
| `appointments.timeout_ms` | integer | 500–30000 | `5000` | Settings › Appointment service | live |
| `appointments.field_map` | object | object, canonical field path → service field path, ≤ 64 entries | `{}` | Settings › Appointment service | live |
| `appointments.method` | enum | one of `POST`, `GET`; the body is sent either way, the number never in the address | `"POST"` | Settings › Appointment service | live |
| `appointments.auth_header` | string | HTTP header name, 1–64 chars; carries `appointments.api_key` | `"Authorization"` | Settings › Appointment service | live |
| `appointments.auth_prefix` | string | ≤ 32 chars, letters, digits, `-` and `_`; put before the key with a space; empty = the key alone | `"Bearer"` | Settings › Appointment service | live |
| `appointments.request_template` | object | JSON object with `{tc}`, optionally `{date}` and `{date_fmt:<strftime>}`; ≤ 32 fields, ≤ 64 values, depth ≤ 4; empty = the canonical body | `{}` | Settings › Appointment service | live |
| `appointments.patient_scope` | enum | one of `root`, `appointment` (patient fields inside each appointment, else at the root) | `"root"` | Settings › Appointment service | live |
| `appointments.date_formats` | list | ≤ 8 entries: `iso`, `iso_datetime` or a strptime format with day, month and year; empty = `iso`, `%d.%m.%Y` | `[]` | Settings › Appointment service | live |
| `appointments.doctor_optional` | boolean | true or false | `false` | Settings › Appointment service | live |
| `appointments.synthesize_id` | boolean | true or false | `false` | Settings › Appointment service | live |
| `lookup.ticket_ttl_s` | integer | 60–3600 | `600` | Settings › Limits | live |
| `lookup.rate_per_kiosk_per_min` | integer | 1–60 | `5` | Settings › Limits | live |
| `lookup.rate_per_kiosk_per_hour` | integer | 1–1000 | `300` | Settings › Limits | live |
| `lookup.kiosk_limits` | object | kiosk (`addr:<ip>` or `device:<id>`) → `{per_min: 1–60, per_hour: 1–1000}`, either or both; ≤ 64 kiosks | `{}` | Settings › Limits | live |
| `lookup.rate_global_per_min` | integer | 1–10000 | `120` | Settings › Limits | live |
| `previsit.retention_days` | integer or null | 30–36500, or null = rows are kept | `null` | Settings › Limits | live |
| `previsit.save_incomplete` | boolean | true or false | `true` | Settings › Features | live |
| `followup.enabled` | boolean | true or false | `false` | Settings › Features | live |
| `followup.max_per_session` | integer | 0–10 | `3` | Settings › Features | live |
| `followup.deadline_ms` | integer | 500–10000 | `2500` | Settings › Features | live |
| `dialogue.side_reply.enabled` | boolean | true or false | `true` | Settings › Features | live |
| `dialogue.side_reply.max_per_session` | integer | 0–20 | `5` | Settings › Features | live |
| `dialogue.side_reply.deadline_ms` | integer | 300–5000 | `1500` | Settings › Features | live |
| `icd.enabled` | boolean | true or false; true only with the active tables loaded and a passed self-check (section 11.1) | `false` | Settings › Features | live |
| `context.questions_mode` | enum | one of `off`, `medicines_only`, `all` | `"all"` | Settings › Features | live |
| `context.disclosure` | enum | one of `named`, `open` | `"named"` | Settings › Features | live |
| `context.max_questions` | integer | 0–30; a safety ceiling, not a target | `12` | Settings › Features | live |
| `context.time_budget_s` | integer | 15–900 | `180` | Settings › Features | live |
| `icd.seats` | integer | 3–9 | `3` | Settings › Features | live |
| `icd.quorum` | integer | 2–9, not above `icd.seats` | `2` | Settings › Features | live |
| `icd.max_suggestions` | integer | 1–3 per code system | `3` | Settings › Features | live |
| `guard.judge_votes` | enum | one of `0`, `3`, `5` | `3` | Settings › Features | live |
| `research.enabled` | boolean | true or false; true only with `research.retention_days` set | `false` | Settings › Features | live |
| `research.allow_test_patients` | boolean | true or false | `true` | Settings › Features | live |
| `research.retention_days` | integer or null | 1–3650, or null = not decided | `3650` | Settings › Features | live |
| `research.deid_mode` | enum | one of `off`, `json`, `text`; not `off` only with `research.deid_url` set | `"off"` | Settings › Features | live |
| `research.deid_url` | string | `http(s)` URL, loopback or private address; empty = not set | `""` | Settings › Features | live |
| `traces.enabled` | boolean | true or false | `true` | Settings › Features | live |
| `traces.retention_days` | integer | 1–3650 | `90` | Settings › Features | live |
| `reports.enabled` | boolean | true or false | `true` | Settings › Features | live |
| `mascot.enabled` | boolean | true or false | `true` | Settings › Features | live |
| `mascot.generator_url` | string | `http(s)` URL, loopback or private address; empty = not set | `""` | Settings › Features | live |
| `host.intro_lines` | list | 1–6 lines of 1–400 chars; `{colleague_name}` is the only placeholder | `["Merhaba, hoş geldiniz! Ben Viva.", "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.", "Bu da ekip arkadaşım {colleague_name}. Arada onun da aklına bir soru gelirse araya girer, şaşırmayın. Hazırsanız başlayalım mı?"]` | Settings › Host and colleague | live |
| `colleague.name` | string | ≤ 40 chars, no line break; empty = not named | `"Vida"` | Settings › Host and colleague | live |
| `colleague.mode` | enum | one of `video`, `voice_only`, `off` | `"video"` | Settings › Host and colleague | live |
| `colleague.handover_line` | string | 1–200 chars, one line | `"Meslektaşımın size bir sorusu var."` | Settings › Host and colleague | live |
| `colleague.return_line` | string | 1–200 chars, one line | `"Teşekkürler, not aldım. Devam edelim."` | Settings › Host and colleague | live |
| `mascot.clips_enabled` | boolean | true or false | `true` | Settings › Mascot and sound | live |
| `pen_sound.enabled` | boolean | true or false | `true` | Settings › Mascot and sound | live |
| `pen_sound.volume` | number | 0.0–1.0 | `0.15` | Settings › Mascot and sound | live |
| `media.voice.provider` | enum | one of `auto`, `cloud`, `on_prem`, `off` | `"auto"` | Settings › Questions and media | live |
| `media.video.provider` | enum | one of `auto`, `cloud`, `on_prem`, `off` | `"auto"` | Settings › Questions and media | live |
| `media.video.cloud_model` | string | ≤ 128 chars of `a-z 0-9 . _ / -`; empty = cloud video off | `""` | Settings › Questions and media | live |
| `media.video.cloud_video_input` | string | 1–64 chars of `a-z 0-9 _`, a letter first; not the audio input's name | `"video_url"` | Settings › Questions and media | live |
| `media.video.cloud_audio_input` | string | 1–64 chars of `a-z 0-9 _`, a letter first; not the video input's name | `"audio_url"` | Settings › Questions and media | live |
| `media.video.cloud_sync_mode` | enum | one of `bounce`, `loop`, `cut_off`, `silence`, `remap` | `"bounce"` | Settings › Questions and media | live |
| `media.daily_cap.voice_chars` | integer | 0–1000000 characters a day sent to a paid voice provider; 0 = none | `5000` | Settings › Questions and media | live |
| `media.daily_cap.video_items` | integer | 0–10000 videos a day sent to a paid video provider; 0 = none | `20` | Settings › Questions and media | live |
| `media.render.max_parallel` | integer | 1–8 lines rendered at once per provider | `2` | Settings › Questions and media | live |
| `media.render.pace_ms` | integer | 0–10000 ms between two render starts at one provider | `250` | Settings › Questions and media | live |
| `media.voice.quality` | enum | one of `standard` (MP3 128 kbit/s), `high` (MP3 192 kbit/s), `studio` (44.1 kHz PCM, kept as WAV) | `"studio"` | Settings › Voice and video | live |
| `media.video.quality` | enum | one of `720` (the booth's copy only), `1080`, `original` (the provider's download) | `"original"` | Settings › Voice and video | live |
| `followup.blocked_items` | list | ≤ 2000 entries of `<department>/<item id>`; a listed question gets no live follow-up | `[]` | Settings › Questions and media | live |
| `triage.unknown_red_flag` | enum | one of `non_red`, `red` | `"non_red"` | Settings › Features | live |
| `triage.told_then_denied` | enum | one of `non_red`, `red` | `"non_red"` | Settings › Features | live |
| `child.mode_enabled` | boolean | true or false | `false` | Settings › Children | live |
| `child.min_age` | integer | 3–12, not above `child.playful_max_age` | `6` | Settings › Children | live |
| `child.playful_max_age` | integer | 6–17, not below `child.min_age` | `12` | Settings › Children | live |
| `child.confirm_with_parent` | boolean | true or false | `true` | Settings › Children | live |
| `child.voice_rate` | number | 0.5–2.0 | `1.0` | Settings › Children | live |
| `localisation.enabled` | boolean | true or false | `true` | Settings › Interview | live |
| `localisation.body_map` | boolean | true or false | `true` | Settings › Interview | live |
| `localisation.ddx` | boolean | true or false | `true` | Settings › Interview | live |
| `localisation.modes` | boolean | true or false | `true` | Settings › Interview | live |
| `ui.mode` | enum | one of `stage`, `chat` | `"stage"` | Settings › Mascot and sound | live |
| `celebrations.level` | enum | one of `off`, `subtle`, `full` | `"subtle"` | Settings › Mascot and sound | live |
| `stage.icon_animations` | boolean | true or false | `true` | Settings › Mascot and sound | live |
| `stage.text_size_default` | enum | one of `normal`, `large`, `larger` | `"normal"` | Settings › Mascot and sound | live |
| `stage.icon_size_default` | enum | one of `normal`, `large`, `larger` | `"normal"` | Settings › Mascot and sound | live |
| `stt.model` | string | ≤ 128 chars, no spaces; sent as `model`; empty = not sent | `""` | Settings › Speech to text | live |
| `stt.language` | string | language code (`tr-TR`, `en-GB`), sent for visits in its own language only; empty = the visit's language | `""` | Settings › Speech to text | live |
| `stt.response_format` | string | ≤ 32 chars, no spaces; sent as `response_format`; empty = not sent | `""` | Settings › Speech to text | live |
| `tts.model` | string | ≤ 128 chars, no spaces; sent as `model`; empty = not sent | `""` | Settings › Text to speech | live |
| `tts.speed` | number | 0 = not sent, else 0.25–4.0; sent as `speed` | `0` | Settings › Text to speech | live |
| `tts.language` | string | language code (`tr-TR`, `en-GB`), sent for visits in its own language only; empty = the visit's language | `""` | Settings › Text to speech | live |
| `stt.languages` | object | booth language (`tr`, `en`, `ar`, `ru`) → language code sent (`en-GB`); a language not listed sends its own code (or `stt.language` when that is of its language) | `{}` | Settings › Speech to text | live |
| `tts.languages` | object | booth language (`tr`, `en`, `ar`, `ru`) → language code sent (`en-GB`); a language not listed sends its own code (or `tts.language` when that is of its language) | `{}` | Settings › Text to speech | live |
| `tts.voices` | object | booth language (`tr`, `en`, `ar`, `ru`) → voice (1–64 chars, no spaces); a language not listed is spoken with `tts.voice` and the speech probe notes it | `{}` | Settings › Text to speech | live |
| `model.auth_header` | string | HTTP header name, 1–64 chars; carries `model.api_key` | `"Authorization"` | Settings › Model | live |
| `voice.confirm_heard` | boolean | true or false | `true` | Settings › Voice | live |
| `voice.answer_max_s` | integer | 5–120 seconds; a spoken answer ends after this long whatever is heard (the open story four times) | `20` | Settings › Voice | live |
| `voice.heard_pick_ms` | integer | 500–5000 ms | `1500` | Settings › Voice | live |
| `voice.barge_level` | number | 0.03–0.6 (microphone level, 0..1) | `0.12` | Settings › Voice | live |
| `booth.idle_s` | integer | 30–1800, above `booth.idle_warn_s` | `120` | Settings › Limits | live |
| `booth.idle_warn_s` | integer | 10–120, below `booth.idle_s` | `30` | Settings › Limits | live |
| `booth.done_reset_s` | integer | 10–600 | `45` | Settings › Limits | live |
| `readback.lean_confirm` | boolean | true or false | `false` | Settings › Features | live |
| `options.icons` | boolean | true or false | `true` | Settings › Features | live |
| `backup.copy_to` | string | absolute folder on this server (another disk or a mounted share), existing, ≤ 512 chars, never a URL or a user name; empty = no copy off this server | `""` | Settings › Backups | live |

Rules that span keys: `voice.rate_min` ≤ `voice.rate_default` ≤ `voice.rate_max`; `model.background_reserve` is
below `model.max_parallel`; `icd.quorum` is not above `icd.seats`; the two access ports differ;
`research.enabled` is true only with `research.retention_days` set; `child.min_age` is not above
`child.playful_max_age`; `booth.idle_warn_s` is below `booth.idle_s`; `tts.speed` is `0` or at least
`0.25`; a host or colleague line carries no
placeholder other than `{colleague_name}`. A value that breaks its bounds or one of these rules is refused with
`422 out_of_bounds` and the previous value stays.

Backups (owner decision 186): `backup.copy_to` is the folder each scheduled database backup is copied to, off
the server's database volume (another disk or a mounted share). Empty, the default, means no copy: the dumps
stay on the server, and the panel says "kopya yok: yedekler yalnızca sunucuda". The key is the on-prem
profile's only (`409 onprem_only` elsewhere) and `platform_operator` sets it like every key; on a change the
folder must exist on this server and lie outside the backups folder (`ONVIZIT_BACKUP_DIR`), else `422
out_of_bounds`. The backup job of `onvizitctl` reads it at each round (no restart); while no row is stored
the bootstrap file's `[backup] copy_to` applies. `GET /admin/v1/backups` (every signed-in admin) returns
`{available, last, copy_to: {value, set}, copy: {result, code, at, source}}`: `last` is the known fields of
`var/backups/last.json` (times, file name, size, tables, kept, `copied`, `copy_source`), never a path.

Research recordings (owner decision 69): they are kept for 10 years, so `research.retention_days` is `3650` by
default (the API's on-prem profile uses the same number when `ONVIZIT_RESEARCH_RETENTION_DAYS` is not given). The
panel can shorten the period; 3650 is also the upper bound. A record older than the period is deleted with its
files. `research.enabled` stays `false`: the period does not switch capture on, and the legal basis for research
recordings is the hospital's to state. On the pod both keys are read live (at most 15 s old): switching
`research.enabled` on in Settings › Features offers research capture to the next patients (each still asked for
consent) with no restart, and the period applies at the next purge. The cloud profile is unchanged: no period
until one is set, and capture follows its start settings.

Stopped pre-visits (RB-63, section 10.6): `previsit.save_incomplete` is `true` at install (owner decision 126:
the card's mark "Tamamlanmadı" is signed). On, a pre-visit stopped before its end is written with what was gathered and its card
carries the mark; off, such a session writes nothing, as before. The `completion` column is written either way.

Conversation traces (RB-50, section 16): `traces.enabled` is `true` by default, so the pod keeps an anonymised
trace of each booth session for the admin panel's "Görüşme izleri" page; `traces.retention_days` (default `90`)
is how long a trace is kept. Both are read live. The cloud profile has no runtime settings and keeps no traces.

Host and colleague (owner decisions 40 to 45 and 53 to 54): `host.intro_lines` is what the host says when the
window opens; `colleague.mode` is `video` by default (the owner's "video and voice for Viva and Vida", decision 177: his
figure on screen only while he speaks; `voice_only` shows his card instead, `off` removes the colleague); `colleague.handover_line` and `colleague.return_line` are what the host says before and after a
question the colleague asks. While `colleague.name` is empty or the mode is `off`, an intro line that carries
`{colleague_name}` is left out. `mascot.clips_enabled` switches the pre-rendered clips, `pen_sound.enabled` and
`pen_sound.volume` the writing sound (low by default). The booth reads these, with the `voice.*` keys, from
`GET /api/v1/booth/presentation`: `{version, deployment, host: {intro_lines}, colleague: {mode, name, handover_line,
return_line}, voice: {...}, mascot: {enabled, clips_enabled}, pen_sound: {enabled, volume}, ui: {mode}, celebrations: {level}, stage: {icon_animations, text_size_default, icon_size_default}, research: {enabled}, reports: {enabled}, booth: {idle_s, idle_warn_s,
done_reset_s}, readback: {lean_confirm}, options: {icons}}` (`research.enabled`: whether the booth offers research capture; `reports.enabled`: whether the stage view shows the "report a problem" control, section 16.1).
`deployment` is the api's profile (`onprem` here; `ONVIZIT_DEPLOYMENT`). It picks the booth's legal texts
(`apps/patient-web/src/i18n/legal.ts`: the KVKK notice, the consent hints and the research screen), so the pod
never shows the cloud's wording about processing abroad; a booth that reads an answer without it takes the pod's.
On the pod speech (the host's lines, live speech, "Dinle", speech to text) needs no AI consent: the voice is the
hospital's own. The AI consent gates the model lanes only, as the on-prem consent text says.
`ui.mode` picks the booth view: `stage` (the call with the host, owner decision 71) or `chat` (the earlier
conversation view). A booth that cannot read the endpoint, the cloud profile included, shows `chat`.
`stage.icon_animations` (default `true`, v1.0.0) lets an answer tile's object picture make one short movement when
tapped: a 1.5 s bundled clip made from the picture itself (starts and ends on the still; WebM with alpha, an
opaque MP4 for Safari), the answer following when it ends; never with reduced motion; a picture without a clip
makes a ≤ 400 ms whole-picture movement instead. Only the clips the owner approved are bundled.
`stage.text_size_default` and `stage.icon_size_default` (default `normal`) are the sizes the stage starts with
until the patient changes the text size herself ("Yazı boyutu" −/+ in the summary sheet, RB-68; her pick lasts
her session only and is wiped at reset): `large` and `larger` are one and two stops up. The answer pictures
follow the text size, never below their own default: the one control moves both. Every answer card of a
question has the same size and shape (picture above, name below, inside the card); a larger stop gives
taller cards, and fewer per row on a landscape screen, never one per row on a portrait one.
`celebrations.level` sets the small rewards of the stage view (the note that flies via her notepad to the
journey capsule, the station stamp when a section is complete, the finish sequence; at `full` also a few soft
light motes, never confetti for adults): `off`, `subtle` (default) or `full`. Whatever the
level, nothing celebrates once a red-flag fact was told, in the RED core or after RED, or on a skipped or
"I do not know" answer; with reduced motion only a static tick shows.
A line changed in
the panel has no pre-rendered clip and is spoken through live speech.

How a story turn is read (`model.story_reading`, owner decision 159): `wait`, the default, makes every story turn
wait for the model's reading before the booth goes on, so a red flag only the model reads in the story is asked
before any other question. The wait ends at the extraction lane's deadline (`model.timeout_ms.extraction` plus
3 s); the booth then goes on with the rules' reading (`narrative_wait_cut` in the api log, codes only) and the
model reads the turn in the background, its facts landing as the turn's late read (a red flag it finds closes a
story still open, or is the next question once the one on screen is answered). `background` reads a turn the
rules see no red flag in while the booth goes on: faster, but a red flag only the model reads in such a turn
comes in when its reading does, after the first questions. It is never the default.

The booth's timers and switches (RB-67): `booth.idle_s` is how long a patient screen may sit without input
before the visit ends, the "are you still here?" prompt showing for the last `booth.idle_warn_s` of it (a RED
screen never times out); `booth.done_reset_s` is the done screen's countdown back to the start.
`readback.lean_confirm` is the read-back's fewer confirmation taps (signed 2026-12-12; the cloud reads
`ONVIZIT_LEAN_CONFIRM`). `options.icons` shows or hides the icon on an answer tile; the name always shows.

What we heard (RB-67, `voice.confirm_heard`, on at install; its words are signed, owner decision 127,
`docs/review/rb67-strings.md`): in the stage view, a spoken reply is not sent on the end-of-speech pause or on
"Bitirdim". The transcript stands in the answer field for the patient to correct or send, and the text sent
(`POST /answers/{item_id}/interpret` `text`, then the answer's `text`) is exactly the field's content, which is
what the text-only model reads. Unchanged, it goes as a spoken reply with its words (`stt_words`); corrected,
as a mixed reply without them (the words no longer describe it). The chat view always works this way: dictation lands in the field, the patient sends.

On a choice question (yes/no, single or multi choice) the options always stay on screen (#429). The option a
spoken reply names is shown pressed: with `voice.confirm_heard` on, the words stand in the field under the
options until the patient sends them or taps an option; with it off, the option is sent after
`voice.heard_pick_ms` (default 1500 ms, owner decision 208) unless a tap or the keyboard replaces it. A
multi-choice tick waits for the patient's "İleri".

Barge-in (#443, owner decision 210, with `voice.barge_in` on): Viva's voice, a stored clip or a live line,
stops within 300 ms when the patient starts speaking (the booth's voice activity detector says speech and the
microphone's level clears `voice.barge_level`, default 0.12), touches or types in the answer dock, or skips.
Her speaking pose stops with the sound. The answer options are on screen with the question's first frame.

Previous-visit context questions (owner decisions 73 and 74, section 13): `context.questions_mode` says which
kinds are asked (`off` none, `medicines_only` the "still used?" questions, `all` also earlier health problems
and other mentions); `context.disclosure` says whether the item is named (`named`) or asked openly without
naming it (`open`); `context.max_questions` is a safety ceiling on how many are asked in one visit and
`context.time_budget_s` how long they may take together. There is no fixed number: as many as the context
warrants are asked inside these two bounds, every medicine before anything else.

Questions and media (owner decision 72, section 14): `media.voice.provider` and `media.video.provider` choose
the provider a regeneration uses (`auto`: the cloud provider when its key is connected, else the on-prem
endpoint; `cloud`; `on_prem`; `off`). `media.daily_cap.voice_chars` and `media.daily_cap.video_items` cap what
a paid provider is sent in one day (Europe/Istanbul). `followup.blocked_items` lists the questions after which
the model may not phrase a follow-up of its own, one `<department>/<item id>` per entry; the catalogue's
per-question switch edits it, and the follow-up lane must skip a listed question.

Who answers in a paediatric visit (owner decision 75; `docs/contracts/api.md`, "Who answers in a paediatric
visit"): `child.mode_enabled` is off by default in every profile, so no session changes until it is switched on.
With it on, a visit in a child pack starts with the choice "Soruları kim yanıtlayacak?". The child option is
offered from `child.min_age`; the playful presentation runs up to `child.playful_max_age` and is restrained above
it; `child.confirm_with_parent` asks a parent to confirm the child's red-flag, medicine and allergy answers
before the session finishes; `child.voice_rate` is the speaking rate for a child (1.0, not the default 1.2;
pitch kept). The child option also needs an approved child wording
(`content/overlays/answerer_wording_tr.yaml`). Child mode sets its own celebrations level (playful `full` with
the child cheer clip, teen `subtle`, `off` after a red-flag fact); it reads the stage layer's
`celebrations.level` only to obey an `off`; the stage view uses the level child mode sends instead of the
setting while one is sent (`presentation.celebration_level`).

Endpoint addresses (`model.base_url`, `stt.url`, `tts.url`, `tts.secondary_url`, `appointments.url`,
`mascot.generator_url`, `research.deid_url`) may be
typed in the panel. In the on-prem profile only a loopback or private-range address is accepted, so a typing
mistake cannot send patient text off the pod. A host name is accepted when every address it resolves to is
loopback, RFC 1918 or a unique local IPv6 address (link-local only for a name listed in `[network]
allowed_hosts` of the bootstrap file; with that list set, only the names on it). The name is resolved and every
address checked when it is set and again on every connection, which goes to a checked address with TLS and the
`Host` header still on the name.

Takes effect: `live` means within one settings pull (15 s) with no restart; `gateway restart` restarts only the
two gateways; `api restart, automatic rollback` tests the new connection first, restarts the API, and returns to
the previous values when the new connection fails.

The widening of the ICD scope, the follow-up guard word lists and every spoken text other than the host and
colleague lines above are signed content, not settings.

Defaults as one document (what `GET /admin/v1/settings` returns under `values` on a fresh install):

<!-- example: runtime-settings.schema.json -->
```json
{
  "access.public_host": "",
  "access.scheme": "https",
  "access.booth_port": 8443,
  "access.admin_port": 8444,
  "database.host": "127.0.0.1",
  "database.port": 5432,
  "database.name": "onvizit",
  "database.user": "onvizit",
  "model.base_url": "http://127.0.0.1:8790",
  "model.tls_pin_sha256": "",
  "model.api_style": "responses",
  "model.name": "",
  "model.allowed_names": [],
  "model.thinking": "off",
  "model.thinking_lanes": {},
  "model.extra_body": {},
  "model.max_output": {},
  "model.interactive_budget_ms": 3500,
  "model.summary_budget_ms": 6000,
  "model.max_parallel": 64,
  "model.background_reserve": 16,
  "model.timeout_ms.interactive": 8000,
  "model.timeout_ms.background": 20000,
  "model.timeout_ms.planner": 20000,
  "model.timeout_ms.extraction": 25000,
  "model.timeout_ms.summary": 45000,
  "model.json_mode": "json_schema",
  "model.max_output.extraction": 256,
  "model.max_output.summary": 1500,
  "model.note.model_text": "auto",
  "model.story_reading": "wait",
  "model.retries.interactive": 1,
  "model.retries.background": 2,
  "model.queue_timeout_ms.interactive": 1500,
  "model.queue_timeout_ms.background": 30000,
  "model.breaker.failures": 5,
  "model.breaker.open_s": 15,
  "stt.adapter": "fake",
  "stt.url": "",
  "stt.tls_pin_sha256": "",
  "stt.mode": "buffered",
  "stt.timeout_ms": 8000,
  "stt.silence_commit_ms": 700,
  "stt.gate_margin_db": 9,
  "hearing.quiet_dbfs": -34,
  "hearing.loud_dbfs": -8,
  "hearing.min_snr_db": 12,
  "hearing.max_clipping_pct": 1,
  "hearing.min_speech_ratio": 0.35,
  "hearing.min_confidence": 0.55,
  "hearing.interim_ms": 0,
  "hearing.prompts": true,
  "stt.wire": "contract",
  "stt.file_field": "file",
  "stt.form_fields": {},
  "stt.content_type": "",
  "stt.audio_format": "wav16k",
  "stt.auth_header": "Authorization",
  "stt.text_path": "",
  "tts.adapter": "fake",
  "tts.url": "",
  "tts.tls_pin_sha256": "",
  "tts.voice": "default",
  "voices.viva.on_prem_voice": "",
  "voices.vida.on_prem_voice": "",
  "tts.format": "mp3",
  "tts.timeout_ms": 4000,
  "tts.live_deadline_ms": 2500,
  "tts.wire": "contract",
  "tts.strict_fields": true,
  "tts.body_template": {"text": "{text}"},
  "tts.response": "auto",
  "tts.audio_path": "",
  "tts.file_root": "",
  "tts.auth_header": "Authorization",
  "tts.secondary_url": "",
  "tts.secondary_body_template": {},
  "tts.secondary_audio_path": "",
  "voice.rate_default": 1.2,
  "voice.rate_min": 0.8,
  "voice.rate_max": 1.6,
  "voice.rate_step": 0.1,
  "voice.barge_in": true,
  "vela.name": "Vela",
  "voices.viva.cloud_voice_id": "NNn9dv8zq2kUo7d3JSGG",
  "voices.vida.cloud_voice_id": "",
  "voices.vela.on_prem_voice": "",
  "voices.on_prem_sexes": {},
  "appointments.adapter": "fake",
  "appointments.url": "",
  "appointments.tls_pin_sha256": "",
  "appointments.timeout_ms": 5000,
  "appointments.field_map": {},
  "appointments.method": "POST",
  "appointments.auth_header": "Authorization",
  "appointments.auth_prefix": "Bearer",
  "appointments.request_template": {},
  "appointments.patient_scope": "root",
  "appointments.date_formats": [],
  "appointments.doctor_optional": false,
  "appointments.synthesize_id": false,
  "backup.copy_to": "",
  "lookup.ticket_ttl_s": 600,
  "lookup.rate_per_kiosk_per_min": 5,
  "lookup.rate_per_kiosk_per_hour": 300,
  "lookup.kiosk_limits": {},
  "lookup.rate_global_per_min": 120,
  "previsit.retention_days": null,
  "previsit.save_incomplete": true,
  "followup.enabled": false,
  "followup.max_per_session": 3,
  "followup.deadline_ms": 2500,
  "dialogue.side_reply.enabled": true,
  "dialogue.side_reply.max_per_session": 5,
  "dialogue.side_reply.deadline_ms": 1500,
  "context.questions_mode": "all",
  "context.disclosure": "named",
  "context.max_questions": 12,
  "context.time_budget_s": 180,
  "icd.enabled": false,
  "icd.seats": 3,
  "icd.quorum": 2,
  "icd.max_suggestions": 3,
  "guard.judge_votes": 3,
  "research.enabled": false,
  "research.allow_test_patients": true,
  "research.retention_days": 3650,
  "research.deid_mode": "off",
  "research.deid_url": "",
  "traces.enabled": true,
  "traces.retention_days": 90,
  "reports.enabled": true,
  "mascot.enabled": true,
  "mascot.generator_url": "",
  "host.intro_lines": [
    "Merhaba, hoş geldiniz! Ben Viva.",
    "Doktorunuz sizi çağırana kadar birlikte biraz sohbet edelim. Siz anlatın, ben not alayım; doktorunuz her şeyi baştan sormak zorunda kalmasın.",
    "Bu da ekip arkadaşım {colleague_name}. Arada onun da aklına bir soru gelirse araya girer, şaşırmayın. Hazırsanız başlayalım mı?"
  ],
  "colleague.name": "Vida",
  "colleague.mode": "video",
  "colleague.handover_line": "Meslektaşımın size bir sorusu var.",
  "colleague.return_line": "Teşekkürler, not aldım. Devam edelim.",
  "mascot.clips_enabled": true,
  "pen_sound.enabled": true,
  "pen_sound.volume": 0.15,
  "media.voice.provider": "auto",
  "media.video.provider": "auto",
  "media.video.cloud_model": "",
  "media.video.cloud_video_input": "video_url",
  "media.video.cloud_audio_input": "audio_url",
  "media.video.cloud_sync_mode": "bounce",
  "media.daily_cap.voice_chars": 5000,
  "media.daily_cap.video_items": 20,
  "media.render.max_parallel": 2,
  "media.render.pace_ms": 250,
  "media.voice.quality": "studio",
  "media.video.quality": "original",
  "followup.blocked_items": [],
  "triage.unknown_red_flag": "non_red",
  "triage.told_then_denied": "non_red",
  "child.mode_enabled": false,
  "child.min_age": 6,
  "child.playful_max_age": 12,
  "child.confirm_with_parent": true,
  "child.voice_rate": 1.0,
  "localisation.enabled": true,
  "localisation.body_map": true,
  "localisation.ddx": true,
  "localisation.modes": true,
  "ui.mode": "stage",
  "celebrations.level": "subtle",
  "stage.icon_animations": true,
  "stage.text_size_default": "normal",
  "stage.icon_size_default": "normal",
  "stt.model": "",
  "stt.language": "",
  "stt.response_format": "",
  "tts.model": "",
  "tts.speed": 0,
  "tts.language": "",
  "stt.languages": {},
  "tts.languages": {},
  "tts.voices": {},
  "model.auth_header": "Authorization",
  "voice.confirm_heard": true,
  "voice.answer_max_s": 20,
  "voice.heard_pick_ms": 1500,
  "voice.barge_level": 0.12,
  "booth.idle_s": 120,
  "booth.idle_warn_s": 30,
  "booth.done_reset_s": 45,
  "readback.lean_confirm": false,
  "options.icons": true
}
```

Admin API:

| Method and path | Body | Result |
| --- | --- | --- |
| `GET /admin/v1/settings` | none | `{version, values, changed, items: [{key, type, bounds, default, page, takes_effect, applied_by, editable, last_probe}], limits: {<key>: {…}}}` |
| `PUT /admin/v1/settings/{key}` | `{value, force?}` with `If-Match: <version>` | `{key, value, version}`; `404 unknown_key`, `409 version_conflict`, `409 restart_apply_unavailable`, `422 out_of_bounds`, `422 probe_failed`, `428 version_required` |
| `GET /internal/settings` | none (internal token of the inference service or the metrics service) | `{version, values, changed}` |
| `POST /admin/v1/probe/{target}` | none | probe result (section 6.3) |
| `GET /admin/v1/access` | none | access links (section 2) |

`limits` repeats the bounds of every key in the form an input can use: the key's entry of
`schemas/runtime-settings.schema.json` without its default (`minimum`, `maximum`, `enum`, `maxLength`,
`pattern`, `items`). The panel builds its fields from `items` and `limits` and names no key itself.

`version` is one number for the whole table: the number of the last change. `changed` lists the keys set from
the panel; every other key is at its default. `applied_by` names the process that acts on a key (`api`,
`inference`, `gateway` or `booth`). The inference service pulls `GET /internal/settings` every 15 s, applies
only the keys in `changed`, passes over a value outside its bounds and keeps the last good values when a pull
fails; a key nobody has changed keeps the value the process was started with. A key that a restart applies
(`access.*`, `database.*`) is shown with `editable: false` and refused with `409 restart_apply_unavailable`
until the supervisor can apply it and roll it back.

Every change is one audit row: who, when, key, old and new value (host only for an address). A new key is added
to the table above, to `schemas/runtime-settings.schema.json` and to the defaults example in the same change;
the test fails when the three differ. The admin pages are generated from the registry, so a new key needs no
page code.

## 9 Secrets

Secrets are not settings. They are write-only from the admin panel (Settings › Anahtarlar), sealed with the
installation key in `runtime_secret` (revision `0015_admin_runtime`), and never returned, logged or audited by
value; a read returns whether it is set, a fingerprint, its version and the time of the last change. An audit
row (`secret.set`, `secret.rotate`, `secret.delete`) names the secret only.

| Name | Used for | Read by |
| --- | --- | --- |
| `database.password` | The PostgreSQL login. Set by the installer only; mirrored into the root-only secrets file. | installer |
| `model.api_key` | Model endpoint, when it needs a key. | inference |
| `stt.api_key`, `tts.api_key` | Speech endpoints, when they need a key. | inference |
| `appointments.api_key` | Appointment service. | api |
| `previsit_query.token` | The service token the hospital's systems present to the query API (section 17); at least 32 characters. | api |
| `mascot.generator_key` | On-prem mascot generator. | inference |
| `elevenlabs.api_key` | Cloud voice provider (question catalogue clips). | inference |
| `higgsfield.api_key` | Cloud video provider, written `<key id>:<key secret>`. | inference |

| Route | Body | Answer |
| --- | --- | --- |
| `GET /admin/v1/secrets` | none | `{items: [{name, used_by, paired, set, fingerprint, updated_at, version}]}` |
| `PUT /admin/v1/secrets/{name}` | `{value}` | the item; `404 unknown_secret`, `422 secret_invalid` |
| `DELETE /admin/v1/secrets/{name}` | none | `204` |
| `GET /internal/secrets` | none (internal token of the inference service) | `{values: {name: value}}` of the secrets it reads |

The processes re-read their secrets every 15 s (the inference service with its runtime-settings pull, the API on
its next appointment lookup), so a set, rotated or deleted key applies with no restart. A secret the panel never
set falls back to the value the process was started with. The cloud video provider's address is not a setting:
it is fixed in the release and listed in `infra/egress-allowlist.yaml`.

### 9.1 Connections

`POST /admin/v1/probe/{target}` (section 6.3) also takes `tts_secondary`, `deid` (sections 7.4, 7.5),
`elevenlabs`, `higgsfield` and `mascot_generator`.
`GET /admin/v1/telemetry/endpoints` answers `{inference_reachable, endpoints: [...]}`: one row per outbound endpoint
of each service (api: `appointments`, `database`, `inference`, `who_map`, `tsa`, `deid`; inference: `model`, `stt`,
`tts`, `tts_secondary`, `elevenlabs`, `higgsfield`, `mascot_generator`, `object_store`, `lambda`, `openbao`) with `state`
(`up`/`down`/`unknown`), `last_success_at`, `last_error_at`, `last_error_code`, `p50_ms`, `p95_ms` (last hour),
`calls_1h`, `calls_24h`, `error_rate_1h`, `error_rate_24h` and the 50 latest calls (`at`, `route`, `status`, `ms`).
A route is the method and the path with ids replaced by `{id}`; no host, query, header or body is kept. The
store is in memory for 24 hours (`onvizit_obs.endpoints`); a restart starts it empty.
`GET /admin/v1/telemetry/slo` answers the lanes' service-level burn over 1 h and 6 h, computed from the MEDLOG
table (`onvizit_api.slo_burn`, the same report as `onvizitctl slo`): `{schema: "onvizit.slo/1", status, min_calls,
slos: [{name, kind, objective, threshold_ms, status, windows: [{window, calls, bad, burn, page_at, status}]}]}`;
`status` is `pass`, `fail` (a window burns at 14.4 over 1 h or 6 over 6 h) or `no_data`. Counts only.

`GET /admin/v1/telemetry/pod-health` answers the pod's last `onvizitctl health` as alerts
(`onvizit_api.pod_health`). The api runs `onvizitctl --config <ONVIZIT_POD_BOOTSTRAP_FILE> health --json`
every 15 minutes and keeps the report in `ONVIZIT_POD_HEALTH_FILE` (`var/run/health.json`). The answer is
`{configured, status, phase, generated_at, stale, alerts: [{kind, check, status, required, code, note?,
days_left?, free_percent?, skew_s?, offset_s?, age_h?, reason?, revision?, expected?}]}`, with one alert per
`warn`/`fail` check, failing and required ones first.
- `kind` is one of `migration_pending`, `service_down`, `disk`, `backup`, `clock`, `certificate`,
  `endpoint`, `resources` or `other`.
- `stale` is true when the report is older than 45 minutes.
- Off the pod the answer is `{configured: false, alerts: []}`.
- It is an operator's concern: only `platform_operator` and `auditor` may read it; other roles get `403`, and
  the panel neither asks for it nor shows the banner to them.
- The panel shows one line on every page (read once per page, never polled) and the list on *Bağlantılar*.

`GET /admin/v1/access` answers `{links: [access-links document per pod address], kiosk_command}` from the file
the installer writes (`access-links.hosts.json`, `ONVIZIT_ACCESS_LINKS_FILE`); `503 access_links_unavailable`
before the installer has written it.

### 9.2 Prompts

The model lanes' prompts and the video provider's prompts are versioned in `prompt_version`. A release ships
version N of each (`GET /internal/prompts` of the inference service: `{prompts: [{id, kind, version, text}]}`); a
draft made in the panel gets the next number, and activating it retires the version in use. Rolling back to
the shipped version retires every panel version. The lanes pull `GET /internal/prompts/active` with the runtime
settings (every 15 s) and use an active version instead of the file. Routes: `GET /admin/v1/prompts`,
`GET /admin/v1/prompts/{id}`, `POST /admin/v1/prompts/{id}/drafts {text, note}`,
`DELETE /admin/v1/prompts/{id}/drafts/{version}`, `POST /admin/v1/prompts/{id}/activate {version}`. Every change
is an audit row (`prompt.draft`, `prompt.discard`, `prompt.activate`, `prompt.rollback`) with the version and the
text's sha256, never the text.

## 10 Form JSON

`content_json` is grouped by the form's own parts and keyed by the form's own field ids, so the owner's service
can place each value without a lookup table. The field map that produces it (`content/forms/`, signed) holds only
ids, labels, option values and fill rules. There is one general map, used by every department, and at most one
more map per department (section 10.5); `form_map_version` names the map a row was built with.

Value rules: a text field is a string on one line (only `9900_TC` has line breaks: one line per sub-heading); a
single-choice field is the option value as a string; a multi-choice field is a list of option values in the
form's own option order, whatever order the patient named them in; an unfilled field is `""` or `[]`, never null
and never absent. Dates are `DD.MM.YYYY`. A jsonb column does not keep key order: the order of parts and fields
is the field map's.

No text field holds an identity number, a phone number, an e-mail address or another long number: one that a
patient said in a reply is replaced by `[KİMLİK]` before the text is stored. This holds for every way a
patient's words reach a field: the sentences of the complaint and the story, the words kept for an "other"
answer (`4231_LM_D`) and a reply a department map places as free text. An identity number is eleven digits,
the first not zero, said in a row, in groups ("100 000 001 46") or digit by digit; with separators it is
taken for one when its last two digits are its check digits, when every digit was said on its own, or when
the word for it ("TC", "kimlik numaram") stands right before it. A content that still holds one is refused
at the write.

A dose is never masked. A long number followed by a unit ("300000 ünite") is kept in every text, and in a
medicine or allergy fact the long-number rule does not run at all, so the doctor's note and the patient's
story state a confirmed medicine or allergy exactly as it was confirmed. An identity number, a phone number,
an e-mail address and the patient's own protocol or patient number are masked there as everywhere.

A field that takes the patient's words for an "other" answer holds at most 200 characters where the map gives
it no length of its own.

### 10.1 `frmnewcomplaint` (Yakınma / Öykü)

| Field id | Label | Values | Filled by the booth |
| --- | --- | --- | --- |
| `complaintdefination` | Yakınma (Şikayet) | text, at most 200 characters | Yes: the brief chief complaint. |
| `checkIsSecretComplaint` | Yakınmayı Gizle | always `""` | Never. |
| `calcDate` | Yakınma başlangıcı: kaç (sayı) önce | number as text | Yes, when the patient gave a count. |
| `chkTime` | Yakınma başlangıcı birimi | `G` Gün, `W` Hafta, `M` Ay, `Y` Yıl | Yes, together with `calcDate`. |
| `dtStartTime` | Yakınma Başlangıç Tarihi | date | Yes: visit date minus the count. Empty when no count was given; a start date is never invented. The one exception is an onset of "today": the start date is the visit date itself, with no count and no unit. |
| `9900_TC` | Öykü (Hikaye) | text | Yes: the story from the doctor's point of view, as listened to the patient. |

Limits for the count: days ≤ 36500, weeks ≤ 5200, months ≤ 1200, years ≤ 100.

`9900_TC` uses fixed sub-headings in this order: Şikâyet ve seyir; Eşlik eden belirtiler; Özgeçmiş; İlaçlar;
Alerjiler; Soygeçmiş; Alışkanlıklar; Beyan edilen ölçümler. It is one line per sub-heading (`<heading>: <text>`),
each heading at most once, a heading with nothing to say left out. Anything the booth asked that has no
structured field goes here, including declared height and weight ("beyan"); every confirmed answer of every
department is a sentence here, whether or not it also fills a field.

Each fact is filed by its own topic, whatever the answer was:

| Sub-heading | What is filed under it |
| --- | --- |
| Şikâyet ve seyir | The complaint, its onset, course, severity and pain; the patient's age and sex; a current pregnancy, its week and the last period. |
| Eşlik eden belirtiler | Symptoms and warning signs, the department's own questions, pertinent negatives. |
| Özgeçmiş | Past and chronic illness, surgery, obstetric history, declared blood groups, fall risk. |
| İlaçlar | Medicines and how they are used. |
| Alerjiler | Every allergy answer, including reactions to a medicine. |
| Soygeçmiş | Family history. |
| Alışkanlıklar | Smoking, alcohol, exposure. |
| Beyan edilen ölçümler | Declared height and weight only. |

A "no" and a "don't know" stay under the heading of their topic (an unknown allergy is under Alerjiler). A line
break inside a patient's reply is written as a space, so a reply can never start a line that reads as a
sub-heading. When the story text already states a fact, the form builder adds nothing for it; what it does add
(an onset given without a count, a word with no option, a count above the form's list) is a sentence under the
fixed sub-heading it belongs to, never a line of its own.

### 10.2 `ExaminationNoteForm` (Muayene Bulguları) and `other`

| Field id | Label | Values | Filled by the booth |
| --- | --- | --- | --- |
| `281008_LS` | Düşme riski var mı? | `1` Evet, `2` Hayır | `1` for a listed problem, `2` for "Hiçbiri" (`muayene-2`; `muayene-1` wrote only `1`); empty means not established. Asked of every adult (pack revision 32), never of a child. |
| `633_LS` | Ağrısı var mı? | `1` Evet, `2` Hayır | Yes. |
| `4229_LS` | Ağrı skoru | `0` to `10` | Only when `633_LS` is `1`. |
| `4232_LS` | Ağrı sıklığı | `1` Aralıklı, `2` Sürekli | Only when `633_LS` is `1`. |
| `4231_LM` | Ağrı yeri (çoklu) | `1` Ameliyat yeri, `2` Baş, `3` Boyun, `4` Sırt, `5` Göğüs, `6` Bel, `7` Karın, `8` Sağ Kol, `9` Sol Kol, `10` Sağ Bacak, `11` Sol Bacak, `12` Tüm Vücut, `999` Diğer | Only when `633_LS` is `1`. |
| `4231_LM_D` | Ağrı yeri: Diğer açıklama | text | With `999`, or to name a more exact site. For "Diğer" it holds the patient's own words for the site, scrubbed as every stored text is and cut to 200 characters. |
| `4233_LM` | Ağrı karakteri (çoklu) | `1` Künt, `2` Yanıcı, `3` Batıcı, `4` Derin, `5` Keskin, `6` Yayılan, `7` Hassasiyet, `8` Dolgunluk, `9` Zonklayıcı, `10` Saplanıcı, `11` Sıkıştırıcı, `999` Diğer | Only when `633_LS` is `1`. A word with no option also goes into `9900_TC`. |
| `6000110_LS` | Diyabet hastası mı? | `2` Evet, `1` Hayır (inverted on the form) | Yes. |
| `201870_TC` | Gravida | number as text | Obstetric visits only. |
| `201871_LS` | Parite | `0` to `15` | Obstetric visits only. |
| `8317_LS` | Abortus | `0` to `15` | Obstetric visits only. |
| `5432_LS` | D/C (Küretaj) | `0` to `15` | Obstetric visits only. |
| `8319_LS` | Ektopik | `0` to `15` | Obstetric visits only. |
| `4552_LS` | Yaşayan Sayısı | `0` to `15` | Obstetric visits only. |
| `2663_TC` | Son adet tarihi (SAT) | date, not in the future | Obstetric visits only. |
| `300188_LS` | İndirekt Coombs Testi | `1` Evet, `2` Hayır | Never: a laboratory result. |
| `47_TC` | Ateş (°C) | text | Never: measured. |
| `4225_LS` | Ateş ölçüm yeri | `1` Rektal, `2` Aksiller, `3` Oral, `4` Timpanik, `5` Mesane, `6` Alın, `7` Isı Probu | Never. |
| `6533_TC` | Bel Çevresi (cm) | text | Never. |
| `5997_TC` | SPO2 (%) | text | Never. |
| `49_TC` | Solunum sayısı (/dk) | text | Never. |
| `174_TC` | Nabız (/dk) | text | Never. |
| `4328_LS` | Nabız ritmi | `1` Ritmik, `2` Aritmik | Never. |
| `173_TC` | Kan Basıncı Sistolik (mmHg) | text | Never. |
| `354_TC` | Kan Basıncı Diastolik (mmHg) | text | Never. |
| `51_TC` | Boy (cm) | text | Never: the measured field. A declared value goes into `9900_TC`. |
| `209_TC` | Kilo | text | Never, same reason. |
| `6000040_LS` | Kilo birimi | `1` kg, `2` gr | Never. |
| `201478_TC` | BMI | text | Never: calculated by the form. |
| `337_TC` | Muayene Notu (Fizik muayene) | text | Never: needs a clinician's examination. |

A visit is obstetric when the department is the obstetrics department or the patient confirmed a pregnancy in any
department, and never for a patient recorded as male. The rule is part of the field map (`obstetric`).

`other` holds the two fields that sit outside a form part:

| Field id | Label | Values | Filled by the booth |
| --- | --- | --- | --- |
| `momBlood` | Beyan edilen kan grubu (anne) | `1` AB Rh Pozitif, `2` AB Rh Negatif, `3` A Rh Pozitif, `4` A Rh Negatif, `5` B Rh Pozitif, `6` B Rh Negatif, `7` 0 Rh Pozitif, `8` 0 Rh Negatif, `9` Bilinmiyor | Obstetric visits only. |
| `dadBlood` | Baba Kan Grubu | same list | Obstetric visits only. |

Never present in the JSON at all: the treatment note (`349_TC`), the next-visit plan fields, the surgery proposal
(`6000143_LS`), the approving doctor and the approval tick (`chbOnay`), and every hidden field of the form. They
are the doctor's decisions or belong to the hospital system.

Required by the form on approval and left to the doctor when the booth could not fill them: listed in
`_onvizit.unfilled_required`. `337_TC` is always in that list.

### 10.3 `diagnosisPopup_TaniEkle` and `_onvizit`

With the general form the booth never writes a diagnosis row: `rows` is always empty and
`hdnPatientDiagnosisCode` is always `""`. Suggestions are in `_onvizit.icd_suggestions` (section 11) for the doctor
to accept or ignore. A department form imported with a diagnosis list (section 10.5) has its own block instead.

`_onvizit.important` lists what the doctor reads first: a red-flag answer said yes, a blood thinner, allergies,
medicines, a pregnancy, and every answer a child gave that is marked child-reported (`kind`, `item_id`, `label_tr`,
`value_tr`). `_onvizit.filler` is the owner's filler's map of the form the row was written with: field key to its
`type`, `id`, `name` and CSS path (`css`), each option value's CSS path (`options`), a calendar's `dateFormat` and a
diagnosis list's `systems` (only the general fields' entries when the row used the general map).

Keys under `_onvizit` are ours; a form filler ignores them.

| Key | Meaning |
| --- | --- |
| `red` | `value` mirrors the `red` column. `sources` lists why: `rule` with the signed rule id, the first item that satisfied it (`item_id`), the signed labels of every such item (`label`, also `label_tr`) and the answer each gave in the pack's words (`answer`, e.g. "Evet"), `model_unconfirmed` when a red-flag question the model flagged was still unanswered at the end, `unknown_red_flag` (a signed "Yanıtlanmadı" rule, with its id) when a red flag was left unknown and `triage.unknown_red_flag` is `red`, or `told_denied` (with `item_id`) when a told red flag was denied and `triage.told_then_denied` is `red`. The model never sets or clears red by itself. No level exists anywhere: the severity is `clinical_severity`, red or non-red. A content whose `value` disagrees with the column is refused at the write. |
| `clinicalSeverity` | `red` or `non_red`, as the column `clinical_severity`: `red` exactly when `red.value` is true. A content where they differ is refused at the write. |
| `icd_suggestions` | Section 11. |
| `unfilled_required` | Field ids the form requires on approval that the booth left empty. |
| `sources` | For a filled field: the booth item it came from and how: `answered` (to the question), `told_confirmed` (told in the patient's own story, then confirmed), `derived` (calculated from an answer), `model` (worded by the model) or `template` (the patient's own words, placed by the signed template). |
| `note` | How the complaint and story text were produced: `model`, `mixed` or `template`, with the prompt tag and run id. No model identifier. |
| `followups` | Each model-phrased question with its hash, the fact ids it followed from, the answer and the validator version. |
| `patient_questions` | Owner decision 106, first in the block and in the page (after the red banner): "Hastanın doktora soruları": each side question the patient asked during the interview (`source: side`) and the answer to the closing question "Doktorunuza sormak istediğiniz bir soru var mı? Varsa söyleyin, not alayım." (`source: closing`), the patient's own words with the time. Absent when there are none. Never an answer, never red. In a session not in Turkish (owner decision 118) each entry also has `machine_translated`: `true` with `text_tr`, the Turkish translation the model lane wrote for the doctor (`/internal/translate`, a translation only, checked by `onvizit_protocols.translation.check`: not empty, at most 200 characters or twice the question's length, no markup or address, no added sentences, no identifier), `text` staying the patient's words; `false` without `text_tr` when there is none (no AI consent, the lane off, down, refused or later than 2.5 s; the write never waits longer and never fails for it). A translation is asked once per question and session and kept. A Turkish session's entries carry neither key. A translation without its mark, or the mark without one, is refused at the write (`bad_patient_questions`). |
| `side_replies` | Present only when the patient asked a side question ("bu ciddi mi?") or went off topic: the question asked at, the patient's words, the booth's reply (the signed line, or the pod's checked variation of it, which never answers the substance and guides to the doctor), its source and the guard version. Never an answer, never red. |
| `unanswered` | Questions that were open to the patient and have no answer, each with its Turkish label and `skipped` or `not_asked`, so the doctor can tell "not asked" from "nothing to report". A red flag (or an item a signed YELLOW rule reads as unknown, such as `y_red_flag_unknown`) answered "Bilmiyorum" is listed too, with `unknown`: a red flag left open is never an answer. |
| `staff_lines` | Present only when there is a line. The signed "Yanıtlanmadı: {yanitlar}" line of the rules with that slot the answers satisfy (clinical sign-off revision 29 S2, decision 130: a red flag left unknown), one line per signed note with every unknown item named once, in pack order, with `item_ids` ("Yanıtlanmadı: Öksürükle kan gelmesi (bilinmiyor)"); a red flag that ended with no confirmed answer (skipped, never asked because the visit was cut, or a told reading never confirmed) is named the same way (decision 145), in the signed `y_red_flag_unknown` note when no signed rule names it; then one line per red flag the story told and the patient then answered "no" (owner, site retest 2026-12-22), with its own `rule_id` `told_denied_<item_id>`: "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır.", `{bulgu}` the item's signed label (wording sign-off pending). Then one line per signed "Doktor dikkatine" staff line of the pack that holds on the confirmed answers (the `d_*` lines, such as ortopedi's `d_fall_hip_no_weight` and `d_anticoag_head_strike`; K3E-STAFFLINES, Medical Directorate ruling 2026-12-23), in pack order, with its own `rule_id` (the line's signed id), `item_ids` (the items it read) and the signed text exactly as the staff view shows it ("Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"); the page shows them in their own "Dikkat" block (`data-block="doctor_attention"`, one `data-rule` per line) after the told-denied one. In a red row, a line the pack marks `told_in_red` may also hold with a told fact not yet confirmed (the visit stopped first); it then ends with the signed "(doğrulanmadı: {labels})", as the staff view writes it. Then (kit 3e.1, Medical Directorate ruling A) one line per signed medicine check the staff summary shows (code `medicine_check`: the allergy groups, condition checks and symptom checks of `content/lexicon/medicine_checks_tr.yaml`, such as a medicine of a group the patient is allergic to), in the staff summary's order, with its own `rule_id` `medcheck_<check id>_<side>[_<side>]` (the signed check's id, then the allergy, condition or symptom key and the medicine's key, in ASCII: `medcheck_penicillin_penisilin_amoksisilin`), `item_ids` (the items its sides were read from) and the signed text exactly as the staff summary shows it ("Doktor dikkatine: penisilin grubu alerjisi bildirildi (penisilin); kullandığı ilaç aynı grupta: Largopen"), shown in the same "Dikkat" block. A line is written once, and none has a level or changes `clinicalSeverity`. Last, one line per item a late story reading of the model found once the patient could no longer be asked (owner decision 207: a red flag told "yes" the answers do not say, or a fact of an item nobody answered, skipped or told), with its own `rule_id` `model_story_<item_id>`: "Modelin hikâye okuması: {label}: kontrol edin." (wording for the Medical Directorate's sign-off). Staff only, Turkish; read from the answers alone (the model lines from the model's reading), whatever the booth's flags. It never makes the row red. |
| `told_denied` | Present only when the patient denied a red flag the story told: one entry per item, shaped like a red source (`kind` `told_denied`, `item_id`, `label`, `answer`, `at`), for audit. The visit stays non-red unless `triage.told_then_denied` is `red` (then the same entry is also a red source). |
| `told_denied_gate` | Present only when the patient denied a red-flag gate the story told (a yes/no item that is no red flag itself but opens red-flag questions, such as kardiyoloji's chest pain; owner decision 161): one entry per item, `kind` `told_denied_gate`, `item_id` and `at` only, never the patient's words, for audit. No staff line and no change to severity, whatever `triage.told_then_denied` says; the doctor's öykü (the story field of the form map) closes its "Şikâyet ve seyir" line with "Şikâyette anlatıldı: {bulgu}. Soruya yanıtı: hayır.", `{bulgu}` the item's signed label. |
| `unconfirmed_told` | Facts the patient told that were not confirmed: label and what was told. They are never in the note, the story or a field. |
| `model_note` | Present only when the model's note came after the end of the confirmations had already shown the signed template texts (owner decision 207, `model.summary_budget_ms`): `origin` `model`, `label_tr` "Model tarafından yazılmış not. Hastanın onayladığı metin değildir.", `complaint`, `oyku`, `prompt`, `run_id`. For staff only; the patient approved the template story, and the form fields, the patient story and `approval` keep exactly that text: this block never replaces them. |
| `notable_findings`, `context_discrepancies`, `narrative_verbatim` | Doctor-facing blocks built by RB-29. |
| `language` | The language the session ran in (`tr`, `en`, `ar`, `ru`). Labels, option texts and the note's sentences are Turkish whatever it is; a patient's own words are kept as said and are not translated, except that the patient's questions also get a machine translation beside them (`patient_questions`, owner decision 118). |
| `context_followups` | Present only when the row had a previous-visit context and questions were planned from it (section 13): the confirmed answers and the audit trail. Absent otherwise. |
| `respondent` | Who answered (the patient or someone with them). |
| `approval` | Whether the patient approved the story, when, and the story hash. |
| `used_previous_context` | Whether `previous_context` was present at session start. |
| `written_at`, `pack` | Time of writing and the pack that was used: its department code and hash, and under `requested` the department code of the appointment when that department had no pack and the general pack was used. |

<!-- example: previsit-content.schema.json -->
```json
{
  "schema": "onvizit.previsit/1",
  "form_map_version": "muayene-1",
  "frmnewcomplaint": {
    "complaintdefination": "3 gündür eforla gelen göğüs ağrısı",
    "checkIsSecretComplaint": "",
    "calcDate": "3",
    "chkTime": "G",
    "dtStartTime": "16.12.2026",
    "9900_TC": "Şikâyet ve seyir: 47 yaşında kadın hasta, 3 gün önce başlayan, merdiven çıkarken ortaya çıkan ve dinlenince geçen sıkıştırıcı göğüs ağrısı tarif ediyor. Ağrı sol kola yayılıyor. Şiddeti şu an 6/10.\nEşlik eden belirtiler: Eforla nefes darlığı var. Soğuk terleme ve bayılma yok.\nÖzgeçmiş: Hipertansiyon (hasta beyanı). Diyabet yok.\nİlaçlar: Ramipril (hasta beyanı).\nAlerjiler: Penisilin (hasta beyanı).\nSoygeçmiş: Babada kalp krizi.\nAlışkanlıklar: Sigara kullanıyor.\nBeyan edilen ölçümler: Boy 165 cm, kilo 72 kg (beyan)."
  },
  "ExaminationNoteForm": {
    "281008_LS": "",
    "633_LS": "1",
    "4229_LS": "6",
    "4232_LS": "1",
    "4231_LM": ["5", "9"],
    "4231_LM_D": "",
    "4233_LM": ["6", "11"],
    "6000110_LS": "1",
    "201870_TC": "",
    "201871_LS": "",
    "8317_LS": "",
    "5432_LS": "",
    "8319_LS": "",
    "4552_LS": "",
    "2663_TC": "",
    "300188_LS": "",
    "47_TC": "",
    "4225_LS": "",
    "6533_TC": "",
    "5997_TC": "",
    "49_TC": "",
    "174_TC": "",
    "4328_LS": "",
    "173_TC": "",
    "354_TC": "",
    "51_TC": "",
    "209_TC": "",
    "6000040_LS": "",
    "201478_TC": "",
    "337_TC": ""
  },
  "other": {"momBlood": "", "dadBlood": ""},
  "diagnosisPopup_TaniEkle": {"icdVersion": "11", "rows": [], "hdnPatientDiagnosisCode": ""},
  "_onvizit": {
    "red": {"value": false, "at": null, "sources": []},
    "icd_suggestions": {"status": "disabled", "kind": "suggestion", "items": []},
    "unfilled_required": ["337_TC", "281008_LS"],
    "sources": {
      "633_LS": {"item": "pain_present", "status": "answered"},
      "4231_LM": {"item": "pain_sites", "status": "answered"},
      "6000110_LS": {"item": "diabetes", "status": "answered"},
      "calcDate": {"item": "onset_days_count", "status": "answered"},
      "complaintdefination": {"item": "chief_complaint", "status": "model"}
    },
    "note": {"mode": "model", "prompt": "note.v1", "run_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e"},
    "followups": [
      {
        "id": "fu-1",
        "text": "Kullandığınız tansiyon ilacının adını söyleyebilir misiniz?",
        "text_sha256": "6b1f0c2d3e4a5b6c7d8e9f0a1b2c3d4e5f60718293a4b5c6d7e8f9a0b1c2d3e4",
        "fact_ids": ["hypertension", "current_medicines"],
        "answer": "Ramipril kullanıyorum.",
        "asked_at": "2026-12-19T09:31:20+03:00",
        "validator": "followup-guard.v1"
      }
    ],
    "unconfirmed_told": [],
    "notable_findings": [],
    "context_discrepancies": [],
    "narrative_verbatim": ["Üç gündür merdiven çıkarken göğsüm sıkışıyor."],
    "respondent": {"kind": "patient"},
    "approval": {
      "story_approved": true,
      "approved_at": "2026-12-19T09:40:55+03:00",
      "story_sha256": "a4c1e09b7d2f4e6a8b0c1d2e3f405162738495a6b7c8d9e0f1a2b3c4d5e6f708"
    },
    "used_previous_context": true,
    "written_at": "2026-12-19T09:41:10+03:00",
    "pack": {"department": "kardiyoloji", "hash": "sha256:9d3c1a7e"},
    "language": "tr",
    "unanswered": [{"item_id": "family_history", "label_tr": "Ailede hastalık", "status": "skipped"}],
    "important": [
      {"kind": "medicine", "item_id": "current_medicines", "label_tr": "Kullandığı ilaçlar", "value_tr": "Ramipril"}
    ],
    "filler": {
      "chkTime": {"type": "radio_group", "css": "input[name=\"chkTime\"]", "id": "", "name": "chkTime",
                  "options": {"G": "input[name=\"chkTime\"][value=\"G\"]"}},
      "dtStartTime": {"type": "calendar", "css": "#dtStartTime", "id": "dtStartTime", "name": "dtStartTime",
                      "dateFormat": "dd.mm.yyyy"}
    }
  }
}
```

A red row looks the same except for the column and this block:
`"red": {"value": true, "at": "<time>", "sources": [{"kind": "rule", "rule_id": "<signed rule id>", "at": "<time>"}]}`.
Nothing else in the row, the interview or the patient's screen changes.

### 10.4 The page (`html`)

The page is made by `onvizit_protocols.previsit_html.render(content, field_map, content_sha256)` and by
nothing else. The doctor sees it as a small hover window in the hospital's agenda (owner decision 115): a brief
card about 360 to 420 px wide that a typical visit fills without scrolling. The doctor hovers the pre-visit icon
of a patient to learn why the patient came today and what is red (owner decision 119), so the card leads with
those two. Everything it leaves out (the form's parts, the owed / told / unanswered lists, the ICD suggestions,
the story, the important items that are not must-know chips) stays in `content_json`, which does not
change, and in the admin panel's record view (JSON, story and ICD tabs). Its structure is fixed, so it can be read
back and compared with the JSON:

| Rule | Detail |
| --- | --- |
| Document | Starts with `<!DOCTYPE html>`, then `<html lang="tr" dir="ltr">`. One `head`, one `body`, one `style`. |
| Elements | Only `html head meta title style body main section footer h2 dl div dt dd p strong ul li span`. No `script`, no `link`, no `img`, no `a`, no `form`, no `iframe`, no `br`. |
| Attributes | Only `lang dir charset name content class` and the `data-` attributes below. No `style`, `src`, `href` or `on…` attribute. The CSS has no `url(` other than the two embedded `data:` URLs (see Order) and no `@import`. Nothing on the page is loaded or followed, and it carries no address. |
| Hash | `<meta name="onvizit-content-sha256">` is the SHA-256 of the canonical `content_json` the page was rendered from (the value stored as `previsit_revision.content_sha256`); `<meta name="onvizit-form-map">` is its `form_map_version`. A page whose hash is not the content's is refused at the write. |
| Order | Owner decision 119. First `<section class="why" data-block="reason">` ("Başvuru nedeni"): `<p class="cc" data-reason="chief_complaint" dir="auto">`, the value of the form field that `_onvizit.sources` says the booth item `chief_complaint` filled (the patient's words), cut after three lines with "…" by CSS (the whole text stays in the markup and prints); then, when the map's `onset` fields were filled, `<p class="onset" data-reason="onset">` "Başlangıç: N <unit> önce · <date>" (the count, the unit's option label and the start date, as the form holds them). Without a filled complaint there is no reason block. When the row is red, right after it `<section class="red" data-red="true">` ("KIRMIZI BULGU") with one `<li data-rule="…">` per source (its `label_tr`, else its rule or item id). Then `<main>`: `data-block="patient_questions"` ("Hastanın doktora soruları", `_onvizit.patient_questions`, owner decision 106) when there are any, with how many beside the title and one `<li data-source="side|closing">` each, the patient's words with their line breaks (CSS `pre-line`); in a session not in Turkish (owner decision 118) the `li` holds the Turkish `text_tr` first (`<span dir="auto">`), the patient's words small and muted below it (`<span class="orig" dir="auto">`) and "makine çevirisi" (`<span class="mt">`), or, without a translation, the patient's words and "Türkçe çevirisi yok"; then `data-block="important"` ("Önemli") when `_onvizit.important` has an item of a must-know kind (`previsit_html.CHIP_KINDS`: `blood_thinner`, `allergy`, `pregnancy`, `child_reported`, in that order): one chip `<div data-kind="…">` per kind with one `<p data-item="…">` (label and value), the kind's first item whose value says more than yes / no or a bare number (the allergy list, the drug), else its first item; the chip shows the kind and the value (a child's answer also its label). The red-flag answers (the red alert names them), the medicines and the kinds' other items stay in the JSON. Then a one-line `<footer>`: "Yazılma zamanı:" and `_onvizit.written_at` in Türkiye time (UTC+3) as `dd.mm.yyyy HH:MM` (the exact timestamp stays in the JSON). The look is "Calm health" with banners across the window (owner decision 119): a white band on top with the Vivax mark (the booth's logo, embedded as a `data:image/png` URL) beside "Vivax" and "Ön vizit", drawn by CSS (no markup), and the reason with the complaint large; the red alert as a solid red banner from edge to edge with an alert mark; then on a soft grey ground the questions as one white card with hairlines and the chips as white pills; one accent and red, no shadow, gradient or glass; the booth's font Inter embedded as two small `data:font/woff2` faces (Latin and Turkish letters); these two kinds of `data:` URL are the only `url(` in the page, nothing is loaded or followed. Printed, the banner is a red outline and nothing is cut. Red or not red is the only mark: no colour code, no level. |
| Stopped | RB-63: when `_onvizit.completion` says `incomplete`, right after the reason (before the red alert) one slim strip `<p class="inc" data-completion="incomplete">Tamamlanmadı</p>` (doctor-facing wording awaiting sign-off; `_onvizit.completion` is written only while `previsit.save_incomplete` is on). Where it stopped stays in the JSON. |
| Long lists | The red sources show the first `RED_SHOWN` (4), the questions their first `QUESTIONS_SHOWN` (2); the rest is one line `<… class="more" data-more="N">+N daha</…>`. A must-know kind is one chip. The entries left out are in the JSON. |
| Text | Every text from a patient is HTML-escaped. Free text carries `dir="auto"`. When the session did not run in Turkish the footer says so (`data-language`). |
| Not shown | What the appointment service passes (name, age, sex, appointment time, department, doctor: in the EHR already, owner decision 118), the TC, the row id, the session id, the form's parts and fields, the story, the owed / told / unanswered lists, the ICD suggestions, the red-flag answers and medicines of `_onvizit.important` (the red alert names the red), `followups`, `side_replies`, the note mode, the story approval, `_onvizit.filler`, the council's tally. |

The page prints without any network access.

### 10.5 Department forms

A department whose examination form has fields of its own gets a file of its own under `content/forms/`:

- a **department extension**: `extends: <version of the general map>`, `departments: [<pack codes>]` and the
  parts the department's form adds. The department's map is the general map followed by those parts, so the
  complaint part, the general examination part, the onset rules, the diagnosis block and the never-fill rules are
  the same for every department;
- or, for a form that shares nothing with the general one, a **whole map** that lists its `departments`.

`FormMapRegistry.select(department_code)` picks the map; a department without a file uses the general map and its
own questions are sentences of `9900_TC`. Two files may not claim one department, and a directory holds exactly
one general map. A map in use is `status: signed`.

Rules a department field may use, besides those of the general form: `text` (the map's own text for an option
code, or the patient's reply on one line), `flags` (one option per yes/no question answered "yes") and `date` (a
date the patient gave, never after the visit). A field with no rule is `fill: never` and stays empty; every field
of a converted form starts that way (docs/ops/department-form-maps.md).

`docs/contracts/schemas/previsit-content.schema.json` is the schema of a row built with the general map. The
schema of a department's rows is the same envelope with that department's parts and is made from its map:
`scripts/form_map_report.py --schema <department>`, or `GET /admin/v1/forms/<service code>/schema` for an
imported form.

**Imported from the admin panel (the pod).** The owner's department-forms export (`schemaVersion` 1.2) is uploaded
on the panel's "Bölüm formları" page (`POST /admin/v1/forms/import`). Each department becomes a whole map in
the database (`department_form_versions`, version `form-<service code>-<n>`): the general form's fields that the
department's page has, with their signed rules, then the page's own fields in its order (`text`/`textarea` →
text, `radio_group`/`select`/`checkbox` → one choice, `checkbox_group` → several, `calendar` → a `dd.mm.yyyy`
date), all `fill: never` except a structured history field (Özgeçmiş, Soygeçmiş, allergies, medicines, habits),
which takes the story's line of that heading whole (rule `section`). The page's `icd_diagnosis_list` becomes the
diagnosis block `{"activeSystem": "ICD-10", "entries": [...]}`: one entry per ICD suggestion, `status:
"suggestion"`, with `icd10` `{code, title}`, `icd11` `{code, title, foundationUri}` and, when both, `mapping`
`{sourceSystem, sourceCode, targetSystem, targetCode, equivalence: "relatedto"}`. The source system's origin,
endpoints, hidden fields, action links and answers are dropped on import. A version is used only once activated
(`department_form_activations`, append-only; roll-back returns to the previous one or to the general map). The
appointment's department code is the service code: it selects the active form, and the panel's route table
(`department_form_routes`, a default from the service name) selects the question pack; an unknown code uses the
general pack and the general map. Department matching (`onvizit_api.department_routes`) folds case
Turkish-aware ("KARDİYOLOJİ" = "kardiyoloji"), leaves out unit words ("Polikliniği", "Kliniği", "Bölümü",
"Servisi", "Birimi", "Anabilim Dalı") and a numeric code's leading zeros, and tries, in order: the route whose
numeric id is the appointment's `department.id`, the route of the exact service code, a route whose code folds
the same, the admin aliases (`department_route_aliases`: a code or
a name and its pack; `PUT /admin/v1/forms/aliases {label, department}`, `POST /admin/v1/forms/aliases/remove
{label}`, `onvizitctl department-route set|list|remove`), then a pack whose code or Turkish name folds the same.
A route of the imported department list (below) always wins over an automatic alias of discovery: it is
matched first, the import replaces any automatic alias of the same name with its own, marks the discovered
departments it routes `routed`, and discovery never adds an alias for a department a route already matches
(by its id or its code). The route that matched also selects the form: the active form of
its `form_code` when the department list linked one, else of its own service code.
No match: the general pack, the requested code kept in `_onvizit.pack.requested`, and one count per day in
`department_route_misses` (code and name as sent, no patient data); `GET /admin/v1/forms` lists the last 7 days
as `unmapped` (`{match_key, code, name, count, last_seen}`) with the `aliases`, and `onvizitctl health` warns
(`department_routes unmapped_codes`). Mapping a code or name (alias or route) clears its counts. Activating a form plans the voice clips and videos its pack still lacks with
the catalogue's media jobs: queued at once on a free provider, quoted and left for the admin's confirm on a paid
one.

**The appointment service's department list.** `onvizitctl department-route import FILE [--dry-run]
[--columns code=SERVISKODU,id=ID,name=SERVISADI,active=AKTIF] [--pack-column COLUMN]` reads the service's list
of departments (CSV, comma, semicolon or tab, UTF-8 or Windows-1254; at most 1 MiB and 5000 rows) and, for each
department in use (a row whose active column is `0`, `hayır` or `pasif` is skipped): chooses its pack (the pack
column's value, `general` for the general pack, empty or `none` for no decision; else `exact`, the pack whose
code or Turkish name its name is; `alias`, an admin alias or a part of a pack name; `partial`, the default a
form import would give it); finds its imported form (the form of the same service code, else the one whose
`medicalServiceId` is its id, else the one form of the same folded name); and writes its route
(`department_form_routes` with `service_id` and `form_code`, migration `0026_department_services`) and an alias
of its name. A department with a form but no pack is routed to the general pack; one with neither gets no
route. An automatic pack never changes a route's pack set in the panel; the pack column does. A code or an id
listed twice, or an unknown pack, refuses the whole file. The dry run prints one line per department (code,
id, name, pack, how, form, action) and the counts and changes nothing; the real run writes one
`admin_audit.v1` row `forms.service_import` (counts and the file's hash) and one `department_service_imports`
row, whose summary `GET /admin/v1/forms` returns as `service_import` (`{at, by, summary: {rows, inactive,
routes, aliases, id_overlaps, by_pack, matched, without_form, without_pack, forms_without_service}}`) and the
panel's "Bölüm formları" page shows. The file is never kept. Codes and ids of one list overlap (code "33" and
id 33 are two departments), so the id is matched only from `appointments[].department.id`, never from
`department.code`; the dry run counts the overlaps.

### 10.6 When the row is written, and the story read-back

The row is written by the booth and by nothing else, through one checked path
(`previsit_output.build` → `previsit_output.write_output` → `previsit_store.write`). Each write is a full new
revision (section 3.2).

| When | What changes in the row |
| --- | --- |
| A signed RED rule holds after an answer | `red` and `red_at`, in the transaction that stores that answer. No content yet. |
| The questions and the end check are done (screen `story`) | Revision 1: `content_json`, `html`, `patient_story`, `written_on`, `written_at`, `status = filled`. `patient_story_approved_at` is NULL. |
| The patient decides on the story | A revision with `_onvizit.approval` and, when approved, `patient_story_approved_at`. The approval names the story's `language` (the session's), the `note_sha256` of the Turkish `9900_TC` written from the same confirmed facts and the `fact_ids` the story states. |
| A fact is corrected while the story is read back | A revision from the corrected answers; the approval is gone until the new story is approved. |
| The ICD suggestions arrive | A revision whose `_onvizit.icd_suggestions` is `ok` (they are asked for after a write and nobody waits for them; until then the status is `unavailable`). |

- The same state written again (a retry, a reload, a second device) is no new revision.
- A session not held in Turkish reads back the story from the signed template lines in its language (the
  packs' signed translations; never a model, never Turkish); its note is Turkish as always, with the patient's
  own free-text words as said and marked "(hastanın kendi dilinde)".
- The doctor's note and the patient story come from the model lanes when the patient gave the AI consent and
  both answer within `ONVIZIT_PREVISIT_TEXT_DEADLINE_S` (20 s on the pod) and pass the checks; otherwise both are the signed
  template texts. A model text the last check refuses is replaced by the template text; it never refuses the
  write.
- `_onvizit.red.sources` lists every signed rule that held at some point in the session, from the event it first
  held at, with the labels of the answers that satisfied it then. It is latched like the column: a corrected
  answer removes nothing. A row whose red was latched by a session that ended before it wrote carries one source
  with `rule_id: "earlier_session"`.
- A write that fails never fails the patient's request. It is recorded on the session with a closed code
  (`previsit_write_failed`) and written again by the API every `ONVIZIT_PREVISIT_RETRY_INTERVAL_S` (30 s), up to
  20 times. `GET /healthz/profile` shows `form_map` (the version of the signed general map, or `missing`),
  `previsit_write` (`ok`, `none`, `pending`, `stuck`), `previsit_pending` (a count) and `previsit_last` (`ok` or
  the code of the last failure: `write_error`, `output_refused`, `form_map_unavailable`, a store code).
- Every write sets `completion` (RB-63): `complete` for a whole interview, `incomplete` for one the patient
  finished early themselves (`stopped_at.reason` `finish_early`, the question on screen when they asked; the
  decision model settling the optional questions is no early finish).
- A session that ends before its questions are done: with `previsit.save_incomplete` on, once the department
  is set and one answer is recorded, it writes what was gathered: the signed template texts (no model call), no
  ICD suggestions, `completion = incomplete` and `stopped_at` (`abandoned` when the patient left, `timeout` when
  the API's retry loop finds it quiet past `ONVIZIT_IDLE_MINUTES`, 10). The block `_onvizit.completion`
  (`{"status": "incomplete", "reason", "screen", "item_id", "minute", "asked", "answered"}`) is in the JSON and
  the card carries its mark. The same session coming back and running to its end writes a `complete` revision.
- Owner decision 221 (2026-12-26): every written visit carries `_onvizit.completion`, whatever the switch:
  `status` `complete`, `ended_early` (stop reason `finish_early`) or `abandoned` (`abandoned`, `timeout`); a
  stopped one also where it stopped (above); and, as machine data only (never rendered as a list for the
  doctor or staff), `presented_unanswered`, `not_reached`, `skipped_by_patient`, `not_asked_by_design` (id
  lists) and `covered_by` (item → the item whose answer covers it). On the doctor's and staff side an item
  without an answer is empty: the staff summary rows, the RED core and the age/sex rows (`value_tr` "", the
  status `not_asked` kept), never "Sorulmadı" and never "no"; «Bilmiyorum» stays an answer. The signed
  "Yanıtlanmadı: …" staff line names only red flags the patient answered «Bilmiyorum»; one skipped, not
  reached or left by a timeout is never listed. The records list carries `completion_status`, shown as its
  own column («Tamamlanma durumu»); the records label of a filled row with an unapproved story is
  «Hikaye onaylanmadı».
  With the switch off, or with nothing gathered, it wrote nothing and its row is `empty` again and free.
- Metrics, with closed label values and no department, code or text (a stopped write counts as
  `onvizit_api_previsit_writes_total{outcome="partial"}`): `onvizit_api_previsit_sessions_total`,
  `onvizit_api_previsit_writes_total`, `onvizit_api_previsit_texts_total`, `onvizit_api_previsit_icd_total`,
  `onvizit_api_previsit_red_total`, `onvizit_api_previsit_story_decisions_total`.

The story read-back (screen `story`). `GET /api/v1/sessions/{id}/story` returns the patient's own story: never
the doctor's note, a code suggestion or the red value. It is spoken through the session's speech route.

<!-- example: story.schema.json -->
```json
{
  "session_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d",
  "language": "tr",
  "story_sha256": "a4c1e09b7d2f4e6a8b0c1d2e3f405162738495a6b7c8d9e0f1a2b3c4d5e6f708",
  "text": "Şikâyetinizi kendi sözlerinizle şöyle anlattınız: göğsümde ağrı var. Şikâyetiniz 3 gün önce başladı.",
  "sentences": [
    {"n": 1, "text": "Şikâyetinizi kendi sözlerinizle şöyle anlattınız: göğsümde ağrı var.", "fact_ids": ["chief_complaint"],
     "words": ["Şikâyetinizi", "kendi", "sözlerinizle", "şöyle", "anlattınız:", "göğsümde", "ağrı", "var."]},
    {"n": 2, "text": "Şikâyetiniz 3 gün önce başladı.", "fact_ids": ["onset_days_count"],
     "words": ["Şikâyetiniz", "3", "gün", "önce", "başladı."]}
  ],
  "decision": null,
  "can_decide": true
}
```

`POST /api/v1/sessions/{id}/story/decision` records what the patient decided and returns the session state.

<!-- example: story-decision-request.schema.json -->
```json
{"decision": "approved", "story_sha256": "a4c1e09b7d2f4e6a8b0c1d2e3f405162738495a6b7c8d9e0f1a2b3c4d5e6f708"}
```

- `story_sha256` is the hash of the story the patient heard. When it is no longer the story, the answer is
  `409 story_changed` and the booth reads the new story back: a story is never approved after it changed.
- "Düzelt" on a sentence corrects one of its `fact_ids` through the existing correction route,
  `PUT /api/v1/sessions/{id}/answers/{item_id}`. The red rules run again (red only ever latches), the note and
  the story are written again, and any earlier decision is void.
- `not_approved` finishes without approving. The row is written either way, with the approval state.
- The decision event holds the decision and the hash, nothing of the text.
- `409 story_not_ready` before the questions are done; `404` for a session that was not started from a lookup.

### 10.7 General map `muayene-2` (signed, owner decision 140)

`content/forms/muayene.yaml` is `muayene-2` (signed 2026-12-22, docs/review/signoff-r31-forms.md): the rules
above, with these changes (a row written with `muayene-1` keeps that version and its rules):

- `_onvizit.history`: `{allergies, medicines, surgeries, smoking, alcohol}`, each one line of the story's
  sentences of its items (`""` when none, and smoking and alcohol always `""` for a child, who is not asked);
  the general form has no field for them. The story keeps them. A
  department form imported on `muayene-2` fills its own history field of one of these topics with the same
  sentences (rule `facts`, `items`); a field for a whole sub-heading keeps rule `section`.
- `4231_LM`: `999` is ticked whenever `4231_LM_D` holds words (`other_value`); a content with words in
  `4231_LM_D` and no `999` is refused (`other_without_option`). The body-map regions the patient tapped
  (RB-59) are read through the map's region table (`regions`): the region's option, or `999` with the region's
  plain name.
- `281008_LS`: `1` Evet for a positive answer, `2` Hayır for "Hiçbiri", empty otherwise.
- `9900_TC`: each answered follow-up question is `Ek soru: <question> <answer>.` under the heading of the fact
  it followed from, else "Eşlik eden belirtiler" (`followups`).
- On import, a general field takes the department page's own option values for the same labels.

## 11 ICD suggestion block

`_onvizit.icd_suggestions`. Parallel ICD-10 and ICD-11 suggestions for the doctor, written to the row in the form
JSON and on the page (section 10.4), never shown to the patient and never in the patient story, a log line, a
metric label or a trace. The form's own diagnosis block stays empty (section 10.3): the field map marks it as the
doctor's, so a suggestion is never placed there.

<!-- example: icd-suggestions.schema.json -->
```json
{
  "status": "ok",
  "kind": "suggestion",
  "tables": {"icd10": "ICD-10 2019", "icd11": "ICD-11 MMS 2024-01"},
  "council": {
    "seats": 3,
    "answered": 3,
    "quorum": 2,
    "run_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0f",
    "tally": [
      {"system": "icd10", "code": "R07.4", "votes": 3, "verified": true},
      {"system": "icd11", "code": "MD30.Z", "votes": 2, "verified": true},
      {"system": "icd10", "code": "I10", "votes": 2, "verified": true}
    ]
  },
  "items": [
    {
      "icd10": {"code": "R07.4", "title": "Göğüs ağrısı, tanımlanmamış"},
      "icd11": {
        "code": "MD30.Z",
        "title": "Göğüs ağrısı, tanımlanmamış",
        "uri": "http://id.who.int/icd/release/11/mms/1069360837"
      },
      "mapped": true,
      "group": "symptom",
      "level": "leaf",
      "side": "",
      "fact_ids": ["main_complaint", "cp_trigger", "cp_radiation"]
    },
    {
      "icd10": {"code": "I10", "title": "Esansiyel (primer) hipertansiyon"},
      "icd11": null,
      "mapped": false,
      "group": "stated_condition",
      "level": "leaf",
      "side": "",
      "fact_ids": ["hypertension"]
    }
  ]
}
```

- `status`: `ok`; `unavailable` (fewer than half the seats answered, or the tables are missing); `disabled`
  (`icd.enabled` is false). For the last two `items` is empty and `tables` and `council` may be absent. There is
  no template fallback: no suggestion is the safe default.
- `kind` is always `suggestion`. The suggestions are in the JSON only: the doctor's hover card (section 10.4) does not show them; the admin panel's record view shows them in its ICD tab.
- `tables`: the edition of each code system the active tables hold. `icd11` is always there; `icd10` is
  absent until an ICD-10 list has been imported (section 11.1), and every item then carries an ICD-11 code
  only, with `mapped: false`.
- `items`: at most `icd.max_suggestions` per code system. An item pairs an ICD-10 and an ICD-11 code when the
  shipped map links them (`mapped: true`); otherwise it carries one code and the other is null.
- `icd11.uri` is the WHO URI of the code. The WHO licence (CC BY-ND 3.0 IGO, section 1.2.3) asks for code,
  title and URI together wherever an ICD-11 code is stored or sent, so an ICD-11 code without a URI is never
  stored. Where ICD-11 content is shown, the page carries the citation "International Classification of
  Diseases, Eleventh Revision (ICD-11), World Health Organization (WHO) 2019, https://icd.who.int/browse11.
  Licensed under CC BY-ND 3.0 IGO." and a link to the licence; no WHO emblem.
- `group`: `symptom` (sign and symptom codes for this visit) or `stated_condition` (a condition the patient
  said they have). A stated past condition is never offered as this visit's diagnosis.
- `level`: `leaf`, or `category` when only the less specific code reached quorum.
- `side`: `""`, `Sağ`, `Sol` or `Bilateral`. Filled only when the code needs a side and the answers give one; a
  code that needs a side with none known is dropped.
- `title` always comes from the shipped table, never from the model. A code that is not in the table, or whose
  model title does not match the table title, is dropped and never repaired.
- `fact_ids` are confirmed facts of this visit, at least one. Nothing from the previous-visit context alone, and
  no suggestion when fewer than three confirmed complaint facts exist.
- `council.tally` is for audit only. No confidence, score or band is stored for display: the order of `items` is
  the rank (symptom codes first, then by the seats that agreed).
- The booth sends the lane the confirmed facts of the doctor's note. A fact's role follows the topic the signed
  pack files it under: the complaint, its course and the accompanying symptoms are complaint facts; a past or
  chronic illness the patient said they have is a stated condition; medicines, allergies, family history, habits
  and who the patient is support no code. A "don't know" is not sent; a "no" is sent as denied.
- A block that breaks this section is refused at the write (`bad_icd`); one that arrives broken from the lane is
  stored as `unavailable`.
- The example codes and titles illustrate the shape; real values come from the tables the owner supplies.

To accept a suggestion the doctor's side adds a form row with the ICD-10 code, type `F` (Ön tanı), the side when
given, and appends `"<code>, "` to `hdnPatientDiagnosisCode`. The form refuses a row without an ICD-10 code, so
an item whose `icd10` is null cannot become a row until the doctor picks a counterpart.

### 11.1 Code tables: import, versions, activation

The tables the suggestions are checked against are imported from the admin panel (page "ICD tabloları";
operator guide: `docs/ops/icd-import.md`). A table set has three parts: the ICD-10 list, the ICD-11 list and
the ICD-10 to ICD-11 map. An upload replaces one part of an existing version and gives a new version, which is
not in use until it is activated. The built-in version (`builtin`) is the WHO ICD-11 list with Turkish titles
that travels with the bundle: ICD-11 only, in use on a fresh install, never deleted.

| Method and path | Body | Result |
| --- | --- | --- |
| `GET /admin/v1/icd` | none | `{active, active_manifest_sha256, versions: [...], enabled, settings_version, inference: {reachable, in_sync, can_enable, status}, limits, supplier_roles, encodings, columns, who: {citation, licence_url, map_url, map_sha256}}` |
| `POST /admin/v1/icd/icd10` | multipart: `file`, `columns`, `edition`, `encoding?`, `base?`, `publisher`, `release`, `licence`, `supplied_by` | `201` the new version; `413 file_too_large`, `422 icd_source_refused` (with `reason`), `422 icd_form_invalid`, `404 icd_version_not_found`, `409 icd_too_many_versions` |
| `POST /admin/v1/icd/icd11` | multipart as above; `columns` and `edition` only for a list that is not a WHO release | the same |
| `POST /admin/v1/icd/map` | multipart as above, without `edition`; `columns` only for a list that is not WHO's `mapping.zip` | the same |
| `POST /admin/v1/icd/map/fetch` | `{base?}` | `201` the new version; `502 icd_fetch_failed` (WHO not reachable), `422 icd_source_refused` (another sha256) |
| `POST /admin/v1/icd/versions/{id}/activate` | none | `{active, previous, enabled_switched_off}`; `404 icd_version_not_found` |
| `POST /admin/v1/icd/rollback` | none | the same; `409 icd_nothing_to_roll_back` |
| `DELETE /admin/v1/icd/versions/{id}` | none | `204`; `409 icd_version_active`, `409 icd_builtin_version` |
| `POST /admin/v1/icd/self-check` | none | `{self_check: {state, code}, inference}`; `502 inference_unreachable` |
| `GET /internal/icd/active` | none (internal token of the inference service or the metrics service) | `{version_id, manifest_sha256, files: [{name, sha256, bytes}]}`; `version_id` null when there is no table set |
| `GET /internal/icd/files/{version_id}/{name}` | none (internal token of the inference service) | the file; `404` |

- Reading needs a signed-in admin; every change needs the role `platform_operator`, the panel's origin and the
  session's CSRF header, and is one audit row (`icd.import`, `icd.activate`, `icd.rollback`, `icd.delete`,
  `icd.self_check`) with counts, hashes and the source statement. No code title and no file content is logged.
- A version: `{id, builtin, state: "active" | "ready", created_at, created_by, base, changed: "icd10" | "icd11" |
  "map", manifest_sha256, synthetic, editions, rows, map: {pairs, links, icd10_codes, icd10_codes_with_a_link,
  coverage, icd10_not_in_list, icd11_not_in_list} | null, needs_side, parts}`. `parts.<kind>` carries the
  edition, the source statement (`publisher`, `release`, `licence`, `supplied_by`), the import counts and the
  sha256 of the uploaded file. `supplied_by` is a role from `supplier_roles`, never a person.
- `columns` maps our names to the column names of the uploaded file, as a JSON object: `code`, `title_tr`,
  `title_en` for ICD-10; also `uri` and `chapter` for a plain ICD-11 list; `icd10`, `icd11` for a plain map.
- Limits: 64 MiB per file, 400,000 rows per list, 20 versions. Accepted: xlsx, csv, tsv, txt, and a zip that
  holds one of them. Refused: any other type, a workbook with macros or a document type declaration, an
  encrypted zip or one that unpacks out of proportion, a title that begins like a formula. A formula cell reads
  as empty; nothing is evaluated. The upload's own file name is never used.
- An ICD-11 code without a WHO URI is refused at import, and tables that are not test data do not load without
  a URI for every ICD-11 code.
- `base` names the version the other parts are taken from: the newest version when left out.
- Activating another version switches `icd.enabled` off (`enabled_switched_off: true`), because the self-check
  belongs to one set of tables. `PUT /admin/v1/settings/icd.enabled` with `true` is refused with
  `409 icd_not_ready` unless the inference service has the active tables loaded (`in_sync`) and their
  self-check has passed.
- The inference service asks `GET /internal/icd/active` every 15 s and before it answers a status or
  self-check call, fetches a version it does not hold, checks the sha256 of every file and of the manifest,
  loads the tables and only then uses them; no restart. A fetch that fails a check is thrown away and the
  tables in use stay. A service started with a table directory of its own (`ONVIZIT_ICD_TABLES_DIR`) keeps
  that directory and does not fetch. It applies `icd.enabled`, `icd.seats`, `icd.quorum` and
  `icd.max_suggestions` from the settings pull.

## 12 Admin sign-in and accounts

There are two panels only, the booth and the admin panel, and no identity server: the admin panel signs in
against local accounts in PostgreSQL (`admin_users`, `admin_sessions`, migration `0009`). The routes exist only
in the on-prem profile. The panel's static export asks `GET /admin/v1/auth/info` once per page; a well-formed
answer means "sign in here with the form", anything else leaves the console's identity-server flow as it is.

Sign-in and the signed-in account:

| Method and path | Body | Result |
| --- | --- | --- |
| `GET /admin/v1/auth/info` | none, no session | `{scheme, warnings, server_time, totp_clock_offset_s, clock_offset_source, ntp_status, ntp_checked_at}` (the panel warns when the browser's clock differs by more than 60 s; `clock_offset_source` is `none`, `bootstrap` or `ntp`, `ntp_status` is `off`, `pending`, `ok`, `failed` or `out_of_range`) |
| `POST /admin/v1/auth/clock-probe` | `{token, browser_time_ms}`, no session | `204`; once per token of `onvizitctl auth clock-offset --from-browser`, which shows root the measured offset and applies nothing without a typed `yes`; `404 probe_unknown` |
| `POST /admin/v1/auth/login` | `{username, password, code?}` | `{status, csrf_token}` and the session cookie; `401 invalid_credentials`, `429 too_many_attempts` with `Retry-After` |
| `POST /admin/v1/auth/first-login/begin` | none (session opened with a one-time password) | `{totp_secret, otpauth_uri}` |
| `POST /admin/v1/auth/first-login/complete` | `{new_password, code}` | `{status: "ok", csrf_token}` and a new cookie; `422 weak_password`, `409 first_login_not_begun` |
| `GET /admin/v1/auth/session` | none | `{sub, username, roles, status, csrf_token, idle_expires_at, expires_at, idle_timeout_s, expires_in_s, two_person_approval, scheme, warnings}` |
| `POST /admin/v1/auth/logout` | none | `204`, cookie cleared |
| `POST /admin/v1/auth/password` | `{current_password, code, new_password}` | `{status, csrf_token}` and a new cookie, every other session of the account ended; `403 reauth_failed`, `422 weak_password` |
| `POST /admin/v1/auth/totp/begin` | `{current_password, code}` | `{totp_secret, otpauth_uri}`; the old secret stays in force |
| `POST /admin/v1/auth/totp/complete` | `{code}` (from the new secret) | `{status, csrf_token}` and a new cookie; `409 code_change_not_begun`, `403 reauth_failed` |

Rules:

- `status` is `ok`, or `password_change_required` for a session opened with a one-time password; that session
  can do nothing but the two first-login steps.
- A wrong password, a wrong or used code, an unknown, closed or locked account all get `401 invalid_credentials`.
  Five failures of one source address for one username hold that pair back for 15 minutes; ten failures in a
  row lock the account for 15 minutes. A wrong password or code on `/auth/password` or `/auth/totp/*` counts
  the same way and is `403 reauth_failed`, not `401`, because the session is still good.
- The cookie is `__Host-onvizit_admin; Secure; HttpOnly; SameSite=Strict; Path=/` over HTTPS. Over plain HTTP,
  which is allowed on a trusted network only, it is `onvizit_admin` with the same attributes but no `Secure`
  and no `__Host-` prefix (a browser drops a `__Host-` cookie that is not `Secure`), and `warnings` carries
  `plain_http`, which the panel shows on every page, the sign-in page included. No token is ever returned for
  the page to keep: `csrf_token` is derived from the cookie and is useless without it.
- Every request that is not a `GET` needs `Origin` equal to the address the panel was opened on (the gateway
  states it in `X-Forwarded-Host`) and, with a session, `X-CSRF: <csrf_token>`: `403 origin_mismatch`,
  `403 csrf_failed`.
- A session ends after `idle_timeout_s` without a request and after `expires_in_s` in any case. The panel
  leaves for the sign-in page at that moment by itself and never polls to stay signed in.

Accounts (`platform_operator` changes, `auditor` reads, every other role gets `403 forbidden`):

| Method and path | Body | Result |
| --- | --- | --- |
| `GET /admin/v1/accounts` | none | `{accounts: [{id, username, roles, status, code_enrolled, locked_until, one_time_password_expires_at, last_login_at, created_at, open_sessions}], pending, roles, two_person_approval}` |
| `POST /admin/v1/accounts` | `{username, roles}` | `201 {status: "applied", account, one_time_password, one_time_password_expires_at}`; `422 invalid_username`, `422 invalid_role`, `409 username_taken` |
| `POST /admin/v1/accounts/{id}/reset` | none | as above with `200`: new one-time password, code secret dropped, sessions ended |
| `POST /admin/v1/accounts/{id}/lock` | none | `{status, account}`: the account is closed and its sessions end |
| `POST /admin/v1/accounts/{id}/unlock` | none | `{status, account}`: reopened, and a lock from failed sign-ins cleared |
| `PUT /admin/v1/accounts/{id}/roles` | `{roles}` | `{status, account}`; holds for open sessions at once |
| `POST /admin/v1/accounts/{id}/sessions/revoke` | none | `{revoked}`; for the caller's own account (any role) the session in use is kept |
| `POST /admin/v1/accounts/approvals/{action_id}/approve` | none | the result of the change, with `action` |
| `POST /admin/v1/accounts/approvals/{action_id}/reject` | none | `{status: "rejected", action}` |

- Account `status` is `active`, `first_login`, `first_login_expired`, `locked` (failed sign-ins) or `closed`.
- The very first account is made on the pod by `onvizit-admin create-first-admin`; there is no open web form.
- A one-time password is returned once, to the admin whose request applied the change, and is stored hashed.
- Nobody closes or changes the roles of their own account (`409 self_action_refused`), and the last open
  `platform_operator` account cannot be closed or lose the role (`409 last_operator`).
- Two-person approval (`ONVIZIT_TWO_PERSON_APPROVAL`, off by default on the pod): add, reset, close, reopen
  and role changes answer `202 {status: "pending_approval", action}` and are applied when a different account
  with a different authenticator approves within 60 minutes (`403 four_eyes_same_user`,
  `403 four_eyes_same_authenticator`); the rules above are checked again at that moment. Ending sessions is
  never held back.
- Every change is one row of the admin audit stream with the acting account's id and the target's id; no
  username, password, code or secret is logged or audited.

Pre-visit rows, read-only (owner decision 82: check what was written to the database). `platform_operator`,
`records_viewer` and `auditor` read; every other role gets `403 forbidden` (`401` signed out). The routes are
mounted in the on-prem profile only. There is no route that changes, removes, exports or downloads a row: the
rows still reach the doctor's side only through the owner's own SQL.

| Method and path | Body | Result |
| --- | --- | --- |
| `GET /admin/v1/previsit` | query: `day` (one visit date, `YYYY-MM-DD`), `from`, `to` (visit date range), `department` (code), `red` (`true`/`false`), `status` (`empty`, `in_progress`, `filled`), `limit` (1-100, default 25), `offset` | `{items: [{id, visit_date, department, department_code, status, red, revision, updated_at, story_approved, icd_present, tc_masked, initials, erased}], total, limit, offset, departments: [{code, name}], statuses}`, newest visit first; `day` is the same as `from` and `to` both set to that date (`422 invalid_filter` when they disagree) |
| `GET /admin/v1/previsit/{id}` | none | the list fields and `appointment_time, created_at, written_at, content_json, html, patient_story, patient_story_approved_at, red_detail: {value, at, rule_ids}, icd, structure: {complete, missing, unknown}, checks: [{check, ok, problems}], revisions: [{revision, change_kind, changed_parts, written_at, red, content_sha256}]` (the latest revision; the revision list without content); `404 record_not_found` |
| `GET /admin/v1/previsit/{id}/revisions/{n}` | none | one stored revision whole: `{id, revision, change_kind, changed_parts, written_at, red, content_sha256, content_json, html, patient_story}`; `404 record_not_found` for an unknown row or revision |
| `POST /admin/v1/previsit/{id}/reveal` | none | `{id, tc, first_name, last_name}` of that row only; `410 record_erased`, `429 too_many_reveals` with `Retry-After` |

<!-- example: admin-previsit-list.schema.json -->
```json
{
  "items": [
    {
      "id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e",
      "visit_date": "2026-12-21",
      "department": "Dahiliye",
      "department_code": "dahiliye",
      "status": "filled",
      "red": true,
      "clinicalSeverity": "red",
      "revision": 3,
      "updated_at": "2026-12-21T06:58:31Z",
      "story_approved": true,
      "icd_present": true,
      "completion_status": "complete",
      "tc_masked": "*********46",
      "initials": "A. Y.",
      "erased": false,
      "test": false
    }
  ],
  "total": 1,
  "limit": 25,
  "offset": 0,
  "departments": [{"code": "dahiliye", "name": "Dahiliye"}],
  "statuses": ["empty", "in_progress", "filled"]
}
```

- The list and the opened row carry the TC number as `*` and its last two digits (`tc_masked`) and the name as
  initials; an erased row (`erased: true`) carries neither. The full TC and name come only from `reveal`,
  ten times per account in ten minutes (counted in the API's memory). The appointment id and `identifiers`
  are never in an answer.
- `content_json` is returned as stored and is read defensively: a block that is missing (for example
  `_onvizit.icd_suggestions` from a booth that does not write it yet) is `null` or absent, never an error.
  `icd` is `_onvizit.icd_suggestions`; `icd_present` is true when it has items or the form's diagnosis rows
  are filled. `completion_status` (owner decision 221) is the written row's completion status (`complete`,
  `ended_early`, `abandoned`), `null` while nothing is written. `red_detail.rule_ids` are the `rule_id`s of
  `_onvizit.red.sources`. `structure` names the
  required top-level parts and `_onvizit` blocks of `previsit-content.schema.json` that are missing, and
  unexpected top-level keys; it is not a full schema validation and carries no value.
- `checks` runs again, on what is stored now, what the write path (section 10.6) checks before a write. Each
  entry is `{check, ok, problems}`, problems as codes and field paths, never values. A row that is empty, in
  progress or erased has the `history` check only.

| `check` | Fails when |
| --- | --- |
| `history` | The revisions have a gap, a revision's digest is not its content, or the row is not its last revision (`<revision>:sequence`, `content_sha256`, `head`, `red`, `erased`). |
| `form_json` | The form JSON breaks its signed map or the `_onvizit` block (the problem codes of section 10.3, as `code:path`), or the map it names is not loaded (`form_map_unknown`). |
| `page` | The page does not carry the hash of this content (`page_not_of_content`). |
| `red` | `_onvizit.red.value` is not the `red` column (`red_column_differs`). |
| `story` | The approval in the content and `patient_story_approved_at` disagree (`approval_differs`, `approved_at_differs`), or there is no story (`no_story`). |
| `icd` | Present only when the row holds a suggestion block; fails as the write would (`bad_icd`). |

- Every list, open, revision and reveal is one admin audit row (`previsit.listed`, `previsit.opened`,
  `previsit.revision_opened`, `previsit.identity_revealed`) with the account's id and roles, the row id and,
  for a list, the filters and the count; never content, TC or name. Nothing of a row is logged or counted in a
  metric (metrics carry the route template only). Every answer has `Cache-Control: no-store`.
- The panel shows the stored HTML in an `iframe` with `sandbox=""` and `srcdoc`, with its own
  Content-Security-Policy (`default-src 'none'; style-src 'unsafe-inline'; img-src data:`) as the first
  element of its head. The panel's page policy also applies to that frame, so the page's own `<style>` block
  is not applied there; its text and structure are shown as stored, and the source is shown beside it.

Operator steps: `docs/ops/admin-sign-in.md`.

## 13 Previous-visit context questions

Owner decision 73: when the row carries a previous-visit context, the booth asks patient-specific questions
from it and writes the answers back. With no context (`NULL`, `{}`, or nothing askable in it) nothing of this
section happens: no model call, no row, no change to the interview or to `content_json`.

### 13.1 What is asked

| Kind | Asked about | Wording |
| --- | --- | --- |
| `medicine_still_used` | A medicine the signed lexicon reads by its exact name in the context | Always the fixed frame with the name as written. No model. |
| `past_condition_relation` | A condition the signed lexicon reads in the context | The fixed frame with the words as written, or a model wording that passed the gate. When the patient says it is still there, one more question asks how it relates to today's complaint; the answer is kept in the patient's own words only. |
| `followup_on_mention` | Something else noted in the context, pointed at by the model | The same. |

The text all offsets refer to is the context flattened in a fixed order: `known.medicines`, `known.conditions`,
each `visits[].note`, `free_text`, one entry per line. Allergies and vulnerability codes are not asked from here.

The lane (`POST /internal/context-questions` on the inference service) is a background call: nobody waits for
it. The model sees the context with the lookup identifiers removed, today's department, the opening complaint
and the signed topic labels. It answers with a kind, a verbatim quote and optionally a wording. The medicine
path and the condition path need no model and still work when the model is off, late or down.

The deterministic gate runs in the lane and again in the API on the context as stored. A question passes only
when all of this holds:

- its span is found verbatim in the context, on word boundaries, inside one sentence, at most 80 characters and
  8 words, and holds no removed identifier;
- the sentence of the span is Turkish, speaks of the patient and not of a relative, carries no instruction to
  a reader or a system ("şunu sor", "talimat", "yoksay" and the like), no advice or urgency word and no
  second-person form; for a medicine or a condition it also does not deny, stop or replace what it names and
  is not about an allergy or a side effect;
- a medicine question is exactly the fixed frame, on a span that is exactly a lexicon medicine name; a medicine
  never appears in a question of another kind;
- a model wording is one question of at most 200 characters that holds the span verbatim and otherwise only
  words of the fixed frames and the signed word list: so no advice, no diagnosis word, no number and no other
  entity than the span can be in it. It must also pass the grounding check of the note and story lanes. A
  wording that fails is replaced by the fixed frame; a span that fails is dropped;
- what the patient already told today is not asked again.

The session language must be Turkish; in any other language nothing is asked. The fixed frames, the "why" line,
the word list and the record lines are new clinical wording (owner decision 80 signed only the lines that
existed on 2026-12-19). They are drafted in `packages/protocols/tests/fixtures/context_questions_tr.draft.yaml`
and listed in `docs/review/context-questions-phrases-draft-2026-12-19.md`, pending clinician sign-off. The
signed copy goes to `content/phrases/context_questions_tr.yaml` with `status: signed`. A draft is used only by a
`test` or `dev` install, never where patients are: a `staging` or `production` install with no signed file asks
no context question at all.

### 13.2 When and how it is asked

`POST /api/v1/sessions/{id}/context-questions/prepare` (202, no body) is called by the booth once the opening
complaint is known; planning runs in the background. `GET /api/v1/sessions/{id}/context-questions/next` returns
the question to ask now, or none with a reason:

<!-- example: context-question-next.schema.json -->
```json
{
  "question": {
    "id": "cq-1",
    "kind": "medicine_still_used",
    "step": "status",
    "answer_type": "yes_no",
    "choices": ["yes", "no", "unknown"],
    "skippable": true,
    "state": "asked",
    "speaker": "vela",
    "origin": "previous_context",
    "colleague": {"mode": "voice_only", "name": "Vida"},
    "handover": {
      "id": "cq-handover",
      "source": "signed",
      "text": "Meslektaşımın size bir sorusu var.",
      "audio": {"kind": "live", "url": "/api/v1/sessions/0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d/tts"},
      "mascot": {"state": "speaking", "video_url": null},
      "interruptible": true,
      "speaker": "viva",
      "origin": "settings"
    },
    "utterance": {
      "id": "cq-1",
      "source": "followup",
      "text": "ramipril kullanmaya devam ediyor musunuz?",
      "audio": {"kind": "live", "url": "/api/v1/sessions/0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d/tts"},
      "mascot": {"state": "checking_notes", "video_url": null},
      "interruptible": true,
      "speaker": "vela",
      "origin": "previous_context"
    },
    "return": {
      "id": "cq-return",
      "source": "signed",
      "text": "Teşekkürler, not aldım. Devam edelim.",
      "audio": {"kind": "live", "url": "/api/v1/sessions/0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d/tts"},
      "mascot": {"state": "speaking", "video_url": null},
      "interruptible": true,
      "speaker": "viva",
      "origin": "settings"
    }
  },
  "reason": null,
  "remaining": 2
}
```

- The host speaks `handover`, Vela (off screen, on-prem voice; owner decisions 103, 104) asks `utterance`, the
  patient answers, the host speaks `return`. The model phrased the question, so it is never the host's or the
  colleague's: `speaker` is `vela`. With `colleague.mode = off` there is no hand-over: `handover` and `return`
  are null and Vela still asks.
  `audio.url` is the session's speech endpoint: the booth posts the line's text to it.
- Order: never during the red handling (the RED core and its closing screen), never before an open red-flag
  question or an open core (T0, T1) question of the department, and only in the question phase or right after
  its last question, before the patient approves the summary. By owner decision 1 a red finding only latches
  the red column, so a red session that goes on with the interview gets these questions after its own. `reason` then says why (`red`, `red_core`, `red_flag_open`,
  `core_open`, `not_interviewing`); the booth asks again after the next answer.
- Every medicine question comes first, in the order of the context; the rest follows by how closely it matches
  today's department and complaint. `count_budget` and `time_budget` end the questions; what was not asked is
  recorded as not asked.
- A question that is on screen is returned again unchanged.

`POST /api/v1/sessions/{id}/context-questions/{question_id}` with `{"action": ...}`:

| `action` | Body | Effect |
| --- | --- | --- |
| `answer` | `choice`: `yes`, `no` or `unknown` | A tap is the patient's own confirmation: the answer is confirmed. |
| `answer` | `text`: typed or spoken words | The words are read into a closed status and kept verbatim; the response carries `needs_confirmation: true` and the reading to show back. Nothing counts yet. |
| `confirm` / `reject` | none | Confirms the reading shown back, or discards it and returns to the question. |
| `skip` | none | The patient may skip any of these questions. |
| `why` | none | "Why are you asking me this?" (also recognised in `text`): the response carries the fixed `why` line, and the question stays. A second "why" records the question as declined. |

Errors: `404 context_question_not_found`, `409 context_question_state` (the question is not on screen, or the
context changed under it).

### 13.3 What is written

Only confirmed answers. `_onvizit.context_followups`:

| Key | Meaning |
| --- | --- |
| `medicines` | One entry per medicine read in the context: `still_used`, `stopped`, `changed` (the patient's words in `said`), `unknown`, or `not_asked`. |
| `conditions` | Confirmed only: `ongoing`, `resolved`, `unknown` or `said`, with `relation_said`, the patient's own words about today's complaint. Never an inference. |
| `mentions` | Confirmed only: `change_reported`, `no_change`, `unknown` or `said`. |
| `open` | The answers to the open questions of `context.disclosure = open`. |
| `audit` | Per question: the span by offsets and hash, the hash of the question text, how it was worded, where it ended. No text. |
| `mode`, `disclosure`, `context_sha256`, `version` | The settings in force, the hash of the flattened context and the validator version. |

The confirmed answers are also added to the fact sheet of the note and story lanes as facts of the
template-only class `previous_context`, each with its fixed record line, so the doctor's note and the patient
story state them through the existing grounding path and a model never words them. The form has no field for
them; they read under "İlaçlar" and "Özgeçmiş" in `9900_TC`. They never set or clear red.

`context_question` holds the questions and answers of a session on the pod (migration `0013_context_questions`)
and is deleted with its row by the erasure procedure. Audit rows (`context.questions_planned`,
`context.question_asked`, `context.question_answered`), metrics and logs carry offsets, hashes, codes and
counts only.

### 13.4 Privacy

A question that names a medicine or a condition tells whoever is in the booth that the hospital's record holds
it. Identity at the screen is the TC number only (owner decision 9). The owner's decision 74 settles this for
the hospital: the booth door is locked and a member of staff verifies who enters, so naming record items in the
booth is accepted and the defaults are `context.questions_mode = all` and `context.disclosure = named`. The
two settings stay: a site without that control at the door sets `context.disclosure = open` (the questions name
nothing: "Daha önce kullandığınız ilaçlarda değişiklik oldu mu?") or `context.questions_mode = off`. The context
text itself is never shown on the screen, in any mode.

## 14 Question catalogue

The admin panel's page "Sorular" (owner decision 72): for every department its questions, each wording in every
offered language, the voice clip and the video of each wording, and the follow-ups. On-prem profile only: in the
cloud profile none of these routes, tables or behaviours exist.

### 14.1 Signed wording and overlays

- The signed packs are read and never written. Ids, rule logic, red-flag marks, thresholds, option codes and
  the pack hash cannot be changed from the panel.
- A wording typed in the panel is a **draft** (`question_overlay_draft`): the pack item key, department,
  language, the hash of the signed text it replaces, the new text and its hash, the author's role and the time.
  A draft is never shown or spoken to a patient and is never loaded into the engine.
- A draft becomes active only through an approval by an account holding the role `clinical_approver`. The
  approver names the hash of the text they read; the approval is one row of `question_overlay_signoff`
  (write-once: the database refuses UPDATE, DELETE and TRUNCATE) with the exact text, its hash, the hash of the
  signed text it replaces, the clip key of the new text, both roles and the time. With two-person approval on,
  the author of a draft cannot approve it.
- A **rollback** to the signed pack text is one action and one more write-once row. The active wording of a
  text is its last sign-off row when that row is an approval.
- The engine reads approved overlays through one seam: `PackRegistry.localized()` applies
  `onvizit_protocols.overlay.apply_overlays` to the signed texts of the department and language. An overlay can
  replace these wordings and nothing else: the question text, help, why, plain wording, relative's wording,
  conditional wordings, option labels and the clarify text. RED scripts, triage texts, labels, units and titles
  are not editable. An overlay whose signed text has changed since (the pack was re-signed) no longer applies.
- How an answer is read (the reader's evidence words) always uses the signed texts. An approved option label is
  also the wording the summary and the doctor note show for that answer; codes and form fields do not change.
- The clip key of an overlaid text is the hash of the new text. A clip rendered for other wording is never
  played for it: until a clip for the new text is rendered on the pod the line is spoken through live speech.

Overlay key grammar (the clip key of the wording): `item:<id>:text`, `item:<id>:help`, `item:<id>:why`,
`item:<id>:simple`, `item:<id>:proxy`, `item:<id>:variant:<n>`, `item:<id>:option:<code>`, `clarify:<id>`.
Text form rules: one line, 1 to 600 characters, at most one question mark, no markup and no placeholder.

One wording as the item detail returns it:

<!-- example: catalogue-text.schema.json -->
```json
{
  "key": "item:onset:text",
  "field": "text",
  "part": "",
  "signed_text": "Şikâyetiniz ne zaman başladı?",
  "signed_sha256": "5f0c3a1b9d2e4f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8",
  "text": "Şikâyetiniz ilk olarak ne zaman başladı?",
  "text_sha256": "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f809",
  "state": "overlay",
  "draft": null,
  "signoff": {
    "action": "approve",
    "approver_role": "clinical_approver",
    "author_role": "content_author",
    "decided_at": "2026-12-19T09:30:00Z",
    "signed_text_sha256": "5f0c3a1b9d2e4f60718293a4b5c6d7e8f90a1b2c3d4e5f60718293a4b5c6d7e8",
    "text_sha256": "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f809",
    "clip_sha256": "3f9a1c0de2b44a7f8c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3"
  },
  "voice": {"state": "stale", "clip_sha256": "3f9a1c0de2b44a7f8c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3"},
  "video": {
    "state": "plate",
    "plate": "speaking.neutral",
    "eligible": true,
    "clip_sha256": "3f9a1c0de2b44a7f8c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3"
  }
}
```

- `voice.state`: `ready` (a clip for the active text exists: `source` is `shipped` or `regenerated`, with
  provider, fingerprint, size, length when known and render time), `stale` (only audio of other wording of this
  text exists) or `missing`.
- `video.state`: `lip_sync` (a lip-synced video of the active text exists) or `plate` (the generic speaking
  plate of the line's expression is used; `eligible` is false for an option label, which never gets a video).

### 14.2 Follow-ups

- Signed: every pack trigger an answer to the question can fire, with its condition, the modules it opens and
  the questions those open. Structure is read-only; the wording of each opened question is its own entry.
- Live: whether the model may phrase a follow-up after this question (`followup.enabled` and the question not
  in `followup.blocked_items`). `recent` lists the follow-ups actually asked, wording only; no record of them is
  kept in this build, so the list is empty and `records_available` is false.

### 14.3 Media

- Providers sit behind adapters with closed results. Voice: the cloud provider when its key is connected, else
  the on-prem endpoint of `tts.url`. Video: the cloud provider when connected, else the on-prem endpoint of
  `mascot.generator_url`, else **voice only** (owner decision 53), which is the baseline and never an error for
  the patient. The speech service reads both addresses when it starts, as it does `tts.url`.
- The video adapters speak one small HTTP interface of our own (`services/inference` module
  `mascot/http_generator.py`): submit the silent plate and the approved clip, poll, download. A generator never
  gets text. The cloud video provider NEEDS THE VENDOR'S API DETAILS: it has no address configured and stays
  disabled until they are supplied.
- A regeneration is asked in two steps. `quote` calls no provider and answers what would be sent (characters
  for voice, items for video), to which provider, whether it is paid, the day's cap, and a confirm token.
  `regenerate` needs that token: it works once, for the admin who asked, for ten minutes, while the same
  provider is still selected and the cap still has room.
- A job runs in the background: `queued`, `running`, `done`, `failed` with one closed reason. Each item is
  rendered from the wording that is active when the job reaches it, and only when that wording still has the
  quoted hash (`text_changed` otherwise). Media is keyed by the hash of its text, so it is active exactly while
  that text is the active text. A job the service left unfinished at a restart is marked `failed`,
  `interrupted`.
- A video is made from the stored clip of the same text and passes the checks of the offline build (length
  equal to the voice line plus the rest pose, no sound track of the generator's own) before it is indexed.
- Every regeneration is one `admin_audit.v1` row: role, job id, kind, provider, counts and the keys and hashes
  of the items. No wording, no key.

<!-- example: media-quote.schema.json -->
```json
{
  "kind": "voice",
  "provider": "cloud",
  "paid": true,
  "item_count": 3,
  "characters": 142,
  "cap": {"limit": 5000, "used": 380, "remaining": 4620},
  "within_cap": true,
  "confirm_token": "example-confirm-token-000000000000000000000",
  "expires_at": "2026-12-19T09:40:00Z",
  "credits": null,
  "vela_lines": {"count": 0, "keys": []}
}
```

<!-- example: media-job.schema.json -->
```json
{
  "id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d",
  "kind": "voice",
  "provider": "cloud",
  "paid": true,
  "status": "done",
  "failure_reason": null,
  "item_count": 2,
  "done_count": 1,
  "failed_count": 1,
  "characters": 71,
  "requested_role": "content_author",
  "created_at": "2026-12-19T09:31:00Z",
  "started_at": "2026-12-19T09:31:00Z",
  "finished_at": "2026-12-19T09:31:04Z",
  "items": [
    {
      "department": "kardiyoloji",
      "language": "tr",
      "key": "item:onset:text",
      "clip_sha256": "3f9a1c0de2b44a7f8c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3",
      "status": "done",
      "reason": null
    },
    {
      "department": "kardiyoloji",
      "language": "tr",
      "key": "item:onset:help",
      "clip_sha256": "7b1d2e3f405162738495a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091",
      "status": "failed",
      "reason": "quota"
    }
  ]
}
```

Closed reasons: `provider_unavailable`, `text_changed`, `unreachable`, `timeout`, `quota`, `rejected`,
`bad_response`, `language_unavailable`, `no_voice_clip`, `no_plate`, `qc_failed`, `interrupted`, `internal`.

### 14.4 Admin API

Session, origin and CSRF checks are those of the other `/admin/v1` routes. Reading is open to every signed-in
admin.

| Method and path | Role | Body | Result |
| --- | --- | --- | --- |
| `GET /admin/v1/catalogue/departments` | any | none | `{departments: [{code, name, questions, drafts_pending, overlays}], languages, filters}` |
| `GET /admin/v1/catalogue/departments/{code}/questions?language=&q=&only=` | any | none | `{department, language, languages, items: [row]}`; `only` is `stale_media`, `drafts_pending` or `no_video`; `404 unknown_department`, `422 language_unavailable` |
| `GET /admin/v1/catalogue/departments/{code}/questions/{item_id}?language=` | any | none | `{department, language, languages, item, texts: [wording], followups: {signed, live}}`; `404 unknown_item` |
| `PUT /admin/v1/catalogue/drafts` | `content_author`, `platform_operator` | `{department, language, key, text, base_sha256}` | `{id, text_sha256, status}`; `404 unknown_text`, `409 signed_text_changed`, `422 invalid_text` (with `reason`), `422 no_change` |
| `DELETE /admin/v1/catalogue/drafts/{id}` | `content_author`, `platform_operator`, `clinical_approver` | none | `204`; `404 unknown_draft` |
| `POST /admin/v1/catalogue/drafts/{id}/approve` | `clinical_approver` | `{text_sha256}` | `{signoff_id, text_sha256, clip_sha256}`; `409 draft_changed`, `409 signed_text_changed`, `403 second_person_required` |
| `POST /admin/v1/catalogue/rollback` | `clinical_approver` | `{department, language, key}` | `{signoff_id, signed_text_sha256}`; `409 no_overlay` |
| `PUT /admin/v1/catalogue/followups` | `clinical_approver`, `platform_operator` | `{department, item_id, allowed}` | `{department, item_id, allowed}` (a change of `followup.blocked_items`) |
| `GET /admin/v1/catalogue/media/providers` | any | none | `{reachable, voice, video}`, each `{choice, selected, cloud: {connected}, on_prem: {configured}, cap}`; presence only |
| `POST /admin/v1/catalogue/media/quote` | `content_author`, `platform_operator` | `{kind, department, language, keys?, stale_only?}` | quote; `409 provider_unavailable` (with `mode`), `422 scope_required`, `422 nothing_to_render`, `422 too_many_items` |
| `POST /admin/v1/catalogue/media/regenerate` | `content_author`, `platform_operator` | `{confirm_token}` | `202` job; `404 quote_not_found`, `409 quote_used`, `409 quote_outdated`, `409 daily_cap_reached`, `410 quote_expired` |
| `GET /admin/v1/catalogue/media/jobs` | any | none | `{jobs: [job]}`, the last 50 |
| `GET /admin/v1/catalogue/media/jobs/{id}` | any | none | job; `404 unknown_job` |
| `GET /admin/v1/catalogue/media/file/{kind}/{clip_sha256}` | any | none | the clip (`audio/mpeg`) or video (`video/mp4`) for the panel's player; `404 no_media` |

Without a real pack registry every route answers `503 catalogue_unavailable`. Audit actions:
`catalogue.draft_saved`, `catalogue.draft_discarded`, `catalogue.approved`, `catalogue.rolled_back`,
`catalogue.media_regenerate`; rows carry ids, roles and hashes only.

Speech service routes the API calls (internal token of the API only):

| Method and path | Body | Result |
| --- | --- | --- |
| `GET /internal/media/providers` | none | `{voice: {cloud, on_prem}, video: {cloud, on_prem}}`, booleans |
| `POST /internal/media/render` | `{kind, provider, text, language, expression?}` | always `200`: `{status: "done", clip_sha256, fingerprint, bytes, duration_ms}` or `{status: "failed", reason}` |
| `GET /internal/media/file/{kind}/{sha}` | none | the stored clip or video; `404` |

### 14.5 Tables

| Table | Holds | Mutability |
| --- | --- | --- |
| `question_overlay_draft` | one draft per (department, language, key): signed-text hash, text, text hash, author and role, times | changed and deleted freely |
| `question_overlay_signoff` | approvals and rollbacks: key, action, signed-text hash, text and hashes (approval), roles, time | write-once |
| `media_quote` | hash of the confirm token, kind, provider, paid, item keys and hashes, counts, who asked, expiry, used time | used once |
| `media_job` | kind, provider, paid, status, closed failure reason, items with their outcome, counts, who and role, times | status and progress only |
| `media_asset` | per (kind, clip key): language, provider, fingerprint, size, length, job, render time | replaced by a later render |

No table holds wording other than drafts and approvals, and none holds a secret or anything from a patient.

## 15 Changing this document

- A shape changes here first, with its schema and example in the same change; the code follows.
- Every JSON example carries the comment line naming its schema, and every schema has at least one example.
- No real address, host name, person, TC or secret is written here. Addresses are loopback examples.
- The medical officer reviews changes to sections 4.2, 10, 11 and 14.1; the watchdog reviews sections 3, 5, 8
  and 14.3.

## 16 Conversation traces

The admin panel's **Görüşme izleri** page (`/izler/`, RB-50) shows, for each booth session, an anonymised trace of how the
conversation went: to find the questions that go wrong, in the spirit of an on-prem trace viewer. Migration
`0020_conversation_traces`; `services/api/src/onvizit_api/traces.py` writes, `routes_admin_traces.py` reads.

**No link to the visit.** A trace has a random id. It holds no session id, no pre-visit row id, no TC number,
no name and no appointment. While the session is live, `group_hash` (an HMAC of the session id under a key
derived from the API's code hasher, domain-separated) and `opened_at` find the trace again for the next turn;
both, with the writer's `cursor`, are cleared when the session ends and at the latest 24 hours after the trace
opened (the retention job). From then on nothing leads from a trace to a session. Event times are
milliseconds since the trace opened; the trace keeps its day only. A withdrawal of the health-data consent
deletes the session's trace while it can still be found.

**What an event holds** (`kind`): `screen` (the screen shown), `prompt` (a signed follow prompt of the story),
`question` (item id, wording id = the first 16 hex of the sha256 of the words, the signed words, `speaker`
`viva`/`vida`/`vela`, `source` `pack`/`model`/`closing`), `premise_check` (Vela's check of an earlier yes),
`reply` (the patient's words de-identified, and how they were read: `source`, `intent`, `abstain`, the
candidate values with their confidence, `unread`, `premise_denied`, `needs_check`, `stt_unsure`, `reask`),
`side_question` (a side question or an off-topic remark, de-identified, with the reply's topic and source),
`answer` (what was recorded: the coded value, or de-identified text, and `skipped`, `unsure`, `needs_check`,
`uncertain`; or the facts a story or reply gave, by item id), `red`, `model_call` (lane, which is the lane's
prompt id, `ok`, closed `outcome`, `latency_ms`, the validator's `verdict` `valid`/`invalid`/`accepted`/
`refused`, and the answer's shape: its keys and list sizes, never its text and never a model name) and `end`
(the closing reason).

**De-identification.** Every text the patient said is passed through the cross-border anonymiser (the
patient's own identifiers, name-like words, TC and other long numbers, phone numbers, e-mail and postal
addresses, full dates) and the spoken identity-number mask before it is stored; at most 2000 characters. Never
stored: the TC number, the name, raw audio, text before de-identification. The patient's clinical words are
kept (the PHI canary's `phrase` may be in `conversation_trace_event.data`, nothing else).

**Settings** (section 8): `traces.enabled` (default `true` on the pod; the cloud profile has no runtime
settings and records none), `traces.retention_days` (default `90`; the api's retention loop deletes older
traces hourly, one audit row `traces.expired` per round that deleted any).

**Admin API** (`platform_operator` only; every other role `403`):

| Route | Answer |
| --- | --- |
| `GET /admin/v1/traces` | `{items, total, offset, limit, enabled, retention_days, departments}`; filters `from`, `to` (ISO days), `department`, `red`, `unread`, `reasks`, `premise_denials`, `model_errors` (a flag keeps traces whose count is above zero) |
| `GET /admin/v1/traces/summary` | over the same filters: `{traces, red, counts, most_unread, most_reasked, most_premise_denied}` (top 10 item ids) |
| `GET /admin/v1/traces/{id}` | the trace and its `events` in time order; audited `traces.viewed` |
| `POST /admin/v1/traces/export` | the filters in the body; JSON Lines, one trace (`schema: onvizit.conversation_trace.v1`) with its events per line, at most 1000; audited `traces.exported` with the count and the filters |

<!-- sql: ddl -->
```sql
CREATE TABLE conversation_trace (
  id                        uuid        PRIMARY KEY,
  group_hash                char(64)    UNIQUE,
  opened_at                 timestamptz,
  cursor                    jsonb,
  started_on                date        NOT NULL,
  department                varchar(64),
  language                  varchar(8)  NOT NULL DEFAULT 'tr',
  red                       boolean     NOT NULL DEFAULT false,
  closed                    boolean     NOT NULL DEFAULT false,
  end_reason                varchar(32),
  questions                 integer     NOT NULL DEFAULT 0,
  replies                   integer     NOT NULL DEFAULT 0,
  unread                    integer     NOT NULL DEFAULT 0,
  reasks                    integer     NOT NULL DEFAULT 0,
  premise_denials           integer     NOT NULL DEFAULT 0,
  side_questions            integer     NOT NULL DEFAULT 0,
  model_calls               integer     NOT NULL DEFAULT 0,
  model_errors              integer     NOT NULL DEFAULT 0,
  CHECK ((group_hash IS NULL) = (opened_at IS NULL))
);
```

<!-- sql: ddl -->
```sql
CREATE TABLE conversation_trace_event (
  trace_id                  uuid        NOT NULL REFERENCES conversation_trace (id) ON DELETE CASCADE,
  seq                       integer     NOT NULL CHECK (seq > 0),
  kind                      varchar(16) NOT NULL,
  t_ms                      integer     NOT NULL CHECK (t_ms >= 0),
  item_id                   varchar(64),
  wording_id                varchar(64),
  speaker                   varchar(8)  CHECK (speaker IN ('viva', 'vida', 'vela')),
  data                      jsonb       NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY (trace_id, seq)
);
```

`kind` is one of the ten kinds above or `timing` (section 16.1; a check constraint in the migration); an update of an event is refused
(append-only trigger); the retention job deletes whole traces.

### 16.1 Line timings and line reports (RB-57)

**Timings.** `POST /api/v1/sessions/{id}/timings` `{samples: [...]}` (1–20; `202 {accepted}`): what the booth
measured for a line, kept as `timing` events of the session's trace (nothing when there is none): `route`
`clip` (a pre-made clip, `cached: true`; the time from asking it to play to its first audio), `live_tts` (a
line said live, `cached: false`; from asking for it to its first audio), `stt` (a speech-to-text turn: the
last words heard to their final text), `silent` (a line heard neither from its clip nor live: the booth showed its text
only; `ms` 0), `ms` (0–120000), and the line's `item_id`, `wording_id`, `clip_id` and
`speaker` where known. Ids only, never text. Model calls carry their own latency (section 16).

**Latency view.** `GET /admin/v1/traces/latency?from=&to=` (default the last 14 days; `platform_operator`):
`{from, to, days: [{day, route, n, p50, p95, max}], slowest: [{route, ms, item_id, wording_id, speaker, day,
trace_id}]}`; a model call's route is `model:<lane>`.

**Reports.** `POST /api/v1/sessions/{id}/line-reports` (`201 {reported: true}`) with `category` (`no_sound`
"Ses yok / duyulmuyor", `pronunciation` "Yanlış telaffuz", `not_understood` "Soruyu anlamadım", `misheard`
"Yanıtımı yanlış anladı / yanlış yazdı", `slow` "Çok yavaş / bekletti", `display` "Görüntü sorunu", `other`
"Başka bir şey"; an older booth's `question` and `media` are still taken), the line's `item_id`, `wording_id`,
`clip_id`, `live`, `speaker`, the booth `screen` (`^[a-z][a-z0-9_]{0,31}$`) and build (`app_version`), and an
optional `note` (the booth allows 200 characters; up to 280 are taken from an older booth, 200 are kept). The
API stores the line, the full time (`reported_at`), the session's department and language, the department
pack's hash (`kit_version`, 16 hex), a key of the line (`line_key`: sha256 of item, wording, clip, clip or live
and language, 32 hex), the trace id while the trace is still linked (else none) and the note **de-identified**
(as in section 16); never the session, the visit or an identity. The booth's labelled "Sorun bildir" button is
in the stage view's control row (pod only), in the same place on every stage screen, never on the RED screen,
shown with `reports.enabled` (default `true`); its sheet quotes the line being reported (or the one before),
offers to hear it again, and never pauses the interview. A voice note is not offered.

`GET /admin/v1/line-reports` (filters `category`, `speaker`, `clip` = `live` / `clip` / a clip id,
`language`, `from`, `to`, `handled` = `true` / `false`; `{items, total, offset, limit, counts}`) and
`POST /admin/v1/line-reports/{id}/handled` `{handled: true|false}` (audited `line_report.handled` /
`line_report.reopened`); `platform_operator` only. `GET /admin/v1/line-reports/lines` (the same filters;
`{items, total, offset, limit}`) groups them by `line_key`, the line reported most first: `{line_key, count,
open, first_at, last_at, categories, department, item_id, label, wording_id, clip_id, live, language, speaker,
screens, app_versions, kit_versions, notes (the latest 3), trace_ids}`; `POST
/admin/v1/line-reports/lines/{line_key}/handled` marks every report of one line (one audit row,
`line_report.line_handled` / `line_report.line_reopened`, with the number changed). The admin page "Satır
bildirimleri" (`/bildirimler/`) lists by line with the count, plays the clip, links each line to the question
catalogue (`/sorular/?department=&item=`) and asks a quote to make the line's clip again (section 14.3).
`GET /admin/v1/telemetry/endpoints` carries `booth_reports` `{no_sound_1h, no_sound_24h, lines_24h, last_at,
alert}` (also on the `tts` row): `warn` from one "Ses yok" report in the last hour, `alarm` from three; the
"Bağlantılar" page shows it on the speech row. Reports are deleted with the traces of the same age
(`traces.retention_days`).

<!-- sql: ddl -->
```sql
CREATE TABLE line_report (
  id                        uuid        PRIMARY KEY,
  trace_id                  uuid        REFERENCES conversation_trace (id) ON DELETE SET NULL,
  reported_on               date        NOT NULL,
  category                  varchar(16) NOT NULL,
  department                varchar(64),
  item_id                   varchar(64),
  wording_id                varchar(64),
  clip_id                   varchar(64),
  live                      boolean     NOT NULL DEFAULT false,
  speaker                   varchar(8),
  language                  varchar(8)  NOT NULL,
  note                      text,
  handled_at                timestamptz,
  handled_by                varchar(128),
  reported_at               timestamptz NOT NULL,
  screen                    varchar(32),
  app_version               varchar(64),
  kit_version               varchar(64),
  line_key                  varchar(32) NOT NULL
);
```

### 16.2 Participation and drop-off (RB-65)

The admin panel's **Katılım ve bırakma** page (`/katilim/`, `platform_operator` only) shows how far the pre-visit
and the research read-aloud get and where patients stop. It is counted when asked from tables that hold no
identity and no link to the visit, and records nothing new: the pre-visit from the conversation traces (this
section), the read-aloud from `research_reading` (section 4.3). It lasts as long as its source
(`traces.retention_days`, `research.retention_days`). Filters: `from`, `to` (ISO days, both inclusive; default the
last 30 days) and `department` (the pack code); `422 invalid_filter` for a bad range.

| Route | Answer |
| --- | --- |
| `GET /admin/v1/telemetry/previsit` | `{from, to, department, departments, sessions, completed, left, timed_out, in_progress, churn_rate, stopped: {minute_histogram, minute_p50, asked_mean, answered_mean, by_item: [{item_id, n, minute_p50, asked_mean, answered_mean, screens}], recent: [{trace_id, day, department, item_id, minute, asked, answered, outcome}]}, completion: {minute_histogram, minute_p50, minute_p90, asked_mean, answered_mean}, days}` |
| `GET /admin/v1/telemetry/research` | `{from, to, department, departments, joined, participants, complete, stopped, churn_rate, recordings, minutes, words_read, words_total, words_per_minute, words_per_minute_p50, duration_p50_s, stop_words, stop_share, stop_word_p50, days}` |

A trace is `completed` when it reached the story screen (`story`, `research` or `done`), `left` when its session
closed before, `timed_out` when it was sealed (section 16) without either, and `in_progress` while it is still
linked to a live session; the churn rate is (`left` + `timed_out`) / (`completed` + `left` + `timed_out`). A stop
is placed at the last question put (`item_id`, null before the first) and the time of the trace's last event; the
questions put and answered are counted until then. Minute buckets are `0-1`, `1-2`, `2-5`, `5-10`, `10-15`, `15+`.
For the read-aloud a participant is a record with a reading; `joined` counts the records that joined the research
in the range (with or without a reading; null under a department filter); the churn rate is the share of
readings not `complete`; `stop_words` buckets `stopped_at_word` by 10 words (`100+` last) and `stop_share` by the
share of the story read (tenths).

## 17 Pre-visit query for the hospital's systems

The hospital's systems fetch the approved pre-anamnesis of one patient for one doctor on one day. Built in
`onvizit_api.previsit_query` and `onvizit_api.routes_query`; the tests are
`services/api/tests/test_previsit_query.py` (on PostgreSQL).

- **Who may ask.** A system on the hospital network: the request must come from a loopback or private address
  (behind the gateway, the address the gateway saw), else `403 forbidden_network`; and it presents the service
  token `previsit_query.token` (section 9) as `Authorization: Bearer <token>`, else `401 unauthorized`. With no
  token set the route answers `503 query_not_configured`. The route is on the pod only, beside the booth routes
  (`/api/v1`), and needs no kiosk.
- **What is answered.** Only a row whose story the patient approved (`patient_story_approved_at` set, status
  `filled`), never an acceptance test row (`is_test`) or an erased row. The row is the latest revision. One
  record per appointment, in appointment time order; several forms for one appointment (a moved appointment
  filled again): the one written last.
- **No record** is `200` with `status` `kayit_yok` and an empty list, never an error.
- **Moved and cancelled appointments.** The rows of the patient number within 30 days of the day are read;
  with none, the answer is `kayit_yok` and the appointment service is not asked. Otherwise the service is asked
  for the patient's appointments on that day (with the TC number the rows hold, in the request body only).
  Each appointment it lists is matched to its row by the appointment number (PAS) on any of those days; an
  appointment with a synthesised id (no PAS number) also by the same department and the same slot
  (`identifiers.appointment.slot`, else the time) when the row's own appointment is no longer listed on the
  row's day. A matched row whose date, time, doctor, branch or id differ is brought up to the service's values
  (`previsit_store.relink`, audit `previsit.link_updated` with the column names). A row on that day whose
  appointment is not listed (or is listed with the cancel flag of section 5.1) is cancelled
  (`link_cancelled_at`, audit `previsit.link_cancelled`) and is not answered, now or later from the stored link.
  Only appointments of the asked doctor (`doctor_code` against the service's doctor id; equal ignoring case,
  or equal numbers) are answered.
- **Service down.** The stored link answers: the rows on that day with that doctor, not cancelled; the answer
  and every record carry `verified: false`.
- Each query writes one `data_access` audit row (`previsit.query`, the caller's address, the day, the outcome
  and the row ids) and counts `onvizit_api_previsit_queries_total{outcome}` (`found`, `kayit_yok`,
  `unverified`, `unauthorized`, `forbidden_network`, `invalid`, `not_configured`).

```yaml
openapi: 3.1.0
info:
  title: Önvizit pre-visit query
  version: "2"
paths:
  /api/v1/previsit:
    get:
      summary: The approved pre-visit records of one patient for one doctor on one day
      security:
        - previsitToken: []
      parameters:
        - name: patient_number
          in: query
          required: true
          description: The hospital's patient number (Cerebral).
          schema: {type: string, pattern: "^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$"}
        - name: doctor_code
          in: query
          required: true
          description: The doctor's staff code (personel kodu).
          schema: {type: string, pattern: "^[A-Za-z0-9][A-Za-z0-9._/-]{0,63}$"}
        - name: date
          in: query
          required: true
          description: The appointment day, YYYY-MM-DD or DD.MM.YYYY.
          schema: {type: string}
        - name: schema
          in: query
          required: false
          description: 2 (default) for onvizit.previsit/2; 1 for the first shape, onvizit.previsit-query/1.
          schema: {type: string, enum: ["1", "2"]}
      responses:
        "200":
          description: The records, or status kayit_yok with none.
          headers:
            Cache-Control: {schema: {type: string, const: no-store}}
          content:
            application/json:
              schema: {$ref: "schemas/previsit-query-v2.schema.json"}
        "401": {description: "unauthorized: no or a wrong token", content: {application/json: {schema: {$ref: "schemas/error.schema.json"}}}}
        "403": {description: "forbidden_network: not from the hospital network", content: {application/json: {schema: {$ref: "schemas/error.schema.json"}}}}
        "422": {description: "invalid_field (ids.field: patient_number, doctor_code, date or schema)", content: {application/json: {schema: {$ref: "schemas/error.schema.json"}}}}
        "503": {description: "query_not_configured: no token is set", content: {application/json: {schema: {$ref: "schemas/error.schema.json"}}}}
components:
  securitySchemes:
    previsitToken:
      type: http
      scheme: bearer
      description: The secret previsit_query.token (Settings › Anahtarlar, or onvizitctl secrets set).
```

### 17.1 The answer, `onvizit.previsit/2`

The hospital's form blocks come exactly as the row holds them, under `form`, keyed by the form's own field ids
(section 10), in the field map's order: `frmnewcomplaint` (with the signed story `9900_TC`),
`ExaminationNoteForm`, `other`, `diagnosisPopup_TaniEkle`, and a department's own parts after them. The
identity block is on top: `appointmentNo` (PAS no, or the synthesised `OV1-` id: `appointmentNoSource` says
`PAS` or `Önvizit`), `patientNo` (Cerebral), `doctorCode`, `date` (`DD.MM.YYYY`), `time` (`HH:MM`),
`branchCode` (şube kodu, empty when the service sends none), `department` (the question pack's code and the
department name as the service sent it), `writtenAt`, `revision`, `verified` and `clinicalSeverity`: `red` or
`non_red`, the column `clinical_severity` (owner decision 145: two values only, no triage level, no yellow or
green anywhere in the answer). `html` is the doctor's hover
card (section 10.4).

`summary` is for the doctor, English keys and Turkish values:

| Key | Content |
| --- | --- |
| `redReasons` | Why the visit is red: each source of `_onvizit.red.sources` as its signed `label` and the `answer` given (`"Gebelikte vajinal kanama: Evet"`; the label alone when a source has no answer, `Kırmızı bayrak` when none is labelled); empty when `clinicalSeverity` is `non_red`. |
| `storyApprovedAt` | When the patient approved the story. |
| `completion` | `tamamlandı` or `yarım kaldı` (section 10.6). |
| `completionStatus` | Owner decision 221: `{code, label}`, always filled: `complete` «Tamamlandı», `ended_early` «Erken bitirildi» (the patient asked to finish), `abandoned` «Yarıda kaldı» (page closed or timed out; also a row from before migration `0022`, whose `completion` is NULL and may be an early finish: never read as complete). The EHR's completion column. Labels pending the owner's sign-off. |
| `respondent` | `hasta`, `ebeveyn`, `çocuk` or `hasta yakını`. |
| `important` | The must-know chips: `{type, label, value}`. |
| `patientQuestions` | The patient's questions for the doctor, one per line: `{text, source}`, `source` `görüşme sırasında` or `sonda`. |
| `followUps` | `{question, answer}`. |
| `unanswered` | Owner decision 221: only the red flags the patient answered «Bilmiyorum», `{label, reason: "bilmiyor"}`. Unasked or unreached items are never listed: their fields are empty and `completionStatus` carries the incompleteness. Known limitation (v1.0.1): an option field whose form has no "unknown" option cannot hold «Bilmiyorum», so its empty cell can mean «Bilmiyorum» as well as unasked; the answer is then in this list (for a red flag) and in the Öykü («bilmediğini söylüyor»). A text field writes «Bilmiyor». |
| `unconfirmed` | What the patient told and did not confirm: `{label, value}`. |
| `missingFields` | The form's own labels of the required fields left empty. |
| `history` | Only from form map `muayene-2` (pending sign-off): `allergies`, `medicines`, `surgeries`, `smoking`, `alcohol`, each the story's sentences of that topic, for the owner's service to place (the general form has no field for them). |

`icd` is `{version, suggestions: [{icd10: {code, title}, icd11: {code, title}, kind: "öneri"}]}` (a side with
no code is null). Left out as internal: field provenance, hashes, validator names, the pack hash, the filler map,
the note's mode, prompt and run id, the previous-context flag, the verbatim narrative, the booth's own side
replies, the language and the `_onvizit` block itself. The whole committed example is
`services/api/tests/fixtures/previsit_query_v2_example.json`; shortened:

<!-- example: previsit-query-v2.schema.json -->
```json
{
  "schema": "onvizit.previsit/2",
  "status": "ok",
  "verified": true,
  "records": [
    {
      "appointmentNo": "RANDEVU-0001",
      "appointmentNoSource": "PAS",
      "patientNo": "TEST-0001",
      "doctorCode": "PILOT-HEKIM",
      "date": "22.12.2026",
      "time": "10:30",
      "branchCode": "TEST",
      "department": {
        "code": "kadin_dogum",
        "name": "Kadın Hastalıkları ve Doğum"
      },
      "writtenAt": "2026-12-21T12:42:05+03:00",
      "revision": 1,
      "verified": true,
      "clinicalSeverity": "red",
      "form": {
        "formMapVersion": "muayene-2",
        "frmnewcomplaint": {
          "complaintdefination": "İki gündür kasıklarımda kramp gibi ağrı var, dün akşamdan beri de hafif lekelenme şeklinde kanamam oldu",
          "checkIsSecretComplaint": "",
          "calcDate": "2",
          "chkTime": "G",
          "dtStartTime": "19.12.2026",
          "9900_TC": "Şikâyet ve seyir: Hasta şikâyetini kendi sözleriyle şöyle anlatıyor: İki gündür kasıklarımda kramp gibi ağrı var, dün akşamdan beri de hafif lekelenme şeklinde kanamam oldu. Şikâyeti 2 gün önce başlamış.\nAlerjiler: Şunlara alerjisi olduğunu söylüyor: penisilin (kaşıntı ve kızarıklık)."
        },
        "ExaminationNoteForm": {
          "281008_LS": "2",
          "633_LS": "1",
          "4229_LS": "4",
          "4232_LS": "1",
          "4231_LM": [
            "7",
            "999"
          ],
          "4231_LM_D": "Alt karın",
          "4233_LM": [
            "1",
            "11"
          ],
          "6000110_LS": "1",
          "337_TC": ""
        },
        "other": {
          "momBlood": "4",
          "dadBlood": "5"
        },
        "diagnosisPopup_TaniEkle": {
          "icdVersion": "11",
          "rows": [],
          "hdnPatientDiagnosisCode": ""
        }
      },
      "summary": {
        "redReasons": [
          "Gebelikte vajinal kanama"
        ],
        "storyApprovedAt": "2026-12-21T12:41:50+03:00",
        "completion": "tamamlandı",
        "completionStatus": {
          "code": "complete",
          "label": "Tamamlandı"
        },
        "respondent": "hasta",
        "important": [
          {
            "type": "Kırmızı bayrak",
            "label": "Gebelikte vajinal kanama",
            "value": "Evet"
          },
          {
            "type": "Alerji",
            "label": "Alerji",
            "value": "Evet"
          },
          {
            "type": "Alerji",
            "label": "Alerjiler",
            "value": "penisilin (kaşıntı ve kızarıklık)"
          }
        ],
        "patientQuestions": [
          {
            "text": "Bu kanama bebeğe zarar verir mi?",
            "source": "görüşme sırasında"
          },
          {
            "text": "Ultrason ne zaman yapılacak?",
            "source": "sonda"
          },
          {
            "text": "Folik asidi ne kadar süre kullanmam gerekiyor?",
            "source": "sonda"
          }
        ],
        "followUps": [
          {
            "question": "Kanamanın rengi ve miktarı nasıl, günde kaç ped değiştiriyorsunuz?",
            "answer": "Kahverengi, lekelenme gibi; ped değiştirmem gerekmedi"
          }
        ],
        "unanswered": [],
        "unconfirmed": [
          {
            "label": "Son rahim ağzı taraması (yıl önce)",
            "value": "2 yıl"
          }
        ],
        "missingFields": [
          "Muayene Notu (Fizik muayene)"
        ],
        "history": {
          "allergies": "Şunlara alerjisi olduğunu söylüyor: penisilin (kaşıntı ve kızarıklık).",
          "medicines": "Düzenli olarak şu ilaçları kullanıyor: folik asit 400 mcg günde 1 tablet. Kan sulandırıcı ya da kan pulcuğu ilacı kullanımı olmadığını belirtiyor.",
          "surgeries": "Daha önce şu ameliyatları geçirdiğini belirtiyor: sezaryen, 2023.",
          "smoking": "Hiç sigara içmediğini belirtiyor.",
          "alcohol": "Alkol kullanımı: Hiç kullanmıyorum."
        }
      },
      "icd": {
        "version": "11",
        "suggestions": [
          {
            "icd10": {
              "code": "O20.0",
              "title": "Abortus tehdidi"
            },
            "icd11": {
              "code": "JA40.0",
              "title": "Abortus tehdidi"
            },
            "kind": "öneri"
          }
        ]
      },
      "html": "<!DOCTYPE html><html lang=\"tr\">…</html>"
    }
  ]
}
```

No record:

<!-- example: previsit-query-v2.schema.json -->
```json
{"schema": "onvizit.previsit/2", "status": "kayit_yok", "verified": true, "records": []}
```

`?schema=1` answers the first shape, `onvizit.previsit-query/1`: `{schema, status, verified, items: [{appointment_id,
appointment_id_source (service | synthesized), patient_number, doctor_code, appointment_date (YYYY-MM-DD),
appointment_time, branch_code, verified, clinical_severity (red | non_red), red_at, revision,
written_at, story_approved_at, content_json, html}]}`, the row's `content_json` as it is stored.

## 18 Admin search (owner request 13)

One search box in the admin panel's top bar (`/` or Ctrl/Cmd+K). The panel searches its own pages, safe actions,
runtime settings (key, Turkish and English name and help) and endpoints in the browser; the API searches the rest.
The sources, the roles that see each, its fields and the indexes that serve them are one registry
(`onvizit_api.search_sources`; `apps/ops-web/src/search/searchSources.json` declares the same per admin page; the
tests fail when the two differ, a page declares nothing, or a declared field has no index).

| Route | Answer |
| --- | --- |
| `POST /admin/v1/search` `{q, type, department, from, to, severity, completion}` | `{groups: [{source, count, more, results: [{source, ref, title, detail, href, …}]}], total, refused, audited, filters, took_ms}` |
| `GET /admin/v1/search/facets` | `{sources, patient_sources, departments, severities, completions}` |

- The query is in the body of a `POST` (origin and CSRF checked), so it is in no address or access log. Text is
  matched folded (`onvizit_fold`): word prefixes on the full-text indexes, infixes on the trigram indexes.
- Sources: questions (item id, label, Turkish wording, wording id, department), ICD codes (code, Turkish and English
  title of the active tables), department forms (service code and name, `medicalServiceId`, pack code, form code),
  prompts, accounts (username, role names), media jobs, line reports, the audit log (action, target), traces and
  pre-visit rows. A result a role cannot open is not answered; a link to a page the role cannot open is null.
- Pre-visit rows and traces are found only by an id or its first characters (rows also by session id and
  appointment id), a day, and the filters `department`, `severity` (`red` | `non_red`) and `completion`
  (`complete` | `incomplete`, rows only). A word never reaches them. Eleven digits, in one token or typed apart, may
  be a T.C. number: they are dropped, nothing searches them, and the answer says `refused: "tc_not_searchable"`.
  Acceptance test rows (`is_test`) are never returned. A result carries no T.C. number, name or initials.
- A search that reads pre-visit rows or traces is one `data_access.v1` row (`search.patient_data`, target
  `admin_search`): the roles, the sources, how many ids, appointment ids and days were typed, the filters and the
  counts found; never the query text.
- `search_doc` is refreshed by fingerprint (the packs' hashes and the approved wording; the active ICD version)
  once a minute by the API process. Counts are capped at 100 (`more: true` beyond).


## 19 Step spans: where a trace broke

Every request of a visit is traced by step (`onvizit_obs.steps`; research and ranking in
`docs/handoff/error-localisation-research.md`), so an error is named by the step it **began** at, not the one
it showed in. On the pod and in the cloud alike; the table and the panel page are the pod's only.

**Steps.** `booth.<screen>` -> `gateway.static` / `gateway.proxy` -> `api.route` -> `engine.frontier`,
`engine.planner`, `engine.extraction`, `engine.judge`, `engine.merge`, `engine.projection`, `engine.note`,
`engine.story` -> `call.<endpoint>` -> `lane.<name>` (speech service) -> `adapter.model`, `adapter.stt`,
`adapter.tts`, `adapter.appointments` -> `db.write`, `log.write`.

**Wire.** The booth sends W3C `traceparent` on every API call to its own origin (one trace id per visit, a new span
id per call) and `tracestate: onvizit=s:booth.<screen>`; to an API on another origin it sends neither (no CORS
preflight to fail), and the api starts the trace; the api sends both to the speech service, naming its own step.
Each response carries `traceresponse` (`00-<trace id>-<span id>-01`). The speech service hands the spans it
recorded back in `onvizit-steps` (base64url JSON, at most 48 spans and 12 000 bytes). The gateway passes them
through; a static page it does not have logs `step_check_failed step=gateway.static check=gateway.route_known
trace_id=<id>`.

**A span** (`onvizit.step_span`): `trace_id` (32 hex), `span_id`, `parent_id` (16 hex), `service`, `step`,
`started_at`, `duration_ms`, `status` (`ok` | `error`), `error_class`, `error_code` (a closed code: digits
folded to `N`), `check` (the first verifier that failed in it), `check_at`, `origin_step` (the step a check
blames, such as the caller for a request the contract does not know), `origin`, `fingerprint`, `links` (span
ids the error came from) and `attrs` (`route` as its template, `method`, `status_code`, `lane`, `endpoint`,
`wire`, `adapter`, `configured`, `event`, `reason`, `offered`, `accepted`, `rejected`, `fields`, `outcome`,
`bytes`, `mime`, `logger`, `checks`, `value`). Every string is a closed token (`[A-Za-z0-9_.:/{}-]`, at most 96
characters, never five digits in a row) or `redacted`; no session id, no patient text, no message.

**Checks** (`onvizit_obs.verifiers.CHECKS`): `openapi.route_known`, `openapi.request_shape`,
`gateway.route_known`, `wire.fields_allowed`, `adapter.matches_config`, `lane.output_schema`,
`extraction.fact_schema`, `extraction.turn_current`, `merge.accounted`, `engine.event_accepted`,
`projection.severity_binary`, `tts.audio`, `log.reachable`. A check never blocks the patient's flow.

**Origin.** The trace's first failing check (by `check_at`); with none, the deepest step an exception surfaced in
first; with none, the earliest error. Later errors link to it. **Group** = origin step + error class + check +
normalised code (16 hex).

**Table** `step_spans` (migration `0032_step_spans`): the spans of traces in which something failed, from the
first failure on, with the ones held before it; a trace where nothing failed is never written. Kept 14 days and
at most 200 000 rows (hourly).

| Route (`platform_operator`) | Answer |
| --- | --- |
| `GET /admin/v1/steps/groups?days=1..14` (default 7) | `{days, groups: [{fingerprint, origin_step, origin_label, check, check_label, error_class, error_code, count, first_seen, last_seen, example_trace_id, timeline: [{day, count}]}], steps, checks, retention_days}` |
| `GET /admin/v1/steps/traces/{trace_id}` | `{trace_id, status, origin_step, origin_label, surfaced_step, check, check_label, error_class, error_code, fingerprint, chain, downstream, waterfall: [{span_id, parent_id, service, step, label, depth, offset_ms, duration_ms, status, check, error_class, error_code, origin, links, attrs}]}`; `404 not_found` for an unknown or malformed id |

The panel's page is **Hata kaynağı** (`/hata-kaynagi/`). On the server: `onvizitctl trace explain <trace-id>
[--json]` prints the chain and the first failing check (exit 0 nothing failed, 1 no spans kept, 3 an origin
named).
