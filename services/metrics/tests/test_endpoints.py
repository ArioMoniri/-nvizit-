import httpx
import pytest

ENDPOINTS = [
    "/ops/v1/overview",
    "/ops/v1/events",
    "/ops/v1/monitors",
    "/ops/v1/slo",
    "/ops/v1/load",
    "/ops/v1/funnel",
    "/ops/v1/fatigue",
    "/ops/v1/safety",
    "/ops/v1/medlog",
    "/ops/v1/packs",
    "/ops/v1/voice",
    "/ops/v1/models",
    "/ops/v1/gpu",
    "/ops/v1/voice/elevenlabs",
    "/ops/v1/stats/resets",
    "/ops/v1/access",
    "/ops/v1/actions/pending",
]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_every_endpoint_returns_envelope(client, auth, path):
    r = client.get(path, headers=auth(roles=("platform_operator",)))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"source", "updated_at", "data"}
    assert body["source"] in {"prometheus", "loki", "tempo", "event_store", "medlog"}
    assert body["updated_at"] == "2026-12-09T11:20:05Z"


@pytest.mark.parametrize("path", ENDPOINTS)
def test_empty_upstreams_stay_empty(client, auth, upstreams, path):
    upstreams.empty = True
    r = client.get(path, headers=auth())
    assert r.status_code == 200, r.text
    _assert_no_numbers(r.json()["data"], path)


def _assert_no_numbers(data, path):
    allowed = {"step_s", "objective", "target", "target_max", "budget_ms", "inactivity_days", "rate_target"}

    def walk(v, key=None):
        if isinstance(v, bool) or v is None or isinstance(v, str):
            return
        if isinstance(v, (int, float)):
            assert key in allowed, f"{path}: invented number at {key}={v}"
        elif isinstance(v, dict):
            for k, x in v.items():
                walk(x, k)
        else:
            for x in v:
                walk(x, key)

    walk(data)


def test_overview_band_outlier_and_meta(client, auth):
    d = client.get("/ops/v1/overview?range=day", headers=auth()).json()["data"]
    assert d["completed"]["now"] == 42
    assert d["departments"] == ["dahiliye", "kardiyoloji", "noroloji"]
    assert d["by_department"][0] == {"department": "kardiyoloji", "count": 17, "previous": 17}
    last = d["intakes"][-1]
    assert last["t"] == "2026-12-09T11:00:00Z" and last["value"] == 31 and last["outlier"] is True
    assert last["lower"] <= last["expected"] <= last["upper"]
    assert d["completed"]["usual"] is not None and d["completed"]["usual"] > 0
    assert d["completed"]["target"] is None
    assert d["forecast"] and all(p["lower"] <= p["value"] <= p["upper"] for p in d["forecast"])
    assert d["forecast"][-1]["t"] == "2026-12-09T21:00:00Z"
    assert d["sessions_by_mode"][-1] == {"t": "2026-12-09T11:00:00Z", "voice": 7, "typed": 6}
    assert {"day": "2026-12-09", "hour": 14, "p95_ms": pytest.approx(790)} in d["turn_latency_heatmap"]
    qt = d["question_time"]
    assert qt["p50"] < qt["p95"] <= qt["p99"]
    assert sum(b["count"] for b in qt["bins"]) == 612
    assert d["active_sessions"] == 6


@pytest.mark.parametrize("rng,step", [("week", 3600), ("month", 21600), ("6m", 86400)])
def test_overview_ranges(client, auth, rng, step):
    d = client.get(f"/ops/v1/overview?range={rng}", headers=auth()).json()["data"]
    assert d["step_s"] == step and d["forecast"] == []


def test_overview_target_from_env(monkeypatch, settings, upstreams, make_token):
    from conftest import NOW
    from fastapi.testclient import TestClient
    from onvizit_metrics.app import create_app

    monkeypatch.setenv("OPS_TARGET_INTAKES_PER_DAY", "60")
    with TestClient(create_app(settings, clock=lambda: NOW, telemetry=False)) as c:
        d = c.get("/ops/v1/overview?range=week", headers={"Authorization": f"Bearer {make_token()}"}).json()[
            "data"
        ]
    assert d["completed"]["target"] == 420


def test_invalid_range_rejected(client, auth):
    r = client.get("/ops/v1/overview?range=year", headers=auth())
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_events_parse_and_strip_free_text(client, auth):
    d = client.get("/ops/v1/events?limit=10", headers=auth()).json()["data"]
    assert [e["event"] for e in d] == [
        "intake_completed",
        "red_triggered",
        "staff_alerted",
        "ranker_fallback",
    ]
    assert d[0]["text_tr"] == "Önvizit tamamlandı" and d[1]["level"] == "alarm"
    assert "free text" not in str(d)
    safety = client.get("/ops/v1/events?topic=safety", headers=auth()).json()["data"]
    assert {e["event"] for e in safety} == {"red_triggered", "staff_alerted"}
    assert len(client.get("/ops/v1/events?limit=1", headers=auth()).json()["data"]) == 1


