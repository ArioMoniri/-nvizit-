# Restore drill

**What it shows:** that `onvizitctl db backup` / `db restore` bring the pod back to exactly the backed-up
state. `onvizitctl db drill --yes` does, on a commissioning pod:

1. writes canary A (an acceptance test patient `restore-drill-a`: made-up T.C. number, prefix 990, valid
   check digits, role words for names), counts every table;
2. `db backup` into `var/backups/restore-drill-<time>.dump` (checks that no row changed meanwhile);
3. writes canary B (`restore-drill-b`) after the backup;
4. stops the services, `db restore`, starts them (`onvizitctl boot`) and waits for the API;
5. checks: canary A back, canary B gone, every table's count as at the backup, the same schema revision,
   the audit, MEDLOG and event hash chains verify (`onvizit-audit-verify`);
6. deletes canary A and the dump (`--keep-dump` keeps it).

Rows written between the backup and the restore are lost, as with any restore: refused in production
unless `--force`. The canaries are written straight to the table, so they leave no audit row.

## Run of 2026-12-21

Version `0.0.0-drill`, bundled PostgreSQL 16.16, after the load test and chaos drill (about 100 visits in
the database).

| Step | Result |
| --- | --- |
| backup | 12.8 MB, 0.2 s |
| stop | services stopped |
| restore | 0.7 s |
| start | API ready after 7.3 s |
| canary before the backup | present |
| canary after the backup | gone |
| row counts | 49 tables as at the backup |
| schema revision | 0019_eval_runs |
| hash chains | audit, MEDLOG, events verify |
| **Total** | **PASS**, 12 s; the booth answered a visit right after |

## Rerun on the hospital server

```sh
sudo /opt/onvizit/bin/onvizitctl db drill --yes          # a pass/fail table; exit 0 when all pass
sudo /opt/onvizit/bin/onvizitctl db drill --yes --keep-dump --to /backup/restore-drill.dump
```

Run it while no kiosk is in use (it stops the services for a few seconds). For the real backups:
`onvizitctl db backup`, copy the dump and `etc/` off the machine (docs/ops/install.md, *Bundled database*).
