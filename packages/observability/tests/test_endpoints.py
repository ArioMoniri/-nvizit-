"""Endpoint telemetry: closed statuses, windows, percentiles, and no content in what is kept."""

from __future__ import annotations

import httpx
import pytest

from onvizit_obs.endpoints import EndpointTelemetry, TelemetryTransport, route_label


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
    assert s["state"] == "down"
    assert s["calls_1h"] == 5 and s["calls_24h"] == 6
    assert s["error_rate_1h"] == 0.2
    assert s["last_error_code"] == "timeout"
    assert s["p50_ms"] == 30 and s["p95_ms"] == 5000
    assert s["recent"][0]["status"] == "timeout"
    clock.now += 25 * 3600
    assert t.summary("stt")["calls_24h"] == 0
    assert t.report(["model"])[0] == t.summary("model") | {}
    assert t.summary("model")["state"] == "unknown"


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
