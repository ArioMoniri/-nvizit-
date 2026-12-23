"""``onvizitctl acceptance``: the pod's go-live self-check (RB-40), as one pass/fail table.

1. every health check (``onvizitctl health``): processes, database, keys, knowledge, outside services;
2. the booth panel and the admin panel answer on their ports, the admin panel asks for a sign-in;
3. one scripted interview per identity of ``--identities`` (one per department; three for go-live) through
   the booth panel, exactly as a kiosk drives it (onprem-v1 sections 5.3, 5.4 and 10.6): T.C. → the day's
   appointment → consent → the complaint → every question → the end check → the story read back and
   approved → done;
4. the pre-visit row of each interview is ``filled`` and passes the checks the admin panel runs
   (form JSON against its field map, page, red, story, ICD block, revision history);
5. optional (``--evals``): every model lane's eval set against ``evals/thresholds.yaml``
   (``onvizitctl eval``).

The identities are the acceptance test patients the owner creates in the admin panel at move time (owner
decision 99; each has an appointment on the day it is looked up), read from the database through the api's
admin tool (``onvizit-admin acceptance identities``). ``--identities`` still takes a JSON file outside the
bundle instead: ``{"<label>": {"tc": "<11 digits>"}}``, identities the appointment service (or its stand-in
while commissioning) has an appointment for today. The numbers are
never printed or written: the table shows the label only. What the interview answers is fixed and plain
("no", "I don't know", the first option), so it never depends on the department's wording.

Exit 0 when every row passes, 1 otherwise. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from onvizit_ctl import health
from onvizit_ctl.config import Bootstrap

#: Fixed words of the scripted patient; nothing about a person.
COMPLAINT = "Üç gündür başım ağrıyor."
TEXT_HASH = hashlib.sha256(b"onvizit-acceptance").hexdigest()
MAX_STEPS = 150
STORY_WAIT_S = 120.0


@dataclass
class Row:
    name: str
    ok: bool
    code: str


#: Called after each step of a visit that moved it on: what was answered (``consent``, ``narrative``,
#: ``narrative_done``, ``question``, ``confirm``, ``story``, ``story_decision``, ...) and the booth's answer.
Observe = Callable[[str, Any], None]


@dataclass
class Booth:
    """The booth panel as a kiosk calls it: JSON over HTTP(S), the booth cookie kept between calls. Each
    call's length and the booth's ``Server-Timing`` header (milliseconds by cause) add up until
    :meth:`take`."""

    base: str
    timeout: float = 30.0
    cookies: dict[str, str] = field(default_factory=dict)
    spent_s: float = 0.0
    timing_ms: dict[str, float] = field(default_factory=dict)

    def take(self) -> tuple[float, dict[str, float]]:
        """The seconds and the ``Server-Timing`` durations of the calls since the last take."""
        out = (self.spent_s, dict(self.timing_ms))
        self.spent_s, self.timing_ms = 0.0, {}
        return out

    def record(self, seconds: float, server_timing: str | None) -> None:
        self.spent_s += seconds
        for name, ms in parse_server_timing(server_timing).items():
            self.timing_ms[name] = self.timing_ms.get(name, 0.0) + ms

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + "/api/v1" + path, data=data, method=method)  # noqa: S310
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.cookies:
            req.add_header("Cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()))
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = (
            ssl.CERT_NONE
        )  # the pod's own panel on loopback; its certificate names other hosts
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
        )
        started = time.perf_counter()
        try:
            with opener.open(req, timeout=self.timeout) as res:
                status, raw, headers = res.status, res.read(), res.headers
        except urllib.error.HTTPError as exc:
            status, raw, headers = exc.code, exc.read(), exc.headers
        except (OSError, ValueError):
            self.record(time.perf_counter() - started, None)
            return 0, None
        self.record(time.perf_counter() - started, headers.get("Server-Timing"))
        for cookie in headers.get_all("Set-Cookie") or []:
            name, _, rest = cookie.partition("=")
            self.cookies[name.strip()] = rest.split(";", 1)[0]
        try:
            return status, json.loads(raw) if raw else None
        except ValueError:
            return status, None


def parse_server_timing(header: str | None) -> dict[str, float]:
    """``total;dur=12.5, db;dur=3.1;desc="n=4"`` → ``{"total": 12.5, "db": 3.1}`` (milliseconds)."""
    out: dict[str, float] = {}
    for part in (header or "").split(","):
        name, *params = (p.strip() for p in part.split(";"))
        for param in params:
            key, _, value = param.partition("=")
            if name and key == "dur" and value.replace(".", "", 1).isdigit():
                out[name] = out.get(name, 0.0) + float(value)
    return out


def _code(body: Any) -> str:
    error = body.get("error") if isinstance(body, dict) else None
    return str(error.get("code")) if isinstance(error, dict) else "no_body"


def answer_for(question: dict[str, Any], skip: bool) -> dict[str, Any]:
    """A fixed, plain answer that fits the question's kind."""
    body: dict[str, Any] = {"item_id": question["item_id"], "mode": "typed", "skipped": False}
    body["client_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
    options = [o.get("code") for o in question.get("options") or [] if isinstance(o, dict)]
    kind = question.get("kind")
    if skip:
        body |= {"value": None, "skipped": True}
    elif question.get("allow_unknown"):
        body["value"] = "unknown"
    elif kind == "yes_no":
        body["value"] = "no"
    elif options:
        body["value"] = [options[0]] if kind == "multi_choice" else options[0]
    else:
        body |= {"value": "yok", "text": "yok"}
    return body


#: An answer policy: ``(booth, session path, question, skip) -> body`` of ``POST /answers``.
Answer = Callable[[Booth, str, dict[str, Any], bool], dict[str, Any]]


def interview(
    booth: Booth,
    tc: str,
    answer: Answer | None = None,
    complaint: str = COMPLAINT,
    observe: Observe | None = None,
) -> tuple[str | None, str]:
    """``(session id, code)``: one visit from the T.C. number to "done". The code names where it stopped.
    ``answer`` replaces the fixed answers (:func:`answer_for`): the booth-level regression tests and the
    simulations drive the very client of the go-live check with their own answers and ``complaint``.
    ``observe`` is called after each step that moved the visit on (``onvizitctl latency-sim``)."""
    seen = observe or (lambda _answered, _state: None)
    status, found = booth.call("POST", "/booth/lookup", {"tc": tc})
    if status != 200 or not isinstance(found, dict) or not found.get("appointments"):
        return None, f"lookup:{_code(found)}"
    start = {
        "lookup_id": found["lookup_id"],
        "choice_id": found["appointments"][0]["choice_id"],
        "confirmed": True,
        "on_existing": "restart",
        "language": "tr",
        "mode": "typed",
    }
    status, started = booth.call("POST", "/booth/sessions", start)
    if status != 201 or not isinstance(started, dict):
        return None, f"start:{_code(started)}"
    sid = str(started["session_id"])
    state: Any = started.get("state")
    refused: set[str] = set()
    s = f"/sessions/{sid}"
    seen("start", started)
    for _ in range(MAX_STEPS):
        screen = state.get("screen") if isinstance(state, dict) else None
        answered = str(screen)
        if (state or {}).get("answerer", {}) and state["answerer"].get("required"):
            answered = "answerer"
            status, state = booth.call("POST", f"{s}/answerer", {"answerer": "parent", "reason": "start"})
        elif screen == "consent":
            scopes = ["health_data_processing", "ai_processing_cross_border"]
            body = {
                "terms_version": "kvkk-aydinlatma-v1",
                "scopes": scopes,
                "text_sha256": dict.fromkeys(scopes, TEXT_HASH),
            }
            status, state = booth.call("POST", f"{s}/consent", body)
        elif screen == "narrative":
            told = bool(state.get("narrative_turns")) or "narrative" in refused
            body = (
                {"done": True, "source": "typed"}
                if told
                else {"text": complaint, "source": "typed", "stt_run_id": None}
            )
            refused.add("narrative")
            answered = "narrative_done" if told else "narrative"
            status, state = booth.call("POST", f"{s}/narrative", body)
        elif screen == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"}
                for f in state.get("pending_confirmations") or []
            ]
            status, state = booth.call("POST", f"{s}/confirmations", {"decisions": decisions})
        elif screen in ("question", "red_core") and isinstance(state.get("question"), dict):
            q = state["question"]
            skip = q["item_id"] in refused
            body = answer(booth, s, q, skip) if answer is not None else answer_for(q, skip)
            status, after = booth.call("POST", f"{s}/answers", body)
            if status == 422 and q["item_id"] not in refused:
                refused.add(q["item_id"])
                status, after = 200, state
            state = after
        elif screen == "story":
            return sid, _story(booth, s, seen)
        elif screen == "research":
            status, state = booth.call("POST", f"{s}/research", {"consent": False})
        elif screen == "done":
            status, _ = booth.call("GET", f"{s}/done")
            return sid, "done" if status == 200 else f"done:{status}"
        else:
            answered = "state"
            status, state = booth.call("GET", f"{s}/state")
        if status not in (200, 201):
            return sid, f"{screen}:{_code(state)}"
        seen(answered, state)
    return sid, "too_many_steps"


