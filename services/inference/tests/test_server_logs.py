"""The web server's own log lines never carry the text of an error (PHI canary, inference side).

This service receives the patient's words and the list of name and protocol strings to remove. When a
request fails with an error nobody handled, the framework answers 500 and raises the error again, and
the web server logs it with its message and traceback through handlers of its own. The service puts a
filter on those handlers when it starts (``onvizit_inference.logsafe``); these tests serve the real
application behind the real web server, without that start (planted) and with it (as shipped).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import logging.config
import secrets
import sys
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import uvicorn
import uvicorn.config
from onvizit_devtools.identities import IdentityGenerator
from onvizit_inference import app as app_module
from onvizit_inference.app import create_app
from onvizit_inference.config import Settings
from onvizit_inference.logsafe import ServerLogFilter, filter_server_logs

from tests.conftest import AUTH, load_fixture

_CONSONANTS = "bcdfghjkmnprstvz"  # no vowels: the tokens are not words


def _token(length: int) -> str:
    return "".join(secrets.choice(_CONSONANTS) for _ in range(length))


@pytest.fixture
def planted() -> dict[str, str]:
    """A synthetic TC-shaped number, a name token and a phrase token, new on every run."""
    return {
        "tc": IdentityGenerator(secrets.randbelow(2**31)).tc(),
        "name": "Kanarya" + _token(10).capitalize(),
        "phrase": "kanarya " + _token(12),
    }


def _held(planted: dict[str, str], text: str) -> set[str]:
    return {kind for kind, value in planted.items() if value.lower() in text.lower()}


@contextlib.asynccontextmanager
async def serve(app: Any, *, lifespan: str) -> AsyncIterator[str]:
    """``app`` behind the real web server on a loopback port, with the log configuration the launch
    commands use (the server's default, access log off). Yields the base URL."""
    logging.config.dictConfig(uvicorn.config.LOGGING_CONFIG)  # fresh handlers bound to the current stderr
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, lifespan=lifespan, access_log=False)
    )
    task = asyncio.create_task(server.serve())
    try:
        for _ in range(500):
            if server.started:
                break
            await asyncio.sleep(0.01)
        assert server.started, "the web server did not start"
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            logger = logging.getLogger(name)
            for handler in list(logger.handlers):
                logger.removeHandler(handler)


@pytest.mark.parametrize("started", [False, True], ids=["planted", "as_shipped"])
async def test_a_failure_served_by_the_real_web_server_is_not_printed(
    planted: dict[str, str],
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    started: bool,
) -> None:
    boom = RuntimeError(f"duplicate key ({planted['tc']}, {planted['name']}): {planted['phrase']}")

    async def failing(*_: Any, **__: Any) -> Any:
        raise boom

    monkeypatch.setattr(app_module, "extract", failing)
    app = create_app(settings, run_gpu_loop=False)
    # "as shipped" runs the application's own start; "planted" serves the same application without it.
    async with serve(app, lifespan="on" if started else "off") as base_url:
        async with httpx.AsyncClient(base_url=base_url) as client:
            r = await client.post(
                "/internal/extract",
                json={
                    "session_id": "s-1",
                    "text": f"Ben {planted['name']}. {planted['phrase']}",
                    "department": "kardiyoloji",
                    "catalogue": load_fixture("catalogue_kardiyoloji.json"),
                    "identifiers": [planted["name"], planted["tc"]],
                },
                headers=AUTH,
            )
            assert r.status_code == 500
            assert _held(planted, r.text) == set()
            assert (await client.get("/healthz")).status_code == 200
    out = capfd.readouterr()
    printed = out.out + out.err
    assert "Exception in ASGI application" in printed, "the server did log the failure"
    assert "RuntimeError" in printed, "the kind of error stays readable"
    assert "/healthz" not in printed, "the access log is off, as in every launch command"
    if started:
        assert _held(planted, printed) == set()
        # The service's own line for it: the class and where it was raised, never the message; written to
        # stderr as it is now (not a stream kept from an earlier start), so a write never fails and logging's
        # own error report (which prints the exception being handled, message and all) never runs.
        assert "unhandled_exception" in printed and "exception=RuntimeError" in printed
        assert "file=test_server_logs.py:" in printed and "--- Logging error ---" not in printed
    else:
        assert _held(planted, printed) == {"tc", "name", "phrase"}, "the planted leak was not seen"


def test_start_filters_the_web_servers_own_handlers() -> None:
    logging.config.dictConfig(uvicorn.config.LOGGING_CONFIG)
    server_log = logging.getLogger("uvicorn")
    try:
        assert server_log.handlers
        filter_server_logs()
        filter_server_logs()  # a second start adds nothing
        for handler in server_log.handlers:
            assert [type(f) for f in handler.filters] == [ServerLogFilter]
    finally:
        for handler in list(server_log.handlers):
            server_log.removeHandler(handler)


def _record(msg: str, *args: Any, exc_info: Any = None) -> logging.LogRecord:
    return logging.LogRecord("uvicorn.error", logging.ERROR, __file__, 1, msg, args, exc_info)


def test_filter_keeps_where_and_what_kind_and_drops_the_text(planted: dict[str, str]) -> None:
    try:
        try:
            raise KeyError(planted["name"])
        except KeyError as inner:
            raise ValueError(f"{planted['tc']} {planted['phrase']}") from inner
    except ValueError:
        record = _record("Exception in ASGI application\n", exc_info=sys.exc_info())
    assert ServerLogFilter().filter(record) is True
    line = logging.Formatter("%(levelname)s %(message)s").format(record)
    assert _held(planted, line) == set()
    assert record.exc_info is None
    assert "ValueError" in line and "KeyError" in line
    assert "test_server_logs.py" in line and "test_filter_keeps_where" in line


def test_filter_redacts_numbers_in_the_message_and_drops_the_coloured_copy(planted: dict[str, str]) -> None:
    record = _record("request %s failed", planted["tc"])
    record.color_message = f"request {planted['tc']} failed"
    ServerLogFilter().filter(record)
    assert record.args is None
    assert planted["tc"] not in record.getMessage()
    assert record.getMessage().startswith("request ") and record.getMessage().endswith(" failed")
    assert not hasattr(record, "color_message")


def test_filter_survives_a_message_that_does_not_format() -> None:
    record = _record("only %s and %s", "one")
    assert ServerLogFilter().filter(record) is True
    assert "only" in record.getMessage()
