"""Chaos drill of a test pod (issue 15): the model lane, then speech-to-text, made unreachable through the
admin panel's settings; the booth must go on (questions in the static order; typing) and the panel's
telemetry must show the outage. The settings are put back at the end, whatever happens.

    /opt/onvizit/current/venv/bin/python scripts/ops/chaos_drill.py \\
        --booth-url https://127.0.0.1:8443 --admin-url https://127.0.0.1:8444 \\
        --admin-user drill-1 --admin-password-file /root/drill/pw --totp-secret-file /root/drill/totp \\
        --identities /root/drill-ids.json --json-out /root/chaos.json

1. baseline: the settings it will change are read and kept; one synthetic visit;
2. model down: ``model.base_url`` → ``--dead-url`` (nothing listens there); after ``--settle`` seconds (the
   speech and model service reads the settings every 15 s) one synthetic visit must reach "done", every
   answer within ``--max-answer-ms``, and the telemetry must show the model endpoint down;
3. STT down: ``stt.adapter`` ``http`` and ``stt.url`` → the dead address; a visit with voice consent opens
   the booth's speech socket and sends one second of a synthetic tone (no voice): the booth must answer
   with an error (the kiosk then offers typing), a typed visit must still reach "done", and the telemetry
   must show the STT endpoint down;
4. the settings go back to their kept values; after the settle time one more visit must reach "done".

The lanes' burn (``/admin/v1/telemetry/slo``, ``onvizitctl slo``) is read before and after and shown. Refused
on a pod not in the commissioning phase (``onvizitctl config check``) unless ``--force``. Synthetic text
only (the acceptance answers); identities are the admin panel's test patients. Exit 0 when every check
passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import math
import ssl
import struct
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import podclient  # noqa: E402

KEYS = ("model.base_url", "stt.adapter", "stt.url")
STT_PATH = "/v1/audio/transcriptions"
VOICE_SCOPES = ("health_data_processing", "ai_processing_cross_border", "voice_recording")
ANSWERS = "POST /api/v1/sessions/{id}/answers"


@dataclass
class Check:
    name: str
    ok: bool
    detail: str


def tone(seconds: float = 1.0, rate: int = 16000, hz: float = 440.0, frame_ms: int = 100) -> list[bytes]:
    """A synthetic sine tone as PCM16 frames (loud enough for the booth's speech gate), then as much
    silence: what a microphone would send, without any voice."""
    n = int(seconds * rate)
    samples = [int(8000 * math.sin(2 * math.pi * hz * i / rate)) for i in range(n)] + [0] * n
    per = rate * frame_ms // 1000
    return [
        struct.pack(f"<{len(chunk)}h", *chunk)
        for chunk in (samples[i : i + per] for i in range(0, len(samples), per))
    ]


def endpoint(telemetry: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((e for e in telemetry.get("endpoints", []) if e.get("endpoint") == name), None)


def outage_shown(before: dict[str, Any] | None, after: dict[str, Any] | None) -> tuple[bool, str]:
    """The endpoint is down, with an error code newer than before the outage."""
    if after is None:
        return False, "no telemetry row"
    newer = after.get("last_error_at") and after.get("last_error_at") != (before or {}).get("last_error_at")
    state, code = after.get("state"), after.get("last_error_code")
    detail = f"state {state}, last error {code}, calls 1 h {after.get('calls_1h')}"
    return bool(after.get("state") == "down" and newer), detail


def slo_bad(doc: dict[str, Any] | None, name: str) -> int:
    for s in (doc or {}).get("slos", []):
        if s["name"] == name:
            return int(s["windows"][0]["bad"])
    return 0


def slo_line(doc: dict[str, Any] | None) -> str:
    if not doc:
        return "unavailable"
    parts = [
        f"{s['name']} {s['status']} (1h {s['windows'][0]['bad']}/{s['windows'][0]['calls']})"
        for s in doc["slos"]
    ]
    return f"{doc['status']}: " + ", ".join(parts)


class Drill:
    def __init__(
        self, args: argparse.Namespace, admin: podclient.Admin, identities: list[tuple[str, str]]
    ) -> None:
        self.args, self.admin, self.identities = args, admin, identities
        self.checks: list[Check] = []
        self.visits: dict[str, dict[str, Any]] = {}
        self.sleep = time.sleep

    def check(self, name: str, ok: bool, detail: str) -> bool:
        self.checks.append(Check(name, ok, detail))
        sys.stdout.write(f"  {'ok  ' if ok else 'FAIL'} {name}: {detail}\n")
        return ok

    def settle(self) -> None:
        self.sleep(self.args.settle)

    def telemetry(self) -> dict[str, Any]:
        try:
            return self.admin.telemetry()
        except podclient.AdminError:
            return {}

    def slo(self) -> dict[str, Any] | None:
        try:
            return dict(self.admin.request("GET", "/telemetry/slo"))
        except podclient.AdminError:
            return None  # a release without the burn page

    def visit(
        self, name: str, *, scopes: tuple[str, ...] = VOICE_SCOPES[:2], stt: bool = False
    ) -> podclient.Visit:
        """One synthetic visit; with ``stt``, first the speech socket of a session at its first question."""
        tc = self.identities[0][1]
        stt_result: dict[str, Any] | None = None

        async def go() -> tuple[podclient.Visit, podclient.Recorder]:
            nonlocal stt_result
            rec = podclient.Recorder()
            async with podclient.client(
                self.args.booth_url, ca=self.args.ca, timeout=self.args.timeout
            ) as http:
                booth = podclient.Booth(http, rec)
                if stt:
                    first = await podclient.interview(booth, tc, scopes=VOICE_SCOPES, stop_after_questions=0)
                    stt_result = await speak(
                        self.args.booth_url, first.session_id, http.cookies, self.args.ca
                    )
                return await podclient.interview(booth, tc, scopes=scopes), rec

        started = time.monotonic()
        v, rec = asyncio.run(go())
        answers = next((r for r in rec.report() if r["route"] == ANSWERS), None)
        self.visits[name] = {
            "code": v.code,
            "questions": len(v.asked),
            "seconds": round(time.monotonic() - started, 1),
            "answers_p95_ms": answers["p95_ms"] if answers else None,
            "answers_max_ms": answers["max_ms"] if answers else None,
            "errors": sum(r["errors"] for r in rec.report()),
            "stt": stt_result,
        }
        return v

    def visit_check(self, name: str, v: podclient.Visit) -> None:
        info = self.visits[name]
        self.check(
            f"{name}: visit done",
            v.code == "done",
            f"{v.code}, {info['questions']} questions in {info['seconds']} s",
        )
        slow = info["answers_max_ms"]
        self.check(
            f"{name}: answers in time",
            slow is not None and slow <= self.args.max_answer_ms,
            f"p95 {info['answers_p95_ms']} ms, max {slow} ms (limit {self.args.max_answer_ms:g})",
        )

    def run(self) -> None:
        kept = self.admin.settings()[1]
        self.original = {k: kept[k] for k in KEYS}
        dead = self.args.dead_url.rstrip("/")
        slo_before = self.slo()
        sys.stdout.write(f"chaos drill; burn before: {slo_line(slo_before)}\n")
        try:
            self.visit_check("baseline", self.visit("baseline"))

            before = endpoint(self.telemetry(), "model")
            self.admin.put_setting("model.base_url", dead)
            self.settle()
            self.visit_check("model down", self.visit("model down"))
            self.check("model down: telemetry", *outage_shown(before, endpoint(self.telemetry(), "model")))
            self.admin.put_setting("model.base_url", self.original["model.base_url"])

            before = endpoint(self.telemetry(), "stt")
            self.admin.put_setting("stt.adapter", "http")
            self.admin.put_setting("stt.url", dead + STT_PATH)
            self.settle()
            v = self.visit("stt down", stt=True)
            said = self.visits["stt down"]["stt"] or {}
            self.check(
                "stt down: booth told the kiosk",
                bool(said.get("error")) and not said.get("finals"),
                f"error {said.get('error')}, transcripts {said.get('finals', 0)}, "
                f"socket closed {said.get('close')}",
            )
            self.visit_check("stt down", v)
            self.check("stt down: telemetry", *outage_shown(before, endpoint(self.telemetry(), "stt")))
        finally:
            self.restore()
        self.settle()
        self.visit_check("restored", self.visit("restored"))
        self.slo_after = self.slo()
        self.slo_before = slo_before
        sys.stdout.write(f"burn after: {slo_line(self.slo_after)}\n")

    def restore(self) -> None:
        for key in ("stt.url", "stt.adapter", "model.base_url"):
            self.admin.put_setting(key, self.original[key])
        now = self.admin.settings()[1]
        back = all(now[k] == self.original[k] for k in KEYS)
        self.check(
            "settings restored",
            back,
            ", ".join(f"{k} {'kept' if now[k] == self.original[k] else 'DIFFERS'}" for k in KEYS),
        )


async def speak(
    booth_url: str, session_id: str | None, cookies: Any, ca: Path | None, timeout: float = 30.0
) -> dict[str, Any]:
    """Opens ``/api/v1/sessions/{id}/stt`` with the session's booth cookie, sends the tone and ``end``, and
    reports what came back: the first error code, the number of final transcripts, the close code."""
    from websockets.asyncio.client import connect
    from websockets.exceptions import ConnectionClosed, InvalidStatus

    if not session_id:
        return {"error": None, "finals": 0, "close": "no_session"}
    parts = urlsplit(booth_url)
    url = f"{'wss' if parts.scheme == 'https' else 'ws'}://{parts.netloc}/api/v1/sessions/{session_id}/stt"
    context = None
    if parts.scheme == "https":
        context = ssl.create_default_context(cafile=str(ca) if ca else None)
        if ca is None and podclient.is_loopback(parts.hostname or ""):
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    cookie = "; ".join(f"{k}={v}" for k, v in cookies.items())
    out: dict[str, Any] = {"error": None, "finals": 0, "close": None}
    try:
        async with asyncio.timeout(timeout):
            async with connect(
                url, ssl=context, additional_headers={"Cookie": cookie, "Origin": booth_url}, proxy=None
            ) as ws:
                for frame in tone():
                    await ws.send(frame)
                await ws.send(json.dumps({"type": "end"}))
                with contextlib.suppress(ConnectionClosed):  # the booth closes after its error
                    async for message in ws:
                        if isinstance(message, bytes):
                            continue
                        event = json.loads(message)
                        if event.get("type") == "error" and out["error"] is None:
                            out["error"] = event.get("code") or "error"
                        elif event.get("type") == "final":
                            out["finals"] += 1
                out["close"] = ws.close_code
    except InvalidStatus as exc:
        out["close"] = f"http_{exc.response.status_code}"
    except (OSError, TimeoutError) as exc:
        out["close"] = type(exc).__name__
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="chaos_drill.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--booth-url", required=True)
    parser.add_argument("--admin-url", required=True)
    parser.add_argument(
        "--admin-user", required=True, help="a drill account's work alias (platform_operator)"
    )
    parser.add_argument("--admin-password-file", type=Path, help="owner-only; else a prompt")
    parser.add_argument("--totp-secret-file", type=Path, help="owner-only; else the code is typed")
    parser.add_argument("--identities", type=Path, required=True, help="the test patients' file (owner-only)")
    parser.add_argument("--dead-url", default="http://127.0.0.1:9", help="an address where nothing listens")
    parser.add_argument(
        "--settle", type=float, default=20.0, help="seconds for a setting to reach the service"
    )
    parser.add_argument(
        "--max-answer-ms", type=float, default=2000.0, help="slowest answer allowed in an outage"
    )
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--ca", type=Path, help="the pod's certificate, for a URL that is not loopback")
    parser.add_argument("--ctl", default="/opt/onvizit/bin/onvizitctl")
    parser.add_argument("--force", action="store_true", help="run although the pod is not commissioning")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args(argv)
    phase = podclient.refuse_production(args.ctl, args.force)
    identities = podclient.load_identities(args.identities)
    admin = podclient.Admin.open(args.admin_url, ca=args.ca)
    podclient.sign_in(admin, args.admin_user, args.admin_password_file, args.totp_secret_file)
    drill = Drill(args, admin, identities)
    try:
        drill.run()
    except podclient.AdminError as exc:
        drill.check("admin panel", False, str(exc))
    ok = all(c.ok for c in drill.checks)
    report = {
        "schema": "onvizit.chaos_drill/1",
        "phase": phase,
        "passed": ok,
        "checks": [c.__dict__ for c in drill.checks],
        "visits": drill.visits,
        "slo_before": getattr(drill, "slo_before", None),
        "slo_after": getattr(drill, "slo_after", None),
    }
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(
        f"chaos drill: {'PASS' if ok else 'FAIL'} ({sum(c.ok for c in drill.checks)}/{len(drill.checks)})\n"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
