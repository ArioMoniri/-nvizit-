# Load test

**What it shows:** how the booth panel answers when several kiosks run whole visits at once.
`scripts/ops/load_test.py` runs N virtual kiosks; each repeats synthetic visits (T.C. number of a test
patient → appointment → consent → the fixed complaint → every question with the acceptance answers → story
approved → done) for the given time and reports p50/p95/p99 and errors per route. Refused on a pod that is
not commissioning (`--force` to override). Each kiosk calls from its own loopback address (127.0.0.2, ...)
because the pod limits T.C. lookups to 5 a minute per kiosk; with `booth_require_device_token` on, give
`--device-tokens FILE` instead.

## Run of 2026-12-21

- Version: bundle `0.0.0-drill` built from branch `claude/hardening-15b` (`scripts/bundle/build_bundle.sh
  --no-clips`), installed `--local-db --service-manager none` on the build machine's container (4 cores,
  15 GB; two other test suites were running on it and used about two cores). Model and STT: the devtools
  stand-ins on loopback. Ten test patients.
- `--kiosks 10 --duration 300 --think-ms 500`, then `--kiosks 3 --duration 120 --think-ms 500`.

| | 10 kiosks, 5 min | 3 kiosks, 2 min |
| --- | --- | --- |
| Visits started / done | 80 / 80 | 19 / 19 |
| Requests / errors | 2800 / 0 | 665 / 0 |
| Throughput | 9.0 req/s | 5.1 req/s |
| Visit length p50 / p95 | 37.7 s / 44.3 s | 19.0 s / 20.3 s |
| `POST /sessions/{id}/answers` p50 / p95 / p99 | 610 / 1330 / 1652 ms | 170 / 345 / 427 ms |
| `POST /booth/lookup` p95 | 1018 ms | 143 ms |
| `POST /booth/sessions` p95 | 1155 ms | 150 ms |
| `POST /sessions/{id}/confirmations` p95 | 2977 ms | 665 ms |
| `POST /sessions/{id}/story/decision` p95 | 2024 ms | 488 ms |
| `GET /sessions/{id}/done` p95 | 1423 ms | 252 ms |
| Verdict (p95 ≤ 1 s per interactive route, errors ≤ 1 %) | **FAIL** (latency) | **PASS** |

**Reading:** no request failed at either load. At 3 kiosks every route is well inside the 1 s interactive
target. At 10 kiosks on a shared 4-core machine the single API process is CPU-bound and every route's p95
passes 1 s (the end check `confirmations` reaches 3 s). The hospital server has 128 cores, so this is an
upper bound, not the pod's figure: **rerun it there before go-live**; if p95 stays over 1 s at the expected
number of kiosks, the API needs more worker processes (a supervisor change, not made here).

## On the pod: `onvizitctl load-test`

The kit carries the same run as a command of its own, so nothing has to be copied onto the server:

```sh
onvizitctl load-test --kiosks 10                      # 120 s of visits, the table below at the end
onvizitctl load-test --kiosks 10 --duration 300 --json-out /root/load.json
```

- **Test patients only.** It adds one temporary acceptance test patient per kiosk (`load-01`, `load-02`, ...,
  made-up T.C. numbers with the stand-ins' 990 prefix, `--department`, default `dahiliye`), runs the visits,
  and removes them again, after Ctrl-C too. The booth answers their lookups from the admin panel's table and
  never asks the appointment service; their pre-visit rows are marked test. Answers are typed: nothing goes
  to the speech service.
- **The model is the pod's own.** In the production phase the hospital's model takes the load as well, so
  the command asks for `--force` there: run it outside clinic hours. While commissioning it runs against the
  stand-ins (their latency is that of the devtools stand-in model).
- Each virtual kiosk calls from its own loopback address (127.0.0.2, ...) because the pod limits T.C. lookups
  per kiosk; lookups are paced to `--lookups-per-min` (4; the pod allows 5).
- The table: visits started and done, calls, errors, calls per second, the visit length p50/p95, and per route
  the calls, errors and p50/p95/p99 in ms. `load-test: PASS` when errors ≤ 1 % (`--max-error-ratio`) and every
  interactive route's p95 ≤ 1000 ms (`--max-p95-ms`; the story poll waits for the model and is reported, not
  judged). Exit 0 on PASS, 1 on FAIL, 2 when refused.

## Rerun on the hospital server

```sh
P=/opt/onvizit/current/venv/bin/python
$P load_test.py --booth-url https://127.0.0.1:<booth-port> --identities /root/drill/ids.json \
  --kiosks 10 --duration 300 --think-ms 500 --json-out /root/drill/load.json
```

Exit 0 when errors ≤ 1 % (`--max-error-ratio`) and each interactive route's p95 ≤ 1000 ms (`--max-p95-ms`;
the story poll is not counted). Test-patient rows are marked test and left out of the records list.
Record the table here with the date and version.
