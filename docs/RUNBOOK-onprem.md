# On-prem runbook

Operator steps for the offline pod. Each section is added by the change that introduces the step.

## Installing, upgrading, rolling back

The whole move is one file and one command: `sudo sh onvizit-<v>-linux-x86_64.run`. The operator guide
with every option, the upgrade and rollback steps, the Chrome kiosk command line and troubleshooting is
[`docs/ops/install.md`](ops/install.md). A bundle built with clips carries them; one built with
`--no-clips` needs the clip import below before the booth speaks with the recorded voice.

An upgrade whose kit lacks the consent texts stops before anything changes: the operator sees `install.sh:
the consent texts of <new> (knowledge/content/consent/text_sha256.json) are missing or unreadable; the
upgrade is refused, nothing was switched or stopped: <previous> keeps running` (exit code 1). The booth
keeps serving on the previous release; get a complete kit and run the upgrade again.

A pod without its consent texts (a fresh install from such a kit, or the file unreadable later) starts
degraded (owner decision 2026-12-26): the installer ends with `WARNING: this pod runs DEGRADED. The consent
texts (...) are missing`, and `onvizitctl health` shows check `consent_texts` as `warn degraded_missing`
with a `DEGRADED:` line. Staff screens work, but no consent can be taken: every patient at the consent step
is sent to staff («Lütfen görevliye başvurun.»). Install a complete kit with `--upgrade` as soon as possible.

## Voice clips: keep a verified copy

The pre-rendered voice clips are not in git. `content/clips/manifest.json` lists each clip with its size and
`audio_sha256`; the audio itself exists only in the clip store of the running stack
(`ONVIZIT_CLIP_FS_ROOT`, files under `clips/`). If that store is lost, every clip has to be rendered again,
which is a paid call. Copy the store out before anything else is moved.

`scripts/bundle/collect_clips.py` needs only Python 3.12 and its standard library. It opens no network
connection, only reads the source store, and prints counts and 12-character hash prefixes.

### 1. Check the store

```sh
python3 scripts/bundle/collect_clips.py verify \
  --clips "$ONVIZIT_CLIP_FS_ROOT" --manifest content/clips/manifest.json
```

Exit code 0 and `N/N manifest clips present with matching hash: OK` mean every clip is there. A missing clip
or one whose bytes differ is listed on stderr and the exit code is 1. `--index FILE` also writes the hash
list.

### 2. Export to a plain folder

```sh
python3 scripts/bundle/collect_clips.py export \
  --clips "$ONVIZIT_CLIP_FS_ROOT" --manifest content/clips/manifest.json --out /path/to/clip-export
```

The folder holds:

| Path | Content |
|---|---|
| `clips/<sha>.mp3` | the audio, byte-identical |
| `clips/<sha>.voice` | voice settings fingerprint of the clip, when the store has one |
| `manifest.json` | the manifest the copy was checked against |
| `SHA256SUMS` | hash index of every file above |

Only clips named in the manifest are copied. Clips rendered on demand during a patient session stay in the
store and are never exported. Nothing is written when a clip is missing or wrong, and `--out` may not be
inside the store. Running the export again into the same folder copies only what is missing.

**Where the copy lives:** keep the export folder on durable storage outside the running stack, on a disk
that is not the pod's own, and keep a second copy with the release media that goes to the hospital. Record
the location in the hand-over notes, not in this repository.

The folder can be checked anywhere with coreutils alone:

```sh
cd /path/to/clip-export && sha256sum --check --strict --quiet SHA256SUMS
```

### 3. Import on the pod

```sh
python3 scripts/bundle/collect_clips.py import \
  --from /path/to/clip-export --clips "$ONVIZIT_CLIP_FS_ROOT" --manifest content/clips/manifest.json
```

The import checks the index, the bundled manifest and every clip before it writes, then copies the clips to
`<store>/clips/` and checks the result. `--manifest` makes it refuse an export that was made from another
manifest than the one of the installed release. Files already in the store that are not manifest clips are
left alone; a damaged manifest clip is replaced. Running it twice changes nothing.

## Admin accounts and booth devices (no identity server)

On the pod the admin panel signs in against local accounts kept in PostgreSQL (`admin_users`, migration
`0009`): a password and a six-digit one-time code from an authenticator app (time-based, 30 seconds). There is
no default account and no built-in password. Usernames are work aliases (`yonetici-1`), never a person's name:
lower-case letters, digits, dot, dash and underscore, 3 to 64 characters.

`onvizit-admin` is installed with the api and reads the same configuration (`ONVIZIT_CONFIG_FILE`, or
`--database-url`). It only writes to the database. A password or token is printed once on standard output and
is stored only as a hash, so run it in a terminal that is not being recorded.

