# API contract v1

All JSON. Base path `/api/v1`. Errors: `{"error": {"code": "string", "message_tr": "string", "retryable": bool}}`.
Timestamps ISO-8601 UTC. Ids are UUIDv7 strings. The browser never sees model names, prompts or raw scores.

## Booth (patient-web) — origin `onvizit.<domain>`

Auth: the booth device holds a Keycloak `booth` realm client credential (server side, in the Next.js BFF). A staff member signs in on P1 (`staff` realm, short session) to start each patient session. The session cookie `__Host-onvizit_booth` is bound to one patient session and is destroyed at P10 or after 10 min idle.

### `POST /booth/sessions`
Staff starts a session.
```json
{ "first_name": "string", "last_name": "string", "protocol_no": "string", "language": "tr" }
```
→ `201 { "session_id": "uuid", "resume_until": "ts", "state": SessionState }`
Identifiers are stored encrypted (column-level, key from OpenBao). Never logged.

### `GET /sessions/{id}/state` → `SessionState`
```json
{
  "session_id": "uuid",
  "screen": "consent|department|narrative|confirm|question|red|summary|readback|research|done",
  "department": { "code": "kardiyoloji", "name_tr": "Kardiyoloji" } ,
  "booked_department": { "code": "...", "name_tr": "..." },
  "progress": { "answered": 7, "estimated_total": 18, "fraction": 0.39 },
  "time_left_s": 240,
  "mode": "voice|typed",
  "question": Question | null,
  "red": { "script_id": "string", "text_tr": "string", "clip_url": "string|null" } | null,
  "pending_confirmations": [ExtractedFact],
  "can_finish_early": true
}
```
`progress.fraction` never decreases within a session (server clamps).

`Question`:
```json
{
  "item_id": "string",
  "kind": "yes_no|single_choice|multi_choice|free_text|number|scale",
  "text_tr": "verbatim pack text",
  "help_tr": "string|null",
  "options": [ { "code": "string", "text_tr": "string" } ],
  "unit": { "code": "mg", "text_tr": "miligram" } | null,
  "allow_skip": false,
  "allow_unknown": true,
  "tier": "T0|T1|T2",
  "clip_url": "/api/v1/clips/<sha256>.mp3 | null",
  "group_id": "string|null"
}
```
`yes_no` answers are `"yes"|"no"|"unknown"|"not_understood"`. `multi_choice` is never used for red-flag items.

### `POST /sessions/{id}/consent`
`{ "terms_version": "string", "scopes": ["care", "voice_recording", "research"] }` → `SessionState`

### `POST /sessions/{id}/department`
`{ "code": "string" }` → `SessionState`

### `POST /sessions/{id}/narrative`
`{ "text": "string", "source": "typed|voice", "stt_run_id": "uuid|null" }` → `SessionState`
Server runs extraction; facts land in `pending_confirmations`.

`ExtractedFact`:
```json
{ "fact_id": "uuid", "item_id": "string", "label_tr": "Göğüs ağrısı", "value_tr": "Var, 2 gündür",
  "value": {}, "spans": [ { "start": 12, "end": 30 } ], "source_text_ref": "narrative" }
```

### `POST /sessions/{id}/confirmations`
`{ "decisions": [ { "fact_id": "uuid", "decision": "confirm|reject|edit", "value": {} } ] }` → `SessionState`
Batch confirm is allowed (one tap "Hepsi doğru").

### `POST /sessions/{id}/answers`
`{ "item_id": "string", "value": any, "mode": "voice|typed", "client_ts": "ts", "skipped": false }` → `SessionState`
Idempotent on `(session_id, item_id, client_ts)`.

### `POST /sessions/{id}/finish-early`
`{ "reason": "tired|other" }` → `SessionState` (T0/T1 still enforced; server may return more T0/T1 questions before summary).

### `POST /sessions/{id}/mode`
`{ "mode": "voice|typed" }` → `SessionState`

### `GET /sessions/{id}/summary` → `PatientSummary`
```json
{
  "sections": [
    { "section_id": "complaint", "title_tr": "Şikâyetiniz", "items": [
        { "item_id": "string", "label_tr": "string", "value_tr": "string", "status": "answered|not_asked|unknown|skipped", "evidence": [ { "kind": "answer|narrative_span", "ref": "string" } ] } ],
      "approved": false, "clip_url": "string|null" }
  ],
  "readback_text_tr": "plain patient-view paragraph to be read aloud",
  "triage": { "level": "GREEN|YELLOW|RED", "patient_text_tr": "string" },
  "document_hash": "sha256"
}
```
Unasked T2 items render with status `not_asked`, never as negatives.

