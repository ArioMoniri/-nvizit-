# Pre-visit rows: what the store does and what a SQL reader sees

This page goes with section 3 of [onprem-v1.md](onprem-v1.md). That section has the tables, the roles and the SQL
for the owner's service. This page says how the booth writes the rows (`onvizit_api.previsit_store`), what each
state looks like to someone reading with SQL, and how one person's data is erased.

Nothing here is used by today's deployment. The store is called only by the on-prem flow.

## 1 Who writes what

| Columns | Written by | When |
| --- | --- | --- |
| `tc`, `appointment_id`, `visit_date` | whoever creates the row: the owner's side (with the context) or the booth | once |
| `previous_context`, `previous_context_at` | the owner's side, with SQL | any time before the patient arrives |
| `identifiers`, `appointment_time`, `department`, `department_code`, `doctor` | the booth | when a session is bound |
| `status`, `session_id` | the booth | bind, write, release |
| `content_json`, `html`, `patient_story`, `patient_story_approved_at`, `revision`, `written_on`, `written_at`, `research_refs` | the booth | every content write |
| `red`, `red_at` | the booth | with the answer that satisfied a red rule, or with a content write |

The booth never writes `previous_context`. The owner's side never writes a booth column; the optional role
`onvizit_context_writer` cannot.

## 2 Before the interview: is there a row already?

`find_for_day(tc, date)` runs `WHERE tc = $1 AND visit_date = $2` before the appointment service is called and
returns one entry per appointment: appointment id and time, department, doctor, `status`, `revision`, the date
and time of writing, the form parts that hold something, whether a previous-visit context exists, and whether a
session is using the row now. It returns no content.

- No entry: nothing exists yet. The row is created when the session is bound.
- `empty`: the owner's side created the row for the context. The booth binds it.
- `filled`: the booth shows that the pre-visit exists, with its time and parts, and the patient chooses to
  change a part, to restart or to leave.
- Several entries: several appointments on that day. The patient picks one. Each has its own row and state.

## 3 Binding: one session, one row

`create_or_bind` runs at session start. It creates the row or takes the existing one, sets `session_id`, and
turns `empty` into `in_progress`. A `filled` row stays `filled` while the patient changes it, so the doctor keeps
reading the last written pre-visit until the new one is written.

- Two booths binding the same appointment at once: one is bound, the other gets `previsit_busy`.
- A session that is bound and has not written keeps the row. The next session gets `previsit_busy` until the
  first one writes, is released (`release`), or the caller takes the row over because that session's resume
  window has ended.
- A session that has written is finished. A later session (change a part, restart) may bind the row.
- One session cannot be bound to two rows (`previsit_session_bound_elsewhere`).

The caller puts `{"previsit_id": "<row id>"}` into the session's `session_started` event. That event is the first
link of the session's hash chain, so the binding cannot be changed afterwards. The row id is random; the TC number
and the appointment id never go into an event.

## 4 Writing

`write` is the only code that changes content. In one transaction it locks the row, checks the binding, inserts
the next full snapshot into `previsit_revision` and brings the head row to it.

The binding check has two halves, and both must hold:

1. `previsit_record.session_id` is the writing session;
2. that session's `session_started` event names this row.

A write that fails either half is refused with `previsit_not_bound` and changes nothing. This is what keeps two
appointments of one day apart: a session can only ever write the row it started with.

| `change_kind` | When | `changed_parts` |
| --- | --- | --- |
| `initial` | the row's first revision, always | the form parts that hold something |
| `part` | a later revision, unless it is a restart | the form parts that differ from the previous revision |
| `restart` | a later revision the caller marks as a restart | the form parts that hold something |

A form part is a top-level key of `content_json` other than `schema`, `form_map_version` and the keys that start
with `_`. `content_sha256` is the SHA-256 of the canonical JSON (sorted keys, no extra whitespace, UTF-8).

Every write stamps `written_at` (the time) and `written_on` (the date in Europe/Istanbul) on the head row and on
the revision.

Red only goes up. `set_red` latches it in the transaction that stores the answer which satisfied the rule, so
both are stored or neither. A content write may raise it and can never clear it; each revision carries the value
the row had after that write. The trigger from migration 0008 refuses any other attempt.

## 5 Reading with SQL: the states you can meet

| What you see | Meaning |
| --- | --- |
| `status = 'empty'`, `revision = 0` | identifiers or context only; no interview yet, or the patient left before finishing |
| `status = 'in_progress'`, `revision = 0` | a session is bound; nothing written yet |
| `status = 'filled'`, `revision >= 1` | the head row is the last revision; `session_id` is the session that wrote it, or the one changing it now |
| `appointment_id LIKE 'erased:%'` | the row was erased (section 7); it holds no identifier and no content |

