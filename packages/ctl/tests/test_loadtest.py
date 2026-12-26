"""``onvizitctl load-test`` (issue 15): virtual kiosks against a stand-in booth that answers the way the
pod's api does, each from its own loopback address; and the command's own test patients, added for the
run and removed after it, also when it is interrupted."""

from __future__ import annotations

import http.server
import itertools
import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from onvizit_ctl import cli, health, loadtest

TCS = [f"9900000{i:04d}" for i in range(10)]
QUESTION = {"item_id": "fever", "kind": "yes_no", "options": [], "allow_skip": False, "allow_unknown": False}


class Booth(http.server.BaseHTTPRequestHandler):
    sources: set[str] = set()
    numbers: list[str] = []
    ids = itertools.count(1)
    lock = threading.Lock()

    def log_message(self, *_: Any) -> None:
        pass

    def _send(self, status: int, body: Any, cookie: str = "") -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if cookie:
            self.send_header("Set-Cookie", f"onvizit_booth={cookie}; Path=/; HttpOnly")
        self.end_headers()
        self.wfile.write(data)

    def _route(self, method: str) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        with Booth.lock:
            Booth.sources.add(self.client_address[0])
        state = lambda screen, **kw: {"screen": screen, "question": None, **kw}  # noqa: E731
        path = self.path
        if path == "/api/v1/booth/lookup":
            with Booth.lock:
                Booth.numbers.append(body["tc"])
            return self._send(200, {"lookup_id": "L", "appointments": [{"choice_id": "c1"}]})
        if path == "/api/v1/booth/consent-texts?lang=tr":
            texts = {"health_data_processing": "1" * 64, "ai_processing_cross_border": "2" * 64}
            return self._send(200, {"terms_version": "kvkk-aydinlatma-v2", "text_sha256": texts})
        if path == "/api/v1/booth/sessions":
            sid = f"S{next(Booth.ids)}"
            return self._send(201, {"session_id": sid, "state": state("consent")}, cookie=sid)
        tail = path.split("/", 5)[-1] if path.startswith("/api/v1/sessions/") else ""
        if tail == "consent":
            return self._send(200, state("narrative"))
        if tail == "narrative":
            if body.get("done"):
                return self._send(200, state("confirm", pending_confirmations=[]))
            return self._send(200, state("narrative", narrative_turns=[1]))
        if tail == "confirmations":
            return self._send(200, state("question", question=QUESTION))
        if tail == "answers":
            return self._send(200, state("story"))
        if tail == "story":
            return self._send(200, {"story_sha256": "a" * 64, "sentences": [{"fact_ids": ["fever"]}]})
        if tail == "story/decision":
            return self._send(200, state("done"))
        if tail == "done":
            return self._send(200, {"marked": True})
        return self._send(404, {"error": {"code": "not_found"}})

    def do_GET(self) -> None:  # noqa: N802
        self._route("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._route("POST")


@pytest.fixture
def booth() -> Iterator[str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Booth)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Booth.sources, Booth.numbers = set(), []
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_ten_kiosks_each_from_its_own_address_with_p50_and_p95_per_route(booth: str) -> None:
    report = loadtest.run(booth, TCS, duration_s=1.0, think_s=0.0, lookups_per_min=0)
    assert Booth.sources == {f"127.0.0.{i}" for i in range(2, 12)}  # the pod counts lookups per address
    assert set(Booth.numbers) == set(TCS)  # each kiosk its own test patient
    assert report["kiosks"] == 10 and report["visits_done"] >= 10 and report["errors"] == 0
    routes = {r["route"]: r for r in report["routes"]}
    assert {"POST /api/v1/booth/lookup", "POST /api/v1/sessions/{id}/answers"} <= set(routes)
    lookup = routes["POST /api/v1/booth/lookup"]
    assert lookup["p50_ms"] is not None and lookup["p95_ms"] >= lookup["p50_ms"]
    bad = loadtest.verdict(report, 0.01, 60_000)  # a busy test machine: the stand-in's speed is not judged
    assert bad == []
    text = loadtest.table(report, bad, 0.01, 60_000)
    assert "load-test: PASS" in text and "p95_ms" in text
    assert not any(tc in text or tc in json.dumps(report) for tc in TCS)  # never a number


def test_errors_and_slow_routes_fail_the_run_and_expected_refusals_do_not() -> None:
    recorder = loadtest.Recorder()
    recorder.add("GET /api/v1/sessions/{id}/story", 409, 5)  # not written yet: by design
    recorder.add("POST /api/v1/sessions/{id}/answers", 422, 5)  # asked to skip: by design
    recorder.add("POST /api/v1/booth/lookup", 429, 5)
    recorder.add("POST /api/v1/booth/lookup", 0, 5)  # no answer
    recorder.add("POST /api/v1/sessions/{id}/consent", 200, 1500)
    kiosk = loadtest.Kiosk(0, TCS[0], None, ends=["done", "lookup:lookup_rate_limited"], lengths_s=[30.0])
    report = loadtest.summarise([kiosk], recorder, 10.0)
    assert report["errors"] == 2 and report["visit_ends"] == {"done": 1, "lookup:lookup_rate_limited": 1}
    bad = loadtest.verdict(report, 0.01, 1000)
    assert any("error ratio" in b for b in bad) and any("consent: p95 1500 ms > 1000 ms" in b for b in bad)
    assert "visits ending at lookup:lookup_rate_limited: 1" in loadtest.table(report, bad, 0.01, 1000)
    assert loadtest.route_of("GET", "/sessions/9b7c/story") == "GET /api/v1/sessions/{id}/story"
    with pytest.raises(ValueError):
        loadtest.source_addresses(loadtest.MAX_KIOSKS + 1)


class _AdminTool:
    """The api's admin tool as ``subprocess.run`` sees it: acceptance add / remove, recorded."""

    def __init__(self) -> None:
        self.added: dict[str, str] = {}
        self.removed: list[str] = []
        self.taken_once = True

    def __call__(self, argv: list[str], **kw: Any) -> Any:
        action, label = argv[argv.index("acceptance") + 1], argv[argv.index("--label") + 1]
        out = ""
        if action == "add":
            number = kw["input"].strip()
            assert number.startswith("990") and len(number) == 11  # made up, the stand-ins' prefix
            if self.taken_once:
                self.taken_once, code, out = False, 2, "refused: acceptance_patient_taken (tc)"
            else:
                self.added[label], code = number, 0
        else:
            self.removed.append(label)
            code = 0 if self.added.pop(label, None) else 2
        return type("Done", (), {"returncode": code, "stdout": out, "stderr": ""})()


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch) -> _AdminTool:
    fake = _AdminTool()
    monkeypatch.setattr(cli.subprocess, "run", fake)
    monkeypatch.setattr(health, "probe_ready", lambda _url: True)
    return fake


