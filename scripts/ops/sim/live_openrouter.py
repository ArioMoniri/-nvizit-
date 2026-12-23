"""Live-model sim harness (r31): the booth driven end to end against a real model.

Runs in one container, from the repository root, after ``uv sync --all-packages --all-extras``::

    ONVIZIT_TEST_PG=postgresql://... uv run python scripts/ops/sim/live_openrouter.py run [--config FILE]
        [--out DIR] [--only ID,ID] [--profile pod|simpod] [--port-offset N] [--min-latency-ms MS]
    ... run --estimate-only                       # one visit, then the estimate
    ... run --baseline [--baseline-status 402]    # the model endpoint refuses every call: rules-only
    ... report out/<run>/results.json             # tables.md of a run

``--profile`` picks the api's feature flags (``[profiles]`` of the config): ``pod`` is what the hospital pod
runs, ``simpod`` the cloud sim pod of rounds 25-30. ``--port-offset`` runs a second stack beside the first
(its own ports and database). ``--min-latency-ms`` makes every model call take at least that long (the
hospital endpoint's pace); with ``--baseline`` it is how long each refused call takes.

What it starts (all on loopback, all stopped at the end):

* a recording proxy on ``stack.proxy_port``: the pod's model endpoint (``model.base_url``). It forwards
  ``POST /v1/chat/completions`` to ``model.upstream`` unchanged except for the upstream's routing and usage
  fields (``provider.require_parameters``, ``usage.include``), and records per call: the lane (the
  ``json_schema.name``), the ``response_format`` type, HTTP status, latency, token counts, cost, the
  finish reason and whether the answer fits the schema sent on the wire. Never the text. The first HTTP
  402 (the upstream account has no credit) stops the run: later calls are not sent, later visits not run.
* a lane proxy between the api and the inference service (``stack.lane_proxy_port``): per lane call the
  session id, status, time and the closed fields of the answer (story and note ``mode``, the guards'
  rejection codes, ``template_share``, ``degraded``);
* a fresh database on the server named by ``stack.pg_env``, migrated;
* the inference service (the model lanes; stand-in speech adapters, typed visits) and the api, on-prem
  profile, as ``onvizitctl env`` renders them, plus the flags of ``stack.api_env`` and the profile;
* the model settings set as the admin panel sets them (``onvizit-admin settings set``):
  ``model.base_url`` (the proxy), ``model.api_style`` ``chat_completions``, ``model.name``,
  ``model.json_mode``, ``model.max_parallel``;
* one acceptance test patient per persona (synthetic T.C. numbers with the test prefix), so each visit is a
  booth lookup → consent → story → questions → end check → story read back → done, through the booth API
  client ``onvizitctl acceptance`` uses (``onvizit_ctl.acceptance.Booth``).

The replies come from the persona modules of ``scripts/ops/sim`` (``run.personas_module``); the reading of
each reply follows ``sim_cli.py`` (the patient page's interpret → answer steps).

Budget: ``budget.visits_in_estimate`` visits are run first; their cost × the number of personas is the
estimate. Above ``budget.max_usd`` the run stops and prints the estimate.

The outcome of a visit is the on-prem row's ``red`` and its rule ids (onprem-v1: one boolean, no triage
levels); the row's ``important`` list and the session's own level are kept beside it.

Output (``--out``, default ``scripts/ops/sim/out/<round>-<live|baseline>-<profile>``; git-ignored):
``calls.jsonl`` (one line per model call), ``lane_calls.jsonl`` (one per lane call), ``visits/<persona>.json``
(the transcript), ``inference.log``, ``api.log``, ``results.json`` (per lane and per visit) and ``tables.md``.
The transcripts hold synthetic text only."""

from __future__ import annotations

import argparse
import base64
import contextlib
import datetime as dt
import json
import os
import re
import secrets
import statistics
import subprocess
import sys
import threading
import time
import tomllib
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "packages" / "ctl" / "src"))

from onvizit_ctl.acceptance import TEXT_HASH, Booth  # noqa: E402

#: The six lanes the review reports on, by the inference job names each covers.
LANES = {
    "extraction": {"extraction"},
    "planner": {"planner", "rank_plan"},
    "judge": {"judge"},
    "story": {"story"},
    "note": {"note"},
    "ranker": {"ranker"},
}
MAX_TURNS = 80


def fold(t: str | None) -> str:
    t = (t or "").lower().replace("ı", "i").replace("İ", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))


def now_iso() -> str:
    return dt.datetime.now(dt.UTC).isoformat()


