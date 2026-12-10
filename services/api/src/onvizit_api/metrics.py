"""Prometheus metrics emitted by services/api. Names mirror ``services/api/metrics_used.yaml``."""

from __future__ import annotations

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter("onvizit_api_http_requests", "HTTP requests handled", ["route", "method", "status"])
HTTP_DURATION = Histogram(
    "onvizit_api_http_request_duration_seconds", "HTTP request duration", ["route", "method"]
)
EVENTS_APPENDED = Counter("onvizit_api_events_appended", "Session events appended", ["type"])
SESSIONS_STARTED = Counter("onvizit_api_sessions_started", "Booth sessions started")
ANSWERS = Counter("onvizit_api_answers", "Answers recorded", ["mode", "skipped"])
RED_TRIGGERS = Counter("onvizit_api_red_triggers", "Sessions that moved to the RED screen", ["department"])
FINISH_EARLY = Counter("onvizit_api_finish_early", "Finish-early requests")
INFERENCE_CALLS = Counter("onvizit_api_inference_calls", "Inference lane calls", ["lane", "outcome"])
INFERENCE_LATENCY = Histogram(
    "onvizit_api_inference_latency_seconds",
    "Inference lane call latency",
    ["lane"],
    buckets=(0.05, 0.1, 0.2, 0.4, 0.8, 1.6, 3.2, 6.4, 12.8),
)
RANKER_FALLBACK = Counter("onvizit_api_ranker_fallback", "Static-order fallbacks", ["reason"])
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
FHIR_EXPORTS = Counter("onvizit_api_fhir_exports", "FHIR exports served", ["basis"])
AUTH_FAILURES = Counter("onvizit_api_auth_failures", "Rejected credentials", ["realm", "reason"])
STT_STREAMS = Counter("onvizit_api_stt_streams", "Booth STT WebSocket relays", ["outcome"])
