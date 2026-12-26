"""Prometheus metrics emitted by services/api. Names mirror ``services/api/metrics_used.yaml``."""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

# Cross-service session SLIs (names, labels and buckets as in /metrics_catalog.yaml).
SESSION_BUCKETS = (60, 120, 180, 240, 300, 420, 600, 900, 1200)
SESSIONS_STARTED_TOTAL = Counter(
    "onvizit_sessions_started", "Patient sessions started by staff on P1.", ["department", "mode"]
)
SESSIONS_COMPLETED_TOTAL = Counter(
    "onvizit_sessions_completed", "Sessions that reached a terminal state.", ["department", "outcome"]
)
SESSION_DURATION = Histogram(
    "onvizit_session_duration_seconds",
    "Wall time from consent to terminal state.",
    ["department", "outcome", "mode"],
    buckets=SESSION_BUCKETS,
)
SESSIONS_ACTIVE = Gauge("onvizit_sessions_active", "Sessions currently open.")

EVENTS_APPENDED = Counter("onvizit_api_events_appended", "Session events appended", ["type"])
SESSIONS_STARTED = Counter("onvizit_api_sessions_started", "Booth sessions started")
ANSWERS = Counter("onvizit_api_answers", "Answers recorded", ["mode", "skipped"])
RED_TRIGGERS = Counter("onvizit_api_red_triggers", "Sessions that moved to the RED screen", ["department"])
FINISH_EARLY = Counter("onvizit_api_finish_early", "Finish-early requests")
#: Issue 396 / voice P0 (kit 3f.1): a hearing prompt the booth said, by kind only (no audio, no words).
HEARING_PROMPTS = Counter("onvizit_api_hearing_prompts", "Hearing prompts the booth said", ["kind"])
RED_CORE = Counter(
    "onvizit_api_red_core", "RED core questions after a RED: started and how they ended early", ["outcome"]
)
ANSWER_CORRECTIONS = Counter("onvizit_api_answer_corrections", "Confirmed answers corrected mid-interview")
REPLY_FACTS_DROPPED = Counter(
    "onvizit_api_reply_facts_dropped", "Reply facts outside the answered question's scope", ["reason"]
)
# Sim review r31 F1: how an answer waited for the model's reading of its words (skip: the rules read it all;
# now: before the next question; later: after the answer was stored) and how a later one ended.
REPLY_EXTRACTION = Counter(
    "onvizit_api_reply_extraction",
    "Reply extractions by how the answer waited for them and how a later one ended",
    ["mode"],
)
# Booth latency: lane calls made ahead of the patient's answer (prefetch.py) and how each ended (started,
# hit = the answer's own call took it, cancelled / unused = a different answer was given, dropped = too many
# in flight, expired, failed), by lane.
PREFETCH = Counter(
    "onvizit_api_prefetch",
    "Lane calls made ahead of the patient's answer, by lane and how they ended",
    ["lane", "outcome"],
)
# Booth latency: how a story turn waited for the model's reading (wait = before the booth went on; streamed =
# the rules' reading at once, the model's applied when it answers; red_flag = streamed off for words that
# name a red flag) and how a streamed one ended (applied, taken = by the request that ended the questions,
# failed, stale).
NARRATIVE_EXTRACTION = Counter(
    "onvizit_api_narrative_extraction",
    "Story turn readings by how the booth waited for the model and how a streamed one ended",
    ["mode"],
)
READBACK_DROPPED = Counter(
    "onvizit_api_readback_dropped_words",
    "Story read-backs replaced by the row read-back because they left out the patient's own words",
)
# Medicine / allergy / condition capture: counts and reasons only, never a name or a dose.
LIST_ENTRIES = Counter(
    "onvizit_api_list_entries", "List-answer entries read by the lexicon", ["kind", "status", "reason"]
)
LIST_ENTRY_DECISIONS = Counter(
    "onvizit_api_list_entry_decisions",
    "List-answer entries as the patient confirmed them",
    ["kind", "outcome"],
)
LIST_REPLIES = Counter(
    "onvizit_api_list_replies",
    "Yes/no replies read as yes plus list entries (offered to the patient), by reader",
    ["kind", "source"],
)
STT_UNSURE = Counter(
    "onvizit_api_stt_unsure", "Answers whose number was heard with low STT confidence", ["kind"]
)
INFERENCE_CALLS = Counter("onvizit_api_inference_calls", "Inference lane calls", ["lane", "outcome"])
INFERENCE_LATENCY = Histogram(
    "onvizit_api_inference_latency_seconds",
    "Inference lane call latency",
    ["lane"],
    buckets=(0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 6.4, 12.8),
)
# The admin panel's "answer submitted -> next question ready": the answer request's whole time in the api.
# Buckets as the panel's rollups (onvizit_api.metric_rollup.LAT_BOUNDS_MS), in seconds.
ANSWER_NEXT_QUESTION = Histogram(
    "onvizit_api_answer_next_question_seconds",
    "Seconds from an answer arriving to the next question being ready",
    buckets=(0.025, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 6.4, 12.8, 25.6, 60.0),
)
RANKER_FALLBACK = Counter("onvizit_api_ranker_fallback", "Static-order fallbacks", ["reason"])
# Sim review r11: an optional booth step (enrichment, ranking) raised and the booth went on without it.
# The step's name only, never patient words.
OPTIONAL_STEP_FAILED = Counter(
    "onvizit_api_optional_step_failed", "Optional booth steps that raised and were skipped", ["step"]
)
# Background rank plans (ONVIZIT_RANK_PLANNER): outcomes only, never plan content.
RANK_PLAN = Counter("onvizit_api_rank_plan", "Background rank plan runs and their use", ["outcome"])
AI_WAIT = Counter(
    "onvizit_api_ai_wait", "Booth waits for the AI at the opening narrative, by how they ended", ["outcome"]
)
AI_WAIT_SECONDS = Histogram(
    "onvizit_api_ai_wait_seconds",
    "Seconds a booth waited for the AI at the opening narrative",
    buckets=SESSION_BUCKETS,
)
# Sim review r6, R6-M1: story turns read again by the model once the GPU was ready. Outcomes only.
AI_LATE_READS = Counter(
    "onvizit_api_ai_late_reads", "Story turns read again by the model once the GPU was ready", ["outcome"]
)
DECISION_MODEL = Counter("onvizit_api_decision_model", "Decision-model question picks and stops", ["outcome"])
AI_LANES_SKIPPED = Counter(
    "onvizit_api_ai_lanes_skipped", "AI lane calls skipped for missing consent", ["lane"]
)
MEDLOG_RECORDS = Counter("onvizit_api_medlog_records", "MEDLOG lifecycle records written", ["lane", "stage"])
AUDIT_RECORDS = Counter("onvizit_api_audit_records", "Audit records written", ["stream"])
CONSENT_CHANGES = Counter("onvizit_api_consent_changes", "Consent ledger entries", ["scope", "action"])
CONSENT_DENIED = Counter("onvizit_api_consent_denied", "Requests refused for missing consent", ["scope"])
SIGNATURES = Counter("onvizit_api_signatures", "Signed documents created")
BOOTH_COOKIES_EXPIRED = Counter("onvizit_api_booth_cookies_expired", "Booth cookies destroyed", ["reason"])
PENDING_ACTIONS = Counter("onvizit_api_pending_actions", "Four-eyes actions", ["kind", "outcome"])
INTAKE_RECORDINGS = Counter(
    "onvizit_api_intake_recordings", "Raw intake audio clips stored, deleted or purged", ["outcome"]
)
RESEARCH_RECORDS = Counter(
    "onvizit_api_research_records", "Anonymised research records by outcome", ["outcome"]
)
RESEARCH_PASSAGES = Counter(
    "onvizit_api_research_passages", "Read-aloud passage recordings for research by outcome", ["outcome"]
)
RESEARCH_STORY_CHUNKS = Counter(
    "onvizit_api_research_story_chunks",
    "Story sentences read aloud for research on the pod by outcome",
    ["outcome"],
)
AUTH_FAILURES = Counter("onvizit_api_auth_failures", "Rejected credentials", ["realm", "reason"])
# Keycloak admin API reads (WebAuthn credential lookup, access review) that failed: a configuration or
# reachability problem (reason http_<status> | token_http_<status> | unreachable | bad_response), kept
# apart from rejected credentials so a routing error never reads as an identity outage.
KEYCLOAK_ADMIN_ERRORS = Counter(
    "onvizit_api_keycloak_admin_errors", "Failed Keycloak admin API reads", ["reason"]
)
# OpenBao service token (infra/openbao/init.sh issues a 72 h periodic token): renew-self outcomes
# (renewed | failed) and the TTL seen at the last renew or lookup. Never the token or its accessor.
AUDIT_CHECKPOINTS = Counter(
    "onvizit_api_audit_checkpoints",
    "Daily audit chain-head checkpoints: written, stamped, stamp_failed, failed",
    ["outcome"],
)
OPENBAO_TOKEN_RENEWALS = Counter(
    "onvizit_api_openbao_token_renewals", "OpenBao service token renew-self attempts", ["outcome"]
)
OPENBAO_TOKEN_TTL = Gauge(
    "onvizit_api_openbao_token_ttl_seconds",
    "Remaining TTL of the OpenBao service token at the last renew or lookup",
)

