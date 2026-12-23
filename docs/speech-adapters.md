# Speech adapters and live speech (RB-16)

Code: `services/inference/src/onvizit_inference/voice/`. Contract: `docs/contracts/onprem-v1.md` section 7.

## What is where

| File | What it holds |
| --- | --- |
| `adapters/base.py` | `TtsAdapter`, `SttAdapter`, `SttSession`, `AdapterError` and its closed codes |
| `adapters/http_tts.py` | One POST per line; wire shapes `contract` and `audio_speech` |
| `adapters/http_stt.py` | One POST per utterance; wire shapes `contract` and `multipart`; `buffered` and `streaming` answers |
| `adapters/elevenlabs.py` | Today's cloud provider (text-to-speech and realtime speech-to-text), moved behind the contracts |
| `adapters/fake.py` | In-process adapters that call nothing: silence, and an empty transcript unless a test registered one |
| `stt.py` | The relay between the booth's WebSocket and a speech-to-text session, with the silence gate |
| `tts.py` | The clip cache (`ClipService`), unchanged |
| `live.py` | Live speech for lines with no pre-rendered clip |

## Settings

Read from the environment of the inference service. The names in brackets are the runtime-settings keys of
contract section 8. The defaults keep today's deployment as it is.

| Variable | Default | Meaning |
| --- | --- | --- |
| `ONVIZIT_STT_ADAPTER` [`stt.adapter`] | `elevenlabs` | `elevenlabs`, `http` or `fake` |
| `ONVIZIT_STT_URL` [`stt.url`] | empty | Full endpoint address, for example `http://127.0.0.1:8791/transcribe` |
| `ONVIZIT_STT_MODE` [`stt.mode`] | `buffered` | `streaming` adds `stream=true` and forwards partial events from the answer |
| `ONVIZIT_STT_WIRE` | `contract` | `contract` (WAV body, `?language=`) or `multipart` (form with `file`) |
| `ONVIZIT_STT_TIMEOUT_MS` [`stt.timeout_ms`] | `8000` | 500–30000 |
| `ONVIZIT_STT_SILENCE_COMMIT_MS` [`stt.silence_commit_ms`] | `700` | 300–2000 |
| `ONVIZIT_STT_API_KEY` [`stt.api_key`] | empty | Sent as a bearer token when set |
| `ONVIZIT_TTS_ADAPTER` [`tts.adapter`] | `elevenlabs` | `elevenlabs`, `http` or `fake` |
| `ONVIZIT_TTS_URL` [`tts.url`] | empty | Full endpoint address, for example `http://127.0.0.1:8792/speech` |
| `ONVIZIT_TTS_WIRE` | `contract` | `contract` (`text`, `format`) or `audio_speech` (`input`, `response_format`) |
| `ONVIZIT_TTS_VOICE` [`tts.voice`] | `default` | Sent as `voice` |
| `ONVIZIT_TTS_FORMAT` [`tts.format`] | `mp3` | `mp3` or `wav` |
| `ONVIZIT_TTS_TIMEOUT_MS` [`tts.timeout_ms`] | `4000` | 500–30000 |
| `ONVIZIT_TTS_LIVE_DEADLINE_MS` [`tts.live_deadline_ms`] | `2500` | 300–10000 |
| `ONVIZIT_TTS_API_KEY` [`tts.api_key`] | empty | Sent as a bearer token when set |
| `ONVIZIT_LIVE_SPEECH_TTL_S` | `7200` | Live speech of a visit that never closed is removed after this long |

An endpoint host is added to the outbound allow-list only while its adapter is `http`.

## Voices by sex (owner decision 164)

Each character is only ever given a voice of its own sex: Viva is female, Vida is male, Vela is female
(owner decision 172). Today the on-prem endpoint gets one voice for every line, `tts.voice` (sent as `voice`), and every
on-prem line is Vela's (owner decision 103). `voices.vela.on_prem_voice` names Vela's own voice; empty, it is
`tts.voice`. The cloud voices are `voices.viva.cloud_voice_id` and `voices.vida.cloud_voice_id`
(`voice/characters.py` hands each generator the voice of the character it renders, and refuses one of the
other sex).

