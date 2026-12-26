"""``onvizitctl acceptance`` (RB-40) against a stand-in booth that answers the way the pod's api does."""

from __future__ import annotations

import http.server
import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import free_port

from onvizit_ctl import acceptance, config, health, voice_check

TC = "10000000146"
QUESTION = {
    "item_id": "fever",
    "kind": "yes_no",
    "options": [],
    "allow_skip": False,
    "allow_unknown": False,
    "text_tr": "Ateşiniz var mı?",
    # The question's own clip is not on this pod (no matching media pack): live speech must answer.
    "clip_url": "/api/v1/clips/own.mp3",
}


#: What the booth's settings say (owner addendum 2026-12-22): the default opening names Viva and Vida.
PRESENTATION = {
    "host": {
        "intro_lines": [
            "Merhaba, hoş geldiniz! Ben Viva.",
            "Bu da ekip arkadaşım Vida. Hazırsanız başlayalım mı?",
        ]
    },
    "colleague": {"mode": "voice_only", "name": "Vida"},
    "vela": {"name": "Vela"},
    "mascot": {"enabled": True},
}


#: The booth's consent texts by sha256 (``GET /booth/consent-texts``): the only hashes a visit consents with.
SHOWN = {
    "terms_version": "kvkk-aydinlatma-v2",
    "text_sha256": {
        "health_data_processing": "1" * 64,
        "ai_processing_cross_border": "2" * 64,
        "voice_recording": "3" * 64,
    },
}


