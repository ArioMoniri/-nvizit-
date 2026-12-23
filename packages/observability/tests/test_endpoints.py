"""Endpoint telemetry: closed statuses, windows, percentiles, and no content in what is kept."""

from __future__ import annotations

import httpx
import pytest

from onvizit_obs.endpoints import (
    DELIBERATE_HEADER,
    EndpointTelemetry,
    TelemetryTransport,
    calling,
    error_code_of,
    query_names,
    route_label,
    shape_of,
)


class Clock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


def test_route_label_hides_ids_and_query():
    assert route_label("post", "/v1/sessions/0193a1b2/turns?tc=10000000146") == "POST /v1/sessions/{id}/turns"
    assert route_label("GET", "/requests/" + "a" * 30 + "/status") == "GET /requests/{id}/status"


def test_summary_windows_and_rates():
    clock = Clock()
    t = EndpointTelemetry(clock)
    t.record("stt", "POST /x", 200, 100)
    clock.now += 2 * 3600
    for ms in (10, 20, 30, 40):
        t.record("stt", "POST /x", 200, ms)
    t.record("stt", "POST /x", "timeout", 5000)
    s = t.summary("stt")
    assert s["state"] == "degraded"  # 1 of the 5 calls of the last five minutes failed
    assert s["calls_1h"] == 5 and s["calls_24h"] == 6
    assert s["error_rate_1h"] == 0.2
    assert s["last_error_code"] == "timeout"
    assert s["p50_ms"] == 30 and s["p95_ms"] == 5000
    assert s["recent"][0]["status"] == "timeout"
    clock.now += 25 * 3600
    assert t.summary("stt")["calls_24h"] == 0
    assert t.report(["model"])[0] == t.summary("model") | {}
    assert t.summary("model")["state"] == "unknown"


def test_a_settings_change_starts_a_view_of_its_own():
    """On-site report: a fixed text-to-speech endpoint read "Hata" for the rest of the hour."""
    clock = Clock()
    t = EndpointTelemetry(clock)
    for _ in range(9):
        t.record("tts", "POST /v1/audio/speech", 400, 50)
    assert t.summary("tts")["since_change"] is None and t.summary("tts")["changed_at"] is None
    clock.now += 60
    t.mark_changed("tts")
    s = t.summary("tts")
    assert s["state"] == "changed" and s["changed_at"] is not None
    empty = {"calls": 0, "error_rate": None, "last_success_at": None, "last_error_at": None}
    assert s["since_change"] == empty
    clock.now += 5
    t.record("tts", "POST /v1/audio/speech", 200, 230)
    s = t.summary("tts")
    assert s["state"] == "up" and s["error_rate_1h"] == 0.9  # the hour still counts the old failures
    assert s["since_change"]["calls"] == 1 and s["since_change"]["error_rate"] == 0.0
    assert s["since_change"]["last_success_at"] == s["last_success_at"]
    assert s["since_change"]["last_error_at"] is None and s["last_error_at"] is not None
    assert t.summary("stt")["since_change"] is None  # another endpoint is not touched


def test_the_state_is_the_failed_share_of_five_minutes_not_the_last_call():
    """Site N3: the model endpoint answered 98.6 % of its calls but was shown "down" because its last call
    was a timeout. The state is now the failed share over five minutes: down above 50 %, degraded above
    10 %; with fewer than three calls in five minutes, the hour (then the day) decides."""
    clock = Clock()
    t = EndpointTelemetry(clock)
    for _ in range(69):
        t.record("model", "POST /v1/responses", 200, 3000)
    t.record("model", "POST /v1/responses", "timeout", 25000)
    s = t.summary("model")
    assert (s["state"], s["state_window_s"], s["success_rate"]) == ("up", 300, 0.9857)
    for _ in range(10):
        t.record("model", "POST /v1/responses", "timeout", 25000)
    s = t.summary("model")
    assert (s["state"], s["success_rate"]) == ("degraded", 0.8625)
    for _ in range(70):
        t.record("model", "POST /v1/responses", 503, 10)
    assert t.summary("model")["state"] == "down"
    # Ten minutes on, two calls in the last five: too few, the hour decides (still mostly failed).
    clock.now += 600
    t.record("model", "POST /v1/responses", 200, 10)
    t.record("model", "POST /v1/responses", 200, 10)
    s = t.summary("model")
    assert (s["state"], s["state_window_s"]) == ("down", 3600)
    for _ in range(3):
        t.record("model", "POST /v1/responses", 200, 10)
    assert (t.summary("model")["state"], t.summary("model")["state_window_s"]) == ("up", 300)
    # Never called: unknown, no window and no rate.
    assert {k: t.summary("tts")[k] for k in ("state", "state_window_s", "success_rate")} == {
        "state": "unknown",
        "state_window_s": None,
        "success_rate": None,
    }