The reader statements in section 3.5 of onprem-v1.md filter on `status = 'filled'` or on a real TC number, so
they never return an erased row. A report that counts rows without such a filter should add
`AND appointment_id NOT LIKE 'erased:%'`.

Earlier revisions stay readable:

```sql
SELECT revision, change_kind, changed_parts, red, written_at, content_json
FROM previsit_revision
WHERE previsit_id = (SELECT id FROM previsit_record WHERE tc = '00000000000' AND appointment_id = 'RV-0000000001')
ORDER BY revision;
```

## 6 Checking the rows

```
onvizit-admin previsit verify
```

checks every row against its history: revision numbers without a gap, each snapshot against its
`content_sha256`, and the head row equal to its last revision. It prints `ok`, the number of revisions checked
and, when something is wrong, `<row id>:<revision>:<what>`; never content or an identifier. Exit code 1 means a
mismatch.

The daily audit checkpoint also covers the revisions: once a revision exists, the checkpoint document gets a
`previsit` entry with one digest over every revision's row id, number and content digest. A revision rewritten
together with its digest passes the row check and fails the checkpoint check.

## 7 Erasure of one person

Erasure is a privileged procedure. No booth route and no admin-panel page calls it. An operator with shell
access on the pod runs it as the database user that owns the tables:

```
onvizit-admin previsit erase --actor <work alias>
```

The TC number is typed at the prompt (not echoed) or piped on standard input. It is never a command-line
argument, so it does not stay in the shell history or the process list. The command prints counts and row ids
only.

In one transaction, for every row of that person:

| Where | What happens |
| --- | --- |
| `previsit_record` | `tc` becomes `00000000000`, `appointment_id` becomes `erased:<row id>`; `identifiers` becomes `{}`; `appointment_time`, `department`, `doctor`, `previous_context`, `previous_context_at`, `session_id`, `content_json`, `html`, `patient_story`, `patient_story_approved_at` and `research_refs` become NULL; `status` becomes `empty` |
| `previsit_revision` | `content_json` becomes `{}`, `html` becomes empty, `patient_story` NULL, `changed_parts` empty, `session_id` the all-zero id |
| `lookup_ticket` | the person's tickets are deleted |
| research | the research record named in `research_refs` is deleted with every file it lists, and the folder named there is removed |
| `audit_log` (admin stream) | one row per erased pre-visit: action `previsit.erased`, the row id, the operator's alias, and counts. No identifier |

What stays is a skeleton with no identifier and no content: the row id, `visit_date`, `department_code`,
`revision`, `red`, `red_at`, the dates of writing, and per revision its number, kind, `red`, dates and
`content_sha256`. The digest stays so that the daily checkpoint still verifies after an erasure; it is a hash of
the erased document and cannot be turned back into it.

The append-only trigger on `previsit_revision` is switched off inside the transaction and on again before it
ends. That needs the owner of the table and locks the table against every other writer for the length of the
run. A user that is not the owner is refused and nothing changes.

On the pod the owner is the login the pod runs as: the database is handed over empty and `onvizitctl migrate`
creates every object in it (owner decision 67). That login needs to be neither a superuser nor allowed to create
roles. `onvizitctl migrate` and the health check `database.owner` fail when a pre-visit table belongs to another
login.

Limits of the procedure, stated plainly:

- The sessions' own tables (`events`, `pii_vault`, the consent ledger) are write-once and are not changed. After
  an erasure no column links them to the person: the session ids are gone from the row and its history, and by
  rule those tables never hold the TC number or an appointment identifier. Free text the patient spoke stays
  sealed in the vault under a session id that no longer leads to anyone.
- Research files are found through `research_refs`. A file that was never recorded there, or in the research
  record it names, is not found.
- File deletion cannot be rolled back. If the run fails after files were removed, run it again; it finishes the
  database part.
- Backups are outside this procedure. An erased person is still in a backup taken before the run until that
  backup expires.

## 8 Retention

`previsit.retention_days` (environment name `ONVIZIT_PREVISIT_RETENTION_DAYS`, 30 to 36500) is unset by
default. Unset means rows are kept, and nothing removes them.

```
onvizit-admin previsit retention
```

does nothing while the setting is unset. When it is set, the command blanks every row whose `visit_date` is
older than that many days, exactly as an erasure does, with `retention` as the actor in the audit row. It is not
scheduled by the application; run it from the pod's scheduler if a retention period is ever decided.
