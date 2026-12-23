"""Prometheus metrics. Every name here is listed in services/inference/metrics_used.yaml.

Labels carry lane names, outcome codes and states only: never ids, text, hosts or model output.
"""

from __future__ import annotations

from contextvars import ContextVar

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

#: Kit 3f (pod rounds 60–63): the model lanes take 3 s and more on a slow model; the buckets around the
#: booth's 3.2 s / 3.5 s budget and the 6 s summary budget tell a cut call from a slow one.
MODEL_BUCKETS = (0.5, 1, 1.5, 2, 2.5, 3, 3.2, 3.5, 4, 5, 6, 8, 12, 25)
#: Tokens one call sent (``input``) or got back (``output``), as the endpoint reported them.
TOKEN_BUCKETS = (16, 32, 64, 128, 256, 512, 1024, 1536, 2048, 4096, 8192, 16384, 32768)
#: The booth request a call serves (services/api ``X-Onvizit-Route``): a closed set, so the label stays
#: bounded; anything else is ``other``. ``end_check`` is the note and story written at the end of the
#: confirmations.
ROUTES = ("narrative", "answers", "confirmations", "end_check", "other")
ROUTE: ContextVar[str] = ContextVar("onvizit_inference_route", default="other")


def route_label(raw: str | None) -> str:
    """The route label of a header value: one of :data:`ROUTES`, never the value itself otherwise."""
    value = (raw or "").strip().lower()
    return value if value in ROUTES else "other"


GPU_STATES = ("cold", "launching", "loading", "ready", "draining")