The on-prem engine's API does not say which sex a voice has, so the sexes are listed:

- **Shipped:** `packages/protocols/src/onvizit_protocols/voice_catalogue.json`. `cloud` holds the cloud voice
  ids, with the gender label the provider's voice list gives; `on_prem` holds voice names. To add one, add
  `"<voice>": {"sex": "female" | "male", "name": "...", "language": "tr"}` under the right provider, then run
  `uv run pytest packages/protocols/tests/test_voices.py`. That release then knows the voice.
- **On one pod:** the voices installed on the hospital's engine go in `voices.on_prem_sexes`, under
  *Settings › Voice* or with `onvizitctl settings set voices.on_prem_sexes` (JSON `{"<voice name>": "female"}`,
  at most 16). The name is exactly what is sent as `voice`.

A voice of the other sex is refused when it is saved and when a line is rendered. A voice of unknown sex is
used but reported: `onvizitctl verify` (clip manifest) and `onvizitctl acceptance` (row `voices by sex`)
warn until it is listed.

## Always listening

With an adapter that is not streaming (`http`, `fake`) the relay keeps the microphone open and needs no talk
button. A gate over 20 ms windows drops the quiet room, keeps the last 300 ms before speech, and commits the
utterance after `stt.silence_commit_ms` of quiet, on the client's `commit`, on `end`, or after 30 s without a
pause. The booth gets one `final` per utterance, and `partial` events first when the endpoint sends them. An
utterance that fails is reported as `{"type": "error", "code": <closed code>}` and listening goes on. A
request still running when the client goes away is cancelled.

The booth protocol is unchanged: binary PCM16 16 kHz frames, `{"type": "commit"}`, `{"type": "end"}`.

## Live speech

Internal routes of the inference service, for the `api` caller only:

| Route | Answer |
| --- | --- |
| `POST /internal/speech/live` with `{"session_id", "line_id", "text", "language"}` | `200 {"status": "ready", "mime", "bytes"}`, or `{"code"}` (below) |
| `GET /internal/speech/live/{session_id}/{line_id}` | The audio, `Cache-Control: private, no-store`; `404` when not held |
| `DELETE /internal/speech/live/{session_id}/{line_id}` | Barge-in: stops a synthesis in flight and drops the line |
| `DELETE /internal/speech/live/{session_id}` | The visit closed: every line of it is removed |

Refusal codes: `not_configured` (503), `deadline` and `timeout` (504), `cancelled` (409),
`numeral_after_normalisation`, `language_unavailable` and `invalid_line` (422), `too_many_lines` (429), and
with 502 the adapter codes `unreachable`, `http_4xx`, `http_5xx`, `not_audio`, `bad_response`, `quota` and
`too_large` (an answer over 8 MiB). On any of them the caller shows the line as text.

The text is written out with the same no-numeral rule as every clip before an adapter sees it. The audio is
held in memory only, at natural speed; the request body takes no speaking rate. Logs carry a code, a duration
and a size.

## Wiring a real endpoint

1. Set the adapter to `http`, the address, and the wire shape that matches. If neither shape matches, add an
   entry to `WIRES` in the adapter file, or write one adapter file beside it.
2. Run the conformance suite against the endpoint:

   ```
   cd services/inference
   ONVIZIT_TEST_TTS_URL=http://127.0.0.1:8792/speech ONVIZIT_TEST_STT_URL=http://127.0.0.1:8791/transcribe \
     uv run pytest -q -o addopts="" tests/adapters -k ContractWire
   ```

   `-k ContractWire` picks the classes of the `contract` shape; use `-k StandInWire` for the other one. Tests
   that need a fault injected are skipped against a real endpoint.
3. Required of the endpoint: no retention and no request-body logging.