def _story(booth: Booth, s: str, seen: Observe) -> str:
    deadline = time.monotonic() + STORY_WAIT_S
    while True:
        status, story = booth.call("GET", f"{s}/story")
        if status == 200 and isinstance(story, dict):
            break
        if _code(story) != "story_not_ready" or time.monotonic() > deadline:
            return f"story:{_code(story)}"
        time.sleep(1.0)
        booth.spent_s += 1.0  # the patient waits through the pause too
    seen("story", story)
    if any(not x.get("fact_ids") for x in story.get("sentences") or []):
        return "story:uncited_sentence"
    status, state = booth.call(
        "POST", f"{s}/story/decision", {"decision": "approved", "story_sha256": story["story_sha256"]}
    )
    if status != 200 or not isinstance(state, dict):
        return f"decision:{_code(state)}"
    seen("story_decision", state)
    if state.get("screen") == "research":
        status, state = booth.call("POST", f"{s}/research", {"consent": False})
        seen("research", state)
    status, _ = booth.call("GET", f"{s}/done")
    return "done" if status == 200 else f"done:{status}"


def _reachable(url: str, want: set[int]) -> str:
    answer = health._get(url, 5.0)  # noqa: SLF001 - the same no-proxy, loopback-safe GET as health
    if answer is None:
        return "unreachable"
    return "ok" if answer[0] in want else f"http_{answer[0]}"


