# Pod incidents: the ten most likely, what you see, what to do

Run every command as root on the server. `onvizitctl` is `/data/onvizit/bin/onvizitctl` (or
`/opt/onvizit/bin/onvizitctl`). First step for every incident: `onvizitctl health` (one line per check;
`ATTENTION:` lines come on stderr) and `onvizitctl status`. Logs are in `var/log/<process>.log` (10 MB × 3
each). They never hold patient text: copy them to the owner as they are.

## 1. The booth or the admin panel does not open after a container restart

- **You see:** the browser cannot connect; `onvizitctl status` says "not running".
- **Cause:** there is no cron or systemd in the container, so the pod starts at the first root login
  (`--boot-hook profile`) or not at all.
- **Do:** `onvizitctl boot`, then `onvizitctl health`. If `process.postgres` stays `unreachable`, run
  `onvizitctl db start-local` once and read `var/log/postgres.log`.

## 2. Every admin sign-in code is refused

- **You see:** correct codes are refused. The sign-in page warns that the clocks differ.
- **Cause:** the server clock is minutes off. On site it was 634 s behind.
- **Do:** look at the `host_clock` line of `onvizitctl health`, then run the command it prints:
  `onvizitctl auth clock-offset <seconds>`. To keep the offset right, set `auth.ntp_host` (a time server,
  or `https://<appointment service host>` where UDP 123 is closed), then `onvizitctl restart api`.

## 3. T.C. lookups say "no appointment" for everyone

- **You see:** every patient gets the same "no appointment found" answer.
- **Check:**
  - `curl -s http://127.0.0.1:8000/healthz/profile`: read `appointments_last` and `appointments_fault`.
  - `auth` means a wrong key: *Ayarlar* → appointments key.
  - `request` or `response` means a wrong field map.
  - `unreachable` means the service or the network is down.
  - Also look at the `endpoint.appointments` line of `onvizitctl health`.
- **Meanwhile:** staff can start a session by hand from the admin panel. That works with the service down.

## 4. A hospital endpoint certificate expired (STT or appointments: 9 Jan 2027)

- **You see:** `certificate.<name>` is `fail`/`expired` in health. Speech or lookups fail with TLS errors.
- **Do:** pin the key the service keeps using:
  `onvizitctl settings set stt.tls_pin_sha256 <sha256>` (the value is `spki_sha256` in health's
  `certificate.stt` line, shown from 21 days before expiry). Then run `onvizitctl restart api` and
  `onvizitctl restart inference`.
- **Better:** pin before the expiry date. Health warns 21, 7 and 1 days ahead.

## 5. The model does not answer or answers slowly

- **You see:** visits still reach "done" (the rules fallback), but the questions are less tailored and the
  story waits. *Bağlantılar* shows `model` down or burning its SLO.
- **Do:**
  - `onvizitctl slo` shows the lanes' burn.
  - Check the address and key in *Ayarlar* → model.
  - `onvizitctl restart inference`.
  - Nothing at the booth needs to change.

## 6. Speech (STT) does not work

- **You see:** the microphone button gives an error and the kiosk offers typing.
- **Do:** check `endpoint.stt` and `certificate.stt` in health, and the STT address in *Ayarlar*. Patients
  can type in the meantime.

## 7. The disk is filling up

- **You see:** health `disk low_space`.
- **Do:**
  - `du -sh var/*` shows what is growing.
  - Backups: lower `[backup] keep`, and delete old `var/backups/pre-*.dump` once you have the newest.
  - Recordings: check the retention settings in *Ayarlar*.
  - Logs are capped already.
  - Never delete `var/pgdata`.

## 8. The scheduled backup failed or is stale

- **You see:** health `backup failed` or `backup stale`.
- **Do:**
  - `onvizitctl db backup --scheduled` shows the reason.
  - `stale` usually means the supervisor is not running: see incident 1.
  - `copy_failed`: the `copy_to` share is not mounted. The dump on the server is still good.

## 9. An upgrade failed

- **You see:** `install.sh --upgrade` ended with "did not become ready: switching back".
- **Do:**
  - The previous version is running again; check with `onvizitctl health`.
  - If the message names a dump, restore it before relying on the old version:
    `onvizitctl stop; onvizitctl db restore var/backups/pre-<version>.dump --yes; onvizitctl boot`.
  - Send `var/log/install.log` to the owner.

## 10. A process keeps restarting

- **You see:** `onvizitctl status` shows `restarts` growing, or `backoff`.
- **Do:**
  - Read the end of `var/log/<process>.log`.
  - A bad edit of `etc/onvizit.toml`: `onvizitctl config check` names the key.
  - A key file with the wrong mode: `onvizitctl keys check`.
  - The database: `process.postgres` in health.
  - Fix the cause, then `onvizitctl restart <process>`.
- **A process that is alive but does not answer:** restart it by hand; the supervisor does not do it yet.

## Before go-live and after each upgrade

1. `onvizitctl acceptance` (all rows PASS).
2. `onvizitctl load-test --kiosks 10` (outside clinic hours).
3. `onvizitctl db drill --yes` while commissioning.
4. `onvizitctl keys export` to the owner's offline copy.
