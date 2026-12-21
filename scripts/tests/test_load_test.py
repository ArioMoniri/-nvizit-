"""scripts/ops/load_test.py: N virtual kiosks against a fake booth panel; the guard and the verdict."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_podclient import FakeBooth, load  # noqa: E402

lt = load("load_test")
pc = sys.modules["podclient"]


def test_source_addresses_spread_kiosks_over_loopback() -> None:
    assert lt.source_addresses("https://127.0.0.1:8443", 3) == ["127.0.0.2", "127.0.0.3", "127.0.0.4"]
    assert lt.source_addresses("https://10.1.2.3:8443", 2) == [None, None]
    assert lt.source_addresses("https://localhost:8443", 1) == [None]
    with pytest.raises(SystemExit):
        lt.source_addresses("https://127.0.0.1:8443", 253)


def test_verdict_passes_slow_story_but_not_slow_answers() -> None:
    route = {"route": "GET /api/v1/sessions/{id}/story", "p95_ms": 9000, "calls": 1, "errors": 0}
    report = {"calls": 10, "error_ratio": 0.0, "routes": [route]}
    assert lt.verdict(report, 0.01, 1000) == []
    report["routes"].append({"route": "POST /api/v1/sessions/{id}/answers", "p95_ms": 1500})
    report["error_ratio"] = 0.05
    bad = lt.verdict(report, 0.01, 1000)
    assert len(bad) == 2 and "answers" in bad[1]
    assert lt.verdict({"calls": 0, "error_ratio": None, "routes": []}, 0.01, 1000) == ["no calls were made"]


def _ids(tmp_path: Path) -> Path:
    f = tmp_path / "ids.json"
    f.write_text(json.dumps({"drill-01": {"tc": "99000000000"}}))
    f.chmod(0o600)
    return f


def test_main_runs_kiosks_and_writes_the_report(tmp_path: Path, monkeypatch: Any, capsys: Any) -> None:
    fakes: list[FakeBooth] = []

    def client(base: str, **_: Any) -> Any:
        fake = FakeBooth()
        fakes.append(fake)
        return httpx.AsyncClient(base_url=base, transport=httpx.MockTransport(fake.handler))

    monkeypatch.setattr(pc, "client", client)
    monkeypatch.setattr(pc, "pod_phase", lambda ctl, run=None: "commissioning")
    out = tmp_path / "report.json"
    tokens = tmp_path / "tokens"
    tokens.write_text("t1\nt2\n")
    tokens.chmod(0o600)
    argv = ["--booth-url", "https://127.0.0.1:8443", "--identities", str(_ids(tmp_path)), "--kiosks", "2",
            "--duration", "0.3", "--think-ms", "0", "--ramp", "0", "--lookups-per-min", "600",
            "--device-tokens", str(tokens), "--json-out", str(out)]  # fmt: skip
    assert lt.main(argv) == 0
    report = json.loads(out.read_text())
    assert report["passed"] and report["kiosks"] == 2 and report["phase"] == "commissioning"
    assert report["visits_done"] == report["visits_started"] >= 2
    assert {f.device for f in fakes} == {"t1", "t2"}
    assert "load test: PASS" in capsys.readouterr().out


def test_main_refuses_a_production_pod(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(pc, "pod_phase", lambda ctl, run=None: "production")
    argv = ["--booth-url", "https://127.0.0.1:8443", "--identities", str(_ids(tmp_path))]
    with pytest.raises(SystemExit, match="refused"):
        lt.main(argv)


def test_a_rate_limited_kiosk_backs_off() -> None:
    sleeps: list[float] = []

    async def go() -> Any:
        rec = pc.Recorder()
        fake = FakeBooth(lookup_status=429)
        http = httpx.AsyncClient(base_url="https://pod.test", transport=httpx.MockTransport(fake.handler))
        kiosk = lt.Kiosk(0, "99000000000", pc.Booth(http, rec), lookups_per_min=0)
        real = asyncio.sleep

        async def fake_sleep(s: float) -> None:
            sleeps.append(s)
            await real(0)

        lt.asyncio.sleep = fake_sleep  # type: ignore[attr-defined]
        try:
            await kiosk.run(lt.time.monotonic() + 0.05, 0)
        finally:
            lt.asyncio.sleep = real  # type: ignore[attr-defined]
            await http.aclose()
        return kiosk

    kiosk = asyncio.run(go())
    assert kiosk.visits and all(v.code == "lookup:429:rate_limited" for v in kiosk.visits)
    assert 5.0 in sleeps


def test_summarise_counts_visit_ends() -> None:
    rec = pc.Recorder()
    rec.add("GET /x", 200, 10)
    rec.add("GET /x", 500, 10)
    k = SimpleNamespace(visits=[pc.Visit("s", "done"), pc.Visit(None, "lookup:429:x")], lengths_s=[4.0])
    report = lt.summarise([k], rec, 2.0)
    assert report["visit_ends"] == {"done": 1, "lookup:429:x": 1}
    assert report["error_ratio"] == 0.5 and report["throughput_rps"] == 1.0
    assert report["visit_length_s"]["p50"] == 4.0
