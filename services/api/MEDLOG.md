# MEDLOG in `services/api`

> **Reconstruction notice.** The nine-field record and the five lifecycle events below are reconstructed
> from the build prompt. They are **pending ROUND3 §2**, which is not in this repository. Reconcile the field
> list, lane names and lifecycle semantics with ROUND3 §2 before the first clinical pilot.

Every AI lane call (ranker, planner, extraction, summary, STT) and every rules-triage evaluation that changes
the triage result writes MEDLOG records through `onvizit_api.medlog.write` (in-process) or
`POST /internal/medlog` (from `services/inference`, `X-Internal-Token`).

## Record (table `medlog`)

| Field | Meaning |
|---|---|
| `run_id` | UUIDv7 of one lane call; the api sends it in the request body and inference echoes it |
| `lane` | `ranker`, `planner`, `extraction`, `summary`, `stt`, `triage`, `voice_anonymise` |
| `model_id` | model identifier from the lane response (`rules-engine` for triage) |
| `model_version` | model version (pack hash for triage) |
| `input_ref` | `sha256:` hash of the anonymised, id-only input; never the raw prompt or text |
| `output_ref` | hash or codes only (item ids, `signed:<payload sha256>`; triage: `LEVEL\|red_rule\|fired,rules` where `red_rule` is the RED rule that fired, empty unless RED) |
| `schema_valid` | whether the response passed validation (eligible-set membership, catalogue membership, schema) |
| `latency_ms` | wall-clock latency of the call |
| `created_at` | UTC timestamp |

Plus `session_id` (nullable), `stage`, and the chain columns `prev_hash`, `hash`
(`hash = sha256(canonical_json({prev_hash, body}))`, one global chain serialised by an advisory lock).

## Lifecycle (write-once per `(run_id, stage)`)

1. `requested` — before/at the call.
2. `responded` — a response arrived (absent on timeout/error).
3. `validated` — validation result in `schema_valid`.
4. `contradicted` | `partial` — at most one per run: the patient rejected an extracted fact (`contradicted`),
   edited it (`partial`), the planner had additions refused (`partial`), or the engine overrode the ranker
   (`contradicted`).
5. `outcome_linked` — when the session is signed, every validated run is linked to the signed document.

Ordering is enforced (`responded` needs `requested`, `validated` needs `responded`, the rest need `validated`).
An identical re-write is idempotent; a different one is a conflict (`409`). Rows are append-only (DB trigger
rejects UPDATE/DELETE/TRUNCATE). `onvizit-audit-verify` checks this chain together with the audit and event chains.

## Who writes which stage

- AI lanes (ranker, planner, extraction, summary, stt): `services/inference` mints the `run_id` and posts one
  record per call to `POST /internal/medlog` without a `stage`; its `outcome` (ok, invalid, degraded,
  short_circuit) becomes `requested`+`responded`+`validated`, any failure outcome only `requested`. The API
  writes stages itself only for calls that never reached the inference service (timeout, connection error).
- `contradicted` / `partial` / `outcome_linked` are written by the API. A judgement made before the remote
  `validated` stage has arrived waits in `medlog_pending_judgements` (migration 0002) and is chained as soon
  as `validated` lands; that table is a queue, not part of the record.
- `triage` (rules engine) is written entirely by the API.
- `voice_anonymise` (research audio voice conversion) is written by `services/inference` with no
  `session_id`; the API does not link it to a session or a research record, so research data stays
  unlinkable to the visit (migration 0003 adds the lane to the CHECK constraint).