RowCheck = Callable[[str], tuple[bool, str]]


def run(cfg: Bootstrap, identities: dict[str, dict[str, Any]], row_check: RowCheck) -> list[Row]:
    """Every row of the table, in order."""
    rows = [
        Row(f"health {c['name']}", c["status"] != "fail" or not c["required"], c["code"])
        for c in health.collect(cfg)["checks"]
    ]
    booth_url = f"{cfg.scheme}://127.0.0.1:{cfg.booth_port}"
    admin_url = f"{cfg.scheme}://127.0.0.1:{cfg.admin_port}"
    for name, url, want in (
        ("booth panel", booth_url + "/", {200}),
        ("booth settings", booth_url + "/api/v1/booth/presentation", {200}),
        ("admin panel", admin_url + "/", {200}),
        ("admin sign-in", admin_url + "/admin/v1/auth/session", {401}),
    ):
        code = _reachable(url, want)
        rows.append(Row(name, code == "ok", code))
    if not identities:
        rows.append(Row("interview", False, "no_identities"))
    for label, who in identities.items():
        sid, code = interview(Booth(booth_url), str(who.get("tc") or ""))
        rows.append(Row(f"interview {label}", code == "done", code))
        if sid is not None and code == "done":
            ok, detail = row_check(sid)
            rows.append(Row(f"row {label}", ok, detail))
    return rows


def api_row_check(argv_for: Callable[[list[str]], list[str]], env: dict[str, str]) -> RowCheck:
    """The api's own check of a written row (``onvizit-admin previsit check``), the panel's checks."""

    def check(session_id: str) -> tuple[bool, str]:
        done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module, a uuid from the api
            argv_for(["previsit", "check", "--session-id", session_id]),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            report = json.loads(done.stdout)
        except ValueError:
            return False, "check_failed"
        bad = [c["check"] for c in report.get("checks", []) if not c.get("ok")]
        if report.get("status") != "filled":
            return False, f"status_{report.get('status')}"
        return (not bad and done.returncode == 0), ("schema_valid" if not bad else "bad:" + ",".join(bad))

    return check


def db_identities(
    argv_for: Callable[[list[str]], list[str]], env: dict[str, str]
) -> dict[str, dict[str, Any]]:
    """The admin panel's acceptance test patients (``onvizit-admin acceptance identities``). Raises
    ValueError when the tool fails; its output is parsed, never printed."""
    done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module and fixed arguments
        argv_for(["acceptance", "identities"]), env=env, capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise ValueError("identities: the admin tool could not read the test patients")
    return _checked(json.loads(done.stdout or "{}"))


def load_identities(path: Path) -> dict[str, dict[str, Any]]:
    return _checked(json.loads(path.read_text(encoding="utf-8")))


def _checked(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict) or not all(
        isinstance(v, dict) and str(v.get("tc", "")).isdigit() for v in raw.values()
    ):
        raise ValueError('identities: {"<label>": {"tc": "<11 digits>"}}')
    return raw


def eval_code(run: dict[str, Any]) -> str:
    """The row code of one lane run (``--evals``): ``within_thresholds`` or the metrics out of bounds."""
    bad = [m["metric"] for m in run["metrics"] if not m["passed"]]
    return "within_thresholds" if not bad else "below:" + ",".join(bad)


def table(rows: list[Row]) -> str:
    width = max(len(r.name) for r in rows)
    lines = [f"{'PASS' if r.ok else 'FAIL'}  {r.name:<{width}}  {r.code}" for r in rows]
    passed = sum(r.ok for r in rows)
    lines.append(f"acceptance: {'PASS' if passed == len(rows) else 'FAIL'} ({passed}/{len(rows)})")
    return "\n".join(lines) + "\n"


def main_output(rows: list[Row]) -> int:
    sys.stdout.write(table(rows))
    return 0 if all(r.ok for r in rows) else 1
