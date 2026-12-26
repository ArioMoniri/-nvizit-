"""``onvizitctl drill`` (:mod:`onvizit_ctl.chaos`) against a stand-in booth whose services follow a settings
table: each outage is set, checked and put back, after a failure or Ctrl-C too; the appointment outage
gives the booth's single answer; production needs --force."""

from __future__ import annotations

import http.server
import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from conftest import free_port

from onvizit_ctl import chaos, cli, config, health

TC = "10000000146"
QUESTION = {"item_id": "fever", "kind": "yes_no", "options": [], "allow_skip": False, "allow_unknown": False}
STORE: dict[str, Any] = {}


class Booth(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_: Any) -> None:
        pass

    def _send(self, status: int, body: Any, cookie: bool = False) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if cookie:
            self.send_header("Set-Cookie", "onvizit_booth=t0k; Path=/")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        state = lambda screen, **kw: {"screen": screen, "question": None, **kw}  # noqa: E731
        tail = self.path.removeprefix("/api/v1")
        if tail == "/booth/lookup":
            down = STORE["appointments.url"].startswith(chaos.DEAD_URL)
            if body["tc"] != TC and down:  # not a test patient, and the service is gone: the single answer
                return self._send(404, {"error": {"code": "lookup_no_result"}})
            return self._send(200, {"lookup_id": "L", "appointments": [{"choice_id": "c1"}]})
        if tail == "/booth/sessions":
            return self._send(201, {"session_id": "S", "state": state("consent")}, cookie=True)
        if tail == "/sessions/S/consent":
            return self._send(200, state("narrative"))
        if tail == "/sessions/S/narrative":
            nxt = (
                state("confirm", pending_confirmations=[])
                if body.get("done")
                else state("narrative", narrative_turns=[1])
            )
            return self._send(200, nxt)
        if tail == "/sessions/S/confirmations":
            return self._send(200, state("question", question=QUESTION))
        if tail == "/sessions/S/answers":
            return self._send(200, state("done"))
        return self._send(404, {"error": {"code": "not_found"}})

    def do_GET(self) -> None:  # noqa: N802
        if self.path.endswith("/booth/consent-texts?lang=tr"):
            texts = {"health_data_processing": "1" * 64, "ai_processing_cross_border": "2" * 64}
            return self._send(200, {"terms_version": "kvkk-aydinlatma-v2", "text_sha256": texts})
        if self.path.endswith("/done"):
            return self._send(200, {"marked": True})
        return self._send(404, {"error": {"code": "not_found"}})


ORIGINAL = {
    "model.base_url": "http://127.0.0.1:8790",
    "stt.adapter": "fake",
    "stt.url": "",
    "tts.adapter": "fake",
    "tts.url": "",
    "appointments.adapter": "http",
    "appointments.url": "http://randevu.hastane.test/randevu",
}


@pytest.fixture
def pod(tree: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[config.Bootstrap]:
    port = free_port()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Booth)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    STORE.clear()
    STORE.update(ORIGINAL)

    def dead(key: str) -> bool:
        return str(STORE[key]).startswith(chaos.DEAD_URL)

    def down(_cfg: Any, _pw: str, name: str) -> tuple[bool, str]:
        return any(dead(k) for k in chaos.OUTAGES[name][0] if k.endswith("url")), "health unreachable"

    monkeypatch.setattr(chaos, "_endpoint_down", down)
    monkeypatch.setattr(
        chaos,
        "_profile",
        lambda _cfg: {"appointments_last": "unreachable" if dead("appointments.url") else "found"},
    )
    yield config.load(tree(scheme="http", ports={"booth_port = 8443": f"booth_port = {port}"}))
    server.shutdown()


def _settings(refuse: str = "") -> chaos.Settings:
    def put(key: str, text: str) -> bool:
        if key == refuse:
            return False
        STORE[key] = text
        return True

    return chaos.Settings(get=lambda key: json.dumps(STORE[key]), set=put)


def _drill(cfg: config.Bootstrap, settings: chaos.Settings, said: list[str] | None = None) -> chaos.Drill:
    return chaos.Drill(cfg, settings, TC, settle_s=0, sleep=lambda _s: None, say=(said or []).append)


def test_every_outage_degrades_as_designed_and_is_put_back(pod: config.Bootstrap) -> None:
    rows = _drill(pod, _settings()).run(list(chaos.OUTAGES))
    assert all(r.ok for r in rows), [(r.name, r.code) for r in rows if not r.ok]
    names = [r.name for r in rows]
    assert names[0] == "baseline: visit" and names[-1] == "restored: visit"
    for outage in chaos.OUTAGES:
        assert (
            f"{outage} down: shown" in names
            and f"{outage} down: visit" in names
            and f"{outage} back" in names
        )
    assert "model down: answers within 2000 ms" in names
    by = {r.name: r for r in rows}
    assert by["appointments down: the booth's single answer"].code == "404 lookup_no_result"
    assert by["appointments down: health profile"].code == "appointments_last unreachable"
    assert STORE == ORIGINAL
    assert chaos.table(rows).startswith("drill: PASS")


def test_a_setting_that_cannot_be_set_fails_and_nothing_stays_changed(pod: config.Bootstrap) -> None:
    rows = _drill(pod, _settings(refuse="stt.url")).run(["stt"])
    assert ("stt down: set stt.url", False, "refused") in [(r.name, r.ok, r.code) for r in rows]
    assert STORE == ORIGINAL  # stt.adapter was set first, and went back


def test_an_interrupted_drill_puts_the_service_back(pod: config.Bootstrap) -> None:
    run = _drill(pod, _settings())

    def interrupted(_s: float) -> None:
        raise KeyboardInterrupt

    run.sleep = interrupted
    with pytest.raises(KeyboardInterrupt):
        run.outage("model")
    assert STORE == ORIGINAL


def test_production_needs_force_and_the_services_must_run(tree, capsys, monkeypatch) -> None:
    assert cli.main(["--config", str(tree(phase="production")), "drill"]) == 2
    assert "--force" in capsys.readouterr().err
    monkeypatch.setattr(health, "probe_ready", lambda _url: False)
    assert cli.main(["--config", str(tree()), "drill"]) == 2
    assert "onvizitctl boot" in capsys.readouterr().err
    monkeypatch.setattr(health, "probe_ready", lambda _url: True)
    assert cli.main(["--config", str(tree()), "drill", "--only", "model,mail"]) == 2
    assert "not mail" in capsys.readouterr().err