# Appointment lookups by outcome (a closed set of codes; never an identity number or a kiosk).
CONTEXT_QUESTIONS = Counter(
    "onvizit_api_context_questions",
    "Previous-visit context questions by outcome and kind",
    ["outcome", "kind"],
)
APPOINTMENT_LOOKUPS = Counter(
    "onvizit_api_appointment_lookups", "Booth appointment lookups by outcome", ["outcome"]
)

# The query API of the hospital's systems (contract section 17): one count per answer, closed outcomes.
PREVISIT_QUERIES = Counter(
    "onvizit_api_previsit_queries",
    "Pre-visit queries of the hospital's systems by outcome",
    ["outcome"],
)

# Flow 2 (the pod): sessions from a lookup ticket and the pre-visit row they write. Closed label sets;
# never a department, an identity number, a code or a text.
PREVISIT_SESSIONS = Counter(
    "onvizit_api_previsit_sessions",
    "Sessions started from a lookup ticket: created, restarted, resumed",
    ["outcome"],
)
PREVISIT_WRITES = Counter(
    "onvizit_api_previsit_writes",
    "Pre-visit row writes: ok, or the closed code of a failed write",
    ["outcome"],
)
PREVISIT_TEXTS = Counter(
    "onvizit_api_previsit_texts", "How the doctor note of a written row was produced", ["mode"]
)
PREVISIT_ICD = Counter(
    "onvizit_api_previsit_icd", "ICD suggestion blocks received for a pre-visit row, by status", ["status"]
)
PREVISIT_RED = Counter(
    "onvizit_api_previsit_red",
    "Red values latched on a pre-visit row, or refused for a row taken over",
    ["outcome"],
)
#: 12-24 review D: a voice visit that stalled on the booth (the booth's own report, a closed set of codes:
#: kiosk_errors.VOICE_STALLS). Never a kiosk, a session or any patient text.
BOOTH_VOICE_STALLS = Counter(
    "onvizit_api_booth_voice_stalls",
    "Voice visits that stalled on the booth (mic, speech socket, no narrative), by reason (the stall code)",
    ["reason"],
)
PREVISIT_BACKFILL = Counter(
    "onvizit_api_previsit_backfill",
    "Visits completed without the model whose note and story the model wrote later, by outcome",
    ["outcome"],
)
PREVISIT_STORY_DECISIONS = Counter(
    "onvizit_api_previsit_story_decisions", "Patient decisions on the story read back to them", ["outcome"]
)
