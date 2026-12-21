# Runbooks: hardening drills (issue 15)

Recorded runs of the on-prem pod's drills, each with how to run it again on the hospital server. The pod is
installed from the `.run` bundle (docs/ops/install.md); there is no Prometheus, no cron and no systemd there.

| Drill | Runbook | Last run | Result |
| --- | --- | --- | --- |
| Load test | [load-test.md](load-test.md) | 2026-12-21, build machine | 0 errors; p95 under 1 s at 3 kiosks, over 1 s at 10 (shared 4-core box) |
| Chaos: model and STT down | [chaos-drill.md](chaos-drill.md) | 2026-12-21, build machine | PASS 12/12 (after a telemetry fix it found) |
| Restore | [restore-drill.md](restore-drill.md) | 2026-12-21, build machine | PASS 10/10, 12 s |
| SLO burn without Prometheus | [slo-burn.md](slo-burn.md) | 2026-12-21, build machine | works; flags the stand-in model's invalid answers |

Common set-up for the two scripts (`scripts/ops/load_test.py`, `scripts/ops/chaos_drill.py`), on the server:

1. Copy `scripts/ops/podclient.py`, `load_test.py` and `chaos_drill.py` next to the bundle (they are not in
   it) and run them with the bundle's Python: `/opt/onvizit/current/venv/bin/python`.
2. A drill account: `sudo onvizitctl admin create --username drill-1 --role platform_operator` prints a
   one-time password; put it in an owner-only file and finish its first login with
   `python podclient.py enrol --admin-url https://127.0.0.1:<admin-port> --username drill-1
   --one-time-password-file F --new-password-file P --totp-secret-file T` (writes the new password and the
   authenticator secret, both 0600). Lock or remove the account after the drills.
3. Test patients: add them on the admin panel's *Test hastaları* page (owner decision 99; one per virtual
   kiosk for the load test) and write their numbers to an owner-only file
   `{"<label>": {"tc": "<11 digits>"}, ...}` (the `onvizitctl acceptance --identities` format).
4. The pod must be in the *commissioning* phase (`onvizitctl config check`); the drills refuse otherwise.