### `POST /sessions/{id}/summary/edits`
`{ "item_id": "string", "value": any }` → `PatientSummary`

### `POST /sessions/{id}/summary/approve`
`{ "section_ids": ["..."] | "all", "document_hash": "sha256" }` → `SessionState`

### `POST /sessions/{id}/readback`
multipart: `audio` (webm/opus), `document_hash`, `duration_ms`. → `{ "recording_id": "uuid", "transcript_match": 0.0-1.0 }`

### `POST /sessions/{id}/signature`
```json
{ "document_hash": "sha256", "attestations": ["read_aloud", "content_correct", "kvkk_ack"],
  "signature_png_b64": "string", "signed_at_client": "ts" }
```
→ `{ "signed_document_id": "uuid", "server_signature": "ed25519 base64", "key_id": "string" }`
The server signs canonical JSON of {summary, triage, readback recording hash, signature image hash, attestations}.

### `POST /sessions/{id}/research`
`{ "consent": true, "recording_id": "uuid|null" }` → `{ "withdrawal_code": "string" }` (only when flag `research_enabled` and ethics approval recorded).

### `GET /sessions/{id}/done` → `{ "visit_time": "ts|null", "location_tr": "string|null" }`

### Voice
- `WS /sessions/{id}/stt` — browser sends 16 kHz PCM16 mono frames; server relays to ElevenLabs realtime STT and emits `{ "type": "partial|final", "text": "string", "words": [ { "w": "string", "start_ms": 0, "end_ms": 0 } ], "stt_run_id": "uuid" }`.
- `GET /clips/{sha256}.mp3` — cached TTS audio, immutable, `Cache-Control: public, max-age=31536000, immutable`.
- `POST /tts` `{ "text_tr": "string" }` → `{ "clip_url": "string" }` (dynamic text; normalised by the number expander first; cached by hash).

## Clinician — origin `klinik.<domain>`, realm `clinician`
- `GET /clinician/worklist?date=YYYY-MM-DD&department=code` → `[ { "session_id", "patient_display", "protocol_no", "triage": "GREEN|YELLOW|RED", "status", "completed_at" } ]`
- `GET /clinician/notes/{session_id}` → `PreVisitNote` (from `onvizit_schemas`) with `evidence` links to answers, narrative spans and audio segments.
- `POST /clinician/notes/{session_id}/review` `{ "action": "accept|edit|reject", "item_id": "string|null", "value": any, "reason": "string|null" }`

## Ops — origin `ops.<domain>`, realm `ops`, served by `services/metrics` under `/ops/v1`
- `GET /ops/v1/overview?range=day|week|month|6m`
- `GET /ops/v1/monitors`
- `GET /ops/v1/slo`
- `GET /ops/v1/load`, `/ops/v1/funnel`, `/ops/v1/fatigue`
- `GET /ops/v1/safety`
- `GET /ops/v1/medlog?lane=ranker|planner|extraction|stt|triage&run_id=`
- `GET /ops/v1/packs`, `POST /ops/v1/packs/{id}/promote` (four-eyes)
- `GET /ops/v1/voice`
- `GET /ops/v1/models`, `PUT /ops/v1/models/{lane}` (four-eyes) — lane → {provider, endpoint, model, timeout_ms, enabled}
- `GET /ops/v1/access`, `GET /ops/v1/actions/pending`, `POST /ops/v1/actions/{id}/approve`
Every response carries `{ "source": "prometheus|loki|tempo|event_store|medlog", "updated_at": "ts", "data": ... }`. Empty data is `[]`/`null`, never invented.

## Service-to-service
- `services/api` → `services/inference` (internal, mTLS in k8s, shared token in compose):
  - `POST /internal/rank` `{ "session_id", "eligible": ["item_id"], "context": {...ids and codes only...}, "deadline_ms": 800 }` → `{ "item_id": "one of eligible", "run_id" }` or 504 → caller uses static order.
  - `POST /internal/plan` → `{ "add_items": ["item_id"], "run_id" }` (may only add from the pack's catalogue)
  - `POST /internal/extract` `{ "session_id", "text", "department", "catalogue": [item specs] }` → `{ "facts": [...], "yellow_review_candidates": [...], "run_id" }`
  - `POST /internal/summarise` → patient-view `readback_text_tr`, constrained to confirmed facts.
- Every lane call writes a MEDLOG record via `services/api` `POST /internal/medlog` (or direct DB write through the shared writer in `onvizit_api.medlog`).
