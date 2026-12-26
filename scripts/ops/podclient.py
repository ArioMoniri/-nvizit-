"""What the hardening drills share (issue 15): the pod's two panels as a kiosk and an admin call them.

- :class:`Recorder` keeps the length and outcome of every call by route (``POST /sessions/{id}/answers``)
  and reports p50/p95/p99 and the error count per route; nothing of a request or answer is kept.
- :class:`Booth` is the booth panel over ``httpx`` (async): one booth cookie per virtual kiosk, an
  optional kiosk device token, an optional loopback source address (the pod's lookup limit counts per
  kiosk address, so virtual kiosks on one machine each use their own ``127.0.0.x``).
- :func:`interview` is one synthetic visit, T.C. number to "done", the way ``onvizitctl acceptance``
  drives it, with the same fixed, plain answers (``onvizit_ctl.acceptance``).
- :class:`Admin` signs in to the admin panel (password and the one-time code; the code is made from the
  account's authenticator secret when a file holds it) and reads or changes runtime settings.
- :func:`pod_phase` asks ``onvizitctl config check`` which phase the pod runs in; the drills refuse a pod
  in the production phase unless ``--force``.

Secrets are never arguments: a password, an authenticator secret and a device token are read from
owner-only files (or a prompt). Standard library and ``httpx`` only, which the bundle's Python carries:
run the drills with ``/opt/onvizit/current/venv/bin/python``.
"""

from __future__ import annotations

import asyncio
import base64
import getpass
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import struct
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from onvizit_ctl import acceptance

STORY_WAIT_S = 120.0
MAX_STEPS = acceptance.MAX_STEPS
_ID_SEGMENT = re.compile(r"^[0-9a-f-]{16,}$|\d")


def route_of(method: str, path: str) -> str:
    """``POST /sessions/{id}/answers``: the method and the path with every id-like segment folded."""
    parts = [
        ("{id}" if _ID_SEGMENT.search(p) and not re.fullmatch(r"v\d", p) else p) for p in path.split("/")
    ]
    return f"{method} {'/'.join(parts)}"


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (``q`` in 0..1) of ``values``; ``None`` when there are none."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


@dataclass
class Recorder:
    """Per-route call lengths (ms) and outcomes. ``status`` 0 means no answer (refused, timed out). An
    ``expected`` refusal (the story not written yet, an answer the booth asks to skip) is not an error."""

    ms: dict[str, list[float]] = field(default_factory=dict)
    errors: dict[str, dict[str, int]] = field(default_factory=dict)
    expected: dict[str, int] = field(default_factory=dict)

    def add(self, route: str, status: int, ms: float, expected: bool = False) -> None:
        self.ms.setdefault(route, []).append(ms)
        if expected:
            self.expected[route] = self.expected.get(route, 0) + 1
        elif status == 0 or status >= 400:
            bucket = self.errors.setdefault(route, {})
            bucket[str(status)] = bucket.get(str(status), 0) + 1

    def report(self) -> list[dict[str, Any]]:
        rows = []
        for route in sorted(self.ms):
            values = self.ms[route]
            errors = self.errors.get(route, {})
            rows.append(
                {
                    "route": route,
                    "calls": len(values),
                    "errors": sum(errors.values()),
                    "error_codes": dict(sorted(errors.items())),
                    "expected_refusals": self.expected.get(route, 0),
                    "p50_ms": _round(percentile(values, 0.50)),
                    "p95_ms": _round(percentile(values, 0.95)),
                    "p99_ms": _round(percentile(values, 0.99)),
                    "max_ms": _round(max(values)),
                }
            )
        return rows


def _round(v: float | None) -> int | None:
    return None if v is None else round(v)


def table(rows: list[dict[str, Any]]) -> str:
    """The per-route report as a fixed-width table."""
    if not rows:
        return "(no calls)\n"
    width = max(len(r["route"]) for r in rows)
    head = f"{'route':<{width}}  {'calls':>6} {'errors':>6} {'p50':>7} {'p95':>7} {'p99':>7} {'max':>7}"
    lines = [head]
    for r in rows:
        cells = [_ms(r[k]) for k in ("p50_ms", "p95_ms", "p99_ms", "max_ms")]
        lines.append(f"{r['route']:<{width}}  {r['calls']:>6} {r['errors']:>6} " + " ".join(cells))
    return "\n".join(lines) + "\n"


def _ms(v: int | None) -> str:
    return f"{'-' if v is None else v:>7}"


# --- the booth panel ------------------------------------------------------------------------------------


