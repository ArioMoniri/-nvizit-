"""respx doubles for Prometheus, Loki, Tempo, services/api and services/inference."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import httpx
import respx

FIXTURES = Path(__file__).parent / "fixtures"
PROM = "http://prometheus.test"
LOKI = "http://loki.test"
TEMPO = "http://tempo.test"
API = "http://api.test"
INFERENCE = "http://inference.test"
BUILD_INFO = "http://ci.test/build-info.json"
GLITCHTIP = "http://glitchtip.test"
ISSUER = "http://keycloak.test/realms/ops"
JWKS = f"{ISSUER}/protocol/openid-connect/certs"


def fixture(rel: str) -> dict | list:
    return json.loads((FIXTURES / rel).read_text(encoding="utf-8"))


Rule = tuple[Callable[[str], bool], str]


def _has(*parts: str) -> Callable[[str], bool]:
    return lambda q: all(p in q for p in parts)


INSTANT_RULES: list[Rule] = [
    (_has("probe_success"), "health_probe"),
    (lambda q: q.startswith("up{"), "health_up"),
    (_has("onvizit_question_dwell_seconds_bucket"), "question_time_buckets"),
    (_has("onvizit_sessions_completed_total", "by (department)"), "intakes_by_department"),
    (_has("onvizit_sessions_completed_total"), "intakes_total"),
    (_has("onvizit_sessions_started_total", "by (department)"), "started_by_department"),
    (_has("onvizit_sessions_started_total"), "sessions_started_total"),
    (_has("onvizit_session_screen_transitions_total"), "screen_transitions"),
    (_has("onvizit_finish_early_total"), "finish_early"),
    (_has("onvizit_sessions_active"), "active_sessions"),
    (lambda q: q == "slo:objective:ratio", "slo_objective"),
    (lambda q: q == "slo:sli_error:ratio_rate28d", "slo_error_28d"),
    (lambda q: q == "slo:sli_error:ratio_rate1h", "slo_error_1h"),
    (lambda q: q == "slo:sli_error:ratio_rate6h", "slo_error_6h"),
    (lambda q: q == "slo:error_budget_remaining:ratio", "slo_budget"),
    (_has("onvizit_stt_real_time_factor_bucket"), "stt_rtf_buckets"),
    (_has("onvizit_ranker_decisions_total", "by (result)"), "ranker_fallback_reason"),
    (_has("onvizit_ranker_decisions_total"), "ranker_fallback_rate"),
    (_has("histogram_quantile", "onvizit_inference_lane_duration_seconds_bucket"), "lane_latency_now"),
    (_has('onvizit_inference_lane_requests_total{result="ok"}[15m]'), "lane_success"),
    (_has("onvizit_inference_lane_requests_total"), "lane_results"),
    (_has("onvizit_session_duration_seconds_bucket"), "intake_duration_buckets"),
    (_has("onvizit_red_flag_coverage_ratio"), "red_flag_coverage"),
    (_has("onvizit_medlog_records_total"), "medlog_by_lane"),
    (_has("onvizit_extraction_decisions_total"), "patient_confirmations"),
    (_has("onvizit_tts_requests_total"), "tts_cache"),
    (_has("onvizit_clip_manifest_mismatches_total"), "clip_mismatches"),
    (_has("onvizit_stt_first_partial_seconds_bucket"), "stt_latency_buckets"),
    (_has("onvizit_stt_confidence_bucket"), "stt_confidence_buckets"),
    (_has("onvizit_inference_gpu_seconds_total"), "gpu_seconds"),
    (_has("onvizit_inference_degraded_total"), "degraded_total"),
]

RANGE_RULES: list[Rule] = [
    (_has("probe_success"), "health_probe_range"),
    (_has("histogram_quantile(0.5,", 'job="api"}'), "api_latency_p50"),
    (_has("histogram_quantile(0.95,", 'job="api"}'), "api_latency_p95"),
    (_has("onvizit_http_requests_total", "5xx"), "error_rate_range"),
    (_has("onvizit_sessions_active"), "active_sessions_range"),
    (_has("sum(increase(onvizit_sessions_started_total"), "sessions_started_range"),
    (_has("onvizit_sessions_completed_total"), "intakes_range"),
    (_has("onvizit_sessions_started_total"), "sessions_by_mode"),
    (_has("onvizit_http_request_duration_seconds_bucket"), "turn_latency_p95"),
    (_has("ALERTS{"), "alert_series"),
    (_has("slo:sli_error:ratio_rate"), "slo_good_series"),
    (_has("onvizit_stt_real_time_factor_bucket"), "stt_rtf_p95"),
    (_has("onvizit_inference_lane_duration_seconds_bucket"), "lane_latency_range"),
    (_has("onvizit_ranker_decisions_total"), "ranker_fallback_range"),
]


class Upstreams:
    """Installs every upstream route on a respx router; tests can override routes afterwards."""

    def __init__(self, router: respx.MockRouter, jwks: dict) -> None:
        self.router = router
        self.queries: list[str] = []
        self.empty = False
        router.get(JWKS).mock(return_value=httpx.Response(200, json=jwks))
        router.get(f"{PROM}/api/v1/query").mock(side_effect=self._instant)
        router.get(f"{PROM}/api/v1/query_range").mock(side_effect=self._range)
        router.get(f"{PROM}/api/v1/rules").mock(side_effect=lambda r: self._file("prometheus/rules.json"))
        router.get(f"{PROM}/api/v1/alerts").mock(side_effect=lambda r: self._file("prometheus/alerts.json"))
        self.glitchtip_issues = router.get(f"{GLITCHTIP}/api/0/organizations/onvizit/issues/").mock(
            side_effect=lambda r: self._file("glitchtip/issues.json")
        )
        router.get(f"{GLITCHTIP}/api/0/issues/101/events/latest/").mock(
            side_effect=lambda r: self._file("glitchtip/latest_event_101.json")
        )
        router.get(url__regex=rf"{GLITCHTIP}/api/0/issues/\d+/events/latest/").mock(
            return_value=httpx.Response(404)
        )
        router.get(f"{LOKI}/loki/api/v1/query_range").mock(
            side_effect=lambda r: self._file("loki/ops_events.json")
        )
        router.get(f"{TEMPO}/api/search").mock(side_effect=lambda r: self._file("tempo/search.json"))
        router.get(BUILD_INFO).mock(side_effect=lambda r: self._file("api/build_info.json"))
        for path, name in {
            "/internal/ops/fatigue": "fatigue",
            "/internal/ops/safety": "safety",
            "/internal/ops/packs": "packs",
            "/internal/ops/models": "models",
            "/internal/ops/access": "access",
            "/internal/ops/actions/pending": "actions_pending",
            "/internal/ops/voice/evals/hb-c10": "voice_eval",
            "/internal/ops/voice/build-jobs": "build_jobs",
            "/internal/ops/model-lines": "model_lines",
            "/internal/ops/gpu/usage": "gpu_usage",
            "/internal/ops/voice/usage": "voice_usage",
            "/internal/ops/secrets": "secrets",
            "/internal/ops/stats/resets": "stats_resets",
        }.items():
            router.get(f"{API}{path}").mock(side_effect=lambda r, n=name: self._file(f"api/{n}.json"))
        router.get(f"{API}/internal/ops/research", name="api_research").mock(
            side_effect=lambda r: self._file("api/research.json")
        )
        router.get(url__regex=rf"{API}/internal/ops/packs/[^/]+/diff").mock(
            side_effect=lambda r: self._file("api/pack_diff.json")
        )
        router.get(url__regex=rf"{API}/internal/medlog/.+").mock(
            side_effect=lambda r: self._file("api/medlog_record.json")
        )
        router.get(f"{INFERENCE}/internal/gpu/status").mock(
            side_effect=lambda r: self._file("api/gpu_status.json")
        )
        self.subscription = router.get(f"{INFERENCE}/internal/voice/subscription").mock(
            side_effect=lambda r: self._file("api/elevenlabs_subscription.json")
        )
        self.secret_put = router.post(url__regex=rf"{API}/internal/ops/secrets/[a-z]+").mock(
            return_value=httpx.Response(202, json={"action_id": "act-key", "kind": "secret.rotate"})
        )
        self.gpu_command = router.post(url__regex=rf"{API}/internal/ops/gpu/(start|stop)$").mock(
            side_effect=lambda r: httpx.Response(
                202,
                json={
                    "command_id": "01a27000-0000-7000-8000-0000000000c1",
                    "kind": r.url.path.rsplit("/", 1)[1],
                    "estimate": {"usd_per_hour": 1.29, "today_cost_usd": 3.48, "daily_cost_cap_usd": 15.0},
                },
            )
        )
        self.audit = router.post(f"{API}/internal/ops/audit").mock(
            return_value=httpx.Response(201, json={"ok": True})
        )
        self.actions = router.post(f"{API}/internal/ops/actions").mock(
            return_value=httpx.Response(201, json={"action_id": "act-new", "state": "pending"})
        )
        self.approve = router.post(url__regex=rf"{API}/internal/ops/actions/[^/]+/approve").mock(
            return_value=httpx.Response(200, json={"action_id": "act-0193-1", "state": "approved"})
        )
        self.warm = router.post(f"{INFERENCE}/internal/gpu/warm").mock(
            return_value=httpx.Response(202, json={"state": "launching"})
        )
        self.terminate = router.post(f"{INFERENCE}/internal/gpu/terminate").mock(
            return_value=httpx.Response(202, json={"state": "draining"})
        )

    def _file(self, rel: str) -> httpx.Response:
        body = fixture(rel)
        if self.empty:
            body = _emptied(rel, body)
        return httpx.Response(200, json=body)

    def _match(self, request: httpx.Request, rules: list[Rule], empty: str) -> httpx.Response:
        q = request.url.params["query"]
        self.queries.append(q)
        if not self.empty:
            for pred, name in rules:
                if pred(q):
                    return httpx.Response(200, json=fixture(f"prometheus/{name}.json"))
        return httpx.Response(200, json=fixture(f"prometheus/{empty}.json"))

    def _instant(self, request: httpx.Request) -> httpx.Response:
        return self._match(request, INSTANT_RULES, "empty_vector")

    def _range(self, request: httpx.Request) -> httpx.Response:
        return self._match(request, RANGE_RULES, "empty_matrix")


def _emptied(rel: str, body: dict | list) -> dict | list:
    if rel.startswith("loki/"):
        return {"status": "success", "data": {"resultType": "streams", "result": []}}
    if rel.startswith("tempo/"):
        return {"traces": []}
    if rel == "prometheus/rules.json":
        return {"status": "success", "data": {"groups": []}}
    if rel == "prometheus/alerts.json":
        return {"status": "success", "data": {"alerts": []}}
    if rel == "api/access.json":
        return {"realms": [], "inactivity_days": 60}
    if rel == "api/research.json":
        data = {k: [] if isinstance(v, list) else v for k, v in body["data"].items()}
        data |= {"active_consents": 0, "totals": {"records": 0, "with_audio": 0, "with_passage": 0}}
        return {**body, "data": data}
    if isinstance(body, list):
        return []
    if rel in (
        "api/gpu_status.json",
        "api/voice_eval.json",
        "api/build_info.json",
        "api/pack_diff.json",
        "api/elevenlabs_subscription.json",
    ):
        return {}
    return {k: [] if isinstance(v, list) else None for k, v in body.items()}
