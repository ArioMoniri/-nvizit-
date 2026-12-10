# API contract v1

All JSON. Base path `/api/v1`. Errors: `{"error": {"code": "string", "message_tr": "string", "retryable": bool}}`.
Timestamps ISO-8601 UTC. Ids are UUIDv7 strings. The browser never sees model names, prompts or raw scores.

## Booth (patient-web) — origin `onvizit.<domain>`

Auth: the booth device holds a Keycloak `booth` realm client credential (server side, in the Next.js BFF). A staff member signs in on P1 (`staff` realm, short session) to start each patient session. The session cookie `__Host-onvizit_booth` is bound to one patient session and is destroyed at P10 or after 10 min idle.

### `GET /booth/departments` → `[ { "code": "string", "name_tr": "string" } ]`
From the loaded `PackRegistry`. No authentication (no personal data).

### `POST /booth/sessions`
Staff starts a session. Staff JWT (realm `booth`, role `booth_staff`) in `X-Staff-Authorization: Bearer <jwt>`
(sent by the booth BFF) or, if absent, `Authorization: Bearer <jwt>`.
```json
{ "first_name": "string", "last_name": "string", "protocol_no": "string", "language": "tr", "booked_department": "code|null" }
```
→ `201 { "session_id": "uuid", "resume_until": "ts", "state": SessionState }`
Identifiers are stored encrypted (column-level, key from OpenBao). Never logged.
Sets `__Host-onvizit_booth` (Secure, HttpOnly, SameSite=Strict, Path=/). Every `/sessions/{id}/…` call below
requires that cookie for that session; it is destroyed by `GET /done`, by withdrawing `health_data_processing`,
or after 10 min without a request (`401 session_idle`).

### `POST /booth/sessions/{id}/resume`
Staff (same auth as above) re-issues the booth cookie for an unsigned session within 7 days of its start
(`410 resume_window_closed` otherwise). → `SessionState`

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
```json
{ "terms_version": "string",
  "scopes": ["health_data_processing", "ai_processing_cross_border", "voice_recording"],
  "text_sha256": { "<scope>": "sha256 hex of the consent text shown for that scope" } }
```
→ `SessionState`. Every scope in `scopes` needs its `text_sha256` (`422 consent_text_hash_required`).

| Scope | Required | Effect when absent |
|---|---|---|
| `health_data_processing` | yes (KVKK md.6 açık rıza) | `422 consent_required`; session cannot start |
| `ai_processing_cross_border` | no (KVKK md.9) | no AI lanes: static question order, no extraction, no planner, deterministic read-back text |
| `voice_recording` | no | voice mode, voice narrative, STT and read-back recording are refused (`403 consent_required`); the read-back is attested by checkbox only |
| `research` | separate, later (`POST /research`) | — |

The ledger stores terms version and text hash per scope; both go into the signed document. Text sent to
inference is anonymised first (names, protocol number, TC kimlik, phone, e-mail, addresses, dates of birth).
Consent errors: `403 { "error": { "code": "consent_required", "scope": "<scope>", ... } }`.

### `POST /sessions/{id}/consent/withdraw`
`{ "scopes": ["voice_recording" | "ai_processing_cross_border" | "health_data_processing" | "research"] }` → `SessionState`.
Withdrawing `health_data_processing` closes the session and clears the cookie.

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

### `POST /sessions/{id}/red/acknowledge`
Staff confirms they have taken over a RED session. Booth cookie **and** staff JWT in `X-Staff-Authorization`.
Only on `screen = red` (`409 invalid_screen` otherwise). Appends `red_acknowledged { staff_sub, script_id }`
(an API-only event, not replayed by the protocol engine) and an `admin_audit.v1` record. Idempotent. → `SessionState`

### `POST /sessions/{id}/summary/approve`
`{ "section_ids": ["..."] | "all", "document_hash": "sha256" }` → `SessionState`

### `POST /sessions/{id}/readback`
multipart: `audio` (webm/opus), `document_hash`, `duration_ms`, optional `transcript` (final STT text of the
read-back). → `{ "recording_id": "uuid", "transcript_match": 0.0-1.0 }` (`0.0` when no transcript is sent).
Requires `voice_recording` consent.

### `POST /sessions/{id}/signature`
```json
{ "document_hash": "sha256", "attestations": ["read_aloud", "content_correct", "kvkk_ack"],
  "signature_png_b64": "string", "signed_at_client": "ts" }
```
→ `{ "signed_document_id": "uuid", "server_signature": "ed25519 base64", "key_id": "string" }`
The server signs canonical JSON of {summary, triage, readback recording hash (null when attested by checkbox),
signature image hash, attestations, consents (scope, terms version, text hash), pack hash, timestamps}.
All three attestations are required. `document_hash` covers summary content, not per-section approval flags.

