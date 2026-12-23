# ADR 0002 — Models, serving and voice

Status: accepted (lead decision; owner decisions on hosting, cross-border transfer and GPU billing included)
Date: 2026-12-10

## Context

Önvizit runs four LLM lanes (planner, extraction, patient-view summary, next-question ranker), a
streaming Turkish speech-to-text and Turkish text-to-speech at a hospital booth. Constraints:

* Turkish first, patient copy at B1 with the "siz" form, clinical history-taking vocabulary.
* The ranker sits on the answer path: p95 well under its 800 ms deadline, otherwise static order.
* The LLM never makes triage decisions (P1–P5); its outputs are constrained, validated and confirmed.
* Open weights with a permissive licence, swappable per lane from the ops console.
* AWS GPU quota is exhausted in every region the account can launch into.
* Budget: the GPU must never bill while idle.

## Decision

### Main LLM and ranker: the designated on-prem model

No model, checkpoint or family name is written in this repository (owner rule: the repository is
public). The served name is `ONVIZIT_LLM_MODEL` (`defaults.model.name` on the pod) and the managed
GPU's checkpoints are `ONVIZIT_GPU_CHECKPOINTS`; both are set at install time, never committed.

* Apache-2.0; strong multilingual instruction following including Turkish; the instruct
  release used is non-thinking only, so no reasoning tokens inflate latency.
* Mixture of experts with a small active parameter count: decode speed of a small dense model
  with the knowledge of a large one. One model serves all four lanes, so one GPU and one prefix
  cache serve the whole session.
