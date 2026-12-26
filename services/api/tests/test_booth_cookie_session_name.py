"""C-SIM finding 11: the booth's speech calls read the booth cookie under the name its page uses.

``POST /api/v1/tts`` and the clip routes on the pod find their session from the booth cookie alone
(``deps.booth_cookie_session``). It read only the ``__Host-`` name, which a browser keeps only on an HTTPS
page: a plain-HTTP booth (no TLS on the pod, a local run) got 401 ``booth_cookie_missing`` on every spoken
line while its other calls, which read the cookie by scheme (``booth_token``), went through.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from starlette.requests import Request

from onvizit_api.deps import COOKIE_NAME, PLAIN_COOKIE_NAME, booth_cookie_session


class _NoRow:
    def scalar_one_or_none(self) -> None:
        return None


class _Db:
    def __init__(self, seen: list[Any]) -> None:
        self.seen = seen

    async def execute(self, statement: Any) -> _NoRow:
        self.seen.append(statement)
        return _NoRow()


def _request(cookie_secure: bool, cookie: str, seen: list[Any]) -> Request:
    @asynccontextmanager
    async def sessionmaker():  # type: ignore[no-untyped-def]
        yield _Db(seen)

    settings = SimpleNamespace(cookie_secure=cookie_secure)
    services = SimpleNamespace(settings=settings, sessionmaker=sessionmaker)
    app = SimpleNamespace(state=SimpleNamespace(services=services))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/tts",
        "headers": [(b"cookie", cookie.encode())],
        "client": ("10.0.0.5", 50000),
        "app": app,
    }
    return Request(scope)


async def _code(cookie_secure: bool, cookie: str) -> tuple[str, int]:
    seen: list[Any] = []
    with pytest.raises(Exception) as caught:
        await booth_cookie_session(_request(cookie_secure, cookie, seen))
    return getattr(caught.value, "code", ""), len(seen)


@pytest.mark.parametrize(
    ("cookie_secure", "name"),
    [(True, COOKIE_NAME), (False, PLAIN_COOKIE_NAME)],
    ids=["https-host-name", "http-plain-name"],
)
async def test_the_cookie_is_read_under_the_name_of_the_pages_scheme(cookie_secure, name):
    """The cookie under its scheme's name is looked up (an unknown token: invalid, never missing)."""
    code, lookups = await _code(cookie_secure, f"{name}=tok")
    assert (code, lookups) == ("booth_cookie_invalid", 1)


@pytest.mark.parametrize(
    ("cookie_secure", "name"),
    [(True, PLAIN_COOKIE_NAME), (False, COOKIE_NAME)],
    ids=["https-ignores-plain-name", "http-ignores-host-name"],
)
async def test_the_other_schemes_name_is_not_taken(cookie_secure, name):
    """As every other booth dependency: only the name the page's scheme sets counts."""
    code, lookups = await _code(cookie_secure, f"{name}=tok")
    assert (code, lookups) == ("booth_cookie_missing", 0)
