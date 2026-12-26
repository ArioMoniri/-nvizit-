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
number of kiosks, the API needs more worker processes (a supervisor change, not made here; see the run of
2026-12-22 below for what changed since).

## Run of 2026-12-22 (issue 15 rerun, release gaps)

- Build machine container, 4 cores, shared: the load average was 12 to 24 from other jobs during every run, so
  the API process got well under one core. The pod is `services/api/tests/load_pod.py`: the API in the on-prem
  profile with the real engine and packs (as `tests/pod.py`), one uvicorn process over TLS on loopback, the
  stand-in appointment server and the inference double; ten synthetic test patients, a fresh database.
- `--kiosks 10 --duration 120 --think-ms 500`, `origin/main` (3395d82) then this branch, back to back.

| | main | this branch |
| --- | --- | --- |
| API CPU per request | 175 ms | 71 ms |
| Visits done / requests / errors | 10 / 365 / 0 | 30 / 1095 / 0 |
| Throughput | 2.7 req/s | 6.7 req/s |
| Visit length p50 / p95 | 126 s / 128 s | 50 s / 60 s |
| `POST /sessions/{id}/answers` p50 / p95 | 3221 / 5082 ms | 962 / 1644 ms |
| Verdict (p95 ≤ 1 s per interactive route) | FAIL | FAIL (on this shared machine) |

At a quieter moment (load average 13) the branch gave `answers` p50 564 ms / p95 1432 ms at 10 kiosks
(180 s, 1825 requests, 9.3 req/s) and p50 224 ms / p95 411 ms at 3 kiosks.

**Where the time went** (py-spy on the API process, GIL samples): 55 % in the engine's replay of the event
log. Every replay derived the frontier after each event from the first one, and a turn replays the log three
or four times (the load, then each event it appends), so a turn's cost grew with the visit (a 69-event visit:
about 240 ms a replay). The rest: SQLAlchemy and asyncpg (about 30 %, 54 statements a turn), the booth's own
code (16 %). No lock waits: Postgres showed no `Lock` wait events at 10 kiosks (the sessions waited on the API,
`idle in transaction`); the YAML lexicons and body sites load once (cached), not per turn; no blocking call in
an async path showed in the samples.

**What changed:**
- the engine resumes a replay from the end of the last replay of the same events (`SessionEngine`, keyed by
  the digest of the events, a copy of its state; 256 kept, a reloaded pack starts again). A turn now derives
  only its new events: 7 ms for the 69-event visit instead of 170 to 240 ms. Equal to a replay from the first
  event for every prefix of a visit (`packages/protocols/tests/test_engine_resume.py`; the whole protocols
  suite, 10 382 tests, passes with it);
- the consent scopes are read once per transaction (`consent.current_scopes`; a ledger write or a rolled-back
  optional step forgets them), the projection row is read back once after its upsert: 54 → 51 statements a turn.

**What the remaining gap is:** one API process at about 70 ms of CPU a request serves about 14 requests a
second on a free core; ten kiosks answering every half second ask for about 12. On a machine whose cores are
busy with other work the process gets less than one core and the queue grows. The test's 0.5 s think time is
far faster than a patient (who takes 5 to 10 s an answer, with the voice), so ten real kiosks ask for about
1 to 2 requests a second. More API processes would be the next step if the hospital server's run still fails
(the in-process state that would need moving first: the lookup rate limits, the replay cache, the background
writers); not done here.

**With the on-site model server (2 at a time):** the inference service already queues per endpoint by priority
(contract section 6.2): `model.max_parallel` slots, interactive calls first, background work (the note, the
story, ICD) never holds more than `max_parallel − background_reserve` (with 2 slots: one), an interactive wait
over `model.queue_timeout_ms.interactive` (1500 ms on-prem) ends with `queue_timeout` and the turn goes on with
the rules, a background wait over 30 s likewise, and the breaker opens after 5 failures. Set
`defaults.model.max_parallel = 2` (or Settings › Model) to match the model server. The SLO with two slots: an
interactive turn that uses the model takes at most its own API time plus the model's latency plus 1.5 s of
queue, and never fails for the queue (it falls back to the rules, which every turn already does when the model
is away); the story read-back and the note wait up to 30 s for a slot. Measured with the double at two slots of
900 ms each (`--model-slots 2 --model-ms 900`): the ten kiosks' interactive routes were unchanged (the pod's
turns are rules-only; the 40 note and story calls of 20 visits queued behind each other and never failed).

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
