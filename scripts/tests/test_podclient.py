"""scripts/ops/podclient.py: what the hardening drills share (issue 15). No pod: a fake booth panel."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
OPS = ROOT / "scripts" / "ops"


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, OPS / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


pc = load("podclient")
#: A made-up authenticator secret, built at run time (base32 of ten zero bytes).
FAKE_B32 = base64.b32encode(bytes(10)).decode()


def test_route_of_folds_ids_but_not_the_version() -> None:
    sid = "0193f3c4-1d2e-7a00-8000-000000000001"
    assert pc.route_of("POST", f"/api/v1/sessions/{sid}/answers") == "POST /api/v1/sessions/{id}/answers"
    assert pc.route_of("GET", "/api/v1/booth/presentation") == "GET /api/v1/booth/presentation"
    assert pc.route_of("PUT", "/admin/v1/settings/stt.url") == "PUT /admin/v1/settings/stt.url"


def test_percentile_nearest_rank() -> None:
    assert pc.percentile([], 0.5) is None
    values = list(range(1, 101))
    assert pc.percentile(values, 0.5) == 51
    assert pc.percentile(values, 0.99) == 99
    assert pc.percentile([7.0], 0.95) == 7.0


def test_recorder_counts_errors_and_no_answer() -> None:
    rec = pc.Recorder()
    rec.add("GET /a", 200, 10)
    rec.add("GET /a", 503, 30)
    rec.add("GET /a", 0, 50)
    rec.add("POST /b", 201, 5)
    rows = {r["route"]: r for r in rec.report()}
    assert rows["GET /a"]["calls"] == 3
    assert rows["GET /a"]["errors"] == 2
    assert rows["GET /a"]["error_codes"] == {"0": 1, "503": 1}
    assert rows["GET /a"]["max_ms"] == 50
    assert rows["POST /b"]["errors"] == 0
    text = pc.table(rec.report())
    assert text.splitlines()[0].startswith("route")
    assert pc.table([]) == "(no calls)\n"


def test_totp_matches_rfc6238_vector() -> None:
    # RFC 6238 appendix B, SHA-1 secret "12345678901234567890", T = 59 s → 94287082 (8 digits).
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert pc.totp(secret, at=59, digits=8) == "94287082"
    assert pc.totp(secret.lower(), at=1111111109, digits=8) == "07081804"
    assert len(pc.totp(secret)) == 6


def test_read_secret_refuses_a_readable_file(tmp_path: Path) -> None:
    f = tmp_path / "s"
    f.write_text("value\n")
    f.chmod(0o644)
    with pytest.raises(SystemExit, match="chmod 600"):
        pc.read_secret(f, "")
    f.chmod(0o600)
    assert pc.read_secret(f, "") == "value"


def _ran(stdout: str, raises: bool = False) -> Any:
    def run(argv: list[str], **_: Any) -> Any:
        if raises:
            raise FileNotFoundError(argv[0])
        return SimpleNamespace(stdout=stdout, returncode=0)

    return run


def test_pod_phase_and_the_production_guard() -> None:
    assert pc.pod_phase("ctl", _ran("config: ok (commissioning)\n  api port 8000\n")) == "commissioning"
    assert pc.pod_phase("ctl", _ran("onvizitctl: broken")) is None
    assert pc.pod_phase("ctl", _ran("", raises=True)) is None
    assert pc.refuse_production("ctl", False, _ran("config: ok (commissioning)")) == "commissioning"
    with pytest.raises(SystemExit, match="phase is production"):
        pc.refuse_production("ctl", False, _ran("config: ok (production)"))
    with pytest.raises(SystemExit, match="phase is unknown"):
        pc.refuse_production("ctl", False, _ran("", raises=True))
    assert pc.refuse_production("ctl", True, _ran("config: ok (production)")) == "production"


def test_load_identities(tmp_path: Path) -> None:
    f = tmp_path / "ids.json"
    f.write_text(json.dumps({"a": {"tc": "99000000000"}, "b": {"tc": "99000000001"}}))
    assert pc.load_identities(f) == [("a", "99000000000"), ("b", "99000000001")]
    for bad in ({}, {"a": {"tc": "123"}}, {"a": "x"}, []):
        f.write_text(json.dumps(bad))
        with pytest.raises(SystemExit):
            pc.load_identities(f)


# --- a fake booth panel -----------------------------------------------------------------------------------

SID = "0193f3c4-1d2e-7a00-8000-0000000000aa"
QUESTIONS = [
    {"item_id": "q.one", "kind": "yes_no", "options": []},
    {"item_id": "q.two", "kind": "single_choice", "options": [{"code": "a"}, {"code": "b"}]},
    {"item_id": "q.three", "kind": "free_text", "options": []},
]


class FakeBooth:
    """Just enough of the booth panel for one visit: consent, narrative (twice), confirm, three
    questions (the third refused once with 422), story (not ready once), decision, done."""

    def __init__(self, *, lookup_status: int = 200) -> None:
        self.lookup_status = lookup_status
        self.answers: list[dict[str, Any]] = []
        self.story_polls = 0
        self.q = 0
        self.refused_once = False
        self.cookie_seen = False
        self.device: str | None = None

    def state(self, screen: str, **extra: Any) -> dict[str, Any]:
        return {"screen": screen, **extra}

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = json.loads(request.content) if request.content else None
        self.device = request.headers.get("x-onvizit-device", self.device)
        if "onvizit_booth" in request.headers.get("cookie", ""):
            self.cookie_seen = True
        s = f"/api/v1/sessions/{SID}"
        if path == "/api/v1/booth/consent-texts":
            # 12-24 review A2: the only hashes a consent is recorded against (sha256 strings, synthetic).
            assert request.url.params.get("lang") == "tr"
            scopes = ("health_data_processing", "ai_processing_cross_border")
            return httpx.Response(
                200, json={"terms_version": "test-v1", "text_sha256": dict.fromkeys(scopes, "0" * 64)}
            )
        if path == "/api/v1/booth/lookup":
            if self.lookup_status != 200:
                return httpx.Response(self.lookup_status, json={"error": {"code": "rate_limited"}})
            assert body == {"tc": "99000000000"}
            return httpx.Response(200, json={"lookup_id": "L", "appointments": [{"choice_id": "C"}]})
        if path == "/api/v1/booth/sessions":
            assert body["lookup_id"] == "L" and body["choice_id"] == "C" and body["mode"] == "typed"
            headers = {"set-cookie": "__Host-onvizit_booth=tok; Path=/; Secure"}
            return httpx.Response(
                201, json={"session_id": SID, "state": self.state("consent")}, headers=headers
            )
        if path == f"{s}/consent":
            assert set(body["text_sha256"]) == set(body["scopes"])
            return httpx.Response(200, json=self.state("narrative", narrative_turns=[]))
        if path == f"{s}/narrative":
            if body.get("done"):
                return httpx.Response(
                    200, json=self.state("confirm", pending_confirmations=[{"fact_id": "f1"}])
                )
            assert body["text"] and body["source"] == "typed"
            return httpx.Response(200, json=self.state("narrative", narrative_turns=[1]))
        if path == f"{s}/confirmations":
            assert body == {"decisions": [{"fact_id": "f1", "decision": "confirm"}]}
            return httpx.Response(200, json=self.state("question", question=QUESTIONS[0]))
        if path == f"{s}/answers":
            self.answers.append(body)
            if body["item_id"] == "q.three" and not self.refused_once:
                self.refused_once = True
                return httpx.Response(422, json={"error": {"code": "validation_error"}})
            self.q += 1
            if self.q < len(QUESTIONS):
                return httpx.Response(200, json=self.state("question", question=QUESTIONS[self.q]))
            return httpx.Response(200, json=self.state("story"))
        if path == f"{s}/story":
            self.story_polls += 1
            if self.story_polls == 1:
                return httpx.Response(409, json={"error": {"code": "story_not_ready"}})
            return httpx.Response(200, json={"story_sha256": "abc", "sentences": []})
        if path == f"{s}/story/decision":
            assert body == {"decision": "approved", "story_sha256": "abc"}
            return httpx.Response(200, json=self.state("research"))
        if path == f"{s}/research":
            return httpx.Response(200, json=self.state("done"))
        if path == f"{s}/done":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"error": {"code": "not_found"}})


def run_visit(fake: FakeBooth, **kw: Any) -> tuple[Any, Any]:
    async def go() -> Any:
        rec = pc.Recorder()
        http = httpx.AsyncClient(base_url="https://pod.test", transport=httpx.MockTransport(fake.handler))
        booth = pc.Booth(http, rec, device_token=kw.pop("token", None))
        try:
            return await pc.interview(booth, "99000000000", sleep=_no_sleep, **kw), rec
        finally:
            await http.aclose()

    return asyncio.run(go())


async def _no_sleep(_: float) -> None:
    return None


def test_interview_runs_a_whole_visit_with_fixed_answers() -> None:
    fake = FakeBooth()
    visit, rec = run_visit(fake, token="kiosk-token", think_s=0.5)  # noqa: S106 - a made-up token
    assert visit.code == "done"
    assert visit.asked == ["q.one", "q.two", "q.three"]
    assert fake.cookie_seen and fake.device == "kiosk-token"
    values = [a.get("value") for a in fake.answers]
    assert values[:2] == ["no", "a"]
    assert fake.answers[-1]["skipped"] is True  # the refused free-text item is skipped the second time
    routes = {r["route"]: r for r in rec.report()}
    story = routes["GET /api/v1/sessions/{id}/story"]
    assert (story["errors"], story["expected_refusals"]) == (0, 1)  # story_not_ready once: not an error
    assert routes["POST /api/v1/sessions/{id}/answers"]["expected_refusals"] == 1
    assert routes["POST /api/v1/sessions/{id}/answers"]["calls"] == 4


def test_interview_stops_after_n_questions_and_reports_a_refused_lookup() -> None:
    visit, _ = run_visit(FakeBooth(), stop_after_questions=1)
    assert visit.code == "stopped" and visit.asked == ["q.one"]
    visit, rec = run_visit(FakeBooth(lookup_status=429))
    assert visit.code == "lookup:429:rate_limited" and visit.session_id is None
    assert rec.report()[0]["error_codes"] == {"429": 1}


def test_booth_call_without_an_answer_is_status_zero() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    async def go() -> Any:
        rec = pc.Recorder()
        async with httpx.AsyncClient(
            base_url="https://pod.test", transport=httpx.MockTransport(refuse)
        ) as http:
            status = await pc.Booth(http, rec).call("GET", "/booth/presentation")
        return status, rec.report()

    (status, body), rows = asyncio.run(go())
    assert (status, body) == (0, None)
    assert rows[0]["error_codes"] == {"0": 1}


# --- the admin panel --------------------------------------------------------------------------------------


class FakeAdmin:
    def __init__(self) -> None:
        self.version = 3
        self.values: dict[str, Any] = {"stt.url": ""}
        self.seen: list[tuple[str, str, dict[str, str]]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.seen.append((request.method, request.url.path, dict(request.headers)))
        body = json.loads(request.content) if request.content else None
        path = request.url.path
        if path == "/admin/v1/auth/login":
            status = "ok" if body["code"] else "password_change_required"
            return httpx.Response(200, json={"status": status, "csrf_token": "csrf-1"})
        if path == "/admin/v1/auth/first-login/begin":
            return httpx.Response(200, json={"totp_secret": FAKE_B32, "otpauth_uri": "x"})
        if path == "/admin/v1/auth/first-login/complete":
            assert len(body["code"]) == 6
            return httpx.Response(200, json={"status": "ok", "csrf_token": "csrf-2"})
        if path == "/admin/v1/settings" and request.method == "GET":
            return httpx.Response(200, json={"version": self.version, "values": self.values})
        if path.startswith("/admin/v1/settings/"):
            if request.headers.get("if-match") != str(self.version):
                return httpx.Response(409, json={"error": {"code": "version_conflict"}})
            self.values[path.rsplit("/", 1)[1]] = body["value"]
            self.version += 1
            return httpx.Response(200, json={"key": "k", "value": body["value"], "version": self.version})
        if path == "/admin/v1/telemetry/endpoints":
            return httpx.Response(200, json={"inference_reachable": True, "endpoints": []})
        return httpx.Response(404, json={"error": {"code": "not_found"}})


def admin_for(fake: FakeAdmin) -> Any:
    http = httpx.Client(base_url="https://pod.test:8444", transport=httpx.MockTransport(fake.handler))
    return pc.Admin(http, "https://pod.test:8444")


def test_admin_sign_in_settings_and_csrf(tmp_path: Path) -> None:
    fake = FakeAdmin()
    admin = admin_for(fake)
    pw, secret = tmp_path / "pw", tmp_path / "totp"
    for f, text in ((pw, "a-long-password-here"), (secret, FAKE_B32)):
        f.write_text(text)
        f.chmod(0o600)
    pc.sign_in(admin, "drill-1", pw, secret)
    assert admin.csrf == "csrf-1"
    assert admin.put_setting("stt.url", "http://127.0.0.1:9") == 4
    assert admin.put_setting("stt.url", "http://127.0.0.1:9") == 4  # same value: nothing sent
    puts = [h for m, p, h in fake.seen if m == "PUT"]
    assert len(puts) == 1 and puts[0]["x-csrf"] == "csrf-1" and puts[0]["origin"] == "https://pod.test:8444"
    assert admin.telemetry()["inference_reachable"] is True
    with pytest.raises(pc.AdminError, match="404 not_found"):
        admin.request("GET", "/nothing")


def test_sign_in_refuses_an_account_before_its_first_login(tmp_path: Path, monkeypatch: Any) -> None:
    fake = FakeAdmin()
    pw = tmp_path / "pw"
    pw.write_text("x" * 20)
    pw.chmod(0o600)
    monkeypatch.setattr("builtins.input", lambda _: "")
    with pytest.raises(SystemExit, match="first login"):
        pc.sign_in(admin_for(fake), "drill-1", pw, None)


def test_enrol_writes_owner_only_files(tmp_path: Path, monkeypatch: Any) -> None:
    fake = FakeAdmin()
    monkeypatch.setattr(pc.Admin, "open", classmethod(lambda cls, base, **_: admin_for(fake)))
    once = tmp_path / "once"
    once.write_text("one-time")
    once.chmod(0o600)
    new, secret = tmp_path / "new", tmp_path / "secret"
    argv = ["enrol", "--admin-url", "https://pod.test:8444", "--username", "drill-1",
            "--one-time-password-file", str(once), "--new-password-file", str(new),
            "--totp-secret-file", str(secret)]  # fmt: skip
    assert pc.main(argv) == 0
    assert secret.read_text().strip() == FAKE_B32
    assert len(new.read_text().strip()) >= 14
    assert new.stat().st_mode & 0o077 == 0 and secret.stat().st_mode & 0o077 == 0


def test_client_checks_certificates_except_on_loopback() -> None:
    assert pc.is_loopback("127.0.0.5") and pc.is_loopback("localhost") and not pc.is_loopback("10.0.0.1")
    assert not pc.is_loopback("pod.example")

    async def go() -> None:
        c = pc.client("https://127.0.0.1:8443", local_address="127.0.0.2")
        await c.aclose()

    asyncio.run(go())


def test_scripts_run_with_help() -> None:
    for name in ("podclient", "load_test"):
        done = subprocess.run(  # noqa: S603 - this interpreter, a script of this repository
            [sys.executable, str(OPS / f"{name}.py"), "--help"], capture_output=True, text=True
        )
        assert done.returncode == 0, done.stderr