def test_the_command_adds_its_own_test_patients_and_removes_them(tree, capsys, tool, monkeypatch) -> None:
    path = tree()
    seen: dict[str, Any] = {}

    def run(base: str, numbers: list[str], **kw: Any) -> dict[str, Any]:
        seen["numbers"], seen["base"] = list(numbers), base
        assert set(tool.added.values()) == set(numbers)  # they exist while the kiosks run
        recorder = loadtest.Recorder()
        recorder.add("POST /api/v1/booth/lookup", 200, 12)
        kiosks = [loadtest.Kiosk(0, numbers[0], None, ends=["done"], lengths_s=[20.0])]
        return loadtest.summarise(kiosks, recorder, 5.0)

    monkeypatch.setattr(loadtest, "run", run)
    code = cli.main(["--config", str(path), "load-test", "--kiosks", "3", "--duration", "30"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert len(seen["numbers"]) == 3 and seen["base"].startswith("https://127.0.0.1:")
    assert tool.added == {} and sorted(set(tool.removed)) == ["load-01", "load-02", "load-03"]
    assert "load-test: PASS" in out and not any(n in out for n in seen["numbers"])


def test_an_interrupted_run_still_removes_its_test_patients(tree, tool, monkeypatch) -> None:
    path = tree()

    def interrupted(*_a: Any, **_kw: Any) -> dict[str, Any]:
        raise KeyboardInterrupt

    monkeypatch.setattr(loadtest, "run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        cli.main(["--config", str(path), "load-test", "--kiosks", "2", "--duration", "30"])
    assert tool.added == {}


def test_production_needs_force_and_the_services_must_run(tree, capsys, tool, monkeypatch) -> None:
    path = tree(phase="production")
    assert cli.main(["--config", str(path), "load-test"]) == 2
    assert "--force" in capsys.readouterr().err and tool.added == {} and tool.removed == []
    monkeypatch.setattr(health, "probe_ready", lambda _url: False)
    assert cli.main(["--config", str(tree()), "load-test"]) == 2
    assert "onvizitctl boot" in capsys.readouterr().err
