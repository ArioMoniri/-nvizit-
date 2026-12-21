# SLO burn without Prometheus

**What it shows:** whether the model and speech lanes are using up their error budget fast, on a server
with no Prometheus. `onvizitctl slo` (and the admin panel's *Bağlantılar › Hizmet hedefleri* card, the same
report from `GET /admin/v1/telemetry/slo`) computes, from the MEDLOG table the pod already writes:

| Objective | Bad call | Target |
| --- | --- | --- |
| `ranker-fallback` | a ranker call with no valid answer (the booth asked in the static order) | 97 % |
| `ranker-latency` | an answered ranker call slower than 800 ms | 99 % |
| `model-availability` | a planner, extraction, summary or triage call with no valid answer | 99 % |
| `stt-availability` | a speech session whose transcription failed | 98 % |

`burn = bad ratio / (1 − target)` over 1 h and 6 h; a window **fails** at 14.4 (1 h) or 6 (6 h), the paging
rates of the cloud rules (scripts/ci/gen_slo_rules.py), and only with at least 10 calls in it (`no_data`
otherwise; `--min-calls`). A lane that is not configured made no call and is left out. Exit 1 when any
window burns. Counts only: no text, session or model name.

## Run of 2026-12-21

After the load test and chaos drill on the build machine (model and STT on the devtools stand-ins):

```
NO_DATA  ranker-fallback      1h 1/1 burn 33.33 (page ≥ 14.4) no_data; 6h 1/1 burn 33.33 (page ≥ 6) no_data
NO_DATA  ranker-latency       1h 0/0 burn - (page ≥ 14.4) no_data; 6h 0/0 burn - (page ≥ 6) no_data
FAIL     model-availability   1h 516/516 burn 100 (page ≥ 14.4) burning; 6h 516/516 burn 100 (page ≥ 6) burning
NO_DATA  stt-availability     1h 1/1 burn 50 (page ≥ 14.4) no_data; 6h 1/1 burn 50 (page ≥ 6) no_data
slo: FAIL (windows with fewer than 10 calls: no_data)
```

Correct for that set-up: the model stand-in's canned answers fit no lane schema, so every model call was
bad; the booth itself answered every request (load test: 0 errors). The ranker asked the model once in the
hour (most next-question picks are the signed decision tables'). The admin card shows the same rows.

## On the hospital server

```sh
sudo /opt/onvizit/bin/onvizitctl slo          # table; exit 1 when a window burns
sudo /opt/onvizit/bin/onvizitctl slo --json
```

The container has no cron and no systemd, and the boot hook runs once per start, so nothing runs it on a
schedule by itself: look at *Bağlantılar › Hizmet hedefleri* (read on each page load), or run it by hand
after `onvizitctl boot`. Where a cron daemon does run, one line keeps a log:
`*/15 * * * * /opt/onvizit/bin/onvizitctl slo >> /opt/onvizit/var/log/slo.log 2>&1`.
