"""Whether the booth's AI is ready: the inference GPU controller's status as the booth sees it.

The GPU runs on demand and a cold start takes minutes. The booth warms it as early as it can (staff
opening a session, the booth app's identity screen) and waits at the opening narrative until it is
ready (``BoothService.sync_ai_wait``). This module turns ``GET /internal/gpu/status`` into the
``ai`` block of the session state and throttles warm requests:

* ``ready``: the GPU answers (or there is no on-demand controller: a fixed model endpoint).
* ``warming``: it is launching or loading, or cold and about to be warmed; ``eta_s`` counts down.
* ``unavailable``: the inference service cannot be reached, the daily runtime cap is spent, or the
  last launch failed. The booth does not wait; the lanes run in their deterministic fallback.

Sim review r23 C5 (the booth said about 8.5 minutes, the GPU took about 23): the estimate shown for
a cold GPU is the warm-up observed, never a fixed figure once one is known. In order: the controller's
own figure (``cold_start_s``: its last observed cold start), else what this process saw (the first
``eta_s`` of a warm-up, or the time a warm-up it requested took), else ``typical_eta_s``. This module
only reads the status and asks for a warm-up as before: it never keeps the GPU running and changes no
schedule or spend.

The status is cached briefly (``ONVIZIT_AI_STATUS_CACHE_S``) behind a single flight, so booths
polling their state do not hammer the inference service. Nothing here carries patient data.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from onvizit_api.inference import InferenceClient

READY = "ready"
WARMING = "warming"
UNAVAILABLE = "unavailable"

#: Cold-state errors that mean the last launch failed (the controller is back to cold).
FAILED = frozenset({"no_capacity", "instance_failed_to_boot", "load_timeout"})


@dataclass(frozen=True)
class Readiness:
    state: str
    eta_s: int | None
    # The controller is cold or draining: a warm request is useful.
    needs_warm: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"state": self.state, "eta_s": self.eta_s}


def _seconds(value: Any) -> int | None:
    """A whole, non-negative number of seconds from the controller status, else None."""
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return round(value)


def cold_start_estimate(status: dict[str, Any] | None, observed_s: int | None, typical_eta_s: int) -> int:
    """Seconds a cold start is expected to take (sim review r23 C5): the controller's last observed
    cold start (``cold_start_s``), else the warm-up this process observed, else the configured typical
    figure (pure)."""
    reported = _seconds((status or {}).get("cold_start_s"))
    if reported:
        return reported
    return observed_s if observed_s else typical_eta_s


def readiness_of(status: dict[str, Any] | None, typical_eta_s: int) -> Readiness:
    """Map the controller status to the booth's readiness (pure). ``typical_eta_s``: the estimate of
    a whole cold start, shown while the controller reports no ``eta_s`` of its own."""
    if status is None:
        return Readiness(UNAVAILABLE, None)
    if status.get("enabled") is False:
        return Readiness(READY, 0)  # no on-demand GPU: a fixed endpoint, nothing to wait for
    state = status.get("state")
    eta = status.get("eta_s")
    eta_s = eta if isinstance(eta, int) and not isinstance(eta, bool) and eta >= 0 else None
    if state == "ready":
        return Readiness(READY, 0)
    if state in {"launching", "loading"}:
        return Readiness(WARMING, eta_s if eta_s is not None else typical_eta_s)
    if status.get("cap_reached") is True:
        return Readiness(UNAVAILABLE, None)
    if state == "cold" and status.get("last_error") in FAILED:
        return Readiness(UNAVAILABLE, None)
    if state in {"cold", "draining"}:
        return Readiness(WARMING, typical_eta_s, needs_warm=True)
    return Readiness(UNAVAILABLE, None)


class AiReadiness:
    """Cached, single-flight GPU readiness plus throttled warm requests (one per process)."""

    def __init__(
        self,
        inference: InferenceClient,
        *,
        cache_s: float = 5.0,
        warm_interval_s: float = 30.0,
        typical_eta_s: int = 510,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.inference = inference
        self.cache_s = cache_s
        self.warm_interval_s = warm_interval_s
        self.typical_eta_s = typical_eta_s
        self.clock = clock
        self._cached: tuple[float, Readiness] | None = None
        self._lock = asyncio.Lock()
        self._last_warm = float("-inf")
        #: Sim review r23 C5: the warm-up this process observed (seconds), None before any.
        self.observed_s: int | None = None
        self._warm_from: float | None = None  # when the warm-up this process requested began
        self._eta_taken = False  # the first ``eta_s`` of the warm-up under way was taken
        self._last_state: Any = None

    async def current(self) -> Readiness:
        """The readiness, from a status at most ``cache_s`` old. A cold controller is warmed."""
        cached = self._cached
        if cached is not None and self.clock() - cached[0] < self.cache_s:
            return cached[1]
        async with self._lock:
            cached = self._cached
            if cached is not None and self.clock() - cached[0] < self.cache_s:
                return cached[1]
            status = await self.inference.gpu_status()
            self._observe(status)
            found = readiness_of(status, cold_start_estimate(status, self.observed_s, self.typical_eta_s))
            self._cached = (self.clock(), found)
        if found.needs_warm:
            await self.warm()
        return found

    def _observe(self, status: dict[str, Any] | None) -> None:
        """Learn how long a warm-up takes from the statuses seen (sim review r23 C5). A warm-up this
        process asked for from cold and saw through gives its real length. One it met under way only
        ever raises the estimate (the controller's first ``eta_s`` is a lower bound of the whole), so
        a short remainder never makes a cold start look short. A failed or unreachable controller
        teaches nothing."""
        status = status or {}
        state = status.get("state") if status.get("enabled") is not False else None
        now = self.clock()
        if state in {"launching", "loading"}:
            eta = _seconds(status.get("eta_s"))
            if not self._eta_taken and eta is not None:
                self._eta_taken = True
                if self._warm_from is not None:
                    self.observed_s = max(1, round(now - self._warm_from) + eta)
                elif eta > (self.observed_s or self.typical_eta_s):
                    self.observed_s = eta
        else:
            if state == "ready" and self._warm_from is not None:
                self.observed_s = max(1, round(now - self._warm_from))
            if state != "cold" or status.get("last_error") in FAILED:
                self._warm_from = None
            self._eta_taken = False
        self._last_state = state

    async def warm(self) -> bool:
        """Ask the controller to warm up, at most once per ``warm_interval_s``; True when sent."""
        now = self.clock()
        if now - self._last_warm < self.warm_interval_s:
            return False
        self._last_warm = now
        accepted = await self.inference.gpu_warm()
        if accepted:
            self._cached = None  # the controller moved on: read it fresh next time
            if self._last_state == "cold" and self._warm_from is None:
                self._warm_from = now  # asked from cold: this warm-up is timed from here
        return True
