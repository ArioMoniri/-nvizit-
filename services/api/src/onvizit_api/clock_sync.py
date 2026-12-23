"""The clock offset for one-time codes, kept up to date from the hospital's time server.

Root sets the offset once (``onvizitctl auth clock-offset``, the bootstrap file's
``auth.totp_clock_offset_s``). With ``auth.ntp_host`` set as well, this process measures the offset from
that server at start and every ``admin_ntp_refresh_s`` seconds (an hour by default) and uses the measured
one when it differs from the one in use by more than :data:`MIN_CHANGE_S`. A measurement beyond
±:data:`MAX_OFFSET_S` is not applied. A failed query keeps the last value and warns. Every change is a log
line and one ``admin_audit`` row (``auth.clock_offset``); ``GET /admin/v1/auth/info`` and ``onvizitctl
health`` show where the offset in use came from (``none``, ``bootstrap`` or ``ntp``) and how the last check
went.

:func:`corrected_now` is this machine's time plus that offset: the booth's T.C. lookup takes "today"
from it, so a clock minutes off (the on-site pod was 634 s behind) does not look up yesterday's or
tomorrow's appointments around midnight. Stored time stamps keep this machine's own time; the audit row of
each change says from when on they are off by how much.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import audit, sntp
from onvizit_api.canonical import iso, utcnow

__all__ = ["MAX_OFFSET_S", "MIN_CHANGE_S", "ClockSync", "corrected_now"]

logger = logging.getLogger("onvizit.clock_sync")

#: A measured offset closer than this to the one in use changes nothing (the code window is 30 s).
MIN_CHANGE_S = 5
#: The largest offset taken from the time server, either way (the bound root's offset has too).
MAX_OFFSET_S = 3600
ACTION = "auth.clock_offset"


def corrected_now(auth: Any, clock: Callable[[], datetime] = utcnow) -> datetime:
    """This machine's time plus the offset in use (``auth.clock_offset_s``: root's, or the time server's)."""
    return clock() + timedelta(seconds=auth.clock_offset_s)


async def _query(host: str) -> float:
    return await asyncio.to_thread(sntp.offset, host)


class ClockSync:
    """Measures the offset from ``host`` and sets it on ``auth`` (anything with ``clock_offset_s``)."""

    def __init__(
        self,
        auth: Any,
        sessionmaker: async_sessionmaker[AsyncSession],
        host: str,
        *,
        interval_s: float = 3600.0,
        query: Callable[[str], Awaitable[float]] = _query,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self.auth = auth
        self.sessionmaker = sessionmaker
        self.host = host
        self.interval_s = interval_s
        self._query = query
        self._now = now
        #: Where the offset in use came from: ``none`` (0 from the start), ``bootstrap`` (root's value)
        #: or ``ntp`` (measured here).
        self.source = "bootstrap" if auth.clock_offset_s else "none"
        #: ``off`` (no time server), ``pending``, ``ok``, ``failed`` or ``out_of_range``.
        self.status = "pending" if host else "off"
        self.checked_at: datetime | None = None
        self.measured_s: int | None = None

    def view(self) -> dict[str, Any]:
        """For ``/auth/info`` and the health report: codes and numbers only, never the server's address."""
        return {
            "clock_offset_source": self.source,
            "ntp_status": self.status,
            "ntp_checked_at": iso(self.checked_at) if self.checked_at else None,
        }

    async def refresh(self) -> str:
        """One measurement; returns the new status. Never raises: a failure keeps the last offset."""
        if not self.host:
            return self.status
        self.checked_at = self._now()
        try:
            seconds = await self._query(self.host)
        except (sntp.SntpError, ValueError, OSError) as exc:
            self.status = "failed"
            reason = str(exc) if isinstance(exc, sntp.SntpError) else "bad_host"
            logger.warning("ntp_failed reason=%s offset_s=%d kept", reason, self.auth.clock_offset_s)
            return self.status
        measured = round(seconds)
        self.measured_s = measured
        if abs(measured) > MAX_OFFSET_S:
            self.status = "out_of_range"
            logger.warning(
                "ntp_out_of_range measured_s=%d offset_s=%d kept; set the clock",
                measured,
                self.auth.clock_offset_s,
            )
            return self.status
        self.status = "ok"
        old = self.auth.clock_offset_s
        if abs(measured - old) <= MIN_CHANGE_S:
            return self.status  # close enough: the code window covers it
        # Audited first: an offset that could not be recorded is not used (the next round tries again).
        async with self.sessionmaker() as db, db.begin():
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub="clock_sync",
                actor_realm="system",
                action=ACTION,
                target_type="clock",
                target_id="totp",
                details={"old_s": old, "new_s": measured, "old_source": self.source, "source": "ntp"},
            )
        self.auth.clock_offset_s, self.source = measured, "ntp"
        logger.info("ntp_offset_applied old_s=%d new_s=%d", old, measured)
        return self.status

    async def run(self) -> None:
        """At start, then every ``interval_s`` seconds, until cancelled."""
        while True:
            try:
                await self.refresh()
            except Exception:  # noqa: BLE001 - the audit write failed: the next round tries again
                logger.warning("ntp_refresh_error offset_s=%d", self.auth.clock_offset_s)
            await asyncio.sleep(self.interval_s)