def test_an_endpoint_failing_since_a_time_says_since_when_and_with_which_code():
    """Site N7: the model service refused connections for 45 minutes: "Ulaşılamıyor · 45 dk"."""
    clock = Clock()
    t = EndpointTelemetry(clock)
    t.record("model", "POST /v1/responses", 200, 900)
    clock.now += 60
    started = clock.now
    for _ in range(3):
        t.record("model", "POST /v1/responses", "unreachable", 1)
        clock.now += 900
    s = t.summary("model")
    assert s["state"] == "down" and s["down_code"] == "unreachable"
    assert s["down_since"] is not None and s["down_for_s"] == int(clock.now - started) == 2700
    t.record("model", "POST /v1/responses", 200, 900)
    assert (t.summary("model")["down_since"], t.summary("model")["down_for_s"]) == (None, None)


def test_auth_refusal_and_unknown_codes_count_as_errors():
    t = EndpointTelemetry(Clock())
    t.record("tts", "GET /", 401, 5)
    t.record("tts", "GET /", "some text from a server", 5)
    s = t.summary("tts")
    assert s["error_rate_1h"] == 1.0
    assert {c["status"] for c in s["recent"]} == {"401", "error"}


async def test_transport_records_status_and_transport_errors():
    t = EndpointTelemetry(Clock())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/down":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(503)

    transport = TelemetryTransport(httpx.MockTransport(handler), t, {"svc.local": "appointments"})
    async with httpx.AsyncClient(transport=transport) as client:
        await client.post("http://svc.local/lookup", json={"tc": "10000000146"})
        with pytest.raises(httpx.ConnectError):
            await client.get("http://svc.local/down")
        await client.get("http://other.local/")
    s = t.summary("appointments")
    assert [c["status"] for c in s["recent"]] == ["unreachable", "503"]
    assert "10000000146" not in repr(s)
    assert t.endpoints() == ["appointments"]


async def test_a_deliberately_disabled_answer_is_recorded_but_never_a_failure():
    """Site N2: a model lane switched off on purpose answers 503 ``lane_disabled`` with the deliberate
    header; the panel counted 243 of them as errors (13 %). Recorded as ``disabled``: no error, no
    success, and left out of the error rate."""
    t = EndpointTelemetry(Clock())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/rank":
            return httpx.Response(503, headers={DELIBERATE_HEADER: "disabled"}, json={})
        return httpx.Response(200 if request.url.path == "/ok" else 503)

    transport = TelemetryTransport(httpx.MockTransport(handler), t, {"inference.local": "inference"})
    async with httpx.AsyncClient(transport=transport) as client:
        for _ in range(3):
            await client.post("http://inference.local/internal/rank")
        await client.get("http://inference.local/ok")
    s = t.summary("inference")
    assert [c["status"] for c in s["recent"]] == ["200", "disabled", "disabled", "disabled"]
    assert s["error_rate_1h"] == 0.0 and s["last_error_code"] is None
    assert s["state"] == "up"
    async with httpx.AsyncClient(transport=transport) as client:
        await client.get("http://inference.local/fault")
    assert t.summary("inference")["error_rate_1h"] == 0.5  # a real 503 still counts: 1 of 2