def test_monitors_cover_slos_and_alert_rules(client, auth):
    d = client.get("/ops/v1/monitors", headers=auth()).json()["data"]
    by_id = {m["id"]: m for m in d}
    assert by_id["alert:RankerLatencyHigh"]["state"] == "alarm"
    assert by_id["alert:SttRealTimeFactorHigh"]["state"] == "warning"
    assert by_id["alert:RedAlertDelay"]["state"] == "ok"
    assert by_id["alert:RankerLatencyHigh"]["series"]
    assert by_id["slo:api/intake-on-time"]["state"] == "alarm"
    assert by_id["slo:api/intake-on-time"]["value"] == pytest.approx(0.994)
    assert by_id["slo:api/intake-on-time"]["series"][-1]["value"] == 0.97
    assert by_id["slo:inference/ranker-latency"]["state"] == "ok"
    assert by_id["slo:ops-web/availability"]["state"] == "unknown"
    assert by_id["slo:ops-web/availability"]["series"] == []


def test_slo_focal_budget_burn_lanes(client, auth):
    d = client.get("/ops/v1/slo", headers=auth()).json()["data"]
    f = d["focal"]
    assert d["focal_id"] == "api/intake-on-time"
    assert f["value"] == pytest.approx(0.994) and f["error_budget_left"] == -0.2
    assert f["burn_rate_1h"] == pytest.approx(0.02 / 0.005)
    assert f["forecast"] and f["series"]
    assert len(d["slos"]) == 4
    ranker = next(lane for lane in d["lanes"] if lane["lane"] == "ranker")
    assert ranker["p95_ms"] == pytest.approx(912) and ranker["budget_ms"] == 800
    assert next(lane for lane in d["lanes"] if lane["lane"] == "planner")["budget_ms"] is None
    assert d["ranker_fallback"]["rate"] == pytest.approx(0.064)
    assert d["ranker_fallback"]["by_reason"][0] == {"reason": "fallback_timeout", "count": 21}
    assert d["stt_rtf"]["p95"] is not None
    assert d["slow_traces"] == [
        {
            "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
            "root": "POST /internal/rank",
            "service": "inference",
            "duration_ms": 1240,
            "start": "2026-12-09T11:08:05Z",
        }
    ]


def test_slo_month_uses_daily_sli(client, auth, upstreams):
    client.get("/ops/v1/slo?range=month", headers=auth())
    assert "1 - slo:sli_error:ratio_rate1d" in upstreams.queries


def test_slo_unknown_focal(settings, upstreams, make_token):
    from dataclasses import replace

    from conftest import NOW
    from fastapi.testclient import TestClient
    from onvizit_metrics.app import create_app

    with TestClient(create_app(replace(settings, focal_slo="x/y"), clock=lambda: NOW, telemetry=False)) as c:
        d = c.get("/ops/v1/slo", headers={"Authorization": f"Bearer {make_token()}"}).json()["data"]
    assert d["focal"] is None and d["focal_id"] == "x/y"


def test_load_funnel(client, auth):
    rows = client.get("/ops/v1/load", headers=auth()).json()["data"]["completion"]
    assert [(r["department"], r["mode"]) for r in rows] == [
        ("dahiliye", "all"),
        ("kardiyoloji", "typed"),
        ("kardiyoloji", "voice"),
    ]
    assert rows[2]["median_s"] < rows[2]["p90_s"]
    f = client.get("/ops/v1/funnel", headers=auth()).json()["data"]
    assert [s["step"] for s in f["steps"]] == [
        "link_opened",
        "consent",
        "narrative",
        "core",
        "review",
        "approved",
    ]
    assert f["steps"][-1]["count"] == 61 and f["finish_early"] == 5
    assert f["by_department"][0] == {
        "department": "dahiliye",
        "opened": 70,
        "approved": 15,
        "completion_rate": pytest.approx(15 / 70),
    }
    assert len(f["by_department"]) == 2


def test_fatigue_passthrough(client, auth):
    d = client.get("/ops/v1/fatigue", headers=auth()).json()
    assert d["source"] == "event_store"
    assert d["data"]["finish_early"]["rate"] == 0.083
    assert {w["dimension"] for w in d["data"]["where"]} == {
        "department",
        "question",
        "previous_questions",
        "triage",
    }


def test_safety(client, auth):
    d = client.get("/ops/v1/safety", headers=auth()).json()["data"]
    ev = d["red_events_today"][0]
    assert ev["time_to_staff_alert_ms"] == 18400 and "free_text" not in ev
    assert d["red_flag_coverage"]["gate_passed"] is True
    props = {p["id"]: p["status"] for p in d["build"]["properties"]}
    assert len(props) == 15 and props["P15"] == "fail" and props["P1"] == "pass"
    assert d["under_triage"][0]["ek4_grade"] == "YELLOW"