def client(base: str, *, local_address: str | None = None, timeout: float = 30.0, ca: Path | None = None):
    """An ``httpx`` client for one of the pod's panels: no proxy from the environment, the pod's own
    certificate (``ca``) or none checked on a loopback address (it names the machine's addresses)."""
    host = urlsplit(base).hostname or ""
    verify: Any = str(ca) if ca else not is_loopback(host)
    transport = httpx.AsyncHTTPTransport(verify=verify, local_address=local_address, retries=0)
    return httpx.AsyncClient(base_url=base, transport=transport, timeout=timeout, trust_env=False)


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass
class Booth:
    """One virtual kiosk: the booth cookie its client keeps, its device token, its recorder."""

    http: Any
    recorder: Recorder
    device_token: str | None = None
    clock: Callable[[], float] = time.monotonic

    async def call(
        self, method: str, path: str, body: Any = None, expected: tuple[int, ...] = ()
    ) -> tuple[int, Any]:
        headers = {"Accept": "application/json"}
        if self.device_token:
            headers["X-Onvizit-Device"] = self.device_token
        started = self.clock()
        try:
            res = await self.http.request(method, "/api/v1" + path, json=body, headers=headers)
            status = res.status_code
            try:
                data = res.json() if res.content else None
            except ValueError:
                data = None
        except httpx.HTTPError:
            status, data = 0, None
        ms = (self.clock() - started) * 1000
        self.recorder.add(route_of(method, "/api/v1" + path), status, ms, expected=status in expected)
        return status, data


def code_of(body: Any) -> str:
    error = body.get("error") if isinstance(body, dict) else None
    return str(error.get("code")) if isinstance(error, dict) else "no_body"


@dataclass
class Visit:
    """How one synthetic visit ended: ``code`` ``done`` or where it stopped; the question items it was
    asked, in order (item ids of the signed packs, nothing a patient said)."""

    session_id: str | None
    code: str
    asked: list[str] = field(default_factory=list)
    steps: int = 0


async def interview(
    booth: Booth,
    tc: str,
    *,
    think_s: float = 0.0,
    scopes: tuple[str, ...] = ("health_data_processing", "ai_processing_cross_border"),
    stop_after_questions: int | None = None,
    sleep: Callable[[float], Any] = asyncio.sleep,
) -> Visit:
    """One visit from the T.C. number to "done" (or ``stop_after_questions`` answers), answered with
    :func:`onvizit_ctl.acceptance.answer_for`. ``think_s`` is the pause before each answer."""
    status, found = await booth.call("POST", "/booth/lookup", {"tc": tc})
    if status != 200 or not isinstance(found, dict) or not found.get("appointments"):
        return Visit(None, f"lookup:{status}:{code_of(found)}")
    start = {
        "lookup_id": found["lookup_id"],
        "choice_id": found["appointments"][0]["choice_id"],
        "confirmed": True,
        "on_existing": "restart",
        "language": "tr",
        "mode": "typed",
    }
    status, started = await booth.call("POST", "/booth/sessions", start)
    if status in (200, 201) and isinstance(started, dict) and started.get("resumed"):
        return Visit(None, acceptance.RESUMED_OPEN_VISIT)  # never a visit it did not start (12-24 review)
    if status != 201 or not isinstance(started, dict):
        return Visit(None, f"start:{status}:{code_of(started)}")
    visit = Visit(str(started["session_id"]), "too_many_steps")
    state: Any = started.get("state")
    refused: set[str] = set()
    s = f"/sessions/{visit.session_id}"
    for visit.steps in range(1, MAX_STEPS + 1):
        screen = state.get("screen") if isinstance(state, dict) else None
        if isinstance(state, dict) and (state.get("answerer") or {}).get("required"):
            status, state = await booth.call(
                "POST", f"{s}/answerer", {"answerer": "parent", "reason": "start"}
            )
        elif screen == "consent":
            # The texts the booth shows, by sha256: the only hashes the api records a consent against.
            status, shown = await booth.call("GET", "/booth/consent-texts?lang=tr")
            texts = shown.get("text_sha256") if status == 200 and isinstance(shown, dict) else None
            if not isinstance(texts, dict) or any(not isinstance(texts.get(x), str) for x in scopes):
                visit.code = f"consent:texts:{status}"
                return visit
            body = {
                "terms_version": shown["terms_version"],
                "scopes": list(scopes),
                "text_sha256": {x: texts[x] for x in scopes},
            }
            status, state = await booth.call("POST", f"{s}/consent", body)
        elif screen == "narrative":
            told = bool(state.get("narrative_turns")) or "narrative" in refused
            body = (
                {"done": True, "source": "typed"}
                if told
                else {"text": acceptance.COMPLAINT, "source": "typed", "stt_run_id": None}
            )
            refused.add("narrative")
            status, state = await booth.call("POST", f"{s}/narrative", body)
        elif screen == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"}
                for f in state.get("pending_confirmations") or []
            ]
            status, state = await booth.call("POST", f"{s}/confirmations", {"decisions": decisions})
        elif screen in ("question", "red_core") and isinstance(state.get("question"), dict):
            q = state["question"]
            if stop_after_questions is not None and len(visit.asked) >= stop_after_questions:
                visit.code = "stopped"
                return visit
            if not visit.asked or visit.asked[-1] != q["item_id"]:
                visit.asked.append(q["item_id"])
            if think_s:
                await sleep(think_s)
            skip = q["item_id"] in refused
            status, after = await booth.call(
                "POST", f"{s}/answers", acceptance.answer_for(q, skip), expected=() if skip else (422,)
            )
            if status == 422 and q["item_id"] not in refused:
                refused.add(q["item_id"])
                status, after = 200, state
            state = after
        elif screen == "story":
            visit.code = await _story(booth, s, sleep)
            return visit
        elif screen == "research":
            status, state = await booth.call("POST", f"{s}/research", {"consent": False})
        elif screen == "done":
            status, _ = await booth.call("GET", f"{s}/done")
            visit.code = "done" if status == 200 else f"done:{status}"
            return visit
        else:
            status, state = await booth.call("GET", f"{s}/state")
        if status not in (200, 201):
            visit.code = f"{screen}:{status}:{code_of(state)}"
            return visit
    return visit