async def test_endpoints_on_one_host_are_told_apart_by_port():
    """Issue 15 chaos drill: on the hospital server every service listens on loopback; a host-only table
    filed the model's and the api's calls under whichever endpoint was named last."""
    t = EndpointTelemetry(Clock())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.port == 9:
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(200)

    names = {"127.0.0.1:9": "model", "127.0.0.1:8000": "api", "127.0.0.1": "stt"}
    transport = TelemetryTransport(httpx.MockTransport(handler), t, names, default="other")
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(httpx.ConnectError):
            await client.post("http://127.0.0.1:9/v1/responses")
        await client.get("http://127.0.0.1:8000/internal/settings")
        await client.get("http://127.0.0.1:7777/x")  # the host alone
        await client.get("http://elsewhere.local/")  # nothing named: the default
    assert t.summary("model")["state"] == "down" and t.summary("model")["last_error_code"] == "unreachable"
    assert t.summary("api")["state"] == "up"
    assert t.summary("stt")["calls_24h"] == 1 and t.summary("other")["calls_24h"] == 1


def test_address_of_keeps_the_port_when_one_is_given():
    from onvizit_obs.endpoints import address_of

    assert address_of("http://127.0.0.1:8790/v1") == "127.0.0.1:8790"
    assert address_of("https://Model.Local/v1") == "model.local"
    assert address_of("http://[::1]:9/") == "::1:9"
    assert address_of("") == "" and address_of("http://h:notaport/") == "h"


# --- the drill-down of a call: shapes and names only --------------------------------------------------------

#: A made-up identity number (valid checksum), phone number and name: none may reach the telemetry.
CANARY_TC = "10000000146"
CANARY_PHONE = "05321234567"
CANARY_NAME = "Ayşe Yılmazcanary"


def _no_canary(value: object) -> None:
    text = repr(value)
    for canary in (CANARY_TC, CANARY_PHONE, CANARY_NAME, "Ayşe", "Yılmaz"):
        assert canary not in text, canary


def test_shape_keeps_field_names_and_kinds_only():
    body = {
        "tc": CANARY_TC,
        "phone": CANARY_PHONE,
        "patient": {"name": CANARY_NAME, "age": 41, "notes": [CANARY_NAME]},
        "Ayşe": "x",
        CANARY_TC: True,
        "empty": "",
        "none": None,
    }
    shape = shape_of(body)
    assert shape == {
        "tc": "text",
        "phone": "text",
        "patient": {"name": "text", "age": "number", "notes": "list[1]"},
        "…": "text",
        "empty": "empty",
        "none": "null",
    }
    _no_canary(shape)


def test_query_names_and_error_codes_drop_values():
    assert query_names(f"tc={CANARY_TC}&date=2026-12-22&tc=2") == "tc=…&date=…"
    assert query_names(f"{CANARY_PHONE}=1") == "…=…"
    assert query_names("") is None
    assert error_code_of({"error": {"code": "not_found", "message_tr": CANARY_NAME}}) == "not_found"
    assert error_code_of({"error": f"patient {CANARY_NAME} unknown"}) is None
    assert error_code_of({"code": f"tc_{CANARY_TC}"}) is None
    assert error_code_of({"detail": "rate_limited"}) == "rate_limited"
    assert error_code_of("plain") is None


