"""``onvizitctl drill``: the chaos drill. The model, speech-to-text, voice and appointment services go away
one at a time, and the drill checks that the booth degrades as designed (issue 15;
``scripts/ops/chaos_drill.py`` was the build machine's version, driven through the admin API).

For each outage the drill does four things:
1. It points that service's address at a dead loopback port (``http://127.0.0.1:9``), the way an operator
   would in *Ayarlar*, through ``onvizitctl settings set``, which is audited.
2. It waits ``--settle`` seconds, because the services read their settings every 15 s.
3. It checks the row of that outage (below).
4. It puts the old values back. That also happens when a step fails, or on Ctrl-C.

The rows:
- **baseline**: a scripted visit of a test patient reaches "done".
- **model down**:
  - the visit still reaches "done", from the rules-only questions (contract §6.2);
  - no answer takes longer than ``--max-answer-ms``;
  - health shows ``endpoint.model`` unreachable.
- **stt down**:
  - the typed visit reaches "done";
  - health shows ``endpoint.stt`` unreachable. The kiosk offers typing when its speech socket errors.
- **tts down**:
  - the visit reaches "done": the question lines are pre-rendered clips, and the screen shows the text;
  - health shows ``endpoint.tts`` unreachable.
- **appointments down**:
  - a made-up T.C. number (990 prefix, not a test patient) gets the booth's single answer: 404
    ``lookup_no_result``, never a 5xx;
  - ``/healthz/profile`` names the outage;
  - a test patient, answered from the panel's table, still reaches "done".
- **restored**: the settings are back as they were, and one more visit reaches "done".

Visits are only the admin panel's acceptance test patients (or ``--identities``), with typed answers.
Nothing reaches a hospital service during an outage, since its address is the dead port. In the production
phase the booth really degrades for a few minutes, so production asks for ``--force``. Standard library
only.
"""

from __future__ import annotations

import json
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from onvizit_ctl import acceptance, drill, health
from onvizit_ctl.config import Bootstrap

DEAD_URL = "http://127.0.0.1:9"
#: Per outage: the settings changed, with the value each gets, and the endpoint health should show down.
OUTAGES: dict[str, tuple[dict[str, str], str]] = {
    "model": ({"model.base_url": DEAD_URL}, "model"),
    "stt": ({"stt.adapter": "http", "stt.url": DEAD_URL + "/v1/audio/transcriptions"}, "stt"),
    "tts": ({"tts.adapter": "http", "tts.url": DEAD_URL + "/v1/audio/speech"}, "tts"),
    "appointments": (
        {"appointments.adapter": "http", "appointments.url": DEAD_URL + "/randevu"},
        "appointments",
    ),
}
#: The lookup outcomes that are not an outage.
LOOKUP_FINE = frozenset({"none", "found", "no_match", "test", "disabled", "rate_limited", "tc_invalid"})


@dataclass
class Row:
    name: str
    ok: bool
    code: str


@dataclass
class Settings:
    """``onvizitctl settings get/set`` as callables: ``get(key) -> JSON text``, ``set(key, text) -> ok``."""

    get: Callable[[str], str]
    set: Callable[[str, str], bool]


@dataclass
class TimedBooth(acceptance.Booth):
    """The acceptance client, keeping the slowest answer (``POST /sessions/{id}/answers``) in ms."""

    slowest_answer_ms: float = 0.0
    answers: int = 0

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        started = time.monotonic()
        result = super().call(method, path, body)
        if method == "POST" and path.endswith("/answers"):
            self.answers += 1
            self.slowest_answer_ms = max(self.slowest_answer_ms, (time.monotonic() - started) * 1000)
        return result


def _as_text(shown: str) -> str:
    """A value as ``settings get`` shows it (JSON) -> the text ``settings set`` takes back."""
    try:
        value = json.loads(shown)
    except ValueError:
        return shown.strip()
    return value if isinstance(value, str) else json.dumps(value)


