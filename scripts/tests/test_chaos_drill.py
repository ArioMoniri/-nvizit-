"""scripts/ops/chaos_drill.py: the outage steps against a fake admin panel, and the speech socket check
against a small local websocket server. No pod."""

from __future__ import annotations

import asyncio
import json
import struct
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_podclient import load  # noqa: E402

cd = load("chaos_drill")
pc = sys.modules["podclient"]

ORIGINAL = {
    "model.base_url": "http://127.0.0.1:8790",
    "stt.adapter": "http",
    "stt.url": "http://127.0.0.1:8791/t",
}


def test_tone_is_loud_then_quiet_pcm16_frames() -> None:
    frames = cd.tone(seconds=0.2, frame_ms=100)
    assert len(frames) == 4 and all(len(f) == 3200 for f in frames)
    assert max(struct.unpack("<1600h", frames[0])) > 7000
    assert set(struct.unpack("<1600h", frames[-1])) == {0}


def test_outage_needs_a_down_state_and_a_new_error() -> None:
    before = {"state": "up", "last_error_at": "t1"}
    assert cd.outage_shown(
        before, {"state": "down", "last_error_at": "t2", "last_error_code": "unreachable"}
    )[0]
    assert not cd.outage_shown(before, {"state": "down", "last_error_at": "t1"})[0]  # an old error
    assert not cd.outage_shown(before, {"state": "up", "last_error_at": "t2"})[0]
    assert cd.outage_shown(None, None) == (False, "no telemetry row")


def test_slo_helpers() -> None:
    window = {"bad": 3, "calls": 4}
    doc = {"status": "fail", "slos": [{"name": "stt-availability", "status": "fail", "windows": [window]}]}
    assert cd.slo_bad(doc, "stt-availability") == 3 and cd.slo_bad(doc, "other") == 0
    assert cd.slo_bad(None, "x") == 0
    assert cd.slo_line(doc) == "fail: stt-availability fail (1h 3/4)" and cd.slo_line(None) == "unavailable"


class FakePanel:
    """Settings, and telemetry that shows an endpoint down while its address is the dead one."""

    def __init__(self, *, stuck: bool = False) -> None:
        self.values = dict(ORIGINAL)
        self.version = 1
        self.stuck = stuck  # a setting that cannot be put back
        self.t = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        if path == "/admin/v1/settings":
            return httpx.Response(200, json={"version": self.version, "values": self.values})
        if path.startswith("/admin/v1/settings/"):
            key = path.rsplit("/", 1)[1]
            if not (self.stuck and key == "stt.url" and body["value"] == ORIGINAL[key]):
                self.values[key] = body["value"]
            self.version += 1
            return httpx.Response(200, json={"version": self.version})
        if path == "/admin/v1/telemetry/endpoints":
            self.t += 1
            rows = []
            for name, key in (("model", "model.base_url"), ("stt", "stt.url")):
                dead = self.values[key].startswith("http://127.0.0.1:9")
                rows.append(
                    {
                        "endpoint": name,
                        "state": "down" if dead else "up",
                        "last_error_code": "unreachable",
                        "last_error_at": f"t{self.t}" if dead else "t0",
                        "calls_1h": 5,
                    }
                )
            return httpx.Response(200, json={"inference_reachable": True, "endpoints": rows})
        return httpx.Response(404, json={"error": {"code": "not_found"}})


def fake_visits(d: Any, code: str = "done", stt_error: str | None = "unreachable") -> Any:
    def visit(name: str, **kw: Any) -> Any:
        stt = {"error": stt_error, "finals": 0, "close": 1000} if kw.get("stt") else None
        d.visits[name] = {
            "code": code,
            "questions": 3,
            "seconds": 1.0,
            "answers_p95_ms": 100,
            "answers_max_ms": 150,
            "errors": 0,
            "stt": stt,
        }
        return pc.Visit("s", code, ["a", "b", "c"])

    return visit


def admin_for(panel: FakePanel) -> Any:
    http = httpx.Client(base_url="https://pod.test:8444", transport=httpx.MockTransport(panel.handler))
    return pc.Admin(http, "https://pod.test:8444", csrf="c")


def drill_for(panel: FakePanel, **kw: Any) -> Any:
    args = SimpleNamespace(settle=0, dead_url="http://127.0.0.1:9", max_answer_ms=2000.0)
    d = cd.Drill(args, admin_for(panel), [("drill-01", "99000000000")])
    d.visit = fake_visits(d, **kw)
    return d


