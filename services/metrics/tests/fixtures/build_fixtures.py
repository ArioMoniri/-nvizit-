"""Regenerates the recorded upstream responses used by the tests.

The shapes follow the Prometheus HTTP API, Loki query_range, Tempo search and the services/api internal ops
endpoints. Values are deterministic so that assertions are stable.
Run: python tests/fixtures/build_fixtures.py
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).parent
NOW = datetime(2026, 12, 9, 11, 20, 5, tzinfo=UTC)
END = int(datetime(2026, 12, 9, 11, 0, tzinfo=UTC).timestamp())
DAY_START = int(datetime(2026, 12, 8, 22, 0, tzinfo=UTC).timestamp())
WEEK = 7 * 86400


def dump(rel: str, body: object) -> None:
    p = HERE / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def matrix(series: list[tuple[dict, list[tuple[int, float]]]]) -> dict:
    return {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [{"metric": m, "values": [[t, f"{v:g}"] for t, v in pts]} for m, pts in series],
        },
    }


def vector(samples: list[tuple[dict, float]], at: int = END) -> dict:
    return {
        "status": "success",
        "data": {
            "resultType": "vector",
            "result": [
                {"metric": m, "value": [at, "NaN" if math.isnan(v) else f"{v:g}"]} for m, v in samples
            ],
        },
    }


def hourly_profile(local_hour: int) -> float:
    if local_hour < 7 or local_hour > 19:
        return 0.0
    return [4, 9, 14, 16, 15, 12, 13, 15, 14, 10, 7, 4, 2][local_hour - 7]


def intakes() -> dict:
    pts = []
    start = DAY_START - 8 * WEEK
    for t in range(start, END + 1, 3600):
        local_hour = (datetime.fromtimestamp(t, UTC) + timedelta(hours=3)).hour
        weeks_back = (END - t) // WEEK
        v = hourly_profile(local_hour) + (weeks_back % 3) - 1
        pts.append((t, max(0.0, v)))
    pts[-1] = (END, 31.0)
    return matrix([({}, pts)])


def hourly(values: list[float], start: int = DAY_START) -> list[tuple[int, float]]:
    return [(start + i * 3600, v) for i, v in enumerate(values)]


def buckets(les: list[str], counts: list[float], extra: dict | None = None) -> list[tuple[dict, float]]:
    return [({**(extra or {}), "le": le}, c) for le, c in zip(les, counts, strict=True)]


def main() -> None:
    dump("prometheus/intakes_range.json", intakes())
    voice = [0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 5, 8, 9, 7]
    typed = [0, 0, 0, 0, 0, 0, 0, 0, 1, 3, 6, 7, 8, 6]
    dump(
        "prometheus/sessions_by_mode.json",
        matrix([({"mode": "voice"}, hourly(voice)), ({"mode": "typed"}, hourly(typed))]),
    )
    dump(
        "prometheus/turn_latency_p95.json",
        matrix(
            [({}, hourly([0.61, 0.58, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.72, 0.81, 0.93, 1.12, 0.88, 0.79]))]
        ),
    )
    dump(
        "prometheus/question_time_buckets.json",
        vector(buckets(["5", "10", "20", "30", "60", "120", "+Inf"], [40, 180, 420, 520, 590, 610, 612])),
    )
    dump("prometheus/intakes_total.json", vector([({}, 42.0)]))
    dump(
        "prometheus/intakes_by_department.json",
        vector(
            [
                ({"department": "kardiyoloji"}, 17.0),
                ({"department": "dahiliye"}, 15.0),
                ({"department": "noroloji"}, 10.0),
            ]
        ),
    )
    dump("prometheus/active_sessions.json", vector([({}, 6.0)]))
    dump(
        "prometheus/rules.json",
        {
            "status": "success",
            "data": {
                "groups": [
                    {
                        "name": "onvizit",
                        "rules": [
                            {
                                "type": "alerting",
                                "name": "RankerLatencyHigh",
                                "state": "firing",
                                "query": "histogram_quantile(...) > 0.8",
                                "labels": {"severity": "page"},
                                "annotations": {
                                    "summary": "Sıralayıcı p95 gecikmesi yüksek",
                                    "threshold_tr": "p95 > 800 ms, 10 dk",
                                },
                                "alerts": [{"state": "firing"}],
                            },
                            {
                                "type": "alerting",
                                "name": "SttRealTimeFactorHigh",
                                "state": "pending",
                                "query": "x > 1",
                                "labels": {"severity": "ticket"},
                                "annotations": {
                                    "summary": "Ses tanıma gerçek zaman katsayısı yüksek",
                                    "threshold_tr": "RTF > 1,0, 15 dk",
                                },
                                "alerts": [],
                            },
                            {
                                "type": "alerting",
                                "name": "RedAlertDelay",
                                "state": "inactive",
                                "query": "y > 60",
                                "labels": {"severity": "page"},
                                "annotations": {
                                    "summary": "KIRMIZI personel uyarısı gecikti",
                                    "threshold_tr": "> 60 sn",
                                },
                                "alerts": [],
                            },
                        ],
                    }
                ]
            },
        },
    )
    dump(
        "prometheus/alert_series.json",
        matrix([({}, [(END - 3600 * i, 1.0 if i < 2 else 0.0) for i in range(24, -1, -1)])]),
    )
    slos = [
        ("api", "intake-on-time", 0.995, 0.006, 0.02, 0.01, -0.2),
        ("api", "availability", 0.995, 0.001, 0.0, 0.0, 0.8),
        ("inference", "ranker-latency", 0.99, 0.004, 0.03, 0.012, 0.6),
        ("ops-web", "availability", 0.995, None, None, None, None),
    ]
    lab = lambda svc, name: {"service": svc, "slo": name}  # noqa: E731
    dump("prometheus/slo_objective.json", vector([(lab(a, b), o) for a, b, o, *_ in slos]))
    dump(
        "prometheus/slo_error_28d.json", vector([(lab(a, b), e) for a, b, _, e, *_ in slos if e is not None])
    )
    dump(
        "prometheus/slo_error_1h.json",
        vector([(lab(a, b), e) for a, b, _, _, e, *_ in slos if e is not None]),
    )
    dump(
        "prometheus/slo_error_6h.json",
        vector([(lab(a, b), e) for a, b, _, _, _, e, _ in slos if e is not None]),
    )
    dump("prometheus/slo_budget.json", vector([(lab(a, b), x) for a, b, *_, x in slos if x is not None]))
    dump(
        "prometheus/slo_good_series.json",
        matrix(
            [
                (
                    lab("api", "intake-on-time"),
                    hourly([1, 1, 1, 1, 1, 1, 1, 1, 1, 0.99, 0.995, 0.98, 0.99, 0.97]),
                ),
                (lab("api", "availability"), hourly([1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0.999, 1, 1])),
            ]
        ),
    )
    dump(
        "prometheus/stt_rtf_buckets.json",
        vector(buckets(["0.25", "0.5", "1", "2", "+Inf"], [30, 160, 230, 236, 236])),
    )
    dump("prometheus/stt_rtf_p95.json", matrix([({}, hourly([0.6, 0.7, 0.72, 0.9]))]))
    dump(
        "prometheus/lane_latency_now.json",
        vector(
            [
                ({"lane": "ranker"}, 0.912),
                ({"lane": "planner"}, 1.4),
                ({"lane": "extraction"}, 2.2),
                ({"lane": "summary"}, 3.1),
            ]
        ),
    )
    dump(
        "prometheus/lane_latency_range.json",
        matrix(
            [
                ({"lane": "ranker"}, hourly([0.7, 0.75, 0.81, 0.91])),
                ({"lane": "planner"}, hourly([1.2, 1.3, 1.4, 1.4])),
            ]
        ),
    )
    dump("prometheus/ranker_fallback_rate.json", vector([({}, 0.064)]))
    dump("prometheus/ranker_fallback_range.json", matrix([({}, hourly([0.02, 0.03, 0.05, 0.08]))]))
    dump(
        "prometheus/ranker_fallback_reason.json",
        vector([({"result": "fallback_timeout"}, 21.0), ({"result": "fallback_invalid"}, 2.0)]),
    )
    dump(
        "prometheus/intake_duration_buckets.json",
        vector(
            buckets(
                ["300", "600", "900", "1200", "+Inf"],
                [2, 9, 14, 16, 17],
                {"department": "kardiyoloji", "mode": "voice"},
            )
            + buckets(
                ["300", "600", "900", "1200", "+Inf"],
                [1, 4, 8, 11, 12],
                {"department": "kardiyoloji", "mode": "typed"},
            )
            + buckets(
                ["300", "600", "900", "1200", "+Inf"],
                [0, 0, 0, 0, 0],
                {"department": "noroloji", "mode": "typed"},
            )
            + buckets(["300", "600", "900", "1200", "+Inf"], [1, 3, 6, 9, 10], {"department": "dahiliye"})
        ),
    )
    dump("prometheus/sessions_started_total.json", vector([({}, 120.0)]))
    screens = {
        "consent": 112,
        "department": 110,
        "narrative": 101,
        "confirm": 98,
        "question": 95,
        "summary": 66,
        "done": 61,
    }
    dump(
        "prometheus/screen_transitions.json", vector([({"screen": k}, float(v)) for k, v in screens.items()])
    )
    dump(
        "prometheus/started_by_department.json",
        vector(
            [
                ({"department": "kardiyoloji"}, 50.0),
                ({"department": "dahiliye"}, 70.0),
                ({"department": "noroloji"}, 0.0),
            ]
        ),
    )
    dump("prometheus/finish_early.json", vector([({}, 5.0)]))
    dump(
        "prometheus/red_flag_coverage.json",
        vector([({"department": "kardiyoloji"}, 1.0), ({"department": "dahiliye"}, 1.0)]),
    )
    dump(
        "prometheus/medlog_by_lane.json",
        vector([({"lane": "ranker"}, 923.0), ({"lane": "extraction"}, 152.0), ({"lane": "summary"}, 0.0)]),
    )
    dump(
        "prometheus/lane_results.json",
        vector(
            [
                ({"lane": "ranker", "result": "ok"}, 900.0),
                ({"lane": "ranker", "result": "deadline"}, 21.0),
                ({"lane": "ranker", "result": "rejected"}, 2.0),
                ({"lane": "extraction", "result": "ok"}, 140.0),
                ({"lane": "extraction", "result": "rejected"}, 12.0),
            ]
        ),
    )
    dump(
        "prometheus/patient_confirmations.json",
        vector([({"result": "confirm"}, 300.0), ({"result": "reject"}, 20.0), ({"result": "edit"}, 30.0)]),
    )
    dump("prometheus/tts_cache.json", vector([({"cache": "hit"}, 1296.0), ({"cache": "miss"}, 17.0)]))
    dump("prometheus/clip_mismatches.json", vector([({}, 0.0)]))
    dump(
        "prometheus/stt_latency_buckets.json",
        vector(buckets(["0.2", "0.4", "0.8", "1.6", "+Inf"], [50, 190, 228, 235, 236])),
    )
    dump(
        "prometheus/stt_confidence_buckets.json",
        vector(buckets(["0.5", "0.7", "0.9", "1", "+Inf"], [3, 12, 80, 236, 236])),
    )
    dump("prometheus/gpu_seconds.json", vector([({}, 15120.0)]))
    dump("prometheus/degraded_total.json", vector([({}, 3.0)]))
    dump(
        "prometheus/lane_success.json", vector([({"lane": "ranker"}, 0.991), ({"lane": "extraction"}, 0.998)])
    )
    dump("prometheus/empty_vector.json", vector([]))
    dump("prometheus/empty_matrix.json", matrix([]))

    ns = lambda dt: str(int(dt.timestamp() * 1e9))  # noqa: E731
    lines = [
        (
            NOW - timedelta(minutes=1),
            {
                "ops_event": "intake_completed",
                "level": "info",
                "department": "kardiyoloji",
                "session_id": "0193a1b2-0000-7000-8000-000000000001",
            },
        ),
        (
            NOW - timedelta(minutes=4),
            {
                "ops_event": "red_triggered",
                "level": "alarm",
                "department": "kardiyoloji",
                "session_id": "0193a1b2-0000-7000-8000-000000000002",
                "topic": "safety",
            },
        ),
        (
            NOW - timedelta(minutes=4),
            {
                "ops_event": "staff_alerted",
                "level": "warning",
                "department": "kardiyoloji",
                "session_id": "0193a1b2-0000-7000-8000-000000000002",
                "topic": "safety",
            },
        ),
        (
            NOW - timedelta(minutes=9),
            {
                "ops_event": "ranker_fallback",
                "level": "warning",
                "run_id": "0193a1b2-0000-7000-8000-0000000000aa",
                "note": "free text never shown",
            },
        ),
    ]
    dump(
        "loki/ops_events.json",
        {
            "status": "success",
            "data": {
                "resultType": "streams",
                "result": [
                    {
                        "stream": {"service": "api"},
                        "values": [[ns(t), json.dumps(b)] for t, b in lines[:3]] + [[ns(NOW), "not json"]],
                    },
                    {
                        "stream": {"service": "inference"},
                        "values": [[ns(lines[3][0]), json.dumps(lines[3][1])]],
                    },
                ],
            },
        },
    )
    dump(
        "tempo/search.json",
        {
            "traces": [
                {
                    "traceID": "4bf92f3577b34da6a3ce929d0e0e4736",
                    "rootServiceName": "inference",
                    "rootTraceName": "POST /internal/rank",
                    "startTimeUnixNano": ns(NOW - timedelta(minutes=12)),
                    "durationMs": 1240,
                },
                {"rootServiceName": "inference"},
            ]
        },
    )

    dump(
        "api/fatigue.json",
        {
            "per_turn": [
                {"turn": i, "fatigue_mean": round(0.1 + 0.03 * i, 2), "n": 60 - i} for i in range(1, 16)
            ],
            "finish_early": {"rate": 0.083, "count": 5, "sessions": 60},
            "where": [
                {"dimension": "department", "key": "noroloji", "count": 3, "rate": 0.15},
                {"dimension": "question", "key": "noro.bas_agrisi.siklik", "count": 2, "rate": 0.05},
                {"dimension": "previous_questions", "key": "12-15", "count": 3, "rate": 0.2},
                {"dimension": "triage", "key": "YELLOW", "count": 2, "rate": 0.1},
            ],
            "value_per_minute": [
                {"dimension": "department", "key": "kardiyoloji", "value": 1.9, "usual": 1.7},
                {"dimension": "mode", "key": "voice", "value": 2.1, "usual": 2.0},
                {"dimension": "age_band", "key": "65+", "value": 1.2, "usual": 1.4},
            ],
        },
    )
    dump(
        "api/safety.json",
        {
            "red_events_today": [
                {
                    "session_id": "0193a1b2-0000-7000-8000-000000000002",
                    "at": "2026-12-09T11:16:02Z",
                    "department": "kardiyoloji",
                    "rule_id": "kardiyo.red.gogus_agrisi_istirahat",
                    "time_to_staff_alert_ms": 18400,
                    "free_text": "Göğsüm ağrıyor",
                }
            ],
            "under_triage": [
                {
                    "session_id": "0193a1b2-0000-7000-8000-000000000009",
                    "at": "2026-12-09T09:02:00Z",
                    "rules_level": "GREEN",
                    "ek4_grade": "YELLOW",
                    "department": "dahiliye",
                }
            ],
            "agreement": [
                {"rules_level": "GREEN", "ek4_grade": "GREEN", "count": 30},
                {"rules_level": "GREEN", "ek4_grade": "YELLOW", "count": 1},
                {"rules_level": "YELLOW", "ek4_grade": "YELLOW", "count": 8},
                {"rules_level": "RED", "ek4_grade": "RED", "count": 1},
            ],
        },
    )
    dump(
        "api/build_info.json",
        {
            "build_id": "2026.12.08-3",
            "commit": "a1b2c3d",
            "deployed_at": "2026-12-08T16:40:00Z",
            "properties": [
                {"id": f"P{i}", "status": "pass", "run_url": f"https://ci.example/run/{i}"}
                for i in range(1, 15)
            ]
            + [{"id": "P15", "status": "fail"}],
        },
    )
    dump(
        "api/packs.json",
        [
            {
                "pack_id": "kardiyoloji@2.4.0",
                "department": "kardiyoloji",
                "version": "2.4.0",
                "hash": "sha256:9f2c1e",
                "signer": "icerik-imza-2026",
                "canary_percent": 100,
                "state": "active",
                "pipeline": [
                    {"stage": s, "status": "done", "at": "2026-12-01T10:00:00Z"}
                    for s in ("author", "second_review", "goldens", "sign", "canary", "active")
                ],
            },
            {
                "pack_id": "kardiyoloji@2.5.0",
                "department": "kardiyoloji",
                "version": "2.5.0",
                "hash": "sha256:1ab77d",
                "signer": "icerik-imza-2026",
                "canary_percent": 10,
                "state": "canary",
                "pipeline": [
                    {"stage": "author", "status": "done", "at": "2026-12-07T09:00:00Z"},
                    {"stage": "second_review", "status": "done", "at": "2026-12-07T15:00:00Z"},
                    {"stage": "goldens", "status": "done", "at": "2026-12-08T08:00:00Z"},
                    {"stage": "sign", "status": "done", "at": "2026-12-08T09:00:00Z"},
                    {"stage": "canary", "status": "running", "at": "2026-12-08T10:00:00Z"},
                    {"stage": "active", "status": "waiting", "at": None},
                ],
            },
        ],
    )
    dump(
        "api/pack_diff.json",
        {
            "from_version": "2.4.0",
            "to_version": "2.5.0",
            "changes": [
                {
                    "path": "items.kardiyo.carpinti.sure.text_tr",
                    "kind": "changed",
                    "before": "Çarpıntınız ne kadar sürüyor?",
                    "after": "Çarpıntı ne kadar sürüyor?",
                },
                {
                    "path": "items.kardiyo.bayilma",
                    "kind": "added",
                    "before": None,
                    "after": "Hiç bayıldınız mı?",
                },
            ],
        },
    )
    dump(
        "api/models.json",
        [
            {
                "lane": "ranker",
                "provider": "vllm",
                "endpoint": "http://llm-gpu:8000/v1",
                "model": "qwen2.5-7b-instruct",
                "timeout_ms": 800,
                "enabled": True,
            },
            {
                "lane": "extraction",
                "provider": "vllm",
                "endpoint": "http://llm-gpu:8000/v1",
                "model": "qwen2.5-14b-instruct",
                "timeout_ms": 6000,
                "enabled": True,
            },
            {
                "lane": "stt",
                "provider": "elevenlabs",
                "endpoint": "https://api.elevenlabs.io",
                "model": "scribe_v2_realtime",
                "timeout_ms": 3000,
                "enabled": True,
            },
            {"lane": "secret", "provider": "x"},
        ],
    )
    envelope = lambda data: {"source": "event_store", "updated_at": "2026-12-09T11:20:00Z", "data": data}  # noqa: E731
    usage = lambda c1, e1, p1, c24, e24, p24, c7, e7, p7: {  # noqa: E731
        "1h": {"calls": c1, "errors": e1, "p95_ms": p1},
        "24h": {"calls": c24, "errors": e24, "p95_ms": p24},
        "7d": {"calls": c7, "errors": e7, "p95_ms": p7},
    }
    dump(
        "api/model_lines.json",
        envelope(
            {
                "lines": [
                    {
                        "lane": "extraction",
                        "provider": "lambda_managed",
                        "endpoint_host": "managed:lambda",
                        "model": "served-llm",
                        "timeout_ms": 20000,
                        "enabled": True,
                        "source": "config",
                        "registered_at": "2026-12-09T07:00:00Z",
                        "status": "ok",
                        "usage": usage(42, 1, 2210.0, 380, 6, 2350.5, 2100, 31, 2290.0),
                        "last_used_at": "2026-12-09T11:18:02Z",
                    },
                    {
                        "lane": "ranker",
                        "provider": "lambda_managed",
                        "endpoint_host": "managed:lambda",
                        "model": "served-llm",
                        "timeout_ms": 800,
                        "enabled": True,
                        "source": "override",
                        "registered_at": "2026-12-09T07:00:00Z",
                        "status": "errors",
                        "usage": usage(30, 6, 912.0, 300, 20, 870.0, 1500, 61, 845.0),
                        "last_used_at": "2026-12-09T11:19:40Z",
                    },
                    {
                        "lane": "stt",
                        "provider": "elevenlabs",
                        "endpoint_host": "api.elevenlabs.io",
                        "model": "scribe_v2_realtime",
                        "timeout_ms": 30000,
                        "enabled": True,
                        "source": "config",
                        "registered_at": "2026-12-09T07:00:00Z",
                        "status": "idle",
                        "usage": usage(0, 0, None, 0, 0, None, 12, 0, 640.0),
                        "last_used_at": "2026-12-07T15:02:11Z",
                    },
                    {"lane": "secret", "provider": "x"},
                ],
                "reset": {
                    "reset_at": "2026-12-01T09:00:00Z",
                    "requested_by": "u-ops-1",
                    "approved_by": "u-ops-2",
                },
            }
        ),
    )
    dump(
        "api/gpu_usage.json",
        envelope(
            {
                "today": {"hours": 2.7, "cost_usd": 3.48},
                "last_7d": {"hours": 14.2, "cost_usd": 18.32},
                "since_reset": {"hours": 31.5, "cost_usd": 40.64},
                "usd_per_hour": 1.29,
                "policy": {
                    "schedule": [
                        {"days": ["mon", "tue", "wed", "thu", "fri"], "start": "08:00", "end": "17:30"}
                    ],
                    "idle_minutes": 30,
                    "daily_cost_cap_usd": 15.0,
                    "updated_by": "u-ops-1",
                    "updated_at": "2026-12-08T09:00:00Z",
                },
                "reset": None,
            }
        ),
    )
    dump(
        "api/voice_usage.json",
        envelope(
            {
                "by_day": [
                    {"day": "2026-12-07", "characters": 18240, "clips": 212, "errors": 0},
                    {"day": "2026-12-08", "characters": 9655, "clips": 118, "errors": 2},
                    {"day": "2026-12-09", "characters": 2410, "clips": 31, "errors": 0},
                ],
                "total_characters": 30305,
                "total_clips": 361,
                "days": 30,
                "reset": None,
            }
        ),
    )
    dump(
        "api/elevenlabs_subscription.json",
        {
            "tier": "creator",
            "status": "active",
            "character_count": 41250,
            "character_limit": 100000,
            "next_reset_at": "2026-12-28T00:00:00+00:00",
        },
    )
    dump(
        "api/secrets.json",
        {
            "source": "openbao",
            "updated_at": "2026-12-09T11:20:00Z",
            "data": {
                "providers": [
                    {
                        "provider": "elevenlabs",
                        "set": True,
                        "version": 3,
                        "updated_at": "2026-12-08T10:00:00Z",
                        "fingerprint": "3f9a01c2",
                        "set_by": {
                            "requested_by": "u-ops-1",
                            "approved_by": "u-ops-2",
                            "at": "2026-12-08T10:00:00Z",
                        },
                        "error": None,
                    },
                    {
                        "provider": "llm",
                        "set": False,
                        "version": None,
                        "updated_at": None,
                        "fingerprint": None,
                        "set_by": None,
                        "error": None,
                    },
                    {
                        "provider": "lambda",
                        "set": True,
                        "version": 1,
                        "updated_at": "2026-12-01T08:00:00Z",
                        "fingerprint": None,
                        "set_by": None,
                        "error": None,
                    },
                    {
                        "provider": "glitchtip",
                        "set": False,
                        "version": None,
                        "updated_at": None,
                        "fingerprint": None,
                        "set_by": None,
                        "error": None,
                    },
                ]
            },
        },
    )
    dump(
        "api/stats_resets.json",
        envelope(
            {
                "models": {
                    "reset_at": "2026-12-01T09:00:00Z",
                    "requested_by": "u-ops-1",
                    "approved_by": "u-ops-2",
                },
                "gpu": None,
                "voice": None,
                "funnel": None,
            }
        ),
    )
    dump(
        "api/gpu_status.json",
        {
            "state": "ready",
            "since": "2026-12-09T07:05:00Z",
            "instance_type": "gpu_1x_a10",
            "region": "europe-central-1",
            "hourly_cents": 75,
            "last_used_at": "2026-12-09T11:19:40Z",
            "idle_terminate_at": "2026-12-09T11:49:40Z",
            "schedule": "mon,tue,wed,thu,fri 08:00-17:30",
            "schedule_source": "panel",
            "idle_minutes": 30,
            "daily_cost_cap_cents": 1500,
            "cost_cap_reached": False,
            "cap_reached": False,
        },
    )
    dump(
        "api/access.json",
        {
            "inactivity_days": 60,
            "realms": [
                {
                    "realm": "ops",
                    "accounts": [
                        {
                            "account_id": "u-ops-1",
                            "username": "a.yilmaz",
                            "roles": ["platform_operator"],
                            "last_login_at": "2026-12-09T08:00:00Z",
                            "disabled": False,
                            "inactivity_disable_at": "2027-02-07T08:00:00Z",
                        },
                        {
                            "account_id": "u-ops-2",
                            "username": "=cmd",
                            "roles": ["auditor"],
                            "last_login_at": "2026-10-01T08:00:00Z",
                            "disabled": False,
                            "inactivity_disable_at": "2026-11-30T08:00:00Z",
                        },
                    ],
                },
                {
                    "realm": "clinician",
                    "accounts": [
                        {
                            "account_id": "u-cl-1",
                            "username": "dr.kaya",
                            "roles": ["clinician"],
                            "last_login_at": "2026-12-08T13:00:00Z",
                            "disabled": False,
                            "inactivity_disable_at": "2027-02-06T13:00:00Z",
                        }
                    ],
                },
            ],
        },
    )
    dump(
        "api/actions_pending.json",
        [
            {
                "action_id": "act-0193-1",
                "kind": "pack.promote",
                "target": "kardiyoloji@2.5.0",
                "summary_tr": "kardiyoloji 2.5.0 → %50 kanarya",
                "requested_by": "u-ops-1",
                "requested_by_name": "a.yilmaz",
                "requested_authenticator": "cred-A",
                "requested_at": "2026-12-09T11:12:00Z",
                "expires_at": "2026-12-09T11:27:00Z",
            },
            {
                "action_id": "act-0193-2",
                "kind": "model.update",
                "target": "ranker",
                "summary_tr": "ranker zaman aşımı 800 → 700 ms",
                "requested_by": "u-ops-3",
                "requested_by_name": "m.demir",
                "requested_authenticator": "cred-C",
                "requested_at": "2026-12-09T10:40:00Z",
                "expires_at": "2026-12-09T10:55:00Z",
            },
        ],
    )
    dump(
        "api/medlog_record.json",
        {
            "run_id": "0193a1b2-0000-7000-8000-0000000000aa",
            "lane": "ranker",
            "session_id": "0193a1b2-0000-7000-8000-000000000001",
            "schema_valid": True,
            "outcome": "fallback",
            "latency_ms": 912,
            "prompt": "Hasta göğüs ağrısı...",
            "chosen_item_code": "kardiyo.gogus_agrisi.sure",
            "raw_score": 0.82,
            "eligible_item_codes": ["kardiyo.gogus_agrisi.sure", "kardiyo.nefes darligi"],
            "hash": "sha256:ab12",
            "created_at": "2026-12-09T11:11:00Z",
        },
    )
    dump(
        "api/voice_eval.json",
        {
            "eval_id": "hb-c10-2026-12-01",
            "model": "scribe_v2_realtime",
            "wer": 0.071,
            "passed": True,
            "threshold_wer": 0.1,
            "at": "2026-12-01T12:00:00Z",
        },
    )
    dump(
        "api/build_jobs.json",
        [
            {
                "job_id": "tts-build-118",
                "status": "succeeded",
                "started_at": "2026-12-08T09:00:00Z",
                "finished_at": "2026-12-08T09:14:00Z",
                "clips": 1312,
                "egress_deny_proof": {
                    "checked_at": "2026-12-08T09:00:05Z",
                    "denied": True,
                    "probe_host": "example.org",
                    "evidence_ref": "loki:tts-build-118",
                },
            }
        ],
    )

    health_fixtures()


def health_fixtures() -> None:
    """Probe, scrape and alert state for /ops/v1/health and /alerts; GlitchTip issues; panel series."""
    end = int(datetime(2026, 12, 9, 11, 20, tzinfo=UTC).timestamp())
    ts = list(range(end - 86400, end + 1, 300))
    at = lambda h, m: int(datetime(2026, 12, 9, h, m, tzinfo=UTC).timestamp())  # noqa: E731
    probes = [
        ("api", "healthz"), ("api", "readyz"), ("inference", "healthz"), ("inference", "readyz"),
        ("metrics", "healthz"), ("metrics", "readyz"), ("patient-web", "healthz"), ("ops-web", "healthz"),
        ("keycloak", "healthz"), ("openbao", "healthz"), ("unleash", "healthz"), ("glitchtip", "healthz"),
        ("otel-collector", "healthz"), ("caddy", "healthz"),
    ]  # fmt: skip
    dump(
        "prometheus/health_probe.json",
        vector(
            [({"target_service": t, "probe": p}, 0.0 if t == "glitchtip" else 1.0) for t, p in probes], at=end
        ),
    )
    jobs = ["api", "inference", "metrics", "patient-web", "ops-web", "prometheus"]
    dump(
        "prometheus/health_up.json",
        vector([({"job": j}, 0.0 if j == "ops-web" else 1.0) for j in jobs], at=end),
    )

    def probe_series(target: str) -> list[tuple[int, float]]:
        if target == "glitchtip":
            return [(t, 0.0 if t >= at(10, 30) else 1.0) for t in ts]
        if target == "keycloak":
            return [(t, 0.0 if t == at(6, 30) else 1.0) for t in ts]
        return [(t, 1.0) for t in ts]

    targets = sorted({t for t, _ in probes})
    dump(
        "prometheus/health_probe_range.json",
        matrix([({"target_service": t}, probe_series(t)) for t in targets]),
    )
    dump(
        "prometheus/alerts.json",
        {
            "status": "success",
            "data": {
                "alerts": [
                    {
                        "labels": {
                            "alertname": "ScrapeTargetDown",
                            "job": "ops-web",
                            "instance": "ops-web:3000",
                            "severity": "ticket",
                            "slo": "platform/telemetry",
                            "service": "platform",
                        },
                        "annotations": {"summary": "Prometheus cannot scrape a service's /metrics"},
                        "state": "firing",
                        "activeAt": "2026-12-09T08:10:00.000000000Z",
                        "value": "0e+00",
                    },
                    {
                        "labels": {
                            "alertname": "PlatformIdentityErrorBudgetBurnSlow",
                            "severity": "ticket",
                            "slo": "platform/identity",
                            "service": "platform",
                        },
                        "annotations": {"summary": "platform identity SLO (99.9 %) burning error budget"},
                        "state": "firing",
                        "activeAt": "2026-12-09T06:45:00.000000000Z",
                        "value": "1e+00",
                    },
                    {
                        "labels": {
                            "alertname": "KeycloakAdminApiFailing",
                            "severity": "ticket",
                            "slo": "platform/identity",
                            "service": "platform",
                        },
                        "annotations": {"summary": "The api cannot read the Keycloak admin API"},
                        "state": "pending",
                        "activeAt": "2026-12-09T11:16:00.000000000Z",
                        "value": "3e+00",
                    },
                ]
            },
        },
    )
    hourly_ts = [END - 3600 * i for i in range(12, -1, -1)]
    dump(
        "prometheus/api_latency_p50.json",
        matrix([({}, [(t, 0.04 + 0.002 * (i % 5)) for i, t in enumerate(hourly_ts)])]),
    )
    dump(
        "prometheus/api_latency_p95.json",
        matrix([({}, [(t, 0.18 + 0.03 * (i % 4)) for i, t in enumerate(hourly_ts)])]),
    )
    dump(
        "prometheus/error_rate_range.json",
        matrix(
            [
                ({"job": "api"}, [(t, 0.002 if i % 6 else 0.011) for i, t in enumerate(hourly_ts)]),
                ({"job": "ops-web"}, [(t, 0.0) for t in hourly_ts]),
            ]
        ),
    )
    dump(
        "prometheus/active_sessions_range.json",
        matrix([({}, [(t, float(i % 7)) for i, t in enumerate(hourly_ts)])]),
    )
    dump(
        "prometheus/sessions_started_range.json",
        matrix([({}, [(t, float(3 + i % 5)) for i, t in enumerate(hourly_ts)])]),
    )
    dump(
        "glitchtip/issues.json",
        [
            {
                "id": "101",
                "shortId": "API-1",
                "title": "KeyError: 'department'",
                "culprit": "onvizit_api.ops_service in packs_view",
                "level": "error",
                "count": "14",
                "status": "unresolved",
                "firstSeen": "2026-12-08T09:00:00.000000Z",
                "lastSeen": "2026-12-09T11:02:00.000000Z",
                "project": {"id": 1, "slug": "onvizit", "name": "onvizit"},
                "metadata": {"type": "KeyError", "value": "'department'"},
            },
            {
                "id": "102",
                "shortId": "OPS-WEB-1",
                "title": "TypeError: cannot read Ayşe",
                "culprit": "/bff/ops/actions/0193b0d2-aaaa-7bbb-8ccc-1234567890ab/approve",
                "level": "warning",
                "count": "2",
                "status": "unresolved",
                "firstSeen": "2026-12-09T10:00:00.000000Z",
                "lastSeen": "2026-12-09T10:05:00.000000Z",
                "project": {"id": 5, "slug": "ops-web", "name": "ops-web"},
                "metadata": {},
            },
        ],
    )
    dump(
        "glitchtip/latest_event_101.json",
        {
            "eventID": "e101",
            "tags": [
                {"key": "release", "value": "6934160"},
                {"key": "environment", "value": "production"},
                {"key": "server_name", "value": "api"},
            ],
        },
    )


if __name__ == "__main__":
    main()