async def _story(booth: Booth, s: str, sleep: Callable[[float], Any]) -> str:
    deadline = booth.clock() + STORY_WAIT_S
    while True:
        status, story = await booth.call("GET", f"{s}/story", expected=(409,))
        if status == 200 and isinstance(story, dict):
            break
        if code_of(story) != "story_not_ready" or booth.clock() > deadline:
            return f"story:{status}:{code_of(story)}"
        await sleep(1.0)
    decision = {"decision": "approved", "story_sha256": story.get("story_sha256")}
    status, state = await booth.call("POST", f"{s}/story/decision", decision)
    if status != 200 or not isinstance(state, dict):
        return f"decision:{status}:{code_of(state)}"
    if state.get("screen") == "research":
        await booth.call("POST", f"{s}/research", {"consent": False})
    status, _ = await booth.call("GET", f"{s}/done")
    return "done" if status == 200 else f"done:{status}"


# --- the admin panel ------------------------------------------------------------------------------------


def totp(secret_b32: str, at: float | None = None, step: int = 30, digits: int = 6) -> str:
    """RFC 6238 code (SHA-1, 6 digits, 30 s), what the panel's authenticator setup asks for."""
    key = base64.b32decode(secret_b32.strip().replace(" ", "").upper() + "=" * (-len(secret_b32.strip()) % 8))
    counter = int((time.time() if at is None else at) // step)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**digits).zfill(digits)


def read_secret(path: Path | None, prompt: str) -> str:
    """A secret from an owner-only file (refused when others can read it), else from a prompt."""
    if path is None:
        return getpass.getpass(prompt)
    if path.stat().st_mode & 0o077:
        raise SystemExit(f"{path}: others can read it; chmod 600 first")
    return path.read_text(encoding="utf-8").strip()


class AdminError(RuntimeError):
    def __init__(self, status: int, code: str) -> None:
        super().__init__(f"admin panel answered {status} {code}")
        self.status, self.code = status, code


@dataclass
class Admin:
    """A signed-in admin session (sync ``httpx``): the session cookie, the CSRF token, the Origin."""

    http: Any
    origin: str
    csrf: str = ""

    @classmethod
    def open(cls, base: str, *, timeout: float = 30.0, ca: Path | None = None) -> Admin:
        host = urlsplit(base).hostname or ""
        verify: Any = str(ca) if ca else not is_loopback(host)
        http = httpx.Client(base_url=base, verify=verify, timeout=timeout, trust_env=False)
        return cls(http, base.rstrip("/"))

    def request(self, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None) -> Any:
        sent = {"Accept": "application/json", "Origin": self.origin, **(headers or {})}
        if self.csrf and method not in ("GET", "HEAD"):
            sent["X-CSRF"] = self.csrf
        res = self.http.request(method, "/admin/v1" + path, json=body, headers=sent)
        data = res.json() if res.content and "json" in res.headers.get("content-type", "") else None
        if res.status_code >= 400:
            raise AdminError(res.status_code, code_of(data))
        return data

    def login(self, username: str, password: str, code: str | None) -> str:
        data = self.request("POST", "/auth/login", {"username": username, "password": password, "code": code})
        self.csrf = data["csrf_token"]
        return str(data["status"])

    def enrol(self, new_password: str) -> str:
        """First login with a one-time password: a new password and an authenticator secret (returned,
        base32), confirmed with a code made from it."""
        secret = self.request("POST", "/auth/first-login/begin")["totp_secret"]
        data = self.request(
            "POST", "/auth/first-login/complete", {"new_password": new_password, "code": totp(secret)}
        )
        self.csrf = data["csrf_token"]
        return str(secret)

    def settings(self) -> tuple[int, dict[str, Any]]:
        doc = self.request("GET", "/settings")
        return int(doc["version"]), dict(doc["values"])

    def put_setting(self, key: str, value: Any) -> int:
        version, values = self.settings()
        if values.get(key) == value:
            return version
        doc = self.request("PUT", f"/settings/{key}", {"value": value}, headers={"If-Match": str(version)})
        return int(doc["version"])

    def telemetry(self) -> dict[str, Any]:
        return dict(self.request("GET", "/telemetry/endpoints"))


def sign_in(
    admin: Admin,
    username: str,
    password_file: Path | None,
    totp_file: Path | None,
    sleep: Callable[[float], Any] = time.sleep,
) -> None:
    """Signs in with the password and a code: made from the secret in ``totp_file``, else typed. A code is
    taken once: a refused one made from the file is retried once with the next 30-second code."""
    password = read_secret(password_file, f"Password of {username}: ")
    secret = read_secret(totp_file, "") if totp_file else None
    code = totp(secret) if secret else input("Code from the authenticator app: ").strip()
    try:
        status = admin.login(username, password, code)
    except AdminError as exc:
        if exc.status != 401 or not secret:
            raise
        sleep(30 - time.time() % 30 + 1)
        status = admin.login(username, password, totp(secret))
    if status != "ok":
        raise SystemExit("the account must finish its first login first (podclient.py enrol)")


# --- the pod itself -------------------------------------------------------------------------------------


def pod_phase(ctl: str, run: Callable[..., Any] = subprocess.run) -> str | None:
    """``commissioning`` or ``production`` from ``onvizitctl config check``; ``None`` when it cannot tell."""
    try:
        done = run([ctl, "config", "check"], capture_output=True, text=True, timeout=60, check=False)
    except OSError:
        return None
    found = re.search(r"config: ok \((\w+)\)", done.stdout or "")
    return found.group(1) if found else None


def refuse_production(ctl: str, force: bool, run: Callable[..., Any] = subprocess.run) -> str:
    """The drills run on a test pod: one in the commissioning phase. Anything else needs ``--force``."""
    phase = pod_phase(ctl, run)
    if phase != "commissioning" and not force:
        raise SystemExit(
            f"refused: the pod's phase is {phase or 'unknown'} (from `{ctl} config check`); the drills run "
            "on a pod in the commissioning phase. --force runs them anyway."
        )
    return phase or "unknown"


def load_identities(path: Path) -> list[tuple[str, str]]:
    """``{"<label>": {"tc": "<11 digits>"}}`` (the ``onvizitctl acceptance --identities`` file): the
    admin panel's test patients. Labels in order; the numbers are never printed."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        raise SystemExit('identities: {"<label>": {"tc": "<11 digits>"}, ...}')
    out = []
    for label, who in raw.items():
        tc = str((who or {}).get("tc", "")) if isinstance(who, dict) else ""
        if not (tc.isdigit() and len(tc) == 11):
            raise SystemExit(f"identities: {label}: tc must be 11 digits")
        out.append((str(label), tc))
    return out


def main(argv: list[str] | None = None) -> int:
    """``podclient.py enrol``: the first login of a drill account (a work alias made with ``onvizitctl
    admin create``), writing its new password and authenticator secret to two owner-only files."""
    import argparse

    parser = argparse.ArgumentParser(prog="podclient.py", description=main.__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("enrol")
    p.add_argument("--admin-url", required=True)
    p.add_argument("--username", required=True)
    p.add_argument("--one-time-password-file", type=Path)
    p.add_argument("--new-password-file", type=Path, required=True, help="read if it exists, else written")
    p.add_argument("--totp-secret-file", type=Path, required=True, help="written, owner-only")
    p.add_argument(
        "--ca", type=Path, help="the pod's certificate (etc/tls/server.crt) for a non-loopback URL"
    )
    args = parser.parse_args(argv)
    admin = Admin.open(args.admin_url, ca=args.ca)
    once = read_secret(args.one_time_password_file, "One-time password: ")
    if args.new_password_file.exists():
        new = read_secret(args.new_password_file, "")
    else:
        new = secrets.token_urlsafe(24)
        _write_private(args.new_password_file, new)
    if admin.login(args.username, once, None) == "ok":
        raise SystemExit("this account has finished its first login already")
    _write_private(args.totp_secret_file, admin.enrol(new))
    print(f"enrolled {args.username}: password and authenticator secret written (owner-only)")
    return 0


def _write_private(path: Path, text: str) -> None:
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    path.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