def _profile(cfg: Bootstrap) -> dict[str, Any]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{cfg.api.url}/healthz/profile", timeout=5) as answer:  # noqa: S310
            doc = json.loads(answer.read(65536))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def _endpoint_down(cfg: Bootstrap, password: str, name: str) -> tuple[bool, str]:
    live = health.live_endpoints(cfg, health.live_endpoint_settings(cfg, password, 3.0))
    endpoint, source = live[name]
    check = health.check_endpoint(name, endpoint, commissioning=True, timeout=2.0, source=source)
    return check["code"] == "unreachable", f"health {check['code']}"


@dataclass
class Drill:
    cfg: Bootstrap
    settings: Settings
    tc: str
    password: str = ""
    settle_s: float = 20.0
    max_answer_ms: float = 2000.0
    say: Callable[[str], None] = print
    rows: list[Row] = field(default_factory=list)
    sleep: Callable[[float], None] = time.sleep

    @property
    def booth_url(self) -> str:
        return f"{self.cfg.scheme}://127.0.0.1:{self.cfg.booth_port}"

    def row(self, name: str, ok: bool, code: str) -> bool:
        self.rows.append(Row(name, ok, code))
        self.say(f"{'PASS' if ok else 'FAIL'}  {name}  {code}")
        return ok

    def visit(self, name: str, *, timed: bool = False) -> TimedBooth:
        booth = TimedBooth(self.booth_url)
        _, code = acceptance.interview(booth, self.tc)
        self.row(f"{name}: visit", code == "done", code)
        if timed:
            within = booth.answers > 0 and booth.slowest_answer_ms <= self.max_answer_ms
            self.row(f"{name}: answers within {self.max_answer_ms:g} ms", within,
                     f"slowest {round(booth.slowest_answer_ms)} ms of {booth.answers}")  # fmt: skip
        return booth

    def outage(self, name: str) -> None:
        changes, endpoint = OUTAGES[name]
        before = {key: _as_text(self.settings.get(key)) for key in changes}
        try:
            for key, value in changes.items():
                if not self.settings.set(key, value):
                    self.row(f"{name} down: set {key}", False, "refused")
                    return
            self.say(f"{name} down: waiting {self.settle_s:g} s for the services to read it")
            self.sleep(self.settle_s)
            self.row(f"{name} down: shown", *_endpoint_down(self.cfg, self.password, endpoint))
            if name == "appointments":
                self.appointments_checks()
            self.visit(f"{name} down", timed=name == "model")
        finally:
            for key in reversed(list(changes)):
                self.settings.set(key, before[key])
        now = {key: _as_text(self.settings.get(key)) for key in changes}
        self.row(f"{name} back", now == before, "settings restored" if now == before else "DIFFERS")

    def appointments_checks(self) -> None:
        booth = acceptance.Booth(self.booth_url)
        status, body = booth.call("POST", "/booth/lookup", {"tc": drill.synthetic_tc()})
        code = acceptance._code(body)  # noqa: SLF001 - the acceptance client's own reading
        self.row("appointments down: the booth's single answer", status == 404 and code == "lookup_no_result",
                 f"{status} {code}")  # fmt: skip
        last = str(_profile(self.cfg).get("appointments_last", ""))
        self.row(
            "appointments down: health profile", last not in LOOKUP_FINE, f"appointments_last {last or '-'}"
        )

    def run(self, outages: list[str]) -> list[Row]:
        self.visit("baseline")
        for name in outages:
            self.outage(name)
        self.settle_and_check()
        return self.rows

    def settle_and_check(self) -> None:
        self.sleep(self.settle_s)
        self.visit("restored")


def table(rows: list[Row]) -> str:
    passed = sum(r.ok for r in rows)
    return f"drill: {'PASS' if passed == len(rows) else 'FAIL'} ({passed}/{len(rows)})\n"
