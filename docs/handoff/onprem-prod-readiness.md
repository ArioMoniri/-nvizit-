# On-prem production readiness (kit from `claude/onprem-adapters`)

Audit of 2026-12-22. It covers the kit that `install.sh` + `onvizitctl` put on the hospital server: the
`claude/onprem-adapters` stack (PR #279, with #312, #313, #317, #318, #322, #323 and #326 on top) and the
three fixes opened with this audit. Constraint: nobody from hospital IT can help, so everything has to work
from the kit alone.

States:
- `ok`: the kit does it, and the evidence says where.
- `gap`: missing or incomplete. The fix column says what closes it and who does it.
- `owner`: needs the owner or the on-site session. It is counted as a gap.

**Score today: 36 ok, 17 gap (15 gap + 2 owner) of 53 items.** The four PRs opened with this audit close
8 of the gaps in the kit:
- #344 (clock)
- #345 (load test)
- #347 (backups)
- #348 (hung processes)

Once they are merged the score is **43 ok, 10 gap**. The off-box copy then still needs the owner's share,
so it stays a gap.

## 1. Install, upgrade, rollback

**On the release train (2026-12-23, PR #407): 50 ok, 3 pending on site, of 53 items.** Done by merged PRs: #344 clock, #345 load test in the kit, #347 backups, #348 liveness, #352 entrypoint, #355 limits, #357 pod alerts, #358 acceptance speech, #359 chaos drill, #371 install gate, #412 retention checks and the kit's dependency scan; the migration chain has one head. Pending on site: the certificate pins, the restart policy, the off-box backup target, a real admin account and the 10-kiosk load test run on the hospital server.

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Install is idempotent and refuses before any change | ok | `scripts/bundle/install.sh` `preflight` (REFUSED rows, nothing changed); rerun = "nothing changes"; `scripts/bundle/tests/test_install.py::test_fresh_rerun_upgrade_rollback_uninstall` | — |
| Atomic switch, current + previous kept | ok | `switch_link` (rename of a symlink); `do_upgrade` keeps `$VERSION` and `$installed` and removes older complete releases; #309 adds `releases.py` pruning on main | — |
| Pre-upgrade database backup | ok | `backup_database` runs only when the schema head changes, and refuses the upgrade if the dump fails | — |
| The pre-upgrade backup is read back before the switch | ok (#347) | before: `db backup --to` only, the dump was never read | #347: `db backup --to F --verify` (`pg_restore --list` must list table data) |
| Automatic rollback when the new version is not healthy | ok | `do_upgrade`: `wait_for_health` fails → links switched back, services restarted, the dump to restore is named when migrations ran | — |
| Rollback refuses a database migrated past the previous release | ok | `do_rollback` compares `alembic_version` with the previous `BUNDLE.env` `SCHEMA_HEAD` | — |
| Bundle integrity | ok | `verify_bundle` (checksums of `BUNDLE.env`), `check_release_config` verifies the knowledge before the switch | — |

## 2. Backups and restore

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Scheduled backups with retention | ok (#347) | before: nothing scheduled, so a backup existed only when someone ran `onvizitctl db backup` | #347: hourly supervisor job / `onvizit-backup.timer`, `[backup] interval_hours = 24`, `keep = 7`; the two newest pre-upgrade dumps are kept |
| Each backup verified, checksummed, its state visible | ok (#347) | — | #347: `pg_restore --list`, `.sha256`, `var/backups/last.json`, health `backup` (`recent` / `none_yet` / `failed` / `stale` / `copy_failed`) |
| Restore drill command | ok | `onvizitctl db drill --yes` (canary rows, backup, stop, restore, chain verify); `docs/runbooks/restore-drill.md` PASS 10/10 | — |
| Off-box copy | pending on site (owner: the share; #347 `copy_to` ready; decision: to the database for now, wirable from the admin panel) | before: one sentence in `docs/ops/install.md` | #347: `[backup] copy_to` (another disk or mounted share) and the guidance (`scp` from the laptop, `keys export` kept apart). **Owner:** pick the off-box place; the pod has one disk |
| Key escrow (`kek.bin`) | ok | `onvizitctl keys export --to F --passphrase-file P`; `infra/onprem/README.md` "keep an offline copy" | — |

## 3. Processes

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Restart on crash | ok | `supervisor.py` backoff 1 s to 30 s, reset after 60 s stable; systemd `Restart=always`; `test_supervisor.py::test_a_crashing_child_is_restarted_with_growing_backoff` | — |
| A hung process (alive, no answer) is restarted | ok (#348) | `_watch` probes readiness only until the first ready; later, nothing | #348: once ready, `/healthz` (no database needed; `pg_isready` for the bundled PostgreSQL) every 15 s; 6 misses in a row = hung, so stop, SIGKILL after the grace, restart with backoff |
| Start at boot | ok in the kit (#352 `boot --foreground`); restart policy pending on site | Container with no cron and no systemd: `--boot-hook profile` starts the pod at the **first root login** after a container restart; `docs/handoff/onprem-bringup.md` §3 | Kit side done. A restart with nobody logging in leaves the booth down. **Owner/on-site:** ask the platform for a restart policy or entrypoint that runs `/data/onvizit/bin/onvizitctl boot` |
| Health endpoints | ok | `/healthz`, `/readyz` (db), `/healthz/profile` (storage, encryption, appointments adapter + last outcome, pre-visit writer) | — |
| `onvizitctl health` coverage | ok | processes, database, table owner, department routes, keys, knowledge, content self-check, 4 endpoints, endpoint certificates, libc, own TLS, disk, clock offset; + `host_clock` (#344) and `backup` (#347) | — |
| Resource limits per service | ok (#355) | No `MemoryMax`/`CPUQuota` in `config/systemd/*`; no limit under `onvizitctl run`; one uvicorn worker per service | A memory watchdog in the supervisor (restart a child above an RSS cap) and `MemoryHigh`/`MemoryMax` in the units. `RLIMIT_AS` is unsafe for Python. Next PR |
| Version / kit identification | ok | `BUNDLE.env`/`BUNDLE.json` (version, commit, `SCHEMA_HEAD`), `current` → version folder, `/healthz` version + commit, `onvizitctl health` knowledge hash | — |

## 4. Disk, logs, database, time

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Log rotation and size caps | ok | `supervisor.RotatingLog` 10 MB × 3 per process, owner-only; journald under systemd | — |
| Disk space warning | ok | health `disk` warns below 10 % free | — |
| Database maintenance | ok | PostgreSQL autovacuum on (bundled server started with defaults, `localdb._server_options` disables nothing); the tables are append-mostly | — |
| Data folder encryption reported | ok | `/healthz/profile` `data_dir_encryption` (`disk.py`, dm-crypt/LUKS from the kernel) | — |
| Time sync | ok (#344) | before: health only compared the api's TOTP offset with the file; a 634 s skew with no offset set showed `ok`; no NTP reachable | #344: health `host_clock` (NTP or the hospital services' `Date` header), `ATTENTION:` on stderr from 60 s, `auth.ntp_host = "https://<host>"` keeps the offset right without UDP 123 |
| Tokens and cookies robust to skew | ok | issued and checked by the pod's own clock, `Max-Age` (relative), `deps.set_booth_cookie` / `set_admin_cookie`; panel idle timer takes `clockSkewS` | — |
| Audit times robust to skew | ok | chains are ordered by id, not time (`audit.py`); every offset change is an `auth.clock_offset` audit row | — |
| Appointment day robust to skew | ok (#344) | `booth_lookup` used the raw clock for "today" | #344: `clock_sync.corrected_now` |

## 5. Certificates and access

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Expiry warning for the hospital's endpoint certificates | ok | `health.check_endpoint_certificate` warns 21, 7 and 1 days before; admin panel *Bağlantılar* → certificates (`/admin/v1/telemetry/certificates`); after expiry only a pinned key keeps working | — |
| The STT and appointment certificate expires 9 Jan 2027 | pending on site (owner: set the pins before 9 January) | 18 days from this audit, so health warns now. Pin support: `stt.tls_pin_sha256`, `appointments.tls_pin_sha256` | **Owner/on-site:** set both pins now (`onvizitctl settings set stt.tls_pin_sha256 <spki_sha256 from health>`) or get the renewed certificate before 9 Jan |
| The pod's own TLS | ok | `gateway/tls.py` kit CA + 825-day server certificate, renewed when the hosts change; health `tls` warns 14 days before | — |
| Kiosk tunnel (no certificates on the kiosk) | ok (#306 via main, in the release train) | #306 is open **against main**, not in the on-prem stack | Rebase #306 on `claude/onprem-adapters`, or merge both to main before the kit is built |

## 6. Security

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Secrets and key file permissions | ok | `config.read_secrets` refuses a secrets file that is not 0600; `keyfiles.py` refuses keys that are not 0400/0600, are links or have another owner | — |
| Database role least privilege | ok | the pod's login is a plain `LOGIN` role that owns its database, not a superuser (`localdb._ensure_login`); `check_table_owner`; superuser password in its own 0600 file | A read-only role for the SQL explorer comes with #324 (main) |
| Admin auth, 2FA, lockout | ok | local accounts with mandatory TOTP enrolment, throttle 5 failures per source+user, account lock 15 min (`local_auth.py`), four-eyes actions, idle expiry | — |
| Rate limits | ok | T.C. lookup per kiosk/min, /hour, global/min (`booth_lookup.RateLimiter`); login throttle | General booth-route limits are not needed (cookie-bound sessions) |
| CSP and security headers | ok | `gateway/headers.py`: CSP with hashes, `nosniff`, `no-referrer`, `X-Frame-Options DENY`, optional HSTS | — |
| No debug endpoints exposed | ok | the gateways forward their prefixes only (`proxy.forwardable_path`, `DEFAULT_PREFIXES`); FastAPI docs exist on loopback only; production health fails on any stand-in | Defense in depth: `docs_url=None` in the on-prem profile (small) |
| Audit log | ok | hash-chained `audit_log` streams + daily checkpoint (`checkpoints.py`), verified by `onvizit_api.cli` (the drill's `chains_ok`) | — |
| PHI masking in logs | ok | `onvizit_obs.redaction.PiiLogFilter` on stderr, `scrub_event` for error tracking, `tests/test_phi_canary.py`, uvicorn access log off | — |
| Dependency CVE scan of the kit | ok (#412: scanned in every kit build, DEPENDENCY-SCAN.json) | 2026-12-22: `pip-audit` on the kit's 69 pinned Python packages (`uv export --all-packages --no-dev`): no known vulnerabilities; `pnpm audit --prod`: 0; bundled PostgreSQL 16.16; CI `trivy-fs` on main | Run both before each kit build (add to `build_bundle.sh`'s checklist) |

## 7. Load and degradation

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Load test of 10 kiosks, in the kit | ok (#345) | `scripts/ops/load_test.py` is not in the kit (copied by hand) and needs hand-made test patients | #345: `onvizitctl load-test --kiosks 10`, which adds and removes its own test patients (990 prefix, never the appointment service) and prints p50/p95/p99 per route |
| p95 ≤ 1 s at 10 kiosks | pending on site (run `onvizitctl load-test --kiosks 10` on the hospital server) | `docs/runbooks/load-test.md`: on a shared 4-core box, 10 kiosks gave `answers` p95 1330 ms and `confirmations` 2977 ms; #307 (main) halves the CPU per request | **On-site:** run `onvizitctl load-test --kiosks 10` on the 128-core server. If p95 > 1 s: more api workers (supervisor change) |
| Model down | ok | rules fallback within 1.5 s (contract §6.2); `docs/runbooks/chaos-drill.md` PASS; *Bağlantılar* shows `model` down | — |
| STT down | ok | booth answers an error code, the kiosk offers typing (chaos drill) | — |
| TTS down | ok | the clips are pre-rendered (media pack); live TTS only for new wording; the booth shows the text | Not in the chaos drill: add it |
| Appointment service down | ok | one answer for "no match / no appointment / down" (`booth_lookup`), staff-started sessions still work (`test_a_staff_started_session_still_works_while_the_service_is_down`), `appointments_last` in `/healthz/profile` | — |
| The chaos drill is in the kit | ok (#359) | `scripts/ops/chaos_drill.py` + `podclient.py` are copied by hand (`docs/runbooks/README.md`) | Move it into `onvizitctl` the way #345 moves the load test |

## 8. Operations

| Item | State | Evidence | Fix |
| --- | --- | --- | --- |
| Alerts in the admin panel | ok (#357) | the panel shows endpoints, certificates, SLO burn and 4xx alerts (#313); disk, backup, clock, process restarts and content checks are in `onvizitctl health` only, and nobody watches the terminal | A supervisor job that writes `onvizitctl health --json` to `var/run/health.json` every 15 min, served at `/admin/v1/telemetry/pod-health` and shown as a banner. Next PR |
| Retention jobs running | ok (#412: each round's last run in health and the panel) | api background loops: research (6 h), traces (1 h), intake purge at session creation; pre-visit rows are kept by owner decision (`previsit retention` is manual) | Their last-run time is not in health. Add it with the panel alerts |
| Migration chain single head | ok (release train re-chain, #349 test) | stack: 0027 (#312 = #311, same file), 0028 (#311). Open PRs on main **also branch from 0026**: 0030 (#324), 0031 (#319), 0032 (#325). Merging them all gives four heads; `alembic upgrade head` then fails on the pod | Re-chain at merge (0027 → 0028 → 0030 → 0031 → 0032). The api tests fail on multiple heads |
| Acceptance suite covers every booth path | ok (#358 speech round trip, #318 voice, #354 cast) | `onvizitctl acceptance`: health, panels, one typed interview per test patient, the written row checked; no voice path (STT socket, TTS, lip-sync) | `acceptance --voice`: a TTS'd fixed sentence through the booth's speech socket, transcript non-empty, clip plays (#318 adds lip-sync rows) |
| Monitoring dashboards | ok | no Prometheus/Grafana on the pod by design (`docs/runbooks/README.md`); admin panel *Bağlantılar* and *Telemetri*, `onvizitctl slo` | — |
| Runbooks for the top 10 incidents | ok | `docs/runbooks/incidents.md` (with this audit): no start after a restart, codes refused (clock), lookups all "no appointment", certificate expiry, model down, STT down, disk, backup, failed upgrade, restart loop; plus `docs/RUNBOOK-onprem.md` and the drill runbooks | — |

## What needs the owner or the on-site session

1. **Certificates expire 9 Jan 2027** (STT and appointments): set the two pins now, or install the renewed
   certificates before then.
2. **Boot without a login:** ask the platform for a container restart policy or entrypoint that runs
   `onvizitctl boot`. Until then, the first root login after a restart starts the pod.
3. **Off-box backups:** a folder on another disk or share for `[backup] copy_to`. If there is none, copy from
   the laptop after each clinic day.
4. **Clock:** after #344, set `auth.ntp_host = "https://<appointment service host>"` and
   `onvizitctl restart api`. Check that `onvizitctl health` shows `host_clock ok` or `skew_covered`.
5. **Load:** run `onvizitctl load-test --kiosks 10` (after #345, outside clinic hours, `--force` in
   production) and record the table in `docs/runbooks/load-test.md`.
6. **Merge order:** re-chain the migrations listed above.
