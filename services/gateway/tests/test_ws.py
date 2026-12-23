"""The speech WebSocket through the gateway, over real loopback sockets."""

from __future__ import annotations

import asyncio
import dataclasses
import json

import pytest
from conftest import running
from onvizit_gateway.app import create_app
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

PATH = "/api/v1/sessions/s1/stt"


@pytest.fixture
def gateway_port(settings, stub):
    with running(stub.app) as api_port:
        cfg = dataclasses.replace(settings, scheme="http", api_url=f"http://127.0.0.1:{api_port}")
        with running(create_app(cfg)) as port:
            yield port


def test_echo_text_and_binary_with_cookie_and_query(gateway_port):
    async def scenario() -> None:
        url = f"ws://127.0.0.1:{gateway_port}{PATH}?lang=tr"
        headers = {"Cookie": "__Host-onvizit_booth=tok-1", "X-Forwarded-Proto": "gopher"}
        async with connect(url, additional_headers=headers, subprotocols=["stt.v1"], proxy=None) as ws:
            hello = json.loads(await ws.recv())
            assert hello == {
                "path": PATH,
                "query": "lang=tr",
                "cookie": "__Host-onvizit_booth=tok-1",
                "forwarded_proto": "http",
                "listener": None,
            }
            assert ws.subprotocol == "stt.v1"
            await ws.send("merhaba")
            assert await ws.recv() == "merhaba"
            frame = bytes(range(256)) * 16
            await ws.send(frame)
            assert await ws.recv() == frame

    asyncio.run(scenario())


def test_upstream_close_code_reaches_the_browser(gateway_port):
    async def scenario() -> None:
        async with connect(f"ws://127.0.0.1:{gateway_port}{PATH}", proxy=None) as ws:
            await ws.recv()
            await ws.send("bye")
            with pytest.raises(ConnectionClosed) as closed:
                await ws.recv()
            assert closed.value.rcvd.code == 4000 and closed.value.rcvd.reason == "done"

    asyncio.run(scenario())


def test_browser_close_reaches_the_upstream(gateway_port, stub):
    async def scenario() -> None:
        ws = await connect(f"ws://127.0.0.1:{gateway_port}{PATH}", proxy=None)
        await ws.recv()
        await ws.close(code=1000)
        # a second socket still works: the relay left nothing hanging
        async with connect(f"ws://127.0.0.1:{gateway_port}{PATH}", proxy=None) as again:
            await again.recv()
            await again.send("x")
            assert await again.recv() == "x"

    asyncio.run(scenario())


@pytest.mark.parametrize("target", [f"{PATH}?deny=1", "/api/v1/sessions/s1/other", "/internal/stt", "/"])
def test_refused_handshakes(gateway_port, target):
    async def scenario() -> None:
        with pytest.raises(InvalidStatus) as refused:
            await connect(f"ws://127.0.0.1:{gateway_port}{target}", proxy=None)
        assert refused.value.response.status_code == 403

    asyncio.run(scenario())


def test_another_sites_page_cannot_open_the_socket(gateway_port):
    async def scenario() -> None:
        url = f"ws://127.0.0.1:{gateway_port}{PATH}"
        with pytest.raises(InvalidStatus):
            await connect(url, origin="http://evil.example", proxy=None)
        async with connect(url, origin=f"http://127.0.0.1:{gateway_port}", proxy=None) as ws:
            await ws.recv()

    asyncio.run(scenario())


def test_api_down_refuses_the_handshake(settings):
    cfg = dataclasses.replace(settings, scheme="http", api_url="http://127.0.0.1:9")

    async def scenario(port: int) -> None:
        with pytest.raises(InvalidStatus):
            await connect(f"ws://127.0.0.1:{port}{PATH}", proxy=None)

    with running(create_app(cfg)) as port:
        asyncio.run(scenario(port))


def test_same_origin_accepts_the_address_the_kiosk_typed_and_nothing_else():
    """Kiosks open the booth by IP and port (or through the SSH tunnel on localhost): the handshake's
    Origin must be exactly the Host the browser sent."""
    from types import SimpleNamespace

    from onvizit_gateway.ws import same_origin

    def ws(host: str, origin: str | None) -> SimpleNamespace:
        headers = {"host": host} if origin is None else {"host": host, "origin": origin}
        return SimpleNamespace(headers=headers)

    assert same_origin(ws("198.51.100.7:8443", "https://198.51.100.7:8443"))
    assert same_origin(ws("localhost:8443", "https://localhost:8443"))
    assert same_origin(ws("198.51.100.7:8443", None)), "not a browser"
    assert not same_origin(ws("198.51.100.7:8443", "https://198.51.100.8:8443"))
    assert not same_origin(ws("198.51.100.7:8443", "https://198.51.100.7:8444"))
    assert not same_origin(ws("", "https://198.51.100.7:8443"))
