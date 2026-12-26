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
| `ONVIZIT_STT_GATE_MARGIN_DB` [`stt.gate_margin_db`] | `9` | 3–30; the gate opens this far over the room's noise floor, kept between −60 and −36 dBFS |
| `ONVIZIT_HEARING_INTERIM_MS` [`hearing.interim_ms`] | `0` | 0–10000; interim transcripts of a request/response endpoint (below); 0 = off |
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
pause. The gate's level follows the room: `stt.gate_margin_db` (9 dB) over the noise floor, never under
−60 dBFS nor over −36 dBFS (the fixed level it had before, which let a quiet patient through to no one: the
booth showed it heard and the endpoint got nothing). A voice under the level is counted
(`onvizit_inference_stt_gate_dropped_seconds_total`; a stretch of it ended by a pause also in
`onvizit_inference_stt_gate_missed_total`), and a booth that asked for hearing gets a `hearing` event for it
with `utterance` −1 (never transcribed), its verdict usually `far`/`quiet`. A failure of the relay's own
reading or sending is logged by its type, counted in `onvizit_inference_stt_relay_errors_total{stage}` and
recorded as `error`. The booth gets one `final` per utterance, and `partial` events first when the endpoint sends them. An
utterance that fails is reported as `{"type": "error", "code": <closed code>}` and listening goes on. A
request still running when the client goes away is cancelled.

The booth protocol is unchanged: binary PCM16 16 kHz frames, `{"type": "commit"}`, `{"type": "end"}`.

## Hearing

The STT lane has a small hearing service (`services/inference voice/hearing.py`): for every utterance it
measures the speech level (`rms_dbfs`), the room between words (`noise_dbfs`, an adaptive floor), the SNR,
the share of clipped samples, the speech ratio (speech windows between the first and the last one) and the
endpoint's confidence when it states one (`confidence`, the mean word `p`, or `exp` of the mean segment
`avg_logprob` of a `verbose_json` answer). Under the `hearing.*` thresholds (Settings › Speech to text, live)
it gives a verdict: `quality`, `distance` (far, good, close from level and SNR together) and one `reason`. A
booth that sends `{"type": "hearing", "on": true}` gets it as `{"type": "hearing", …}` right after the
`final`; others get the protocol as before. Each verdict is counted in
`onvizit_inference_stt_hearing_total{result, reason}`. Offline, no model, no paid service.

| Setting | Default | Meaning |
| --- | --- | --- |
| `hearing.quiet_dbfs` | `-34` | Speech under this is too quiet (too far); just above the relay's gate (RMS 500, −36 dBFS) |
| `hearing.loud_dbfs` | `-8` | Speech over this is too loud (too close) |
| `hearing.min_snr_db` | `12` | Speech less far over the room is heard poorly |
| `hearing.max_clipping_pct` | `1` | More clipped samples is too close |
| `hearing.min_speech_ratio` | `0.35` | A voice that is speech for less of its span keeps dropping out (pauses of 200 ms or more after 300 ms of speech, between phrases, are not counted in the span) |
| `hearing.min_confidence` | `0.55` | A transcript the endpoint is less sure of is checked |
| `hearing.prompts` (booth) | `true` | The booth's distance hint and Viva's hearing lines (signed, owner decision 162) |

**Voice activity.** The window decision, here and in the booth (`apps/patient-web/src/lib/vad.ts`), is an
energy + zero-crossing VAD with an adaptive noise floor: a 20 ms window is speech when it is 9 dB over the
floor (and over −60 dBFS) and crosses zero on fewer than 42 % of its samples (broadband hiss crosses on about
half; voiced speech far fewer); speech starts after 40 ms and ends after 200 ms of quiet. WebRTC-VAD (a WASM
build of its GMM) and Silero (an ONNX model of about 2 MB with onnxruntime-web) are both bundleable offline;
they were not chosen because the booth needs only "a voice or not, how loud, over what room" at a 20 ms
cadence on a kiosk, the server transcribes the words, and this detector has no download, no WASM, no worker,
the same code on both sides and tests on synthetic audio of known SNR. Viva's listening pose, her writing and
her nod follow this detector only: she nods at a pause after a phrase of at least 1.2 s of the patient's
speech, at most once every 6 s; never on a timer and never on what the page shows.