class Metrics:
    def __init__(self, registry: CollectorRegistry | None = None) -> None:
        self.registry = registry or CollectorRegistry()
        r = self.registry
        self.lane_latency = Histogram(
            "onvizit_inference_lane_latency_seconds",
            "Wall time of a lane call inside the inference service, by the booth route it served",
            ["lane", "outcome", "route"],
            buckets=MODEL_BUCKETS,
            registry=r,
        )
        self.lane_calls = Counter(
            "onvizit_inference_lane_calls_total",
            "Lane calls by schema validity of the model output",
            ["lane", "schema_valid"],
            registry=r,
        )
        self.fallback = Counter(
            "onvizit_inference_fallback_total",
            "Lane calls answered by a fallback (static order, template, empty result)",
            ["lane", "reason"],
            registry=r,
        )
        self.degraded = Counter(
            "onvizit_inference_degraded_total",
            "Lane calls answered in degraded mode because the GPU was not ready",
            ["lane"],
            registry=r,
        )
        self.extraction_dropped = Counter(
            "onvizit_inference_extraction_dropped_total",
            "Extracted facts dropped by validation",
            ["reason"],
            registry=r,
        )
        self.extraction_replaced = Counter(
            "onvizit_inference_extraction_replaced_total",
            "Extracted free-text values replaced by the normalised patient quote",
            ["reason"],
            registry=r,
        )
        self.icd_codes = Counter(
            "onvizit_inference_icd_codes_total",
            "Codes the ICD council handled, by stage (a stage word: never a code or a title)",
            ["stage"],
            registry=r,
        )
        self.context_questions = Counter(
            "onvizit_inference_context_questions_total",
            "Previous-visit context questions that passed the gate, by kind and wording",
            ["kind", "mode"],
            registry=r,
        )
        self.pii_redactions = Counter(
            "onvizit_inference_pii_redactions_total",
            "Identifier occurrences removed before text was sent to an LLM",
            registry=r,
        )
        self.medlog_failures = Counter(
            "onvizit_inference_medlog_write_failures_total",
            "MEDLOG records that could not be written to services/api",
            registry=r,
        )
        self.registry_failures = Counter(
            "onvizit_inference_registry_fetch_failures_total",
            "Failed fetches of the lane registry from services/api",
            registry=r,
        )
        self.egress_denied = Counter(
            "onvizit_inference_egress_denied_total",
            "Outbound requests refused by the egress allow-list",
            registry=r,
        )
        self.model_requests = Counter(
            "onvizit_inference_model_requests_total",
            "Model calls through the model client seam by job and outcome code",
            ["lane", "outcome"],
            registry=r,
        )
        self.model_latency = Histogram(
            "onvizit_inference_model_latency_seconds",
            "Model call time by job, stage (queue = waiting for a slot, upstream = the endpoint) and route",
            ["lane", "stage", "route"],
            buckets=MODEL_BUCKETS,
            registry=r,
        )
        self.model_call_tokens = Histogram(
            "onvizit_inference_model_call_tokens",
            "Tokens of one model call by job, kind (input = the prompt, output = the answer) and route, as "
            "the endpoint reported them; a call it reports none for is not counted. Counts only, never text",
            ["lane", "kind", "route"],
            buckets=TOKEN_BUCKETS,
            registry=r,
        )
        self.model_tokens = Counter(
            "onvizit_inference_model_tokens_total",
            "Tokens the model endpoint reported, by job and direction (nothing when not reported)",
            ["lane", "kind"],
            registry=r,
        )
        self.model_in_flight = Gauge(
            "onvizit_inference_model_in_flight",
            "Model calls in flight (bounded by the configured parallelism)",
            registry=r,
        )
        self.model_queue_depth = Gauge(
            "onvizit_inference_model_queue_depth",
            "Model calls waiting for a slot, by priority class (kind: interactive, background)",
            ["kind"],
            registry=r,
        )
        self.model_breaker_open = Gauge(
            "onvizit_inference_model_breaker_open",
            "1 while the circuit breaker of a model endpoint is open, else 0",
            registry=r,
        )
        self.model_retries = Counter(
            "onvizit_inference_model_retries_total",
            "Model call retries by job and reason code",
            ["lane", "reason"],
            registry=r,
        )
        self.model_repairs = Counter(
            "onvizit_inference_model_repairs_total",
            "Repair calls after a structured answer failed validation, by job and outcome",
            ["lane", "outcome"],
            registry=r,
        )
        self.stt_rtf = Histogram(
            "onvizit_inference_stt_rtf",
            "Realtime factor per committed STT segment (finalisation time / audio duration)",
            buckets=(0.05, 0.1, 0.2, 0.3, 0.5, 0.75, 1.0, 1.5, 2.0, 4.0),
            registry=r,
        )
        self.stt_sessions = Counter(
            "onvizit_inference_stt_sessions_total",
            "STT relay sessions by outcome",
            ["outcome"],
            registry=r,
        )
        self.stt_hearing = Counter(
            "onvizit_inference_stt_hearing_total",
            "Hearing events (one per utterance) by verdict and its main reason",
            ["result", "reason"],
            registry=r,
        )
        self.clip_cache = Counter(
            "onvizit_inference_clip_cache_total",
            "TTS clip lookups by result",
            ["result"],
            registry=r,
        )
        self.tts_characters = Counter(
            "onvizit_inference_tts_characters_total",
            "Characters sent to ElevenLabs TTS (billing driver)",
            registry=r,
        )
        self.voice_anonymise = Counter(
            "onvizit_inference_voice_anonymise_total",
            "Research voice-anonymisation requests by outcome (ok, unavailable, failed, rejected)",
            ["outcome"],
            registry=r,
        )
        self.voice_anonymise_duration = Histogram(
            "onvizit_inference_voice_anonymise_duration_seconds",
            "Wall time of an ElevenLabs Speech-to-Speech conversion (research voice anonymiser)",
            ["outcome"],
            buckets=(0.5, 1, 2, 4, 8, 15, 30, 60, 120),
            registry=r,
        )
        self.gpu_state = Gauge(
            "onvizit_inference_gpu_state",
            "Managed GPU lifecycle state (1 for the current state)",
            ["state"],
            registry=r,
        )
        self.gpu_seconds = Counter(
            "onvizit_inference_gpu_seconds_total",
            "Billed seconds of the managed GPU instance (launch to terminate)",
            registry=r,
        )
        self.gpu_cost_today = Gauge(
            "onvizit_inference_gpu_cost_usd_today",
            "Estimated GPU spend today in USD (Europe/Istanbul day)",
            registry=r,
        )
        self.gpu_launches = Counter(
            "onvizit_inference_gpu_launches_total",
            "GPU launch attempts by outcome",
            ["outcome"],
            registry=r,
        )
        self.gpu_cold_start = Histogram(
            "onvizit_inference_gpu_cold_start_seconds",
            "Time from launch request to vLLM ready",
            buckets=(60, 120, 180, 240, 300, 420, 600, 900, 1200, 1800),
            registry=r,
        )
        for state in GPU_STATES:
            self.gpu_state.labels(state=state).set(1 if state == "cold" else 0)

    def set_gpu_state(self, current: str) -> None:
        for state in GPU_STATES:
            self.gpu_state.labels(state=state).set(1 if state == current else 0)
