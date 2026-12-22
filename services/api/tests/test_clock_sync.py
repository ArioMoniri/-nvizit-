"""The clock offset for one-time codes from the hospital's time server (``auth.ntp_host``): the SNTP client
against a stand-in time server on loopback, and the hourly refresh that applies a measured offset when it
differs by more than 5 s, keeps the last value when the server fails, stays within ±3600 s, logs and audits
each change, and shows its source on ``/admin/v1/auth/info``. No real time server is contacted."""

from __future__ import annotations

import json
import logging
import socket
import struct
import threading
import time
from typing import Any

import pytest

from onvizit_api import clock_sync, sntp
from onvizit_api.clock_sync import ClockSync
from tests.conftest import client_for
from tests.test_local_auth import _onprem_app, _rows

_EPOCH = 2_208_988_800
_PACKET = struct.Struct("!B B b b 11I")


class TimeServer:
    """A stand-in SNTP server on loopback whose clock is ``ahead_s`` ahead of this machine's."""

    def __init__(self, ahead_s: float = 0.0, *, stratum: int = 2, mode: int = 4, echo: bool = True) -> None:
        self.ahead_s, self.stratum, self.mode, self.echo = ahead_s, stratum, mode, echo
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.address = f"127.0.0.1:{self.sock.getsockname()[1]}"
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)

    @staticmethod
    def _ntp(seconds: float) -> tuple[int, int]:
        return int(seconds) + _EPOCH, int((seconds % 1) * 2**32)

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                data, peer = self.sock.recvfrom(512)
            except TimeoutError:
                continue
            words = _PACKET.unpack_from(data)[4:]
            origin = words[9:11] if self.echo else (1, 2)
            now = self._ntp(time.time() + self.ahead_s)
            reply = _PACKET.pack(
                (0 << 6) | (4 << 3) | self.mode, self.stratum, 6, -20, 0, 0, 0, 0, 0, *origin, *now, *now
            )
            self.sock.sendto(reply, peer)

    def __enter__(self) -> TimeServer:
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._stop.set()
        self.thread.join()
        self.sock.close()


# --- the client ---------------------------------------------------------------------------------------


def test_the_offset_is_measured_from_a_time_server():
    for ahead in (630.0, -42.5, 0.0):
        with TimeServer(ahead) as server:
            assert sntp.offset(server.address, timeout=1.0) == pytest.approx(ahead, abs=0.5)


@pytest.mark.parametrize(
    ("server", "reason"),
    [
        (dict(stratum=0), "unsynchronised"),  # a "kiss of death" or a server that lost its source
        (dict(mode=3), "bad_answer"),  # not a server's answer
        (dict(echo=False), "bad_answer"),  # not an answer to this request
    ],
)
def test_an_answer_that_is_not_a_usable_time_is_refused(server, reason):
    with TimeServer(5.0, **server) as stand_in:
        with pytest.raises(sntp.SntpError, match=reason):
            sntp.offset(stand_in.address, timeout=1.0)


def test_no_answer_is_a_timeout_and_a_bad_host_is_refused():
    quiet = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    quiet.bind(("127.0.0.1", 0))
    try:
        with pytest.raises(sntp.SntpError, match="timeout"):
            sntp.offset(f"127.0.0.1:{quiet.getsockname()[1]}", timeout=0.3)
    finally:
        quiet.close()
    for bad in ("", "two words", "host:0", "host:99999", "a/b"):
        with pytest.raises(ValueError):
            sntp.split_host(bad)
    assert sntp.split_host("ntp.hastane.test") == ("ntp.hastane.test", 123)
    assert sntp.split_host("[::1]:1123") == ("::1", 1123)


# --- the refresh --------------------------------------------------------------------------------------


class _Measured:
    """A time server answer per call: a number of seconds, or an exception."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)

    async def __call__(self, _host: str) -> float:
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.mark.integration
async def test_the_refresh_applies_audits_keeps_and_shows_its_source(app_factory, raw_dsn, caplog):
    caplog.set_level(logging.INFO, logger="onvizit.clock_sync")
    app, _clock = _onprem_app(app_factory)
    auth = app.state.services.local_auth
    assert app.state.services.clock_sync.view()["ntp_status"] == "off"  # no time server configured
    host = "ntp.hastane.test"
    sync = ClockSync(
        auth,
        app.state.services.sessionmaker,
        host,
        query=_Measured(630.4, 633.0, 640.2, sntp.SntpError("timeout"), 4000.0, -0.3),
    )
    app.state.services.clock_sync = sync
    assert sync.source == "none" and sync.status == "pending"

    assert await sync.refresh() == "ok" and auth.clock_offset_s == 630 and sync.source == "ntp"
    assert await sync.refresh() == "ok" and auth.clock_offset_s == 630  # 3 s off: within the window
    assert await sync.refresh() == "ok" and auth.clock_offset_s == 640  # 10 s off: applied
    assert await sync.refresh() == "failed" and auth.clock_offset_s == 640  # the last value is kept
    assert await sync.refresh() == "out_of_range" and auth.clock_offset_s == 640  # beyond the bound
    async with client_for(app) as c:
        info = (await c.get("/admin/v1/auth/info")).json()
    assert (info["totp_clock_offset_s"], info["clock_offset_source"], info["ntp_status"]) == (
        640,
        "ntp",
        "out_of_range",
    )
    assert info["ntp_checked_at"] and host not in str(info)
    assert await sync.refresh() == "ok" and auth.clock_offset_s == 0  # the clock was fixed

    rows = await _rows(
        raw_dsn,
        "SELECT actor_sub, actor_realm, details FROM audit_log WHERE action = $1 ORDER BY id",
        clock_sync.ACTION,
    )
    details = [json.loads(r["details"]) if isinstance(r["details"], str) else r["details"] for r in rows]
    assert [(d["old_s"], d["new_s"]) for d in details] == [(0, 630), (630, 640), (640, 0)]
    assert details[0]["old_source"] == "none" and all(d["source"] == "ntp" for d in details)
    assert {(r["actor_sub"], r["actor_realm"]) for r in rows} == {("clock_sync", "system")}
    lines = [r.getMessage() for r in caplog.records]
    assert "ntp_offset_applied old_s=0 new_s=630" in lines
    assert any(line.startswith("ntp_failed reason=timeout offset_s=640 kept") for line in lines)
    assert any(line.startswith("ntp_out_of_range measured_s=4000") for line in lines)
    assert host not in caplog.text


@pytest.mark.integration
async def test_the_refresh_reads_a_real_time_server_and_starts_from_roots_offset(app_factory, monkeypatch):
    monkeypatch.setenv("ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S", "600")
    with TimeServer(615.0) as server:
        app, _clock = _onprem_app(app_factory, admin_ntp_host=server.address)
        sync = app.state.services.clock_sync
        assert (sync.host, sync.source, sync.status) == (server.address, "bootstrap", "pending")
        assert await sync.refresh() == "ok"
    assert app.state.services.local_auth.clock_offset_s == 615 and sync.source == "ntp"