**Tones are not voices (the booth).** A hospital is full of tones (monitor beeps, alarms, the mains hum) that
pass the energy and zero-crossing test like a voice; a monitor beeping twice a second read as someone speaking
twice a second, so an answer's end-of-speech pause never came. In the booth a window is speech only when the
spectrum of the last 64 ms also has a voice's shape: a harmonic series on one fundamental between 70 and 600 Hz
with at least three of its first four harmonics present, holding 70 % or more of the peaks' energy (a peak is a
local maximum holding 0.3 % of the energy between 40 Hz and 5 kHz). A voice has every harmonic; Chromium's
fake-microphone beep, captured, is a 400 Hz square-ish wave with only the odd ones (1.2, 2, 2.8 kHz), so its 2nd
and 4th are missing; a tone has one peak, the mains hum leaves half its peaks off any series in the range. A
loud sound that is not a voice does not lift the room's floor either, so a voice that starts over a beeping room
still stands out of it. Level plays no part, so a quiet or older voice is heard as before
(`tests/unit/hearing.test.ts`: the hearing kit's voices at 0.3 and 0.004 peak, an older man's 95 Hz voice at
−45 dBFS, a voice in white noise at 10 dB SNR; the square-wave beep, a sine beep, a 1 kHz tone, a three-pulse
alarm, white noise and the hum are never speech). The server's gate is unchanged (it ends an utterance at
`max_utterance_ms`).

