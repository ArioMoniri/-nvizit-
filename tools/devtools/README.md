# onvizit-devtools

Developer tools for the on-prem rebuild. Test code only: this wheel is never part of the pod bundle, and
service source may not import it (`.importlinter`).

| Part | Module | What it is |
|---|---|---|
| Model stand-in | `onvizit_devtools.model` | `POST /v1/responses` with `model`, `instructions`, `input`; flat or nested answer, usage on or off, canned output per task key |
| STT stand-in | `onvizit_devtools.stt` | `POST /v1/audio/transcriptions` (multipart); transcript registered per audio, or carried in the file name |
| TTS stand-in | `onvizit_devtools.tts` | `POST /v1/audio/speech` (JSON); a tone whose length follows the text; refuses digits and a speaking rate |
| Appointment stand-in | `onvizit_devtools.appointment` | `POST /v1/appointments/lookup` with `{"tc"}`; none, one or several appointments, identifiers, previous-visit context |
| Synthetic identities | `onvizit_devtools.identities` | Seeded TC numbers (valid check digits, prefix `990`), role-word names only |
| Contract kits | `onvizit_devtools.contracts.*` | Test classes every real adapter must pass |
| Fixtures | `onvizit_devtools.fixtures` | `model_stub`, `stt_stub`, `tts_stub`, `appointment_stub`, `identities` |

The STT, TTS and appointment wire shapes are ours until the real services are handed over. When one is,
the adapter's mapping changes; the kit stays.

## Rules the stand-ins keep

- They bind to a loopback address only (`127.0.0.1`, `::1`, `localhost`); any other host is refused.
- Every answer carries the header `x-onvizit-stub: <kind>` and `GET /_stub` describes the stand-in, so a
  service can tell a stand-in from a real endpoint.
- Nothing is written to stdout, stderr or a log. Request bodies stay in memory for assertions.
- TC numbers are generated at run time; none is written in the repository. The prefix is a project
  convention, not an official reserved range, so a number is never paired with a name that reads as a
  person's, and the appointment kit never sends a generated number to a real service.

## Behaviours

All four: `ok`, `slow`, `error`, `malformed`, `over_ceiling`, plus a latency added to every request and an
in-flight counter with a ceiling (default 256). Requests over the ceiling get `429` and are counted;
`stub.assert_ceiling_respected()` fails the test if any happened.

| Stand-in | Extra behaviours |
|---|---|
| model | `truncated` (output cut in half), `empty`, `think` (reasoning block first), `reject_optional` (400 on `max_output_tokens`, `temperature`, `text`) |
| stt | `silence` (empty text); `stream=true` in the form gives `partial` … `final` lines |
| tts | `not_audio` (200 with a JSON body) |
| appointment | set by the registered case: `single`, `multiple`, `none`, `with_context`, `with_context_text`, `no_time`, `bare`; an unregistered TC is `404 no_match` |

In a test:

```python
pytest_plugins = ["onvizit_devtools.fixtures"]  # conftest.py


def test_lane_falls_back(model_stub):
    model_stub.stub.canned["note.v1"] = '{"yakinma": "..."}'
    model_stub.stub.faults.set("error", times=1)  # next request only
    endpoint = model_stub.base_url + "/v1/responses"
```

From another process (the simulator):

```
python -m onvizit_devtools serve model --port 8790      # prints {"stub": "model", "url": "http://127.0.0.1:8790"}
python -m onvizit_devtools serve appointment --seed 7 --cases 14
curl -X POST http://127.0.0.1:8790/_stub/behaviour -d '{"behaviour": "slow", "times": 3, "slow_ms": 4000}'
curl -X POST http://127.0.0.1:8790/_stub/reset
curl http://127.0.0.1:<port>/_stub/cases                # appointment stand-in: scenario and TC of each case
```

`--port 0` picks a free port. The model endpoint in a service's configuration is then
`http://127.0.0.1:8790/v1/responses`.

## Contract kits

An adapter's test module subclasses the kit and fills in two hooks, plain or `async`:

```python
from onvizit_devtools.contracts.model import ModelAdapterContract


class TestResponsesAdapter(ModelAdapterContract):
    async def complete(self, url, *, model, instructions, input_text, timeout_s):
        return await adapter_for(url, model).complete(instructions, input_text, timeout_s)

    def error_code(self, exc):
        return exc.code
```

| Kit | Hooks | Real endpoint from |
|---|---|---|
| `contracts.model.ModelAdapterContract` | `complete`, `error_code` | `ONVIZIT_TEST_MODEL_URL`, `ONVIZIT_TEST_MODEL_NAME` |
| `contracts.stt.SttAdapterContract` | `transcribe`, `error_code` | `ONVIZIT_TEST_STT_URL` |
| `contracts.tts.TtsAdapterContract` | `synthesize`, `error_code` | `ONVIZIT_TEST_TTS_URL`, `ONVIZIT_TEST_TTS_VOICE` |
| `contracts.appointment.AppointmentAdapterContract` | `find`, `outcome` | `ONVIZIT_TEST_APPOINTMENT_URL`, `ONVIZIT_TEST_APPOINTMENT_TC` |

Without the URL variable a kit starts its own stand-in. With it, the kit calls that endpoint and skips
every test that needs a fault injected. Error codes come from one closed set (`unreachable`, `timeout`,
`http_4xx`, `http_5xx`, `not_audio`, `bad_response`, `language_unavailable`, `quota`); the lookup adapter
reports `no_match` or `unavailable`. An error may carry its code only: the kits fail an adapter whose
error text holds the prompt, the transcript, the spoken text or the identity number.

With the hooks left as shipped, every test of a kit fails.