### `POST /sessions/{id}/research`
`{ "consent": true, "recording_id": "uuid|null", "terms_version": "string", "text_sha256": "sha256" }` →
`{ "withdrawal_code": "string|null" }` (only when flag `research_enabled` and ethics approval recorded; `404
research_disabled` otherwise). `recording_id` must be this session's read-back recording (`422 unknown_recording`).

### `POST /research/withdraw`
`{ "withdrawal_code": "XXXX-XXXX-XXXX" }` → `{ "withdrawn": true }`. No cookie needed.

### `GET /sessions/{id}/done` → `{ "visit_time": "ts|null", "location_tr": "string|null" }`

### Voice
- `WS /sessions/{id}/stt` — authenticated by the `__Host-onvizit_booth` cookie (Caddy routes it to `services/api`,
  which relays to `services/inference` `WS /internal/stt/{session_id}`); requires `health_data_processing`,
  `voice_recording` and `ai_processing_cross_border` (close codes `4401` no/invalid cookie, `4403` consent,
  `4502` upstream unavailable). Browser sends 16 kHz PCM16 mono frames; server relays to ElevenLabs realtime STT and emits `{ "type": "partial|final", "text": "string", "words": [ { "w": "string", "start_ms": 0, "end_ms": 0 } ], "stt_run_id": "uuid" }`.
- `GET /clips/{sha256}.mp3` — cached TTS audio, immutable, `Cache-Control: public, max-age=31536000, immutable`.
- `POST /tts` `{ "text_tr": "string" }` → `{ "clip_url": "string" }` (dynamic text; normalised by the number expander first; cached by hash).

## HIS export and signed documents — realm `ops`
There is no clinician app or clinician realm.
- `GET /sessions/{id}/export/fhir` → FHIR R4 `Bundle` (collection): `Patient` (protocol number, name),
  `QuestionnaireResponse` (items from the signed summary, coded answers), `DocumentReference` (signed document:
  payload SHA-256, Ed25519 signature, key id). Allowed for: a service account with role `his_integration`; an
  `ops_admin` holding a four-eyes export grant (`POST /internal/ops/exports/{id}/request` + approval by a second
  user, valid 15 min); or role `ops_break_glass` with header `X-Break-Glass-Reason: emergency_care|patient_safety|legal_request`
  (written to `admin_audit.v1`). Requires `health_data_processing` consent and a signed session. Every export is
  written to `data_access.v1`.
- `GET /signed-documents/{id}/verify` (`his_integration`, `ops_admin`, `ops_viewer`) →
  `{ "valid": bool, "payload_sha256", "document_hash", "key_id", "server_signature", "signed_at" }`.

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

`services/api` serves the event-store/MEDLOG side to `services/metrics` under `/internal/ops/*` (header
`X-Internal-Token`; mutating calls also forward the ops user's JWT in `Authorization`): `funnel`, `durations`,
`fatigue`, `red`, `medlog?lane=&run_id=`, `access`, `chains`, `models`, `PUT models/{lane}`, `packs`,
`POST packs/{dept}/promote`, `POST exports/{session_id}/request`, `actions/pending`, `POST actions/{id}/approve`
(all `?range=day|week|month|6m`). Four-eyes: approver must be a different `sub` with a different credential id
(`cred_id` claim), within 15 minutes; requester and approver assertions are written to `admin_audit.v1` before
execution.

## Service-to-service
- `services/api` → `services/inference` (internal, mTLS in k8s, shared token in compose):
  - `POST /internal/rank` `{ "session_id", "eligible": ["item_id"], "context": {...ids and codes only...}, "deadline_ms": 800 }` → `{ "item_id": "one of eligible", "run_id" }` or 504 → caller uses static order.
  - `POST /internal/plan` → `{ "add_items": ["item_id"], "run_id" }` (may only add from the pack's catalogue)
  - `POST /internal/extract` `{ "session_id", "text", "department", "catalogue": [item specs] }` → `{ "facts": [...], "yellow_review_candidates": [...], "run_id" }`
  - `POST /internal/summarise` → patient-view `readback_text_tr`, constrained to confirmed facts.
- `GET /internal/models` (api, `X-Internal-Token`) → `[ { "lane", "provider", "endpoint", "model", "timeout_ms", "enabled" } ]`.
- `POST /internal/medlog` (api, `X-Internal-Token`) `{ run_id, lane, stage, model_id, model_version, input_ref, output_ref, schema_valid, latency_ms, session_id }`
  — idempotent per `(run_id, stage)`; `409` if the stage exists with different content. See `services/api/MEDLOG.md`.
- The api sends `run_id` in every lane request body; inference should echo it.
- Every lane call writes a MEDLOG record via `services/api` `POST /internal/medlog` (or direct DB write through the shared writer in `onvizit_api.medlog`).