**Safety net (the booth's turn).** Whatever the detector takes for a voice, an answer ends anyway once it has
lasted `voice.answer_max_s` (default 20 s; the open story four times as long), `stage/turn.ts`. Nothing ends
it earlier while the patient is speaking: a sound that is not voice-like never counts as speaking, so the
usual pause already ends the answer (an earlier "same words for 2.5 s" rule was dropped: on the hospital's
speech service, which sends words only at the patient's pauses, it would have cut a patient mid-sentence). The e2e
`tests/e2e/stageBeeps.spec.ts` runs a visit on Chromium's beeping fake microphone: the words are taken at the
usual pause, within 8 s of them (2.4 to 4 s measured), with and without "what we heard".

**Booth.** The listening bar is the meter: its bars follow the live level, "Dinliyorum" takes an ellipsis
while a voice is heard, and a dot (named for assistive technology) says how the last utterance was heard
(the server's verdict, else the booth's own on its last stretch of speech). With `hearing.prompts` on, the
bar says "Biraz yaklaşın" / "Biraz uzaklaşın" when the voice is far or close, and on a poor verdict (or a
far or close voice the relay heard nothing of within 2 s) Viva says one of her hearing lines over the open
question, with a short lean toward the patient; the poorly heard words are dropped, at most once per
question and 15 s apart. The lines are keyed `hearing_far`, `hearing_close`, `hearing_noisy`,
`hearing_unclear`, phrase ids of `content/phrases` (signed with the hint and the meter's names, owner decision
162, 2026-12-23: `content/phrases/SIGNOFF.md`, `docs/review/signoff-162-hearing.md`); `hearing.prompts` is on at install.

The two clips (filmed 2026-12-23): `lean_in.mp4`, Viva leans a little toward the camera as if to hear better,
and `cup_ear.mp4`, Viva lifts her hand to her ear for a moment. Each is 1.52 s, starts and ends in the idle pose
and has the framing of `idle.mp4`. They are listed in `public/stage/clips/manifest.json` as the optional clips
`lean_in` and `cup_ear`, played once, unpaced. Where a clip is missing or fails to load, about 2 s of the turn
back toward the patient (`lookback`) stands in. How they were made: magi_2, 4 s at 1080p, with the master still as
both first and last frame, no audio; the motion (the first 2.7 s and 3.0 s) sped up to 1.52 s; near-white lifted
to pure white; 720x720 H.264 High, CRF 23, 12-frame GOP, faststart.

## Sneezes

Owner feature, v1.0.1 (wording owner-approved 2026-12-26): when the patient sneezes, Viva says «Çok yaşayın!»
over the open question and the same question stays open. A sneeze never counts as an answer, never reaches the
visit's log and never changes triage.

- **Relay** (`services/inference` `voice/sneeze.py`, standard library only, no model): a booth that sends
  `{"type": "sounds", "on": true}` has each utterance the silence gate closes looked at as well. **Every utterance
  is posted to the speech service as before: no audio is ever dropped, so the detector can never lose an
  answer** (orchestrator and C-MED, #271). When the detector took the utterance for a sneeze (one short, loud,
  broadband burst: 100–700 ms, peak at least −32 dBFS and 25 dB over the room, a sharp attack, a high
  zero-crossing rate; no voice to speak of before it or after it, 20 ms at most) and the speech service heard no
  words in it (an empty final, as it answered every sneeze tried on the pod), the booth also gets
  `{"type": "sound", "kind": "sneeze", "stt_run_id": …}` after that final, and no hearing event for it. Any words
  make it an ordinary answer, with no sneeze told. Counted in `onvizit_inference_stt_sneezes_total`.
- **Booth** (`stage/sneeze.ts`, `hooks/useStt.ts` `sounds`): the line is said as an aside (like a hearing line)
  when `voice.bless_sneeze` is on (on at install), speech is allowed, she is not speaking herself and she has
  not said it in the last 10 s (one blessing per burst of sneezes). Lines: owner decision 226, signed 2026-12-26, in Turkish, English, Arabic
  and Russian (`docs/review/bless-sneeze-2026-12.md`).
- **Measured** on seeded synthetic sounds (`services/inference/tests/sounds.py`, license-free, 200 seeds each):
  sneezes 46/200 taken for one: those without a voiced "haa-" before the burst, about one in four of the
  generator's; a sneeze after a voiced "haa-" is never blessed (C-MED: voice before the burst may be an answer).
  Coughs 2/200 (1 %); speech, a loud word, a shush, a clap, a door, beeps and rustling 0/200 each. A one- to
  three-syllable answer said 0, 0.2 or 0.5 s before a sneeze in the same utterance: never taken for one (0/180).
  CI pins these (`test_voice_sneeze.py`), and that a word within 0.7 s of a sneeze, before or after it, is always
  posted and comes back as the answer. A cough taken for a sneeze costs one «Çok yaşayın!».
- **Turkish short answers** (asked for by C-MED, 2026-12-26): 15 answers (evet, hayır, var, yok, çok, az,
  bilmiyorum, ıhı, hı hı, hiç, şu, şimdi, şeker, şişti, şurası ağrıyor) rendered with the Mac's built-in Turkish
  system voice, **not the project voice**, at 140, 180 and 220 words a minute. Each was played at two levels (about
  −12 and −3 dBFS) over two room-noise floors (−62 and −48 dBFS), alone and 0.3 s before and after a sneeze in the
  same utterance (180 utterances each). The samples are not in the repository.

  | Case | Taken for a sneeze |
  | --- | --- |
  | The answer alone | 0/180 |
  | The answer, then a sneeze | 0/180 |
  | A sneeze, then the answer | 2/180 (hayır, hı hı; the louder floor) |

  The two after a sneeze are still posted. When the speech service hears the word, it is the answer and there is
  no blessing; she blesses only when the transcript comes back empty.
- **On the pod**: `onvizit_inference_stt_sneezes_total` shows how often she blessed. If it runs high in a day,
  turning `voice.bless_sneeze` off is the owner's decision.

## Interim transcripts

The hospital STT is OpenAI-style `POST /v1/audio/transcriptions` (multipart, not streaming): it answers
once per request, so no partial can come while the patient speaks, whatever the relay does (`stt.mode =
streaming` asks for newline-delimited events, which that endpoint does not send). The booth therefore shows
a "Dinliyorum…" state driven by voice activity. With `hearing.interim_ms` > 0 the relay also posts the
utterance so far as a separate request every `interim_ms` of speech (at most one in flight, never in the
utterance queue) and sends the answer as a `partial`; the `final` replaces it.

Measured with a stub endpoint (`tests/test_voice_hearing.py`, the relay itself in scaled real time; each
request takes 0.25 s + 0.1 × the audio seconds, which brackets the site's 0.2–1.3 s), median of 3, final
after the end of speech (it includes the 0.7 s pause that ends the utterance):

| Endpoint | Speech | `interim_ms` 0 | `interim_ms` 2000 | Requests (on) |
| --- | --- | --- | --- | --- |
| one request at a time (a single model worker) | 2 s | 1.56 s | 1.52 s | 2 |
| | 4 s | 1.68 s | 1.66 s | 3 |
| | 6 s | 1.87 s | 1.90 s | 4 |
| | 10 s | 2.32 s | 2.48 s | 6 |
| parallel | 2–10 s | 1.50–2.37 s | 1.42–2.30 s | 2–6 |

The final is at most about 0.15 s later (one worker, long answers), and the first words show about 2.3 s
after speech starts, but the endpoint transcribes 2 to 3 times as much audio (a 10 s answer: 2 + 4 + 6 + 8 +
10 s instead of 10 s). On a pod whose one GPU also runs the model lanes that load is not free, so the
setting is off by default; switch it on (2000) where the STT endpoint has headroom.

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
