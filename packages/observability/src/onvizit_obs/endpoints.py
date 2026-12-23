"""Outbound endpoint telemetry: up or down, latency, error rate and the latest calls of every endpoint a
service talks to (the admin panel's "Bağlantılar" page).

Kept in memory, per process, for 24 hours: a restart starts empty. When an endpoint's settings
change (:meth:`EndpointTelemetry.mark_changed`), its summary also counts the calls since that change, so
a fixed endpoint does not read as failing for the rest of the hour; with no call since, it is
``changed``. A call is recorded with the endpoint's
fixed name, a route label, the status (an HTTP status or a closed error code) and its length. The route
label is the method and the path with every segment that carries a digit (a version such as ``v1``
excepted) or is long replaced by ``{id}``;
no query string, header, body or host is ever kept, so nothing a patient said can reach this store.

:class:`TelemetryTransport` records every request of an ``httpx`` client; :meth:`EndpointTelemetry.timed`
records anything else (a database round trip, a file download).
"""

from __future__ import annotations

import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

HOUR_S = 3600.0
DAY_S = 24 * HOUR_S
#: An endpoint's state is the share of failed calls over the last five minutes (site N3), not the last call:
#: ``down`` when more than half failed, ``degraded`` above a tenth, ``up`` otherwise. With fewer than
#: :data:`STATE_MIN_CALLS` calls in five minutes the window widens to the hour, then the day.
STATE_WINDOW_S = 300.0
STATE_WINDOWS = (STATE_WINDOW_S, HOUR_S, DAY_S)
STATE_MIN_CALLS = 3
DOWN_ABOVE = 0.5
DEGRADED_ABOVE = 0.1
RECENT = 50
#: Samples kept per endpoint (a day at about one call every two seconds); the oldest go first.
MAX_SAMPLES = 50_000
#: The closed codes a failed call is recorded with (besides an HTTP status).
ERROR_CODES = ("timeout", "unreachable", "denied", "error")
#: A call answered by a part switched off on purpose (a model lane that is off on this install): recorded,
#: never counted as a failure.
DISABLED = "disabled"
#: The response header with which a service says its answer is such a deliberate refusal.
DELIBERATE_HEADER = "x-onvizit-deliberate"
_ID_SEGMENT = re.compile(r"^(?!v\d{1,2}$).*\d|^.{25,}$")


def route_label(method: str, path: str) -> str:
    parts = [("{id}" if _ID_SEGMENT.search(p) else p) for p in path.split("?", 1)[0].split("/") if p]
    return f"{method.upper()} /{'/'.join(parts)}"[:96]