The steps as the operator sees them in the panel (first sign-in, adding an admin, recovery) are in
`docs/ops/admin-sign-in.md`; the routes are in `docs/contracts/onprem-v1.md`, section 12.

### 1. First admin (installer, once)

```sh
onvizit-admin create-first-admin --username yonetici-1
```

It prints a one-time password, valid for 72 hours (`--valid-hours`), and refuses to run once any account
exists. Hand the password to the administrator in person. At first login the panel:

1. accepts the username and the one-time password and opens a session that can do nothing else;
2. shows a one-time-code secret to add to an authenticator app (`POST /admin/v1/auth/first-login/begin`);
3. asks for a new password (14 characters or more, not containing the username) and a code from the app
   (`POST /admin/v1/auth/first-login/complete`).

Only after step 3 does the account open the panel, and the one-time password stops working at that moment.
If the steps are left half-way nothing is changed; start again with the same one-time password.

### 2. More accounts, lost password or authenticator

```sh
onvizit-admin create-admin --username denetci-1 --role auditor   # roles: platform_operator (default), auditor
onvizit-admin create-admin --username yazar-1 --role content_author       # writes wording drafts (question catalogue)
onvizit-admin create-admin --username onayci-1 --role clinical_approver   # approves and rolls back wording
onvizit-admin reset-admin --username yonetici-1                  # new one-time password, code secret dropped
```

The same can be done in the panel by a platform operator (Hesaplar: add, reset, close, reopen, roles, end
sessions); the command line is for when nobody can sign in.

`reset-admin` ends every open session of the account and clears a lock. Each command writes one row to the
admin audit stream (actor realm `local-cli`, the account's id, no username).

### 3. What the login does

- A wrong password, a wrong or already used code, an unknown, closed or locked account all get the same answer.
- Five failures from one source address for one username hold that pair back for 15 minutes (`429`). Ten
  failures in a row on one account, from anywhere, lock it for 15 minutes. The first counter is kept in memory
  and starts again when the api restarts; the lock is stored.
- A session ends after 30 minutes without a request and after 8 hours in any case
  (`ONVIZIT_ADMIN_IDLE_MINUTES`, `ONVIZIT_ADMIN_SESSION_HOURS`).
- A code is accepted one step (30 seconds) early or late, so keep the pod's clock within about half a minute.
- The source address is the last `X-Forwarded-For` entry when the request arrives from the pod's own gateway
  (a loopback peer); state-changing requests must carry an `Origin` equal to the address the panel was opened
  on. A panel reached under more than one address needs the others in `ONVIZIT_ADMIN_ALLOWED_ORIGINS`.
- Over HTTPS the cookie is `__Host-onvizit_admin` with `Secure`. With `ONVIZIT_ACCESS_SCHEME=http` it cannot be
  `Secure`, and the panel shows a standing warning on every page, the login page included, that the password
  and the code cross the network unencrypted.

### 4. Two-person approval

Off by default on the pod (`ONVIZIT_TWO_PERSON_APPROVAL`), because there may be one administrator. When it is
switched on, create a second account first: an approval must come from a different account.

### 5. Booth device tokens (optional, off by default)

With the default (`ONVIZIT_BOOTH_REQUIRE_DEVICE_TOKEN=false`) the printed booth link works as soon as it is
opened and a kiosk is told apart by its source address. To let only enrolled kiosks use the booth:

```sh
onvizit-admin device-add --label kiosk-1     # prints the device id and the token, once
onvizit-admin device-revoke --id <device id>
```

Enrol the kiosk by posting the token once to `POST /api/v1/booth/device/enrol` from the kiosk browser (it
keeps it as a cookie), then switch the setting on. An unenrolled browser then gets `401 device_not_enrolled`
on every booth route.

## ICD code tables

A fresh install runs the ICD suggestion lane on the built-in WHO ICD-11 list alone, with the suggestions
off. Importing the hospital's ICD-10 list, another ICD-11 release and the ICD-10 to ICD-11 map, activating a
version, rolling back and switching the suggestions on are all done from the admin panel, page "ICD
tabloları": see [docs/ops/icd-import.md](ops/icd-import.md). Nothing is installed by hand and no service is
restarted. The versions are in PostgreSQL, so the database backup carries them.

## SQL explorer (page "SQL gezgini")

The admin panel's read-only SQL explorer (`/veritabani/`, `platform_operator` and `auditor`) runs one read
statement at a time over the masked views of the `explorer` schema, as the role `onvizit_readonly`, in a READ
ONLY transaction, at most `ONVIZIT_SQL_EXPLORER_ROW_LIMIT` rows (1000) and `ONVIZIT_SQL_EXPLORER_TIMEOUT_S`
seconds (10). No view holds a TC number, phone, name or patient text. Every query is in the audit stream
`data_access.v1` (action `sql.query`) with its text, outcome, row count and duration.

The explorer connects as its own login `onvizit_explorer_login` on a pool of its own: NOINHERIT, a member of
`onvizit_readonly` only, read-only by default, so no query can step back to the pod's main login (`SET ROLE`,
`set_config('role', …)`, `RESET ROLE` and `SET SESSION AUTHORIZATION` reach at most that login, which reads
nothing). The installer makes the login and its random password (kept in the secrets file as
`ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD`, never shown) on the bundled database (`onvizitctl db init-local`,
and `onvizitctl db explorer-login` on every upgrade) and on a database it creates with an administrator
login. On a database handed over with a plain login the page says "SQL gezgini hazır değil"; a database
administrator then makes the login with a password, runs, once, in the pod's database:

    psql "postgresql://<administrator>@<host>/<pod database>" -f scripts/sql/explorer_role.sql