class Booth(http.server.BaseHTTPRequestHandler):
    calls: list[tuple[str, str, Any]] = []
    #: The pod gave back a visit it did not start (its open visit of that appointment).
    resumed = False
    story_reads = 0
    tts_status = 200
    #: Who the pod says speaks a line said live (the pod's rule: Vela).
    live_speaker = "vela"
    presentation: dict[str, Any] = PRESENTATION
    phrases: dict[str, str] = {}

    def log_message(self, *_: Any) -> None:
        pass

    def _send(self, status: int, body: Any = None, cookie: bool = False) -> None:
        data = json.dumps(body).encode() if body is not None else b"<!doctype html>"
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if cookie:
            self.send_header("Set-Cookie", "onvizit_booth=t0k; Path=/; HttpOnly")
        self.end_headers()
        self.wfile.write(data)

    def _route(self, method: str) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length)) if length else None
        path = self.path
        Booth.calls.append((method, path, body))
        state = lambda screen, **kw: {"screen": screen, "question": None, **kw}  # noqa: E731
        if path == "/":
            return self._send(200, None)
        if path == "/api/v1/booth/presentation":
            return self._send(200, Booth.presentation)
        if path == "/stage/colleague.jpg":
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.end_headers()
            self.wfile.write(b"\xff\xd8")
            return None
        if path == "/admin/v1/auth/session":
            return self._send(401, {"error": {"code": "signin_required"}})
        if path == "/api/v1/booth/lookup":
            return self._send(200, {"lookup_id": "L", "appointments": [{"choice_id": "c1"}]})
        if path == "/api/v1/booth/sessions":
            started = {"session_id": "S", "state": state("question" if Booth.resumed else "consent")}
            return self._send(
                201 if not Booth.resumed else 200, {**started, "resumed": Booth.resumed}, cookie=True
            )
        if path == "/api/v1/booth/consent-texts?lang=tr":
            return self._send(200, SHOWN)
        if "onvizit_booth=t0k" not in (self.headers.get("Cookie") or ""):
            return self._send(401, {"error": {"code": "booth_cookie_missing"}})
        if path == "/api/v1/booth/phrases?lang=tr":
            return self._send(200, {"phrases": Booth.phrases})
        if path == "/api/v1/tts":
            if Booth.tts_status != 200:
                return self._send(Booth.tts_status, {"error": {"code": "tts_unavailable"}})
            # Asked for Vela by name, the pod says it with her voice; else by its own rule.
            who = "vela" if (body or {}).get("speaker") == "vela" else Booth.live_speaker
            return self._send(200, {"clip_url": "/api/v1/clips/live.mp3", "speaker": who})
        if path == "/api/v1/clips/live.mp3":
            self.send_response(206)
            self.send_header("Content-Type", "audio/mpeg")
            self.end_headers()
            self.wfile.write(b"ID3")
            return None
        tail = path.removeprefix("/api/v1/sessions/S")
        if tail == "/consent":
            if body["text_sha256"] != {s: SHOWN["text_sha256"][s] for s in body["scopes"]}:
                return self._send(422, {"error": {"code": "consent_text_unknown"}})
            return self._send(200, state("narrative"))
        if tail == "/narrative":
            if body.get("done"):
                return self._send(200, state("confirm", pending_confirmations=[{"fact_id": "f1"}]))
            return self._send(200, state("narrative"))
        if tail == "/confirmations":
            return self._send(200, state("question", question=QUESTION))
        if tail == "/answers":
            return self._send(200, state("story"))
        if tail == "/story":
            Booth.story_reads += 1
            if Booth.story_reads == 1:
                return self._send(409, {"error": {"code": "story_not_ready"}})
            sentences = [{"n": 1, "text": "x", "fact_ids": ["fever"]}]
            return self._send(200, {"story_sha256": "a" * 64, "sentences": sentences})
        if tail == "/story/decision":
            return self._send(200, state("done"))
        if tail == "/done":
            return self._send(200, {"marked": True})
        return self._send(404, {"error": {"code": "not_found"}})

    def do_GET(self) -> None:  # noqa: N802
        self._route("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._route("POST")


@pytest.fixture
def pod(tree: Any, monkeypatch: pytest.MonkeyPatch) -> Iterator[config.Bootstrap]:
    numbers = [free_port(), free_port()]
    ports = {
        "booth_port = 8443": f"booth_port = {numbers[0]}",
        "admin_port = 8444": f"admin_port = {numbers[1]}",
    }
    servers = [http.server.ThreadingHTTPServer(("127.0.0.1", p), Booth) for p in numbers]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    path: Path = tree(scheme="http", ports=ports)
    checks = [{"name": "process.api", "status": "ok", "required": True, "code": "ready"}]
    monkeypatch.setattr(health, "collect", lambda _cfg: {"checks": checks})
    # The speech round trip has its own tests (test_voice_check.py): here, what the table makes of it.
    monkeypatch.setattr(voice_check, "round_trip", lambda _booth, _tc, *, stand_in: "ok")
    Booth.calls, Booth.story_reads, Booth.tts_status, Booth.resumed = [], 0, 200, False
    Booth.live_speaker, Booth.presentation, Booth.phrases = "vela", PRESENTATION, {}
    yield config.load(path)
    for s in servers:
        s.shutdown()


def test_a_scripted_visit_passes_and_prints_no_number(pod: config.Bootstrap, capsys: Any) -> None:
    seen: list[str] = []
    rows = acceptance.run(
        pod, {"kardiyoloji": {"tc": TC}}, lambda sid: (seen.append(sid), (True, "schema_valid"))[1]
    )
    assert [(r.name, r.ok, r.code) for r in rows] == [
        ("health process.api", True, "ready"),
        ("booth panel", True, "ok"),
        ("booth settings", True, "ok"),
        ("admin panel", True, "ok"),
        ("admin sign-in", True, "ok"),
        ("booth bundle: no staff call", True, "clean"),
        ("interview kardiyoloji", True, "done"),
        ("voice kardiyoloji", True, "ok"),
        ("vela kardiyoloji", True, "ok"),
        ("intro cast", True, "ok"),
        ("row kardiyoloji", True, "schema_valid"),
        ("stt round-trip", True, "ok"),
    ]
    assert seen == ["S"]
    start = next(b for m, p, b in Booth.calls if p == "/api/v1/booth/sessions")
    assert start == {
        "lookup_id": "L",
        "choice_id": "c1",
        "confirmed": True,
        "on_existing": "restart",
        "language": "tr",
        "mode": "typed",
    }
    assert (
        "POST",
        "/api/v1/sessions/S/story/decision",
        {"decision": "approved", "story_sha256": "a" * 64},
    ) in Booth.calls
    consent = next(b for m, p, b in Booth.calls if p == "/api/v1/sessions/S/consent")
    assert consent == {
        "terms_version": "kvkk-aydinlatma-v2",
        "scopes": ["health_data_processing", "ai_processing_cross_border"],
        "text_sha256": {"health_data_processing": "1" * 64, "ai_processing_cross_border": "2" * 64},
    }
    assert acceptance.main_output(rows) == 0
    out = capsys.readouterr().out
    assert TC not in out and out.strip().endswith("acceptance: PASS (12/12)")
    # The question's missing clip is asked of Vela by name, as the kiosk asks it (#318's fallback).
    asked = [b for m, p, b in Booth.calls if p == "/api/v1/tts"]
    assert {"text_tr": "Ateşiniz var mı?", "language": "tr", "speaker": "vela"} in asked
    assert {"text_tr": acceptance.UNSCRIPTED, "language": "tr"} in asked


def test_a_visit_the_pod_gives_back_is_never_answered(pod: config.Bootstrap) -> None:
    """12-24 review: the go-live check finished two patients' open visits ("unknown" answers, a placeholder
    consent, the story approved). A start that comes back ``resumed`` stops the visit at once."""
    Booth.resumed = True
    rows = acceptance.run(pod, {"kardiyoloji": {"tc": TC}}, lambda _sid: (True, "schema_valid"))
    assert ("interview kardiyoloji", False, acceptance.RESUMED_OPEN_VISIT) in [
        (r.name, r.ok, r.code) for r in rows
    ]
    sent = [p for m, p, _b in Booth.calls if m == "POST" and p.startswith("/api/v1/sessions/")]
    assert sent == []  # no consent, answer, confirmation or story decision in that visit
    assert acceptance.main_output(rows) == 1


def test_a_booth_that_names_no_consent_text_stops_the_visit_before_consent() -> None:
    class NoTexts:
        def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
            return 503, {"error": {"code": "consent_texts_unavailable"}}

    body, code = acceptance.consent_body(NoTexts(), ["health_data_processing"])  # type: ignore[arg-type]
    assert body is None and code == "consent:texts_consent_texts_unavailable"


def test_a_question_that_cannot_be_heard_fails_acceptance(pod: config.Bootstrap) -> None:
    """The on-site silent booth (2026-12-22): the question's clip is missing and live speech fails too."""
    Booth.tts_status = 503
    rows = acceptance.run(pod, {"a": {"tc": TC}}, lambda _sid: (True, "schema_valid"))
    assert ("voice a", False, "no_audio:fever") in [(r.name, r.ok, r.code) for r in rows]
    assert acceptance.main_output(rows) == 1


def test_a_booth_bundle_that_still_calls_staff_fails(pod: config.Bootstrap) -> None:
    """Owner decision: the hospital has no staff call; a kit whose booth still names it fails go-live."""
    web = pod.prefix / "web" / "patient"
    chunk = web / "_next" / "static" / "chunks" / "app.js"
    chunk.parent.mkdir(parents=True, exist_ok=True)
    chunk.write_text('const t={callStaff:"G\\u00f6revli \\u00e7a\\u011f\\u0131r"};', encoding="utf-8")
    rows = acceptance.run(pod, {}, lambda _sid: (True, "x"))
    assert ("booth bundle: no staff call", False, "found:1") in [(r.name, r.ok, r.code) for r in rows]
    chunk.write_text('const t={more:"Bu kadar, başka yok"};', encoding="utf-8")
    assert acceptance.staff_call_code(web) == "clean"
    assert acceptance.staff_call_code(pod.prefix / "nowhere") == "no_bundle"


def test_no_identities_or_a_bad_row_fails(pod: config.Bootstrap) -> None:
    rows = acceptance.run(pod, {}, lambda _sid: (True, "x"))
    assert ("interview", False, "no_identities") in [(r.name, r.ok, r.code) for r in rows]
    rows = acceptance.run(pod, {"a": {"tc": TC}}, lambda _sid: (False, "bad:form_json"))
    row = next(r for r in rows if r.name == "row a")
    assert row.ok is False and row.code == "bad:form_json"
    assert acceptance.main_output(rows) == 1


def test_identities_file_shape(tmp_path: Path) -> None:
    good = tmp_path / "ids.json"
    good.write_text(json.dumps({"a": {"tc": TC}}))
    assert acceptance.load_identities(good) == {"a": {"tc": TC}}
    good.write_text(json.dumps({"a": {"tc": "name"}}))
    with pytest.raises(ValueError):
        acceptance.load_identities(good)


def test_identities_come_from_the_admin_panel_by_default() -> None:
    """Owner decision 99: the admin panel's test patients, through the api's admin tool."""
    import sys

    out = json.dumps({"kabul-1": {"tc": TC}})
    script = f"import sys; sys.stdout.write({out!r})"
    argv_for = lambda a: [sys.executable, "-c", script, *a]  # noqa: E731
    assert acceptance.db_identities(argv_for, {}) == {"kabul-1": {"tc": TC}}
    failing = lambda a: [sys.executable, "-c", "raise SystemExit(3)", *a]  # noqa: E731
    with pytest.raises(ValueError):
        acceptance.db_identities(failing, {})


def test_an_unscripted_line_in_the_hosts_voice_fails(pod: config.Bootstrap) -> None:
    """Owner addendum 2026-12-22, item 7: every line with no pre-rendered clip is Vela's, on the pod."""
    Booth.live_speaker = "viva"
    rows = acceptance.run(pod, {"a": {"tc": TC}}, lambda _sid: (True, "schema_valid"))
    assert ("vela a", False, "not_vela:unscripted") in [(r.name, r.ok, r.code) for r in rows]
    assert acceptance.main_output(rows) == 1


def test_every_character_the_opening_names_is_seen_or_has_her_badge(pod: config.Bootstrap) -> None:
    """Owner addendum 2026-12-22, item 6: "...ve bu da Vida" while nothing of Vida is on screen fails."""
    off = {**PRESENTATION, "colleague": {"mode": "off", "name": "Vida"}}
    Booth.presentation = off
    rows = acceptance.run(pod, {"a": {"tc": TC}}, lambda _sid: (True, "schema_valid"))
    assert ("intro cast", False, "no_visual:vida") in [(r.name, r.ok, r.code) for r in rows]
    # On video the booth must serve her still; Vela, once her own line is signed, has her badge.
    Booth.presentation = {**PRESENTATION, "colleague": {"mode": "video", "name": "Vida"}}
    Booth.phrases = {"vela_intro": "Ben de {name}."}
    rows = acceptance.run(pod, {"a": {"tc": TC}}, lambda _sid: (True, "schema_valid"))
    assert ("intro cast", True, "ok") in [(r.name, r.ok, r.code) for r in rows]
    assert ("GET", "/stage/colleague.jpg", None) in Booth.calls
    # No mascot: Viva is named but not seen.
    Booth.presentation = {**PRESENTATION, "mascot": {"enabled": False}}
    rows = acceptance.run(pod, {"a": {"tc": TC}}, lambda _sid: (True, "schema_valid"))
    assert ("intro cast", False, "no_visual:viva") in [(r.name, r.ok, r.code) for r in rows]


def test_names_are_whole_words() -> None:
    assert acceptance._names("Bu da ekip arkadaşım Vida.", "Vida")
    assert acceptance._names("Vida'yı tanıyın", "Vida")
    assert not acceptance._names("gravida", "Vida")
    assert not acceptance._names("Bu da ekip arkadaşım.", "")


def test_a_speech_round_trip_that_fails_fails_acceptance(pod: config.Bootstrap, monkeypatch) -> None:
    seen: list[bool] = []

    def unheard(_booth: Any, tc: str, *, stand_in: bool) -> str:
        seen.append(stand_in)
        assert tc == TC
        return "mismatch:20%"

    monkeypatch.setattr(voice_check, "round_trip", unheard)
    rows = acceptance.run(pod, {"a": {"tc": TC}}, lambda _sid: (True, "schema_valid"))
    assert ("stt round-trip", False, "mismatch:20%") in [(r.name, r.ok, r.code) for r in rows]
    assert seen == [True]  # the example's STT is the commissioning fake
    assert acceptance.main_output(rows) == 1


def test_voices_by_sex_row() -> None:
    """Owner decision 164: a voice of the other sex fails the table; one of unknown sex passes, named."""
    import sys

    def tool(doc: dict[str, Any], code: int = 0) -> Any:
        script = f"import sys; sys.stdout.write({json.dumps(doc)!r}); raise SystemExit({code})"
        return lambda a: [sys.executable, "-c", script, *a]

    ok = acceptance.voice_row(tool({"ok": True, "findings": []}), {})
    assert (ok.name, ok.ok, ok.code) == ("voices by sex", True, "match")
    vela = {"key": "tts.voice", "code": "voice_sex_unknown", "severity": "warning"}
    unknown = {"key": "voices.vida.cloud_voice_id", "code": "voice_sex_unknown", "severity": "warning"}
    row = acceptance.voice_row(tool({"ok": True, "findings": [vela, unknown]}), {})
    assert (row.ok, row.code) == (True, "unknown_sex:tts.voice,voices.vida.cloud_voice_id")
    wrong = {"key": "voices.vida.cloud_voice_id", "code": "voice_sex_mismatch", "severity": "error"}
    row = acceptance.voice_row(tool({"ok": False, "findings": [wrong]}, 1), {})
    assert (row.ok, row.code) == (False, "other_sex:voices.vida.cloud_voice_id")
    broken = acceptance.voice_row(lambda a: [sys.executable, "-c", "raise SystemExit(3)", *a], {})
    assert (broken.ok, broken.code) == (False, "check_failed")