async def test_transport_drill_down_has_no_patient_text():
    t = EndpointTelemetry(Clock())
    seen: list[tuple[str, object]] = []
    t.listeners.append(lambda endpoint, call: seen.append((endpoint, call)))

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/fail":
            return httpx.Response(
                422,
                json={
                    "error": {"code": "invalid_tc", "message": f"{CANARY_TC} {CANARY_NAME}"},
                    "tc": CANARY_TC,
                },
            )
        return httpx.Response(200, json={"name": CANARY_NAME, "phone": CANARY_PHONE})

    transport = TelemetryTransport(httpx.MockTransport(handler), t, {}, default="appointments")
    async with httpx.AsyncClient(transport=transport, base_url="http://appointments.test") as c:
        with calling("booth_lookup"):
            ok = await c.post(
                f"/lookup?tc={CANARY_TC}&phone={CANARY_PHONE}", json={"tc": CANARY_TC, "name": CANARY_NAME}
            )
            bad = await c.post("/fail", json={"tc": CANARY_TC}, extensions={"onvizit_attempt": 1})
        assert ok.json()["name"] == CANARY_NAME  # the caller still reads the whole answer
        assert bad.json()["error"]["code"] == "invalid_tc"  # and the error body it was handed on
    calls = t.calls_since(0)
    assert [c["status"] for c in calls] == ["200", "422"]
    first, second = calls
    assert (
        first["query"] == "tc=…&phone=…" and first["caller"] == "booth_lookup" and first["method"] == "POST"
    )
    assert first["request_shape"] == {"tc": "text", "name": "text"} and first["bytes"] > 0
    assert second["error_code"] == "invalid_tc" and second["retries"] == 1
    assert second["error_shape"] == {"error": {"code": "text", "message": "text"}, "tc": "text"}
    _no_canary(calls)
    _no_canary(t.summary("appointments"))
    assert len(seen) == 2


async def test_calls_since_orders_and_filters_by_time():
    clock = Clock()
    t = EndpointTelemetry(clock)
    t.record("stt", "POST /x", 200, 5)
    clock.now += 10
    t.record("model", "POST /y", "timeout", 50)
    calls = t.calls_since(clock.now - 5)
    assert [(c["endpoint"], c["status"], c["error_code"]) for c in calls] == [("model", "timeout", None)]
    assert len(t.calls_since(0)) == 2


async def test_calls_inside_untracked_are_not_recorded():
    """The panel's "Test et" probe runs untracked: its calls never move the endpoint's state or counts."""
    from onvizit_obs.endpoints import untracked

    t = EndpointTelemetry(Clock())

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    transport = TelemetryTransport(httpx.MockTransport(handler), t, {"h:1": "appointments"})
    client = httpx.AsyncClient(transport=transport)
    with untracked():
        await client.get("http://h:1/health")
        t.record("appointments", "GET /health", 401, 3)
    s = t.summary("appointments")
    assert s["calls_24h"] == 0 and s["state"] == "unknown" and s["last_error_code"] is None
    await client.post("http://h:1/lookup")
    assert t.summary("appointments")["calls_24h"] == 1  # outside the block it counts again


def test_hourly_buckets_count_ok_bad_and_deliberate_per_clock_hour():
    clock = Clock()
    clock.now = 1_800_000_000.0 - 1_800_000_000.0 % 3600 + 60  # a minute past the hour
    t = EndpointTelemetry(clock)
    t.record("model", "POST /x", 200, 1)
    t.record("model", "POST /x", "unreachable", 1)
    clock.now += 3600
    t.record("model", "POST /x", "disabled", 1)
    t.record("model", "POST /x", 500, 1)
    t.record("model", "POST /x", 422, 1)
    t.record("model", "POST /x", 401, 1)
    hours = t.hourly("model")
    counts = [(h["ok"], h["bad"], h["client_error"], h["disabled"]) for h in hours]
    assert counts == [(1, 1, 0, 0), (0, 3, 1, 1)]
    assert str(hours[0]["hour"]).endswith(":00:00Z")
    assert t.hourly("stt") == []
    assert len(t.boot) == 16


async def test_a_status_the_request_names_as_an_answer_is_a_success():
    """The appointment service's 404 is "no appointment for this number": a healthy answer."""
    t = EndpointTelemetry(Clock())
    transport = TelemetryTransport(
        httpx.MockTransport(lambda r: httpx.Response(404)), t, {"h:1": "appointments"}
    )
    async with httpx.AsyncClient(transport=transport) as client:
        await client.post("http://h:1/lookup", extensions={"onvizit_answered": (404,)})
        await client.get("http://h:1/other")
    s = t.summary("appointments")
    assert s["error_rate_24h"] == 0.5 and [c["status"] for c in s["recent"]] == ["404", "404"]