# --------------------------------------------------------------------------------------------- proxy
class Recorder:
    """The proxy's per-call records (numbers and closed words only), appended to ``calls.jsonl``."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.lock = threading.Lock()
        self.calls: list[dict[str, Any]] = []
        self.offline = False
        #: What the offline (baseline) proxy answers: 503 (retried once by the pod) or 402 (not retried).
        self.offline_status = 503
        #: Set by the first HTTP 402 of the upstream (no credit): later visits are not run.
        self.out_of_credit = False

    def add(self, rec: dict[str, Any]) -> None:
        with self.lock:
            self.calls.append(rec)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")

    def cost(self) -> float:
        with self.lock:
            return sum(c.get("cost_usd") or 0.0 for c in self.calls)


def _schema_ok(text: str, schema: dict[str, Any] | None) -> bool | None:
    if schema is None:
        return None
    try:
        import jsonschema
    except ImportError:  # pragma: no cover - the workspace has it
        return None
    m = re.search(r"\{.*\}", text or "", re.S)
    if m is None:
        return False
    try:
        jsonschema.validate(json.loads(m.group(0)), schema)
    except (ValueError, jsonschema.ValidationError, jsonschema.SchemaError):
        return False
    return True


def make_proxy(cfg: dict[str, Any], rec: Recorder) -> ThreadingHTTPServer:
    model = cfg["model"]
    upstream = model["upstream"].rstrip("/") + "/chat/completions"
    client = httpx.Client(timeout=float(model.get("upstream_timeout_s", 120)), trust_env=True)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: Any) -> None:  # no access log (paths only, but keep it quiet)
            return

        def _send(self, status: int, body: bytes) -> None:
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):  # the lane's timeout passed
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        def do_GET(self) -> None:  # the admin probe's model list
            self._send(200, json.dumps({"object": "list", "data": [{"id": model["name"]}]}).encode())

        def do_POST(self) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if not self.path.rstrip("/").endswith("/chat/completions"):
                self._send(404, b'{"error":{"message":"not found"}}')
                return
            try:
                body = json.loads(raw)
            except ValueError:
                self._send(400, b'{"error":{"message":"bad json"}}')
                return
            rf = body.get("response_format") or {}
            js = rf.get("json_schema") or {}
            entry: dict[str, Any] = {
                "at": now_iso(),
                "job": js.get("name"),
                "rf": rf.get("type") or "off",
                "max_tokens": body.get("max_tokens"),
                "messages": len(body.get("messages") or []),
                "chars_in": sum(len(str(m.get("content") or "")) for m in body.get("messages") or []),
            }
            if rec.offline:
                floor = float(model.get("min_latency_ms", 0)) / 1000.0
                if floor > 0:
                    time.sleep(floor)  # a refused call that takes as long as the hospital's answers
                entry.update(status=rec.offline_status, latency_ms=int(floor * 1000), offline=True)
                rec.add(entry)
                self._send(rec.offline_status, b'{"error":{"message":"offline (baseline run)"}}')
                return
            if rec.out_of_credit:
                entry.update(status=402, latency_ms=0, skipped="out_of_credit")
                rec.add(entry)
                self._send(402, b'{"error":{"message":"upstream out of credit: not sent"}}')
                return
            out = dict(body)
            if model.get("require_parameters"):
                out["provider"] = {"require_parameters": True}
            out["usage"] = {"include": True}
            headers = {"Authorization": f"Bearer {model['api_key']}", "Content-Type": "application/json"}
            t0 = time.perf_counter()
            try:
                resp = client.post(upstream, json=out, headers=headers)
                status, data = resp.status_code, resp.content
            except httpx.TimeoutException:
                status, data = 504, b'{"error":{"message":"upstream timeout"}}'
            except httpx.HTTPError as exc:
                status, data = 502, json.dumps({"error": {"message": type(exc).__name__}}).encode()
            floor = float(model.get("min_latency_ms", 0)) / 1000.0
            if floor > 0 and time.perf_counter() - t0 < floor:
                time.sleep(floor - (time.perf_counter() - t0))  # emulate the hospital endpoint's pace
            entry["latency_ms"] = int((time.perf_counter() - t0) * 1000)
            entry["status"] = status
            try:
                parsed = json.loads(data)
            except ValueError:
                parsed = None
            if status == 200 and isinstance(parsed, dict):
                usage = parsed.get("usage") or {}
                choice = (parsed.get("choices") or [{}])[0]
                content = str((choice.get("message") or {}).get("content") or "")
                entry.update(
                    tokens_in=usage.get("prompt_tokens"),
                    tokens_out=usage.get("completion_tokens"),
                    cost_usd=usage.get("cost"),
                    finish=choice.get("finish_reason"),
                    provider=parsed.get("provider"),
                    chars_out=len(content),
                    fenced="```" in content,
                    think="<think>" in content,
                    wire_schema_ok=_schema_ok(content, js.get("schema")) if js else None,
                )
                if entry["cost_usd"] is None:
                    entry["cost_usd"] = (entry["tokens_in"] or 0) * model["price_in_per_mtok"] / 1e6 + (
                        entry["tokens_out"] or 0
                    ) * model["price_out_per_mtok"] / 1e6
            elif isinstance(parsed, dict):
                err = parsed.get("error") or {}
                entry["error"] = str(err.get("code") or "")[:40]
            if status == 402:
                rec.out_of_credit = True  # the upstream account has no credit left: stop the run
            rec.add(entry)
            self._send(status, data)

    server = ThreadingHTTPServer(("127.0.0.1", int(cfg["stack"]["proxy_port"])), Handler)
    server.daemon_threads = True
    return server


#: Response fields of the inference lanes the lane proxy keeps: closed words, numbers and code counts only.
LANE_FIELDS = (
    "mode",
    "degraded",
    "template_share",
    "rejected",
    "source",
    "outcome",
    "fallback",
    "abstain",
    "reason",
    "intent",
)


def make_lane_proxy(
    port: int, target: str, sink: list[dict[str, Any]], lock: threading.Lock
) -> ThreadingHTTPServer:
    """Between the api and the inference service: what each lane call answered (``LANE_FIELDS``), with its
    session id, status and time. Request and response bodies pass through unchanged."""
    client = httpx.Client(timeout=300, trust_env=False)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: Any) -> None:
            return

        def _relay(self, method: str) -> None:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if method == "POST" else None
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower() not in ("host", "content-length", "connection")
            }
            t0 = time.perf_counter()
            try:
                resp = client.request(method, target + self.path, content=raw, headers=headers)
                status, data, ctype = (
                    resp.status_code,
                    resp.content,
                    resp.headers.get("content-type", "application/json"),
                )
            except httpx.HTTPError as exc:
                status, data, ctype = (
                    502,
                    json.dumps({"error": type(exc).__name__}).encode(),
                    "application/json",
                )
            ms = int((time.perf_counter() - t0) * 1000)
            if self.path.startswith("/internal/") and "/gpu/" not in self.path and method == "POST":
                entry: dict[str, Any] = {
                    "at": now_iso(),
                    "path": self.path.split("?")[0],
                    "status": status,
                    "ms": ms,
                }
                with contextlib.suppress(ValueError, TypeError, AttributeError):
                    entry["session"] = json.loads(raw or b"{}").get("session_id")
                with contextlib.suppress(ValueError, TypeError, AttributeError):
                    body = json.loads(data)
                    if isinstance(body, dict):
                        for k in LANE_FIELDS:
                            v = body.get(k)
                            if isinstance(v, (str, int, float, bool)) or (
                                k == "rejected" and isinstance(v, dict)
                            ):
                                entry[k] = v
                        sents = body.get("sentences")
                        if isinstance(sents, list):
                            entry["origins"] = [x.get("origin") for x in sents if isinstance(x, dict)]
                with lock:
                    sink.append(entry)
            with contextlib.suppress(BrokenPipeError, ConnectionResetError):  # the api's lane deadline passed
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        def do_GET(self) -> None:
            self._relay("GET")

        def do_POST(self) -> None:
            self._relay("POST")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    return server


# --------------------------------------------------------------------------------------------- stack
class Stack:
    def __init__(self, cfg: dict[str, Any], out: Path) -> None:
        self.cfg = cfg
        self.out = out
        st = cfg["stack"]
        base = os.environ.get(st["pg_env"])
        if not base:
            raise SystemExit(f"set {st['pg_env']} to a PostgreSQL server DSN")
        self.pg_base = base
        self.db = st["database"]
        self.dsn = base.rsplit("/", 1)[0] + "/" + self.db
        self.procs: list[subprocess.Popen[bytes]] = []
        self.api = f"http://127.0.0.1:{st['api_port']}"
        self.inference = f"http://127.0.0.1:{st['inference_port']}"
        self.tok_api, self.tok_inf = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
        self.run_dir = out / "run"
        self.run_dir.mkdir(parents=True, exist_ok=True)

    def psql(self, dsn: str, sql: str) -> str:
        done = subprocess.run(
            ["psql", dsn, "-v", "ON_ERROR_STOP=1", "-tAc", sql], capture_output=True, text=True, check=True
        )
        return done.stdout.strip()

    def api_env(self) -> dict[str, str]:
        env = {
            "ONVIZIT_DEPLOYMENT": "onprem",
            "ONVIZIT_ENV": "dev",
            "ONVIZIT_DATABASE_URL": self.dsn.replace("postgresql://", "postgresql+asyncpg://", 1),
            "ONVIZIT_LOCAL_KEK_B64": base64.b64encode(os.urandom(32)).decode(),
            "ONVIZIT_LOCAL_SIGNING_KEY_B64": base64.b64encode(os.urandom(32)).decode(),
            "ONVIZIT_STORAGE_ROOT": str(self.run_dir / "objects"),
            "ONVIZIT_PACKS_DIR": str(ROOT / "content" / "packs"),
            "ONVIZIT_LEXICON_DIR": str(ROOT / "content" / "lexicon"),
            "ONVIZIT_ICD_CODES_DIR": str(ROOT / "knowledge" / "codes"),
            "ONVIZIT_ACCESS_SCHEME": "http",
            "ONVIZIT_COOKIE_SECURE": "false",
            "ONVIZIT_LOG_LEVELS": "onvizit=INFO",
            "ONVIZIT_INFERENCE_URL": f"http://127.0.0.1:{self.cfg['stack']['lane_proxy_port']}",
            "ONVIZIT_INFERENCE_TOKEN": self.tok_api,
            "ONVIZIT_INTERNAL_TOKENS": f"inference={self.tok_inf}",
        }
        env.update(self.cfg["stack"].get("api_env") or {})
        return env

    def inference_env(self) -> dict[str, str]:
        m = self.cfg["model"]
        return {
            "ONVIZIT_DEPLOYMENT": "onprem",
            "ONVIZIT_ENV": "dev",
            "ONVIZIT_API_BASE_URL": self.api,
            "ONVIZIT_INTERNAL_TOKEN": self.tok_inf,
            "ONVIZIT_INTERNAL_TOKENS": f"api={self.tok_api}",
            "ONVIZIT_LLM_PROVIDER": "openai_compatible",
            "ONVIZIT_LLM_MODEL": m["name"],
            "ONVIZIT_LLM_BASE_URL": f"http://127.0.0.1:{self.cfg['stack']['proxy_port']}/v1",
            "ONVIZIT_LLM_API_KEY": "local-dummy",  # the proxy sends the upstream's own (dummy) key
            "ONVIZIT_LLM_MAX_PARALLEL": str(m["max_parallel"]),
            "ONVIZIT_LLM_JSON_MODE": m["json_mode"],
            "ONVIZIT_STT_ADAPTER": "fake",
            "ONVIZIT_TTS_ADAPTER": "fake",
            "ONVIZIT_CLIP_STORE": "fs",
            "ONVIZIT_CLIP_FS_ROOT": str(self.run_dir / "clips"),
            "ONVIZIT_GPU_STATE_PATH": str(self.run_dir / "gpu-state.json"),
            "ONVIZIT_ICD_CACHE_DIR": str(self.run_dir / "icd-tables"),
            "ONVIZIT_PACKS_DIR": str(ROOT / "content" / "packs"),
            "ONVIZIT_LEXICON_DIR": str(ROOT / "content" / "lexicon"),
        }

    def _env(self, extra: dict[str, str]) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("ONVIZIT_")}
        env.update(extra)
        return env

    def _spawn(self, name: str, argv: list[str], env: dict[str, str]) -> None:
        log = (self.out / f"{name}.log").open("ab")
        self.procs.append(
            subprocess.Popen(argv, env=self._env(env), stdout=log, stderr=subprocess.STDOUT, cwd=ROOT)  # noqa: S603
        )

    @staticmethod
    def _wait(url: str, secs: float = 90) -> None:
        end = time.monotonic() + secs
        while time.monotonic() < end:
            with contextlib.suppress(httpx.HTTPError):
                if httpx.get(url, timeout=2, trust_env=False).status_code == 200:
                    return
            time.sleep(0.5)
        raise SystemExit(f"not ready: {url}")

    def up(self) -> None:
        self.psql(self.pg_base, f'DROP DATABASE IF EXISTS "{self.db}" WITH (FORCE)')
        self.psql(self.pg_base, f'CREATE DATABASE "{self.db}"')
        api_env = self.api_env()
        self._admin_env = api_env
        subprocess.run(  # noqa: S603
            [sys.executable, "-m", "onvizit_api.migrate"], env=self._env(api_env), check=True, cwd=ROOT
        )
        py = sys.executable
        st = self.cfg["stack"]
        uv = ["--host", "127.0.0.1", "--no-access-log", "--no-server-header"]
        self._spawn(
            "inference",
            [
                py,
                "-m",
                "uvicorn",
                "onvizit_inference.app:create_app",
                "--factory",
                "--port",
                str(st["inference_port"]),
                *uv,
            ],
            self.inference_env(),
        )
        self._spawn(
            "api", [py, "-m", "uvicorn", "onvizit_api.main:app", "--port", str(st["api_port"]), *uv], api_env
        )
        self._wait(self.inference + "/healthz")
        self._wait(self.api + "/readyz")
        m = self.cfg["model"]
        for key, value in (
            ("model.base_url", f"http://127.0.0.1:{st['proxy_port']}"),
            ("model.api_style", "chat_completions"),
            ("model.name", m["name"]),
            ("model.json_mode", m["json_mode"]),
            ("model.background_reserve", int(m["background_reserve"])),
            ("model.max_parallel", int(m["max_parallel"])),
        ):
            self.admin(["settings", "set", key], json.dumps(value))
        time.sleep(20)  # the inference service pulls the runtime settings every 15 s

    def admin(self, args: list[str], stdin: str = "") -> str:
        done = subprocess.run(  # noqa: S603
            [
                sys.executable,
                "-c",
                "from onvizit_api.cli import admin_main; raise SystemExit(admin_main())",
                *args,
            ],
            input=stdin,
            env=self._env(self._admin_env),
            capture_output=True,
            text=True,
            cwd=ROOT,
        )
        if done.returncode != 0:
            raise SystemExit(f"onvizit-admin {' '.join(args)}: {done.stderr[-400:]}")
        return done.stdout

    def add_patient(self, label: str, tc: str, dept: str, sex: str, age: int) -> None:
        self.psql(
            self.dsn,
            "insert into acceptance_patient (label, tc, first_name, last_name, sex, age_years, "
            "department_code, department_name, doctor_name, updated_by) values "
            f"('{label}', '{tc}', 'Test', 'Hasta', '{sex}', {int(age)}, '{dept}', '{dept}', 'Test Hekim', 'livesim')",
        )

    def down(self) -> None:
        for p in self.procs:
            p.terminate()
        for p in self.procs:
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=15)
            if p.poll() is None:
                p.kill()


# --------------------------------------------------------------------------------------------- driver
APP_WHY_TR = "(app why line)"


class Visit:
    """One persona through the booth, read like ``sim_cli.py`` reads the patient page."""

    def __init__(self, booth: Booth, persona_id: str, persona: dict[str, Any], tc: str) -> None:
        self.b = booth
        self.pid = persona_id
        self.P = persona
        self.tc = tc
        self.sid: str | None = None
        self.log: dict[str, Any] = {
            "persona": persona_id,
            "dept": persona["dept"],
            "steps": [],
            "timeline": [],
        }
        self.earlier: dict[str, list[str]] = {}
        self.told_declined: str | None = None
        self.turn_ms: list[int] = []

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        t0 = time.perf_counter()
        status, out = self.b.call(method, path, body)
        self.turn_ms.append(int((time.perf_counter() - t0) * 1000))
        return status, out

    def step(self, kind: str, sent: Any, res: Any) -> None:
        self.log["steps"].append({"kind": kind, "sent": sent, "res": res, "at": now_iso()})

    def mark(self, st: Any) -> None:
        if not isinstance(st, dict):
            return
        q = st.get("question") or {}
        nar = st.get("narrative") or {}
        ev: dict[str, Any] = {"screen": st.get("screen")}
        if st.get("screen") == "narrative":
            fp = nar.get("follow_prompt")
            ev["follow"] = fp and fp.get("n")
        elif q:
            ev.update(item=q.get("item_id"), rf=bool(q.get("red_flag")), told=q.get("told") is not None)
        self.log["timeline"].append(ev)

    def state(self) -> Any:
        return self.call("GET", f"/sessions/{self.sid}/state")[1]

    def run(self) -> dict[str, Any]:
        t_start = time.perf_counter()
        status, found = self.call("POST", "/booth/lookup", {"tc": self.tc})
        if status != 200 or not isinstance(found, dict) or not found.get("appointments"):
            self.log["end"] = f"lookup:{status}"
            return self.log
        start = {
            "lookup_id": found["lookup_id"],
            "choice_id": found["appointments"][0]["choice_id"],
            "confirmed": True,
            "on_existing": "restart",
            "language": "tr",
            "mode": "typed",
        }
        status, started = self.call("POST", "/booth/sessions", start)
        if status != 201 or not isinstance(started, dict):
            self.log["end"] = f"start:{status}:{json.dumps(started)[:200]}"
            return self.log
        self.sid = str(started["session_id"])
        self.log["session_id"] = self.sid
        st = started.get("state")
        story = list(self.P["story"])
        follows = dict(self.P.get("follow", {}))
        seen: dict[str, int] = {}
        qn = 0
        end = "too_many_turns"
        for _ in range(MAX_TURNS):
            if not isinstance(st, dict):
                st = self.state()
                if not isinstance(st, dict):
                    end = "state_unreadable"
                    break
            self.mark(st)
            screen = st.get("screen")
            s = f"/sessions/{self.sid}"
            if (st.get("answerer") or {}).get("required"):
                status, st = self.call("POST", f"{s}/answerer", {"answerer": "parent", "reason": "start"})
                self.step("answerer", "parent", status)
            elif screen == "consent":
                scopes = ["health_data_processing", "ai_processing_cross_border"]
                body = {
                    "terms_version": "kvkk-aydinlatma-v1",
                    "scopes": scopes,
                    "text_sha256": dict.fromkeys(scopes, TEXT_HASH),
                }
                status, st = self.call("POST", f"{s}/consent", body)
                self.step("consent", None, status)
            elif screen == "department":
                status, st = self.call("POST", f"{s}/department", {"code": self.P["dept"]})
                self.step("department", self.P["dept"], status)
            elif screen == "narrative":
                fp = (st.get("narrative") or {}).get("follow_prompt")
                n = fp and fp.get("n")
                if n and n in follows:
                    text, kind = follows.pop(n), f"follow{n}"
                elif story:
                    text, kind = story.pop(0), "story"
                else:
                    text, kind = None, "done"
                body = {"text": text, "source": "typed", "done": text is None}
                status, st = self.call("POST", f"{s}/narrative", body)
                self.step(kind, text, {"status": status, "follow": n})
                if status >= 400:
                    status, st = self.call(
                        "POST", f"{s}/narrative", {"text": None, "source": "typed", "done": True}
                    )
                    self.step("done_after_error", None, status)
            elif screen in ("question", "red_core") and isinstance(st.get("localise"), dict):
                # RB-58/59/60: the booth's place question (question null, ``state.localise`` set). Answered as
                # the patient page does: the preset place, else "not sure"; a question the place opened: no.
                body = self.localise_body(st["localise"])
                status, st = self.call("POST", f"{s}/localise", body)
                self.step("localise", body, status)
                if status >= 400:
                    lz = (self.state() or {}).get("localise") if status != 404 else None
                    if isinstance(lz, dict) and lz.get("kind") != "question":
                        body = {
                            "area": lz.get("area"),
                            "question_id": lz.get("question_id"),
                            "not_sure": True,
                        }
                        status, st = self.call("POST", f"{s}/localise", body)
                        self.step("localise_not_sure", body, status)
                    if status >= 400:
                        end = f"localise:{status}"
                        break
            elif screen in ("question", "red_core") and isinstance(st.get("question"), dict):
                q = st["question"]
                key = q.get("item_id")
                seen[key] = seen.get(key, 0) + 1
                qn += 1
                hay = fold(
                    " ".join(
                        [
                            q.get("text_tr") or "",
                            q.get("confirm_tr") or "",
                            " ".join(o.get("text_tr") or "" for o in q.get("options") or []),
                        ]
                    )
                )
                ans = self.P["answer"](
                    key,
                    hay,
                    {"kind": q.get("kind"), "told_check": q.get("told") is not None},
                    seen[key],
                    qn,
                    screen,
                )
                if seen[key] >= 4:
                    ans = "bilmiyorum"
                if seen[key] >= 6:
                    end = f"loop:{key}"
                    break
                st = self.say(q, ans)
            elif screen == "confirm":
                decisions = [
                    {"fact_id": f["fact_id"], "decision": "confirm"}
                    for f in st.get("pending_confirmations") or []
                ]
                self.log["end_check"] = [
                    {"label": f.get("label_tr"), "value": f.get("value_tr")}
                    for f in st.get("pending_confirmations") or []
                ]
                status, st = self.call("POST", f"{s}/confirmations", {"decisions": decisions})
                self.step("confirm", len(decisions), status)
            elif screen == "story":
                end = self.story()
                break
            elif screen == "research":
                status, st = self.call("POST", f"{s}/research", {"consent": False})
                self.step("research", False, status)
            elif screen == "done":
                end = "done"
                break
            elif screen == "red_core" or (st.get("red") and screen not in ("question",)):
                self.log["red_screen"] = {"patient": (st.get("red") or {}).get("text")}
                end = "red_screen"
                break
            else:
                time.sleep(1.0)
                st = None
        self.log["end"] = end
        self.log["questions"] = qn
        self.log["distinct_items"] = len(seen)
        self.log["wall_s"] = round(time.perf_counter() - t_start, 1)
        self.log["booth_call_ms"] = self.turn_ms
        return self.log

    def localise_body(self, lz: dict[str, Any]) -> dict[str, Any]:
        """The answer to ``state.localise``: a question the place opened gets the persona's ``localise``
        reply (default "no"); a place, side or check its preset codes, else "not sure"."""
        body: dict[str, Any] = {"area": lz.get("area"), "question_id": lz.get("question_id")}
        if lz.get("kind") == "question":
            body["value"] = (self.P.get("localise") or {}).get(lz.get("question_id"), "no")
        elif lz.get("preset"):
            body["codes"] = list(lz["preset"])
        else:
            body["not_sure"] = True
        return body

    def story(self) -> str:
        s = f"/sessions/{self.sid}"
        deadline = time.monotonic() + 180
        t0 = time.perf_counter()
        while True:
            status, story = self.call("GET", f"{s}/story")
            if status == 200 and isinstance(story, dict):
                break
            code = ((story or {}).get("error") or {}).get("code") if isinstance(story, dict) else None
            if code != "story_not_ready" or time.monotonic() > deadline:
                self.step("story", None, {"status": status, "code": code})
                return f"story:{code or status}"
            time.sleep(1.0)
        self.log["story"] = {
            "wait_ms": int((time.perf_counter() - t0) * 1000),
            "mode": story.get("mode"),
            "sentences": [
                {
                    "n": x.get("n"),
                    "origin": x.get("origin"),
                    "text": x.get("text"),
                    "cited": bool(x.get("fact_ids")),
                }
                for x in story.get("sentences") or []
            ],
            "keys": sorted(story),
        }
        status, st = self.call(
            "POST", f"{s}/story/decision", {"decision": "approved", "story_sha256": story.get("story_sha256")}
        )
        self.step("story_decision", "approved", status)
        if isinstance(st, dict) and st.get("screen") == "research":
            status, st = self.call("POST", f"{s}/research", {"consent": False})
        status, _ = self.call("GET", f"{s}/done")
        return "done" if status == 200 else f"done:{status}"

    def say(self, q: dict[str, Any], text: str) -> Any:
        """``sim_cli.py say`` on a question: interpret, then answer as the patient page would."""
        s = f"/sessions/{self.sid}"
        item = q["item_id"]
        t0 = time.perf_counter()
        code, interp = self.call("POST", f"{s}/answers/{item}/interpret", {"text": text})
        interp_ms = int((time.perf_counter() - t0) * 1000)
        result: dict[str, Any] = {
            "item": item,
            "kind": q.get("kind"),
            "red_flag": bool(q.get("red_flag")),
            "interpret_ms": interp_ms,
        }
        if not isinstance(interp, dict) or code >= 400:
            interp = {"note": f"interpret {code}"}
            if item.startswith("pc-"):
                t = text.lower()
                interp["yes_no"] = (
                    "no"
                    if any(w in t for w in ("hayır", "var "))
                    else ("yes" if any(w in t for w in ("evet", "yok")) else None)
                )
        cands = interp.get("candidates") or []
        result["interpret"] = {
            k: interp.get(k)
            for k in ("intent", "source", "yes_no", "abstain", "note")
            if interp.get(k) is not None
        }
        result["interpret"]["candidates"] = [
            {"label": c.get("label"), "confidence": c.get("confidence")} for c in cands
        ]
        value: Any = None
        premise = False
        intent = interp.get("intent")
        if intent == "premise_denied" and interp.get("premise"):
            premise = True
            result["booth_does"] = "premise denied"
        elif intent in ("why_asked", "side_question") and len(cands) == 1:
            c = cands[0]
            value = c.get("code") if c.get("code") is not None else c.get("value")
            if q.get("kind") == "yes_no":
                value = interp.get("yes_no") or c.get("code") or c.get("value")
            result["booth_does"] = f"{intent}, read back, simulated yes"
        elif intent in ("why_asked", "side_question", "off_topic", "restated"):
            side = interp.get("side") or {}
            result["booth_does"] = f"{intent} [{side.get('phrase_id')}/{side.get('source')}], same question"
        elif intent:
            result["booth_does"] = f"re-asks (intent {intent})"
        elif interp.get("abstain"):
            result["booth_does"] = f"abstained ({interp['abstain']})"
        elif (
            q.get("told") is not None
            and q.get("confirm_tr")
            and self.told_declined != item
            and q.get("kind") != "yes_no"
            and interp.get("yes_no") in ("yes", "no")
            and not cands
        ):
            if interp["yes_no"] == "yes":
                value = q["told"].get("value")
                result["booth_does"] = "told-check yes"
            else:
                self.told_declined = item
                result["booth_does"] = "told-check no: asks the question itself"
        elif q.get("kind") == "yes_no" and interp.get("yes_no") in ("yes", "no", "unknown"):
            value = interp["yes_no"]
        elif cands:
            c = cands[0]
            value = c.get("code") if c.get("code") is not None else c.get("value")
            if q.get("kind") == "multi_choice":
                value = [x.get("code") for x in cands if x.get("code")] or [value]
            if c.get("confidence") != "confident" or len(cands) > 1:
                result["booth_confirmed_with_patient"] = True
        elif q.get("kind") == "free_text":
            value = text
        else:
            result["booth_does"] = "did not understand; asks again"
        st: Any = None
        if value is None and not premise:
            self.earlier.setdefault(item, []).append(text)
        if value is not None or premise:
            body: dict[str, Any] = {
                "item_id": item,
                "value": value,
                "mode": "typed",
                "client_ts": now_iso(),
                "text": text,
            }
            if self.earlier.get(item):
                body["earlier_text"] = "\n".join(self.earlier[item])
            if premise:
                body["premise"] = True
            code, st2 = self.call("POST", f"{s}/answers", body)
            if code >= 400:
                result["answer_error"] = code
            else:
                st = st2
                result["recorded"] = value if not premise else "premise"
        self.step("answer", text, result)
        return st


# --------------------------------------------------------------------------------------------- collect
LOG_LINE = re.compile(
    r" (model_call|model_json_mode_stepped_down|model_schema_invalid|text_sentences_rejected|model_call_refused|model_breaker_opened|extraction_chunks_late) (.*)$"
)


def parse_inference_log(path: Path) -> list[dict[str, Any]]:
    out = []
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        m = LOG_LINE.search(line)
        if not m:
            continue
        ev = {"event": m.group(1), "level": line.split(" ")[2] if len(line.split(" ")) > 2 else ""}
        for kv in m.group(2).split(" "):
            k, _, v = kv.partition("=")
            if k:
                ev[k] = v
        out.append(ev)
    return out


def pct(xs: list[int], p: float) -> int | None:
    if not xs:
        return None
    xs = sorted(xs)
    i = min(len(xs) - 1, max(0, round(p * (len(xs) - 1))))
    return xs[i]


def lane_of(job: str | None) -> str:
    for lane, jobs in LANES.items():
        if job in jobs:
            return lane
    return job or "?"


def collect(stack: Stack, visits: list[dict[str, Any]], rec: Recorder, cfg: dict[str, Any]) -> dict[str, Any]:
    logs = parse_inference_log(stack.out / "inference.log")
    calls = [e for e in logs if e["event"] == "model_call"]
    lanes: dict[str, dict[str, Any]] = {}
    for e in calls:
        lane = lane_of(e.get("lane"))
        d = lanes.setdefault(
            lane, {"calls": 0, "ok": 0, "errors": {}, "modes": {}, "latency": [], "attempts_gt1": 0}
        )
        d["calls"] += 1
        err = e.get("error")
        if err in (None, "None", ""):
            d["ok"] += 1
        else:
            d["errors"][err] = d["errors"].get(err, 0) + 1
        d["modes"][e.get("json_mode")] = d["modes"].get(e.get("json_mode"), 0) + 1
        with contextlib.suppress(ValueError, TypeError):
            d["latency"].append(int(e.get("latency_ms")))
        if str(e.get("attempts")) not in ("1", "None"):
            d["attempts_gt1"] += 1
    for e in logs:
        lane = lane_of(e.get("lane"))
        d = lanes.setdefault(
            lane, {"calls": 0, "ok": 0, "errors": {}, "modes": {}, "latency": [], "attempts_gt1": 0}
        )
        if e["event"] == "model_json_mode_stepped_down":
            d.setdefault("step_downs", []).append(f"{e.get('from_mode')}->{e.get('to_mode')}")
        elif e["event"] == "model_schema_invalid":
            d.setdefault("schema_invalid", []).append(f"{e.get('pointer')}:{e.get('keyword')}")
        elif e["event"] == "text_sentences_rejected":
            d.setdefault("guard", []).append({k: e.get(k) for k in ("outcome", "codes", "kept", "total")})
        elif e["event"] == "model_call_refused":
            d.setdefault("refused", []).append(e.get("error"))
    wire: dict[str, dict[str, Any]] = {}
    for c in rec.calls:
        lane = lane_of(c.get("job"))
        w = wire.setdefault(
            lane,
            {
                "calls": 0,
                "schema_ok": 0,
                "schema_bad": 0,
                "tokens_in": 0,
                "tokens_out": 0,
                "cost": 0.0,
                "latency": [],
                "status": {},
                "fenced": 0,
            },
        )
        w["calls"] += 1
        w["status"][str(c.get("status"))] = w["status"].get(str(c.get("status")), 0) + 1
        if c.get("wire_schema_ok") is True:
            w["schema_ok"] += 1
        elif c.get("wire_schema_ok") is False:
            w["schema_bad"] += 1
        w["tokens_in"] += c.get("tokens_in") or 0
        w["tokens_out"] += c.get("tokens_out") or 0
        w["cost"] += c.get("cost_usd") or 0.0
        w["fenced"] += 1 if c.get("fenced") else 0
        if c.get("latency_ms") is not None:
            w["latency"].append(c["latency_ms"])
    for d in [*lanes.values(), *wire.values()]:
        lat = d.pop("latency")
        d["p50_ms"], d["p95_ms"], d["max_ms"] = pct(lat, 0.5), pct(lat, 0.95), max(lat) if lat else None
    # MEDLOG rows (one per lane run): outcome/stage and schema_valid, per session
    medlog = stack.psql(
        stack.dsn,
        "select coalesce(json_agg(json_build_object('session', session_id, 'lane', lane, 'stage', stage, "
        "'schema_valid', schema_valid, 'latency_ms', latency_ms)), '[]') from medlog",
    )
    medlog_rows = json.loads(medlog or "[]")
    proj = json.loads(
        stack.psql(
            stack.dsn,
            "select coalesce(json_agg(json_build_object('session', session_id, 'triage', triage_level, 'red', red, "
            "'status', status, 'screen', screen)), '[]') from session_projection",
        )
        or "[]"
    )
    by_sid = {p["session"]: p for p in proj}
    rows = json.loads(
        stack.psql(
            stack.dsn,
            "select coalesce(json_agg(json_build_object('session', session_id, 'status', status, 'red', red, "
            "'note', content_json->'_onvizit'->'note', 'red_sources', content_json->'_onvizit'->'red'->'sources', "
            "'important', content_json->'_onvizit'->'important', 'unanswered', content_json->'_onvizit'->'unanswered')), '[]') "
            "from previsit_record",
        )
        or "[]"
    )
    row_by = {r["session"]: r for r in rows}
    trig = json.loads(
        stack.psql(
            stack.dsn,
            "select coalesce(json_agg(json_build_object('session', session_id, 'type', type, 'payload', payload) order by id), '[]') "
            "from events where type ilike '%triage%' or type ilike '%red%'",
        )
        or "[]"
    )
    for v in visits:
        sid = v.get("session_id")
        v["projection"] = by_sid.get(sid)
        v["row"] = row_by.get(sid)
        v["triage_events"] = [t for t in trig if t["session"] == sid][-3:]
        v["medlog"] = [m for m in medlog_rows if m["session"] == sid]
    return {
        "lanes_log": lanes,
        "lanes_wire": wire,
        "medlog": medlog_rows,
        "cost_usd": rec.cost(),
        "calls": len(rec.calls),
    }


def lane_summary(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Per inference route as the api saw it: calls, status, time p50/p95, modes and rejection codes."""
    out: dict[str, Any] = {}
    for c in calls:
        d = out.setdefault(
            c["path"],
            {"calls": 0, "status": {}, "ms": [], "mode": {}, "rejected": {}, "degraded": 0, "source": {}},
        )
        d["calls"] += 1
        d["status"][str(c["status"])] = d["status"].get(str(c["status"]), 0) + 1
        d["ms"].append(c["ms"])
        if c.get("mode") is not None:
            d["mode"][str(c["mode"])] = d["mode"].get(str(c["mode"]), 0) + 1
        if c.get("source") is not None:
            d["source"][str(c["source"])] = d["source"].get(str(c["source"]), 0) + 1
        for code, n in (c.get("rejected") or {}).items():
            d["rejected"][code] = d["rejected"].get(code, 0) + (n if isinstance(n, int) else 1)
        d["degraded"] += 1 if c.get("degraded") else 0
    for d in out.values():
        ms = d.pop("ms")
        d["p50_ms"], d["p95_ms"], d["max_ms"] = pct(ms, 0.5), pct(ms, 0.95), max(ms) if ms else None
    return out