* Served by vLLM (OpenAI-compatible API) with:
  * `--enable-prefix-caching`: system prompts and catalogues repeat across calls in a session;
  * structured outputs, asked for with the OpenAI field `response_format` (`json_schema`, strict; a
    closed choice such as the ranker's id is the object `{"answer": <one of the ids>}`), so any
    OpenAI-compatible server takes the request (the vLLM-only `structured_outputs` field is not sent;
    `model.json_mode` steps down to `json_object` or to the schema in the prompt, see
    `services/inference/.../llm.py`). The ranker can only emit one eligible id, typically 1–5 tokens; extraction
    item ids are an enum over the catalogue; the planner can only name unplanned catalogue ids;
    the summary must cite fact ids per sentence.
  * temperature 0.
* Checkpoints per GPU (revision-pinned, from `ONVIZIT_GPU_CHECKPOINTS`): a 4-bit (AWQ) checkpoint on
  24–48 GB Ampere cards (A10, A6000, A100 40 GB), the official FP8 checkpoint on
  Hopper. MEDLOG `model_id` is the logical id; `model_version` records checkpoint@revision plus the
  prompt file hash (`extraction.v1:<sha12>`).
* Per-lane swap through the model registry (`GET /internal/models` from services/api, 15 s cache,
  env fallback): e.g. a medical-domain model for extraction/summary, or a small model of the
  same family as a dedicated low-latency ranker. A lane points either at the
  managed GPU (`provider: lambda_managed`) or at any allow-listed OpenAI-compatible endpoint.

#### Alternatives considered

| Option | Why not (now) |
|---|---|
| A dense 27B medical-domain model | Better English medical knowledge, weaker Turkish colloquial understanding, dense 27B is ~3–4× slower to decode than the mixture-of-experts model on the same GPU, a narrower licence rather than Apache-2.0. Kept as a registry swap for extraction/summary experiments. |
| Dense 70B-class models | Do not fit a 24 GB card; 2× the hourly cost for little gain on constrained extraction. |
| A 4B / 8B model of the same family for everything | Fast and cheap; noticeably weaker on Turkish negation/hedging in extraction. Good ranker candidate. |
| Hosted APIs (OpenAI, Anthropic, Google) | Cross-border transfer to another processor with broader data use terms; no per-token cost control; harder to pin versions. |
| "Abliterated"/"uncensored" variants | Rejected. Refusal removal is weight surgery that also degrades calibration, instruction following and safety behaviour; standard instruct models take clinical histories without refusing (the eval harness reports refusals as invalid outputs, so this is measured on the golden sets once the GPU is up), and the LLM never makes triage decisions, so there is nothing a refusal could block that we need. |

### Serving location: Lambda Cloud on-demand

* AWS GPU quota is exhausted, so the owner approved Lambda Cloud as the backup provider: 1× A10
  24 GB (US regions; A100 then H100 fallback by availability), vLLM behind an API key and TLS.
* Instances cannot be stopped, only terminated, so the inference service runs a **GPU lifecycle
  controller** (`onvizit_inference.gpu`): launch on demand (`POST /internal/gpu/warm` from the booth
  BFF at staff sign-in and from ops, optional clinic-hours pre-warm), terminate after 20 idle
  minutes with no active session, one instance maximum, a daily runtime cap, reconciliation of
  strays on restart, only instances named `onvizit-llm*` ever touched. Model weights persist on a
  Lambda filesystem in the instance's region so warm starts skip the download.
* While the GPU is not `ready`, lanes degrade immediately: rank → 503 (api uses static order),
  extract → no facts (patient answers the scripted questions), plan → no additions, summary →
  deterministic template from confirmed facts. Recorded as `outcome=degraded` in MEDLOG and in
  `onvizit_inference_degraded_total`.
* Cold-start budget ≤ 15 min (6–12 min measured design estimate with a warm weights cache), hence
  the 15-minute pre-warm lead. Cost at $1.29/h (A10, 2026-12-10): ≈ $6.50 per clinic day on demand,
  $12.58 if held for the whole clinic window, hard cap $14.19/day. Details in `infra/lambda/README.md`.
* TLS by Caddy with a public certificate for `<ip-dashed>.sslip.io` (TLS-ALPN-01, only 443 open via a
  dedicated per-region firewall ruleset); per-launch random API key; the inference service's egress
  allow-list admits the node's host only while it is up.

### Data protection (owner decision)

* KVKK and TİTCK approved processing on the US-hosted LLM **for anonymised text only**.
* Lanes call the LLM only when the session carries consent scope `ai_processing_cross_border`
  (services/api passes `ai_processing_cross_border: true`); otherwise they degrade as above.
* Strict anonymiser before any LLM call: patient name tokens and protocol number (sent transiently by
  services/api, never stored or logged), TC kimlik numbers, any other run of 7+ digits, phone numbers,
  e-mail addresses, street addresses (mahalle/sokak/cadde/bulvar/apartman/site + numbers), dates of
  birth and full dates. Spans the model reports are mapped back to the original text; facts whose
  span touches a redaction are dropped.
* Nothing patient-derived is logged: MEDLOG stores sha256 references (`input_ref` over the
  anonymised text actually sent, `output_ref`), metrics carry lane/outcome labels only.

### Speech

* **STT: ElevenLabs Scribe realtime** — `wss://api.elevenlabs.io/v1/speech-to-text/realtime`,
  `model_id=scribe_v2_realtime` (the API default; `scribe_v3_live` available as a registry swap),
  `language_code=tr`, `audio_format=pcm_16000`, `commit_strategy=vad`, `include_timestamps=true`,
  `xi-api-key` header. Audio as `input_audio_chunk` messages; `partial_transcript` and
  `committed_transcript_with_timestamps` are relayed to the booth as `partial`/`final` events with
  word timings. Verified against the current API reference (Context7) on 2026-12-10.
* **TTS: ElevenLabs `eleven_multilingual_v2`**, voice `Hvrobr8BhLPfiaSv2cHi` ("Gamze Özdemir",
  Turkish, Istanbul accent, calm narrator), `output_format=mp3_44100_128`, fixed `seed`.
  `GET /v1/models` (2026-12-10) lists Turkish for multilingual_v2, v3, v4, flash/turbo v2.5; the voice
  lists multilingual_v2 among its high-quality base models. Multilingual v2 is ElevenLabs' most stable
  model for verbatim reading, which matters more here than expressiveness; `eleven_v4` is a registry
  swap. `language_code` is not sent (not supported on multilingual_v2). Voice and model are
  configurable via registry (`tts` lane) or env.
* **One delivery for every line.** Each line is a separate request, and with the voice's stored
  defaults prosody, pitch and energy drifted between lines (owner: "tonation is so different between
  messages"). Every request — clipbuild and on-demand `/tts` alike — now sends explicit
  `voice_settings`: `stability=0.75` (high: calm, even, little run-to-run variation),
  `similarity_boost=0.8`, `style=0` (no exaggeration), `use_speaker_boost=true`, `speed=1.0` (the
  booth already plays at 1.15× client-side), plus the fixed `seed` and the same `output_format`
  everywhere. Env: `ONVIZIT_TTS_STABILITY`, `ONVIZIT_TTS_SIMILARITY_BOOST`, `ONVIZIT_TTS_STYLE`
  (0–1), `ONVIZIT_TTS_SPEAKER_BOOST`, `ONVIZIT_TTS_SPEED` (0.7–1.2), `ONVIZIT_TTS_SEED`
  (0–4294967295); out-of-range values fail startup. Fields verified against the current API reference
  (Context7) on 2026-12-10. `previous_text`/`next_text` are not used: clips are cached by content and
  played in any order, so a line has no fixed neighbour. No server-side audio processing.
* **Voice fingerprint.** `Voice.fingerprint` (16 hex of sha256 over voice, model, output format, seed
  and voice settings) is part of a clip's identity without changing its key (still sha256 of the
  normalised text, P11): the manifest entry carries `voice_settings` and `settings_sha`, the store
  records it (S3 metadata `voice-fingerprint`, or a `<sha>.voice` sidecar), and a clip with another
  fingerprint is treated as missing — clipbuild re-renders it, `/tts` re-synthesises it and returns
  `clip_url` with `?v=<fingerprint>` so the immutable browser cache cannot replay old audio.
  `verify_manifest.py` reports stale clips of signed wording as a warning (one summary line) and fails
  on them with `--strict-settings`. The clips rendered before this change carry no fingerprint, so they
  are stale until re-rendered: `python -m onvizit_inference.clipbuild --dry-run` prints the cost
  (11,714 characters for the 283 Turkish clips; 44,742 with `--languages en,ar,ru`), `--yes` renders
  (owner approval for the spend). Pre-rendered clip URLs from services/api carry no `?v=`, so after a
  re-render clear the booth browsers' cache (or wait for a fresh kiosk profile).
* All scripted `text_tr` (questions, options, RED scripts, fixed booth phrases) is normalised with
  `onvizit_protocols.to_spoken_tr` (no numerals reach TTS, P12), hashed (sha256 of the normalised
  text, P11) and pre-rendered once by `clipbuild` into object storage; `content/clips/manifest.json`
  maps hash → object key, voice, model, voice settings and their fingerprint, size and audio hash. The account is pay-as-you-go
  (~65k characters), so clipbuild skips rendered hashes, prints the character total, and needs
  `--yes`. Dynamic text uses the same normalise-hash-cache path.

### Prompt optimisation

Owner decision: use whichever method gives the best results for the budget. The harness
(`evals/onvizit_evals/optimise.py`) supports DSPy GEPA (default: reflective instruction evolution,
sample-efficient, good with small golden sets) and MIPROv2 (instruction-only); before/after numbers
are measured through the production lane code on a held-out split and a new prompt version is
written only when the held-out metric improves. Constrained decoding does most of the format work,
so instruction optimisation targets semantics (negation, hedges, unit conversion).

Prompt versions live in `services/inference/src/onvizit_inference/prompts/<lane>.v<N>.md`; the highest
version is active and `ONVIZIT_PROMPT_<LANE>=v<N>` pins an older one for rollback (the tag with the
file hash is in every MEDLOG `model_version`). After the 2026-12-10 eval, hand-written versions
`extraction.v3`, `ranker.v2` and `summary.v2` became active (v2/v1/v1 kept). `ranker.v2` reasons over a
hidden differential: JSON-schema output with up to five working hypotheses (internal only, never
shown, never used by triage or the summary; MEDLOG keeps only a hash), a per-candidate
"discriminates/value" score and a pick constrained to the eligible slice. Code drops answered items,
keeps the frontier's precedence groups, lets the model's own scores decide and returns non-200 on
invalid output or deadline, so P3/P4 are unchanged. The JSON costs output tokens: its p95 against the
800 ms deadline is measured live before relying on it; `ranker.v1` (guided choice of one id) is the
rollback. Precision is enforced in
code where it can be: besides the answer-support check, the extraction lane drops a yes/no "no" whose
quote holds no negation and an "unknown" whose quote holds no uncertainty cue, in the session
language. The summary validator compares numbers by value (digits and Turkish number words through
`to_spoken_tr`), per sentence, and grounds clinical terms in any fact of the same summary.

## Consequences

* One open model and one GPU type to operate; per-lane swaps without redeploying.
* The booth works without the GPU (degraded but safe), so GPU outages and cold starts never block
  a patient; red-flag coverage and triage are unaffected because they never depended on the LLM.
* Cross-border processing depends on consent and on the anonymiser; both are tested
  (`services/inference/tests/test_pii.py`, `test_extract.py`).
* Running more than one inference replica requires moving the controller to a single leader
  (pilot: `replicas: 1`).
