"""Contract kits: the executable form of the adapter contracts.

Each kit is a class of tests. An adapter's test module subclasses it under a ``Test…`` name and fills in
two hooks (the call, and how its errors map to a closed code). The hooks may be plain or ``async``
functions. The kit then runs against a stand-in server it starts itself, or, when the kit's environment
variable holds a URL, against that real endpoint; tests that need a fault to be injected are skipped
there.

    from onvizit_devtools.contracts.model import ModelAdapterContract

    class TestResponsesAdapter(ModelAdapterContract):
        async def complete(self, url, *, model, instructions, input_text, timeout_s):
            return await my_adapter(url).complete(...)      # has .text, .input_tokens, .output_tokens

        def error_code(self, exc):
            return exc.code

With the hooks left as shipped, every test of a kit fails with :class:`ContractNotWired`.
"""

from __future__ import annotations

import asyncio
import inspect
import os
import socket
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, ClassVar

import pytest

from onvizit_devtools.server import StubApp, StubServer

# The closed set an adapter error may carry. Codes only: never text, audio or an identity number.
ADAPTER_ERROR_CODES = frozenset(
    {
        "unreachable",
        "timeout",
        "http_4xx",
        "http_5xx",
        "not_audio",
        "bad_response",
        "language_unavailable",
        "quota",
    }
)
LOOKUP_OUTCOMES = frozenset({"no_match", "unavailable"})


class ContractNotWired(AssertionError):
    """A kit hook was not implemented by the adapter's test class."""


@dataclass
class Target:
    """Where a kit test sends its calls: ``url`` is the full endpoint URL."""

    url: str
    stub: Any | None

    def require_stub(self) -> Any:
        if self.stub is None:
            pytest.skip("needs the stand-in server (fault injection); not run against a real endpoint")
        return self.stub


def run(value: Any) -> Any:
    """The result of a hook call, whether the hook is a plain or an ``async`` function."""
    if inspect.isawaitable(value):

        async def wait() -> Any:
            return await value

        return asyncio.run(wait())
    return value


def run_many(call: Callable[[], Any], count: int, *, is_async: bool) -> list[Any]:
    """``count`` calls of ``call`` at the same time; exceptions are returned in place of results.

    ``is_async`` says whether ``call`` returns an awaitable (one event loop) or blocks (one thread each).
    """
    if is_async:

        async def gather() -> list[Any]:
            return await asyncio.gather(*(call() for _ in range(count)), return_exceptions=True)

        return asyncio.run(gather())

    def one(_: int) -> Any:
        try:
            return call()
        except Exception as exc:  # handed back to the kit, which asserts on it
            return exc

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(one, range(count)))


def closed_port_url(path: str) -> str:
    """A loopback URL on which nothing listens."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"http://127.0.0.1:{port}{path}"


class ContractKit:
    """Shared plumbing of the four kits."""

    url_env: ClassVar[str]  # full endpoint URL of a real service; unset means the stand-in
    path: ClassVar[str]
    timeout_s: ClassVar[float] = 5.0

    def make_stub(self) -> StubApp:
        raise ContractNotWired("kit has no stand-in")

    @contextmanager
    def open_target(self) -> Iterator[Target]:
        url = os.environ.get(self.url_env, "").strip()
        if url:
            yield Target(url=url, stub=None)
            return
        stub = self.make_stub()
        with StubServer(stub) as server:
            yield Target(url=server.base_url + self.path, stub=stub)

    @pytest.fixture
    def target(self) -> Iterator[Target]:
        with self.open_target() as target:
            yield target

    def attempt(self, call: Callable[[], Any]) -> BaseException | None:
        """Run ``call``; an adapter error is returned, an unimplemented hook is raised."""
        try:
            run(call())
        except ContractNotWired:
            raise
        except Exception as exc:  # the adapter's own error type is not known here
            return exc
        return None

    def failure(self, call: Callable[[], Any]) -> BaseException:
        """Run ``call``, which must raise; the exception is returned."""
        exc = self.attempt(call)
        if exc is None:
            raise AssertionError("the call succeeded where the contract requires an error")
        return exc


def assert_no_payload(exc: BaseException, *secrets: str) -> None:
    """The error's text, arguments and causes hold none of ``secrets``."""
    seen: list[str] = []
    current: BaseException | None = exc
    while current is not None:
        seen.append(str(current))
        seen.append(repr(current.args))
        current = current.__cause__ or current.__context__
    text = "\n".join(seen)
    for secret in secrets:
        # No message on purpose: pytest would print the secret.
        assert secret not in text