def _f(x: Any) -> str:
    return "–" if x is None else str(x)


def tables(r: dict[str, Any]) -> str:
    """``tables.md`` of one run: the lanes (inference log, wire, api side) and the visits."""
    lines = [
        f"Model `{r['model']}`, profile `{r.get('profile')}`, cost ${r.get('cost_usd', 0):.4f}, {r.get('calls')} calls.",
        "",
    ]
    lines += [
        "| Lane | Calls | OK | Errors | JSON mode | Step-downs | Schema-invalid (ours) | Wire schema ok/bad | p50 ms | p95 ms | max ms | Tokens in/out |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    log, wire = r.get("lanes_log", {}), r.get("lanes_wire", {})
    for lane in [*LANES, *sorted(set(log) - set(LANES))]:
        d, w = log.get(lane, {}), wire.get(lane, {})
        if not d and not w:
            lines.append(f"| {lane} | 0 | – | – | – | – | – | – | – | – | – | – |")
            continue
        errs = ", ".join(f"{k} {v}" for k, v in sorted((d.get("errors") or {}).items())) or "–"
        refused = d.get("refused") or []
        if refused:
            errs += "; refused " + ", ".join(f"{k} {refused.count(k)}" for k in sorted(set(refused)))
        modes = ", ".join(f"{k} {v}" for k, v in (d.get("modes") or {}).items()) or "–"
        lines.append(
            f"| {lane} | {_f(d.get('calls'))} | {_f(d.get('ok'))} | {errs} | {modes} | {len(d.get('step_downs') or [])} | "
            f"{len(d.get('schema_invalid') or [])} | {_f(w.get('schema_ok'))}/{_f(w.get('schema_bad'))} | {_f(d.get('p50_ms'))} | "
            f"{_f(d.get('p95_ms'))} | {_f(d.get('max_ms'))} | {_f(w.get('tokens_in'))}/{_f(w.get('tokens_out'))} |"
        )
    lines += [
        "",
        "| Inference route (api side) | Calls | Status | p50 ms | p95 ms | Modes | Rejection codes |",
        "|---|---|---|---|---|---|---|",
    ]
    for path, d in sorted((r.get("lane_api") or {}).items()):
        st = ", ".join(f"{k} {v}" for k, v in sorted(d["status"].items()))
        md = ", ".join(f"{k} {v}" for k, v in sorted(d["mode"].items())) or "–"
        rj = ", ".join(f"{k} {v}" for k, v in sorted(d["rejected"].items())) or "–"
        lines.append(
            f"| `{path}` | {d['calls']} | {st} | {_f(d['p50_ms'])} | {_f(d['p95_ms'])} | {md} | {rj} |"
        )
    lines += [
        "",
        "| Persona | Dept | End | Asks (items) | Wall s | Expected | Row red | Red rules | Story | Note | Booth p95 ms |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for v in r.get("visits") or []:
        e = v["expect"]
        story = "/".join(c.get("mode") or "?" for c in v.get("story_lane") or []) or "–"
        note = "/".join(c.get("mode") or "?" for c in v.get("note_lane") or []) or _f(v.get("note_mode"))
        lines.append(
            f"| {v['persona']} | {v['dept']} | {v['end']} | {v['questions']} ({v['distinct_items']}) | {v['wall_s']} | "
            f"{e.get('triage')} {e.get('rule', '')} | {v.get('row_red')} | {', '.join(v.get('red_rules') or []) or '–'} | {story} | {note} | {_f(v.get('booth_p95_ms'))} |"
        )
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run", "report"])
    ap.add_argument("results", nargs="?", help="report: a results.json")
    ap.add_argument("--config", default=str(HERE / "live_openrouter.toml"))
    ap.add_argument("--out", default="")
    ap.add_argument("--baseline", action="store_true", help="the model endpoint answers 503: rules-only")
    ap.add_argument("--estimate-only", action="store_true")
    ap.add_argument("--only", default="", help="comma-separated persona ids (default: the config's list)")
    ap.add_argument("--profile", default="pod", help="a [profiles.<name>] table of api flags (default: pod)")
    ap.add_argument(
        "--port-offset", type=int, default=0, help="added to every port; a second run beside the first"
    )
    ap.add_argument("--min-latency-ms", type=int, default=None, help="override model.min_latency_ms")
    ap.add_argument(
        "--baseline-status", type=int, default=503, help="what the baseline proxy answers (503 or 402)"
    )
    args = ap.parse_args(argv)
    if args.command == "report":
        sys.stdout.write(tables(json.loads(Path(args.results).read_text(encoding="utf-8"))))
        return 0
    cfg = tomllib.loads(Path(args.config).read_text(encoding="utf-8"))
    cfg["stack"]["api_env"] = {
        **cfg["stack"].get("api_env", {}),
        **cfg.get("profiles", {}).get(args.profile, {}),
    }
    for key in ("proxy_port", "api_port", "inference_port", "lane_proxy_port"):
        cfg["stack"][key] = int(cfg["stack"][key]) + args.port_offset
    if args.port_offset:
        cfg["stack"]["database"] += f"_{args.port_offset}"
    if args.min_latency_ms is not None:
        cfg["model"]["min_latency_ms"] = args.min_latency_ms
    tag = cfg["run"]["round"] + ("-baseline" if args.baseline else "-live") + f"-{args.profile}"
    out = Path(args.out or HERE / "out" / tag)
    (out / "visits").mkdir(parents=True, exist_ok=True)
    for f in ("calls.jsonl", "inference.log", "api.log"):
        (out / f).unlink(missing_ok=True)
    personas = __import__(cfg["run"]["personas_module"]).PERSONAS
    ids = [p for p in (args.only.split(",") if args.only else cfg["run"]["personas"]) if p]
    rec = Recorder(out / "calls.jsonl")
    rec.offline = args.baseline
    rec.offline_status = args.baseline_status
    proxy = make_proxy(cfg, rec)
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    stack = Stack(cfg, out)
    lane_calls: list[dict[str, Any]] = []
    lane_proxy = make_lane_proxy(
        int(cfg["stack"]["lane_proxy_port"]), stack.inference, lane_calls, threading.Lock()
    )
    threading.Thread(target=lane_proxy.serve_forever, daemon=True).start()
    from onvizit_devtools.identities import IdentityGenerator

    gen = IdentityGenerator(seed=31)
    tcs = {}
    visits: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "model": cfg["model"]["name"],
        "baseline": args.baseline,
        "profile": args.profile,
        "api_flags": cfg["stack"]["api_env"],
        "min_latency_ms": cfg["model"].get("min_latency_ms", 0),
        "started": now_iso(),
    }
    try:
        stack.up()
        for i, pid in enumerate(ids):
            exp = cfg["expect"][pid]
            tcs[pid] = gen.tc()
            stack.add_patient(f"p{i:02d}", tcs[pid], personas[pid]["dept"], exp["sex"], exp["age"])
        booth_base = stack.api

        def one(pid: str) -> dict[str, Any]:
            if rec.out_of_credit:
                return {
                    "persona": pid,
                    "dept": personas[pid]["dept"],
                    "end": "not_run:upstream_out_of_credit",
                    "steps": [],
                }
            n0 = len(rec.calls)
            v = Visit(Booth(booth_base, timeout=120.0), pid, personas[pid], tcs[pid]).run()
            mine = rec.calls[n0:]  # calls made while this visit (and any beside it) ran
            v["model_status"] = {
                str(k): sum(1 for c in mine if c.get("status") == k)
                for k in sorted({c.get("status") for c in mine}, key=str)
            }
            (out / "visits" / f"{pid}.json").write_text(
                json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            return v

        n_first = 0 if args.baseline else int(cfg["budget"]["visits_in_estimate"])
        for pid in ids[:n_first]:
            visits.append(one(pid))
        per_visit = rec.cost() / max(1, n_first)
        estimate = per_visit * len(ids)
        tokens = sum((c.get("tokens_in") or 0) + (c.get("tokens_out") or 0) for c in rec.calls)
        summary["estimate"] = {
            "visits_measured": n_first,
            "calls_per_visit": len(rec.calls) / max(1, n_first),
            "tokens_per_visit": tokens / max(1, n_first),
            "usd_per_visit": per_visit,
            "usd_for_all": estimate,
            "limit_usd": cfg["budget"]["max_usd"],
        }
        print(json.dumps({"estimate": summary["estimate"]}), flush=True)
        if args.estimate_only or estimate > float(cfg["budget"]["max_usd"]) or rec.out_of_credit:
            summary["stopped"] = (
                "estimate_only"
                if args.estimate_only
                else "upstream_out_of_credit"
                if rec.out_of_credit
                else "over_budget"
            )
        else:
            with ThreadPoolExecutor(max_workers=int(cfg["stack"]["parallel_visits"])) as pool:
                visits.extend(pool.map(one, ids[n_first:]))
        if rec.out_of_credit:
            summary["stopped"] = "upstream_out_of_credit"
        time.sleep(5)
        summary.update(collect(stack, visits, rec, cfg))
        summary["lane_api"] = lane_summary(lane_calls)
        for v in visits:
            v["lane_calls"] = [c for c in lane_calls if c.get("session") == v.get("session_id")]
    finally:
        stack.down()
        proxy.shutdown()
        lane_proxy.shutdown()
        (out / "lane_calls.jsonl").write_text(
            "".join(json.dumps(c) + "\n" for c in lane_calls), encoding="utf-8"
        )
    summary["finished"] = now_iso()
    summary["visits"] = [
        {
            "persona": v["persona"],
            "dept": v["dept"],
            "end": v.get("end"),
            "questions": v.get("questions"),
            "distinct_items": v.get("distinct_items"),
            "wall_s": v.get("wall_s"),
            "model_status": v.get("model_status"),
            "expect": cfg["expect"][v["persona"]],
            # On-prem the outcome is the row's one boolean (onprem-v1: no triage levels, no patient notice).
            "row_red": (v.get("row") or {}).get("red"),
            "red_rules": [x.get("rule_id") for x in (v.get("row") or {}).get("red_sources") or []],
            "important": [
                (x.get("kind"), x.get("item_id"), x.get("value_tr"))
                for x in (v.get("row") or {}).get("important") or []
            ],
            "unknown_items": [
                x.get("item_id")
                for x in (v.get("row") or {}).get("unanswered") or []
                if x.get("status") not in ("not_asked",)
            ],
            "session_triage": (v.get("projection") or {}).get("triage"),
            "note_mode": ((v.get("row") or {}).get("note") or {}).get("mode")
            if isinstance((v.get("row") or {}).get("note"), dict)
            else None,
            "story_lane": [
                {k: c.get(k) for k in ("status", "ms", "mode", "rejected", "template_share", "degraded")}
                for c in v.get("lane_calls") or []
                if c["path"] == "/internal/story"
            ],
            "note_lane": [
                {k: c.get(k) for k in ("status", "ms", "mode", "rejected", "template_share", "degraded")}
                for c in v.get("lane_calls") or []
                if c["path"] == "/internal/note"
            ],
            "booth_p50_ms": pct(v.get("booth_call_ms") or [], 0.5),
            "booth_p95_ms": pct(v.get("booth_call_ms") or [], 0.95),
            "triage_events": v.get("triage_events"),
            "medlog": v.get("medlog"),
        }
        for v in visits
    ]
    (out / "results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )
    (out / "tables.md").write_text(tables(json.loads(json.dumps(summary, default=str))), encoding="utf-8")
    print(json.dumps({"out": str(out), "cost_usd": summary.get("cost_usd"), "calls": summary.get("calls")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
