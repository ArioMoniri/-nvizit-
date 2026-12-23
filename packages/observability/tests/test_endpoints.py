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
