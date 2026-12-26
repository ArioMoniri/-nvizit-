"""Nothing a patient or a staff member sends may reach the log: no path, no query, no header, no body."""

from __future__ import annotations

import logging

import httpx
from onvizit_gateway.app import create_app
from starlette.testclient import TestClient

CANARIES = ["kanarya-yol", "kanarya-sorgu", "kanarya-baslik", "kanarya-cerez", "kanarya-govde", "00000000000"]


def test_no_path_query_header_or_body_in_logs(settings, stub, caplog):
    caplog.set_level(logging.DEBUG)

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    headers = {"X-Canary": "kanarya-baslik", "Cookie": "c=kanarya-cerez"}
    for transport in (httpx.ASGITransport(app=stub.app), httpx.MockTransport(boom)):
        with TestClient(create_app(settings, upstream_transport=transport)) as via:
            via.post(
                "/api/v1/sessions/kanarya-yol/answers?tc=00000000000&q=kanarya-sorgu",
                content=b"kanarya-govde",
                headers=headers,
            )
            via.get("/kanarya-yol/?q=kanarya-sorgu", headers=headers)
            via.get("/kapasite?q=kanarya-sorgu", headers=headers)
    text = "\n".join(f"{r.name} {r.getMessage()} {r.__dict__}" for r in caplog.records)
    for canary in CANARIES:
        assert canary not in text
    ours = [r.getMessage() for r in caplog.records if r.name == "onvizit_gateway.access"]
    assert "panel=booth kind=proxy method=POST status=200" in ours[0]
    assert any("kind=proxy method=POST status=502" in line for line in ours)
    assert any("kind=static method=GET status=404" in line for line in ours)


def test_an_internal_error_is_a_plain_500_and_logs_only_its_type(settings, caplog):
    caplog.set_level(logging.DEBUG)

    def boom(request: httpx.Request) -> httpx.Response:
        raise RuntimeError("kanarya-govde")

    with TestClient(create_app(settings, upstream_transport=httpx.MockTransport(boom))) as via:
        res = via.get("/api/v1/sessions/kanarya-yol/state")
    assert res.status_code == 500
    assert res.json() == {"error": {"code": "internal_error"}}
    assert res.headers["x-frame-options"] == "DENY"
    text = "\n".join(f"{r.getMessage()} {r.exc_text}" for r in caplog.records)
    assert "RuntimeError" in text
    assert "kanarya" not in text


def test_the_server_itself_logs_no_path_or_query_for_a_socket(settings, stub, caplog):
    """uvicorn prints `"WebSocket <path>?<query>" [accepted]` at INFO; the gateway's server must not."""
    import asyncio
    import dataclasses
    import threading
    import time

    from conftest import free_socket, running
    from onvizit_gateway.app import build_server
    from websockets.asyncio.client import connect

    caplog.set_level(logging.DEBUG)
    with running(stub.app) as api_port:
        cfg = dataclasses.replace(settings, scheme="http", api_url=f"http://127.0.0.1:{api_port}")
        server = build_server(cfg)
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            logging.getLogger(name).addHandler(caplog.handler)
        sock = free_socket()
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        while not server.started:
            time.sleep(0.01)

        async def speak() -> None:
            url = f"ws://127.0.0.1:{sock.getsockname()[1]}/api/v1/sessions/kanarya-yol/stt?q=kanarya-sorgu"
            async with connect(url, proxy=None, additional_headers={"Cookie": "c=kanarya-cerez"}) as ws:
                await ws.recv()

        try:
            asyncio.run(speak())
            import httpx as _httpx

            _httpx.get(
                f"http://127.0.0.1:{sock.getsockname()[1]}/kanarya-yol/?q=kanarya-sorgu", trust_env=False
            )
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            sock.close()
    text = "\n".join(f"{r.name} {r.getMessage()}" for r in caplog.records)
    assert "kind=static method=GET status=404" in text
    for canary in CANARIES:
        assert canary not in text


def test_a_socket_gets_one_line_too(settings, caplog):
    caplog.set_level(logging.DEBUG)
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with TestClient(create_app(settings)) as via:
        with pytest.raises(WebSocketDisconnect), via.websocket_connect("/kanarya-yol?q=kanarya-sorgu"):
            pass
    lines = [r.getMessage() for r in caplog.records if r.name == "onvizit_gateway.access"]
    assert lines == [next(line for line in lines if "kind=ws method=WS status=403" in line)]
    assert "kanarya" not in "\n".join(lines)


def test_an_invented_method_is_not_written_to_the_log(settings, caplog):
    caplog.set_level(logging.DEBUG)
    with TestClient(create_app(settings)) as via:
        assert via.request("KANARYA", "/").status_code == 405
    lines = [r.getMessage() for r in caplog.records if r.name == "onvizit_gateway.access"]
    assert lines and "method=OTHER status=405" in lines[-1]
    assert "KANARYA" not in "\n".join(lines)


def test_a_booth_address_the_export_lacks_is_a_failed_gateway_step(settings, stub, caplog):
    """Step tracer (onvizit_obs.steps): the static 404 names gateway.static, its check and the booth's
    trace id, and still nothing of the path."""
    caplog.set_level(logging.DEBUG)
    trace = "0af7651916cd43dd8448eb211c80319c"
    with TestClient(create_app(settings, upstream_transport=httpx.ASGITransport(app=stub.app))) as via:
        assert (
            via.get("/kanarya-yol/", headers={"traceparent": f"00-{trace}-b7ad6b7169203331-01"}).status_code
            == 404
        )
        assert via.get("/kanarya-yol/", headers={"traceparent": "kanarya-baslik"}).status_code == 404
    lines = [r.getMessage() for r in caplog.records if r.name == "onvizit_gateway"]
    assert f"step_check_failed step=gateway.static check=gateway.route_known trace_id={trace}" in lines
    assert "step_check_failed step=gateway.static check=gateway.route_known trace_id=none" in lines
    assert not [line for line in lines if "kanarya" in line]