def test_the_drill_takes_the_endpoints_down_and_puts_them_back(capsys) -> None:
    panel = FakePanel()
    d = drill_for(panel)
    d.run()
    assert all(c.ok for c in d.checks), d.checks
    names = [c.name for c in d.checks]
    assert "model down: telemetry" in names and "stt down: booth told the kiosk" in names
    assert names[-3:] == ["settings restored", "restored: visit done", "restored: answers in time"]
    assert panel.values == ORIGINAL
    assert "burn before: unavailable" in capsys.readouterr().out


def test_a_booth_that_stops_or_stays_silent_fails_and_the_settings_still_go_back() -> None:
    panel = FakePanel()
    d = drill_for(panel, code="question:503:inference_unavailable", stt_error=None)
    d.run()
    failed = {c.name for c in d.checks if not c.ok}
    assert {"model down: visit done", "stt down: booth told the kiosk"} <= failed
    assert panel.values == ORIGINAL

    stuck = FakePanel(stuck=True)
    d = drill_for(stuck)
    d.run()
    restored = next(c for c in d.checks if c.name == "settings restored")
    assert not restored.ok and "stt.url DIFFERS" in restored.detail


def test_the_settings_go_back_when_a_step_raises() -> None:
    panel = FakePanel()
    d = drill_for(panel)
    calm = d.visit

    def boom(name: str, **kw: Any) -> Any:
        if name == "model down":
            raise pc.AdminError(500, "error")
        return calm(name, **kw)

    d.visit = boom
    with pytest.raises(pc.AdminError):
        d.run()
    assert panel.values == ORIGINAL


def test_main_writes_the_report(tmp_path: Path, monkeypatch) -> None:
    panel = FakePanel()
    ids = tmp_path / "ids.json"
    ids.write_text(json.dumps({"drill-01": {"tc": "99000000000"}}))
    out = tmp_path / "chaos.json"
    monkeypatch.setattr(pc, "pod_phase", lambda ctl, run=None: "commissioning")
    monkeypatch.setattr(pc, "sign_in", lambda *a, **k: None)
    monkeypatch.setattr(pc.Admin, "open", classmethod(lambda cls, base, **_: admin_for(panel)))
    real = cd.Drill.__init__

    def init(self: Any, args: Any, admin: Any, identities: Any) -> None:
        real(self, args, admin, identities)
        self.visit = fake_visits(self)
        self.sleep = lambda s: None

    monkeypatch.setattr(cd.Drill, "__init__", init)
    argv = ["--booth-url", "https://127.0.0.1:8443", "--admin-url", "https://127.0.0.1:8444",
            "--admin-user", "drill-1", "--identities", str(ids), "--json-out", str(out)]  # fmt: skip
    assert cd.main(argv) == 0
    report = json.loads(out.read_text())
    assert report["passed"] and report["phase"] == "commissioning"
    assert report["visits"]["restored"]["code"] == "done"


def test_speak_reports_the_booths_error_and_the_close_code() -> None:
    from websockets.asyncio.server import serve

    got: dict[str, Any] = {"bytes": 0}

    async def handler(ws: Any) -> None:
        got["path"] = ws.request.path
        got["cookie"] = ws.request.headers.get("Cookie")
        async for message in ws:
            if isinstance(message, bytes):
                got["bytes"] += len(message)
            elif json.loads(message).get("type") == "end":
                await ws.send(json.dumps({"type": "error", "code": "unreachable", "stt_run_id": "r"}))
                await ws.close(code=4502)

    async def go() -> Any:
        async with serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            said = await cd.speak(f"http://127.0.0.1:{port}", "s-1", {"__Host-onvizit_booth": "c"}, None)
            nothing = await cd.speak(f"http://127.0.0.1:{port}", None, {}, None)
        refused = await cd.speak(f"http://127.0.0.1:{port}", "s-1", {}, None, timeout=5)
        return said, nothing, refused

    said, nothing, refused = asyncio.run(go())
    assert said == {"error": "unreachable", "finals": 0, "close": 4502}
    assert got["path"] == "/api/v1/sessions/s-1/stt" and got["cookie"] == "__Host-onvizit_booth=c"
    assert got["bytes"] == sum(len(f) for f in cd.tone())
    assert nothing["close"] == "no_session"
    assert refused["error"] is None and refused["close"] in ("ConnectionRefusedError", "OSError")
