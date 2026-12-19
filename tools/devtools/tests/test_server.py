"""The shared runner: loopback only, control routes, marker header, behaviour plan, in-flight ceiling."""

from __future__ import annotations

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from onvizit_devtools.model import ModelStub
from onvizit_devtools.server import STUB_HEADER, Faults, StubServer

BODY = {"model": "m", "instructions": "i", "input": "x"}


def test_refuses_a_host_that_is_not_loopback() -> None:
    with pytest.raises(ValueError, match="loopback"):
        StubServer(ModelStub(), host="0.0.0.0")  # noqa: S104 - the refusal is what is tested


def test_serves_on_a_free_loopback_port_and_stops() -> None:
    with StubServer(ModelStub()) as server:
        assert server.base_url.startswith("http://127.0.0.1:")
        seen = httpx.get(f"{server.base_url}/_stub", timeout=5)
        assert seen.status_code == 200
        assert seen.headers[STUB_HEADER] == "model"
        assert seen.json()["stub"] == "model"
        assert "slow" in seen.json()["behaviours"]
        url = server.base_url
    with pytest.raises(httpx.TransportError):
        httpx.get(f"{url}/_stub", timeout=2)


def test_every_answer_carries_the_marker_header() -> None:
    with StubServer(ModelStub()) as server:
        ok = httpx.post(f"{server.base_url}/v1/responses", json=BODY, timeout=5)
        missing = httpx.get(f"{server.base_url}/nothing-here", timeout=5)
    assert ok.headers[STUB_HEADER] == "model"
    assert missing.status_code == 404 and missing.headers[STUB_HEADER] == "model"


def test_behaviour_can_be_set_over_http_for_a_number_of_requests_then_reset() -> None:
    with StubServer(ModelStub()) as server:
        url = f"{server.base_url}/v1/responses"
        set_it = httpx.post(f"{server.base_url}/_stub/behaviour", json={"behaviour": "error", "times": 2})
        assert set_it.status_code == 200
        codes = [httpx.post(url, json=BODY, timeout=5).status_code for _ in range(3)]
        assert codes == [503, 503, 200]
        httpx.post(f"{server.base_url}/_stub/behaviour", json={"behaviour": "error"})
        assert httpx.post(url, json=BODY, timeout=5).status_code == 503
        assert httpx.post(f"{server.base_url}/_stub/reset").status_code == 200
        assert httpx.post(url, json=BODY, timeout=5).status_code == 200
        stats = httpx.get(f"{server.base_url}/_stub").json()["stats"]
        assert stats["requests"] == 1 and stats["in_flight"] == 0


def test_unknown_behaviour_is_refused_in_process_and_over_http() -> None:
    stub = ModelStub()
    with pytest.raises(ValueError, match="behaviour"):
        stub.faults.set("explode")
    with StubServer(stub) as server:
        bad = httpx.post(f"{server.base_url}/_stub/behaviour", json={"behaviour": "explode"})
    assert bad.status_code == 400


def test_faults_queue_runs_before_the_default() -> None:
    faults = Faults(allowed=frozenset({"ok", "error", "slow"}))
    faults.set("error", times=1)
    faults.set("slow", times=1)
    assert [faults.take() for _ in range(3)] == ["error", "slow", "ok"]
    faults.set("slow")
    assert faults.take() == "slow"
    faults.reset()
    assert faults.take() == "ok"


def test_in_flight_is_counted_and_requests_over_the_ceiling_are_refused_and_recorded() -> None:
    stub = ModelStub(ceiling=3)
    stub.faults.latency_s = 0.4
    with StubServer(stub) as server:
        url = f"{server.base_url}/v1/responses"
        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(lambda _: httpx.post(url, json=BODY, timeout=10).status_code, range(8)))
    assert sorted(codes) == [200, 200, 200, 429, 429, 429, 429, 429]
    assert stub.stats.peak_in_flight == 8
    assert stub.stats.ceiling_breaches == 5
    assert stub.stats.in_flight == 0
    with pytest.raises(AssertionError, match="ceiling"):
        stub.assert_ceiling_respected()


def test_ceiling_respected_passes_when_never_exceeded() -> None:
    stub = ModelStub(ceiling=256)
    with StubServer(stub) as server:
        httpx.post(f"{server.base_url}/v1/responses", json=BODY, timeout=5)
    stub.assert_ceiling_respected()
    assert stub.stats.peak_in_flight == 1


def test_over_ceiling_behaviour_can_be_forced_without_real_load() -> None:
    stub = ModelStub()
    stub.faults.set("over_ceiling", times=1)
    with StubServer(stub) as server:
        answer = httpx.post(f"{server.base_url}/v1/responses", json=BODY, timeout=5)
    assert answer.status_code == 429
    assert answer.json()["error"]["code"] == "over_ceiling"


@pytest.mark.parametrize("kind", ["model", "stt", "tts", "appointment"])
def test_starts_from_the_command_line(kind: str) -> None:
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, our own module
        [sys.executable, "-m", "onvizit_devtools", "serve", kind, "--port", "0"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        line = json.loads(proc.stdout.readline())
        assert line["stub"] == kind
        assert line["url"].startswith("http://127.0.0.1:")
        assert httpx.get(f"{line['url']}/_stub", timeout=5).json()["stub"] == kind
    finally:
        proc.terminate()
        # The server shuts down on the signal; the exit status is 0 or the re-raised signal.
        assert proc.wait(timeout=10) in (0, -15)


def test_command_line_refuses_a_public_host() -> None:
    done = subprocess.run(  # noqa: S603 - fixed argv, our own module
        [sys.executable, "-m", "onvizit_devtools", "serve", "model", "--host", "0.0.0.0", "--port", "0"],  # noqa: S104
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert done.returncode != 0
    assert "loopback" in done.stderr


def test_command_line_prints_synthetic_cases() -> None:
    done = subprocess.run(  # noqa: S603 - fixed argv, our own module
        [sys.executable, "-m", "onvizit_devtools", "identities", "--seed", "4", "--count", "3"],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    rows = [json.loads(line) for line in done.stdout.splitlines()]
    assert len(rows) == 3
    assert all(row["first_name"] == "Deneme" and len(row["tc"]) == 11 for row in rows)


def test_command_line_entry_points_in_process(capsys: pytest.CaptureFixture[str]) -> None:
    from onvizit_devtools import cli

    assert cli.main(["identities", "--seed", "4", "--count", "2", "--date", "2031-03-04"]) == 0
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [row["scenario"] for row in rows] == ["single", "multiple"]
    assert cli.main(["serve", "model", "--behaviour", "explode"]) == 2
    assert "behaviour" in capsys.readouterr().err
    for kind in cli.KINDS:
        assert cli.build_stub(kind, ceiling=4, seed=1, cases=7).kind == kind
    assert len(cli.build_stub("appointment", ceiling=4, seed=1, cases=7).cases) == 7