and the operator stores the password with `onvizitctl secrets set ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD` and
restarts the services (the script's header has the exact `CREATE ROLE`).

The views are made again after every `onvizitctl migrate`, so nothing else is needed after an upgrade.

## The pre-visit row: is it being written?

A finished interview writes its row by itself (contract `docs/contracts/onprem-v1.md`, section 10.6). There is
no doctor page and no read API: the owner's service reads `previsit_record` with SQL.

`GET /healthz/profile` on the API (loopback) answers, with codes and counts only:

| Key | Healthy | Otherwise |
| --- | --- | --- |
| `form_map` | `muayene-1` (the signed general map) | `missing`: `content/forms` is not in the bundle or does not load; no row can be written. |
| `previsit_write` | `ok`, or `none` before the first write | `pending`: a write failed and is retried every 30 s. `stuck`: one failed 20 times and waits for a fix. |
| `previsit_pending` | `0` | How many sessions wait for their write. |
| `previsit_last` | `ok` | The code of the last failure: `write_error` (the database refused), `output_refused` (the content did not pass its last check), `form_map_unavailable`. |

A patient is never held up by a failed write: the interview and the story read-back go on, the row follows
when the cause is gone. After fixing the cause nothing needs to be started: the retry writes the rows. A
`stuck` session is no longer retried by itself and there is no command for it yet: report the code in
`previsit_last` to the maintainer. `SELECT session_id, count(*) FROM events WHERE type =
'previsit_write_failed' GROUP BY 1;` lists the sessions (ids only, no patient data).

Red is one value on the row (`red`, `red_at`). It is set in the same transaction as the answer that satisfied
a signed red rule and never returns to false. Nobody is alerted and the interview is not stopped.

ICD suggestions are asked for after the row is first written and arrive as a new revision a little later; while
`icd.enabled` is off, or the tables or the model cannot serve, the row says `disabled` or `unavailable` and the
page has no suggestion section.

To look at the rows themselves without SQL, the admin panel has a read-only records page, "Kayıtlar"
(signed in as an operator, a records viewer or an auditor; contract section 12, `GET /admin/v1/previsit`). It
lists the rows (one day with `day`, or a date range) and opens one row as stored: the form JSON, the page, the
patient story, red, the ICD suggestions and every revision, each with the checks the write path runs (history,
form JSON against its signed map, page hash, red, story approval, ICD block). A failed check means the row was
changed outside the booth or a write went wrong: report the check name and its code. Every list, opened row,
opened revision and identity reveal is recorded in the admin audit.

## Booth latency: measure it, and the model server's prefix cache

`onvizitctl latency-sim [--visits N] [--think-s 3] [--steps] [--json-out F]` drives the admin panel's
acceptance test patients through the booth as `onvizitctl acceptance` does, with a pause on every screen as a
patient reads it, and prints the wait per step ("answer submitted → next screen ready" and "→ its audio
ready") as p50/p90/p95/p99 per department, split by cause (planner, extraction, judge, TTS, DB, other) from
the booth's `Server-Timing` header. Run it in the commissioning phase; it writes test rows only.

The hospital runs the model server, so we only recommend this setting there: **automatic prefix caching**
(vLLM `--enable-prefix-caching`; on by default in vLLM's V1 engine, check `vllm serve --help` for the
installed version; `--no-enable-prefix-caching` turns it off). Every lane sends its signed prompt first and the
patient's words last (`services/inference/tests/test_prompt_prefix.py`), so the cached prefix is reused across
calls and visits. Lane calls the booth makes ahead of an answer (`ONVIZIT_PREFETCH=on`) are sent at the
speech service's background priority (`model.background_reserve` keeps a slot for a patient's own call).
See `docs/handoff/latency-research.md`.

