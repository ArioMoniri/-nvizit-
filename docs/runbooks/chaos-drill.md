# Chaos drill: model lane and speech-to-text down

**What it shows:** that the booth keeps going when the model service or the STT service stops answering,
and that the admin panel shows the outage. `scripts/ops/chaos_drill.py` changes the settings through the
admin API (as an operator would in *Ayarlar*), never the services themselves:

1. baseline visit;
2. `model.base_url` → `--dead-url` (default `http://127.0.0.1:9`, where nothing listens); after 20 s (the
   model service reads settings every 15 s) a synthetic visit must reach "done" with every answer within
   2 s (questions in the static order), and *Bağlantılar* must show `model` down with a new error;
3. `stt.adapter` `http`, `stt.url` → the dead address; a visit with voice consent opens the booth's speech
   socket and sends one second of a synthetic tone (no voice): the booth must answer with an error code
   (the kiosk then offers typing); a typed visit must reach "done"; *Bağlantılar* must show `stt` down;
4. the three settings are put back (also when a step fails) and one more visit must reach "done".

The lanes' burn (`onvizitctl slo`) is printed before and after.

## On the pod: `onvizitctl drill`

The kit carries the drill as a command of its own; nothing has to be copied, and no admin account is needed:

```sh
onvizitctl drill                         # model, stt, tts, appointments down one at a time (~2 min)
onvizitctl drill --only model,appointments --settle 30
```

- **What happens:** each service's address is set to a dead loopback port (`http://127.0.0.1:9`) through
  `onvizitctl settings set` (audited, the panel's own rules), the drill waits `--settle` seconds (20; the
  services read settings every 15 s), checks, and puts the old values back (also after a failure or
  Ctrl-C). Nothing reaches a hospital service during an outage.
- **Rows:** baseline visit; model down (visit done, every answer ≤ `--max-answer-ms` 2000, health shows
  `endpoint.model` unreachable); stt down and tts down (typed visit done, health shows the endpoint down);
  appointments down (a made-up 990 number gets the booth's single answer `404 lookup_no_result`,
  `/healthz/profile` names the outage, a test patient still reaches done); each `<name> back` (settings as
  before); restored visit. `drill: PASS (n/n)`; exit 0 on PASS, 1 on FAIL, 2 when refused.
- **Who:** the admin panel's acceptance test patients (or `--identities FILE`), typed answers only.
- **Production:** refused without `--force`, because the booth really loses each service for a while: run it
  outside clinic hours.

## Run of 2026-12-21

Version `0.0.0-drill` (branch `claude/hardening-15b`), build machine container, model and STT on the
devtools stand-ins on loopback (as the hospital's services are), then made unreachable.

| Check | Result |
| --- | --- |
| baseline visit | done, 25 questions, 3.6 s; answers p95 128 ms |
| model down: visit | done, 25 questions, 3.9 s; answers p95 125 ms, max 134 ms |
| model down: telemetry | `model` down, last error `unreachable` |
| STT down: booth told the kiosk | error `unreachable`, 0 transcripts, socket closed normally |
| STT down: typed visit | done, 33 questions, 7.6 s; answers p95 199 ms, max 393 ms |
| STT down: telemetry | `stt` down, last error `unreachable` |
| settings restored | all three back to their earlier values |
| restored: visit | done, 25 questions, 3.7 s |
| **Total** | **PASS 12/12** |

Burn after: `model-availability` 516 bad of 516 in 1 h (the stand-in's canned answers do not fit the lanes'
schemas, so every model call already counted as bad before the outage; with the real model this row is the
outage alone); `stt-availability` 1/1 (too few calls to page).

**Found by the first run, fixed on this branch:** the first run failed both telemetry checks: `model` and
`stt` showed **up** during the outage. With every service on 127.0.0.1 (the hospital layout), the endpoint
names were keyed by host only, so the inference service's own calls to the API were filed under whichever
endpoint had been set last. Names are now keyed by host and port (`onvizit_obs.endpoints.address_of`).
Also, a buffered STT session whose every utterance failed was recorded as `ok`; it is now
`connect_failed`/`upstream_error`, so the STT burn sees it.

## Rerun on the hospital server

On a commissioning pod with the real model and STT entered in *Ayarlar* (common set-up in README.md):

```sh
P=/opt/onvizit/current/venv/bin/python
$P chaos_drill.py --booth-url https://127.0.0.1:<booth-port> --admin-url https://127.0.0.1:<admin-port> \
  --admin-user drill-1 --admin-password-file /root/drill/pw --totp-secret-file /root/drill/totp \
  --identities /root/drill/ids.json --json-out /root/drill/chaos.json
```

Without `--totp-secret-file` it asks for the code from the authenticator app. If it is interrupted, check
*Ayarlar* › Model and Konuşmayı yazıya çevirme: the drill restores them in a `finally`, but a killed
process cannot. Exit 0 when every check passes.