def address_of(url: str) -> str:
    """``host:port`` of a URL with an explicit port, else its host (lower case; empty when there is none).
    Endpoints on one machine (every hospital service on loopback) differ by port only."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        port = None
    return f"{host}:{port}" if host and port is not None else host


def _iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class Call:
    at: float
    route: str
    status: str
    ms: int
    ok: bool


def _pct(values: list[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


class EndpointTelemetry:
    def __init__(self, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._samples: dict[str, deque[Call]] = {}
        self._last_ok: dict[str, float] = {}
        self._last_error: dict[str, tuple[float, str]] = {}
        self._changed: dict[str, float] = {}

    def mark_changed(self, endpoint: str) -> None:
        """The endpoint's address or request shape was changed (the admin panel): its "since the change"
        view starts now."""
        with self._lock:
            self._changed[endpoint] = self._clock()

    def record(self, endpoint: str, route: str, status: int | str, ms: float) -> None:
        ok = status == DISABLED or (isinstance(status, int) and status < 400 and status not in (401, 403))
        code = (
            str(status)
            if isinstance(status, int)
            else (status if status in (*ERROR_CODES, DISABLED) else "error")
        )
        now = self._clock()
        call = Call(now, route[:96], code, max(0, round(ms)), ok)
        with self._lock:
            samples = self._samples.setdefault(endpoint, deque(maxlen=MAX_SAMPLES))
            samples.append(call)
            while samples and samples[0].at < now - DAY_S:
                samples.popleft()
            if code == DISABLED:
                pass  # neither a success nor a failure of the endpoint
            elif ok:
                self._last_ok[endpoint] = now
            else:
                self._last_error[endpoint] = (now, code)

    @contextmanager
    def timed(self, endpoint: str, route: str) -> Iterator[None]:
        """Records the block as one call: ``200`` when it ends, ``timeout`` or ``error`` when it raises."""
        start = time.monotonic()
        try:
            yield
        except TimeoutError:
            self.record(endpoint, route, "timeout", (time.monotonic() - start) * 1000)
            raise
        except Exception:
            self.record(endpoint, route, "error", (time.monotonic() - start) * 1000)
            raise
        self.record(endpoint, route, 200, (time.monotonic() - start) * 1000)

    def summary(self, endpoint: str) -> dict[str, object]:
        now = self._clock()
        with self._lock:
            calls = [c for c in self._samples.get(endpoint, ()) if c.at >= now - DAY_S]
            last_ok = self._last_ok.get(endpoint)
            last_error = self._last_error.get(endpoint)
            changed = self._changed.get(endpoint)
        hour = [c for c in calls if c.at >= now - HOUR_S]
        since = [c for c in calls if c.at >= changed] if changed is not None else None

        def rate(window: list[Call]) -> float | None:
            counted = [c for c in window if c.status != DISABLED]  # a deliberate refusal is no failure
            return None if not counted else round(sum(not c.ok for c in counted) / len(counted), 4)

        state, window_s, failed = "unknown", None, None
        counted = [c for c in calls if c.status != DISABLED]
        for span in STATE_WINDOWS:
            inside = [c for c in counted if c.at >= now - span]
            if len(inside) >= STATE_MIN_CALLS or (span == DAY_S and inside):
                window_s, failed = span, rate(inside)
                break
        if failed is not None:
            state = "down" if failed > DOWN_ABOVE else "degraded" if failed > DEGRADED_ABOVE else "up"
        elif calls:
            state = "up"  # only deliberate refusals: nothing failed

        # Site N7: since when the endpoint has failed without a success in between (its latest counted
        # calls all failed), and with which code: "Ulaşılamıyor · 45 dk" on the panel, the outage banner.
        down_since = down_code = None
        for c in reversed(counted):
            if c.ok:
                break
            down_since, down_code = c.at, down_code or c.status

        if since is not None:
            # Set again in the panel: only the calls since then say what it does now (a fixed endpoint
            # does not read as failing for the rest of the hour); none yet: "changed".
            if not since:
                state = "changed"
            elif (failed_since := rate(since)) is not None:
                window_s, failed = max(0.0, now - changed), failed_since  # type: ignore[operator]
                state = "down" if failed > DOWN_ABOVE else "degraded" if failed > DEGRADED_ABOVE else "up"
        return {
            "endpoint": endpoint,
            "state": state,
            "changed_at": _iso(changed),
            "since_change": None
            if since is None
            else {
                "calls": len(since),
                "error_rate": rate(since),
                "last_success_at": _iso(max((c.at for c in since if c.ok), default=None)),
                "last_error_at": _iso(max((c.at for c in since if not c.ok), default=None)),
            },
            "down_since": _iso(down_since),
            "down_for_s": None if down_since is None else max(0, int(now - down_since)),
            "down_code": down_code,
            #: The window the state was judged over (seconds) and the share of its calls that succeeded.
            "state_window_s": None if window_s is None else int(window_s),
            "success_rate": None if failed is None else round(1 - failed, 4),
            "last_success_at": _iso(last_ok),
            "last_error_at": _iso(last_error[0]) if last_error else None,
            "last_error_code": last_error[1] if last_error else None,
            "p50_ms": _pct([c.ms for c in hour], 0.5),
            "p95_ms": _pct([c.ms for c in hour], 0.95),
            "calls_1h": len(hour),
            "calls_24h": len(calls),
            "error_rate_1h": rate(hour),
            "error_rate_24h": rate(calls),
            "recent": [
                {"at": _iso(c.at), "route": c.route, "status": c.status, "ms": c.ms}
                for c in reversed(calls[-RECENT:])
            ],
        }

    def endpoints(self) -> list[str]:
        with self._lock:
            return sorted(self._samples)

    def report(self, names: list[str] | tuple[str, ...] = ()) -> list[dict[str, object]]:
        """A summary of every named endpoint (an endpoint never called is ``unknown``) and of every other
        endpoint that has calls."""
        return [self.summary(n) for n in dict.fromkeys([*names, *self.endpoints()])]


class TelemetryTransport(httpx.AsyncBaseTransport):
    """Wraps a transport and records each request under the endpoint ``classify`` names for its address:
    ``host:port`` first (see :func:`address_of`), then the host alone, then ``default`` (``None``: not
    recorded)."""

    def __init__(
        self,
        inner: httpx.AsyncBaseTransport,
        telemetry: EndpointTelemetry,
        classify: Callable[[str], str | None] | Mapping[str, str],
        default: str | None = None,
    ) -> None:
        self._inner = inner
        self._telemetry = telemetry
        self._classify = classify if callable(classify) else classify.get
        self._default = default

    def _name(self, url: httpx.URL) -> str | None:
        host = url.host.lower()
        named = self._classify(f"{host}:{url.port}") if url.port is not None else None
        return named or self._classify(host) or self._default

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        endpoint = request.extensions.get("onvizit_endpoint") or self._name(request.url)
        start = time.monotonic()
        try:
            response = await self._inner.handle_async_request(request)
        except httpx.TimeoutException:
            self._note(endpoint, request, "timeout", start)
            raise
        except httpx.TransportError as exc:
            self._note(
                endpoint,
                request,
                "denied" if type(exc).__name__ == "EgressDeniedError" else "unreachable",
                start,
            )
            raise
        deliberate = response.headers.get(DELIBERATE_HEADER) == DISABLED
        self._note(endpoint, request, DISABLED if deliberate else response.status_code, start)
        return response

    def _note(self, endpoint: object, request: httpx.Request, status: int | str, start: float) -> None:
        if isinstance(endpoint, str) and endpoint:
            ms = (time.monotonic() - start) * 1000
            self._telemetry.record(endpoint, route_label(request.method, request.url.path), status, ms)

    async def aclose(self) -> None:
        await self._inner.aclose()