def test_safety_without_build_info(settings, upstreams, make_token):
    from dataclasses import replace

    from conftest import NOW
    from fastapi.testclient import TestClient
    from onvizit_metrics.app import create_app

    with TestClient(
        create_app(replace(settings, build_info_url=""), clock=lambda: NOW, telemetry=False)
    ) as c:
        d = c.get("/ops/v1/safety", headers={"Authorization": f"Bearer {make_token()}"}).json()["data"]
    assert d["build"] is None


def test_medlog_record_ids_only(client, auth):
    d = client.get("/ops/v1/medlog?run_id=0193a1b2-0000-7000-8000-0000000000aa", headers=auth()).json()
    assert d["source"] == "medlog"
    rec = d["data"]["record"]
    assert rec["chosen_item_code"] == "kardiyo.gogus_agrisi.sure"
    assert "prompt" not in rec and "raw_score" not in rec
    assert rec["eligible_item_codes"] == ["kardiyo.gogus_agrisi.sure"]
    lanes = {r["lane"]: r for r in d["data"]["lanes"]}
    assert set(lanes) == {"ranker", "extraction"}
    assert lanes["ranker"]["calls"] == 923
    assert lanes["ranker"]["schema_valid_rate"] == pytest.approx(1 - 2 / 923)
    assert d["data"]["patient_confirmations"]["rates"]["reject"] == pytest.approx(20 / 350)
    assert "clinician_reviews" not in d["data"]
    only = client.get("/ops/v1/medlog?lane=extraction", headers=auth()).json()["data"]
    assert [r["lane"] for r in only["lanes"]] == ["extraction"] and only["record"] is None


def test_medlog_rejects_bad_run_id(client, auth):
    assert client.get("/ops/v1/medlog?run_id=../../etc", headers=auth()).status_code == 422


def test_packs_and_diff(client, auth):
    d = client.get("/ops/v1/packs", headers=auth(roles=("content_author",))).json()["data"]
    assert d[1]["canary_percent"] == 10
    diff = client.get("/ops/v1/packs/kardiyoloji@2.5.0/diff", headers=auth(roles=("auditor",))).json()["data"]
    assert diff["changes"][1]["kind"] == "added"
    assert client.get("/ops/v1/packs/a%20b/diff", headers=auth()).status_code == 422


def test_voice(client, auth):
    d = client.get("/ops/v1/voice", headers=auth()).json()["data"]
    assert d["clips"] == {"coverage": pytest.approx(1296 / 1313), "requests": 1313, "hash_mismatches": 0}
    assert d["hb_c10"]["passed"] is True
    assert d["build_jobs"][0]["egress_deny_proof"]["denied"] is True
    assert d["stt_latency"]["p95"] is not None


def test_models_and_gpu(client, auth):
    d = client.get("/ops/v1/models", headers=auth()).json()["data"]
    rows = d["lines"]
    assert [r["lane"] for r in rows] == ["extraction", "ranker", "stt"]
    ext = rows[0]
    assert ext["endpoint_host"] == "managed:lambda" and "endpoint" not in ext
    assert ext["usage"]["1h"] == {"calls": 42, "errors": 1, "p95_ms": 2210.0}
    assert ext["usage"]["7d"]["calls"] == 2100 and ext["last_used_at"] == "2026-12-09T11:18:02Z"
    assert rows[1]["status"] == "errors" and rows[1]["source"] == "override"
    assert rows[2]["usage"]["24h"]["p95_ms"] is None
    assert d["reset"]["reset_at"] == "2026-12-01T09:00:00Z"
    g = client.get("/ops/v1/gpu", headers=auth(roles=("auditor",))).json()["data"]
    assert g["status"]["state"] == "ready" and g["status"]["schedule_source"] == "panel"
    assert g["today_hours"] == pytest.approx(2.7) and g["today_cost_usd"] == pytest.approx(3.48)
    assert g["week_hours"] == pytest.approx(14.2) and g["usd_per_hour"] == pytest.approx(1.29)
    assert g["policy"]["idle_minutes"] == 30 and g["reset"] is None
    assert g["degraded_today"] == 3


def test_elevenlabs_card(client, auth, upstreams):
    d = client.get("/ops/v1/voice/elevenlabs", headers=auth()).json()["data"]
    assert d["subscription"]["character_count"] == 41250 and d["subscription"]["tier"] == "creator"
    assert d["subscription_error"] is None
    assert d["total_characters"] == 30305 and d["by_day"][-1]["clips"] == 31
    upstreams.subscription.mock(
        return_value=httpx.Response(503, json={"error": {"code": "elevenlabs_no_api_key"}})
    )
    d = client.get("/ops/v1/voice/elevenlabs", headers=auth()).json()["data"]
    assert (
        d["subscription"] is None and d["subscription_error"] == "elevenlabs_no_api_key"
    )  # inference keeps its own code
    assert d["total_clips"] == 361  # our own records still show
