from __future__ import annotations

import http.server
import json
import re
import threading
from collections.abc import Iterator
from pathlib import Path

import jsonschema
import pytest
from conftest import free_port

from onvizit_ctl import config, health, keys, libc, verify


class _Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        server: _Server = self.server  # type: ignore[assignment]
        status, headers, body = server.answers.get(self.path, (404, {}, b"{}"))
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        return None


class _Server(http.server.ThreadingHTTPServer):
    answers: dict[str, tuple[int, dict[str, str], bytes]]


@pytest.fixture
def serve() -> Iterator:
    servers: list[_Server] = []

    def start(answers: dict[str, tuple[int, dict[str, str], bytes]], port: int | None = None) -> int:
        server = _Server(("127.0.0.1", port or 0), _Handler)
        server.answers = answers
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return int(server.server_address[1])

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


READY = {"/readyz": (200, {}, b'{"status":"ready"}')}
STUB = {"/_stub": (200, {"x-onvizit-stub": "model"}, b'{"stub":"model"}')}


@pytest.fixture
def pod(tree, serve):
    """A tree whose four processes are answered by local test servers over plain HTTP."""

    def build(*, ready: bool = True, **options) -> config.Bootstrap:
        ports = {name: free_port() for name in ("api", "inference", "booth", "admin")}
        path = tree(
            scheme="http",
            ports={
                '"127.0.0.1:8000"': f'"127.0.0.1:{ports["api"]}"',
                '"127.0.0.1:8001"': f'"127.0.0.1:{ports["inference"]}"',
                "booth_port = 8443": f"booth_port = {ports['booth']}",
                "admin_port = 8444": f"admin_port = {ports['admin']}",
            },
            **options,
        )
        cfg = config.load(path)
        keys.init(cfg)
        if ready:
            for port in ports.values():
                serve(READY, port)
        return cfg

    return build


def by_name(report: dict) -> dict[str, dict]:
    return {c["name"]: c for c in report["checks"]}


def test_report_matches_the_schema_and_passes_against_stand_ins(pod) -> None:
    cfg = pod()
    report = health.collect(cfg, database=False)
    jsonschema.validate(report, health.schema())
    jsonschema.Draft202012Validator.check_schema(health.schema())
    checks = by_name(report)
    assert report["phase"] == "commissioning"
    assert {n for n in checks if n.startswith("process.")} == {
        "process.api", "process.inference", "process.gateway-booth", "process.gateway-admin",
    }  # fmt: skip
    assert all(checks[n]["status"] == "ok" for n in checks if n.startswith("process."))
    assert checks["keys"]["status"] == "ok"
    assert checks["knowledge"]["status"] == "ok"
    # adapter "fake" and an unreachable example model address: warnings while commissioning.
    assert checks["endpoint.stt"] == {**checks["endpoint.stt"], "status": "warn", "code": "stand_in"}
    assert checks["endpoint.model"]["status"] == "warn"
    assert report["status"] == "warn"
    assert health.exit_code(report) == 0


def test_stand_in_server_is_recognised(pod, serve) -> None:
    port = serve(STUB)
    cfg = pod(extra="")
    path = cfg.path
    path.write_text(path.read_text().replace("http://127.0.0.1:8790", f"http://127.0.0.1:{port}"))
    report = health.collect(config.load(path), database=False)
    assert by_name(report)["endpoint.model"]["code"] == "stand_in"
    assert by_name(report)["endpoint.model"]["status"] == "warn"
    assert health.exit_code(report) == 0


def test_production_fails_on_any_stand_in(pod, serve) -> None:
    port = serve(STUB)
    cfg = pod(phase="production")
    cfg.path.write_text(cfg.path.read_text().replace("http://127.0.0.1:8790", f"http://127.0.0.1:{port}"))
    report = health.collect(config.load(cfg.path), database=False)
    jsonschema.validate(report, health.schema())
    checks = by_name(report)
    assert checks["endpoint.model"] == {**checks["endpoint.model"], "status": "fail", "code": "stand_in"}
    assert checks["endpoint.stt"]["status"] == "fail"
    assert checks["endpoint.appointments"]["status"] == "fail"
    assert report["status"] == "fail"
    assert health.exit_code(report) == 1


def test_real_endpoint_passes_in_production(pod, serve) -> None:
    port = serve({"/": (404, {}, b"{}")})  # answers, and is not a stand-in
    cfg = pod(phase="production")
    text = cfg.path.read_text().replace("http://127.0.0.1:8790", f"http://127.0.0.1:{port}")
    for name, route in (
        ("stt", "/v1/audio/transcriptions"),
        ("tts", "/v1/audio/speech"),
        ("appointments", "/v1/x"),
    ):
        text = text.replace(
            f'[defaults.{name}]\nadapter = "fake"   # fake | http\nurl = ""',
            f'[defaults.{name}]\nadapter = "http"\nurl = "http://127.0.0.1:{port}{route}"',
        )
    cfg.path.write_text(text)
    report = health.collect(config.load(cfg.path), database=False)
    checks = by_name(report)
    for name in ("model", "stt", "tts", "appointments"):
        assert checks[f"endpoint.{name}"] == {
            **checks[f"endpoint.{name}"],
            "status": "ok",
            "code": "reachable",
        }
    assert health.exit_code(report) == 0


def test_a_process_that_does_not_answer_fails(pod) -> None:
    report = health.collect(pod(ready=False), database=False, timeout=0.5)
    checks = by_name(report)
    assert checks["process.api"] == {**checks["process.api"], "status": "fail", "code": "unreachable"}
    assert health.exit_code(report) == 1


def test_a_process_that_is_not_ready_fails(pod, serve) -> None:
    cfg = pod(ready=False)
    serve({"/readyz": (503, {}, b'{"status":"not_ready"}')}, cfg.api.port)
    checks = by_name(health.collect(cfg, database=False, timeout=0.5))
    assert checks["process.api"]["code"] == "not_ready"


def test_wrong_key_file_mode_fails(pod) -> None:
    cfg = pod()
    cfg.kek_file.chmod(0o644)
    report = health.collect(cfg, database=False)
    assert by_name(report)["keys"] == {**by_name(report)["keys"], "status": "fail", "code": "key_file_mode"}
    assert health.exit_code(report) == 1


def test_changed_knowledge_fails(pod) -> None:
    cfg = pod()
    (cfg.knowledge / "content/packs/genel.yaml").write_text("id: genel\nrevision: 9\n")
    check = by_name(health.collect(cfg, database=False))["knowledge"]
    assert (check["status"], check["code"]) == ("fail", "file_changed")
    assert check["detail"]["findings"] == 1


def test_database_check_is_skipped_without_a_driver(pod, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(health, "_load_driver", lambda: None)
    check = by_name(health.collect(pod()))["database"]
    assert (check["status"], check["code"], check["required"]) == ("skipped", "driver_missing", False)


def test_database_check_reports_unreachable_without_the_address(pod) -> None:
    cfg = pod()
    cfg.path.write_text(re.sub(r"127\.0\.0\.1:5432(?!\d)", f"127.0.0.1:{free_port()}", cfg.path.read_text()))
    report = health.collect(config.load(cfg.path), timeout=1.0)
    check = by_name(report)["database"]
    assert (check["status"], check["code"]) == ("fail", "unreachable")
    assert "db-pass-canary" not in json.dumps(report)


def test_report_never_holds_a_secret_or_an_address(pod, serve) -> None:
    cfg = pod()
    text = json.dumps(health.collect(cfg, database=False))
    for value in config.read_secrets(cfg).values():
        assert value not in text
    assert "127.0.0.1" not in text and str(cfg.prefix) not in text


def test_text_form_is_one_line_per_check(pod) -> None:
    report = health.collect(pod(), database=False)
    lines = health.format_text(report).splitlines()
    assert lines[0].startswith("health: warn (commissioning)")
    assert len(lines) == 1 + len(report["checks"])
    assert any(line.split()[:2] == ["ok", "process.api"] for line in lines)


def test_low_disk_space_is_a_warning(pod, monkeypatch: pytest.MonkeyPatch) -> None:
    import shutil
    from collections import namedtuple

    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: usage(1000, 950, 50))
    check = by_name(health.collect(pod(), database=False))["disk"]
    assert (check["status"], check["code"], check["required"]) == ("warn", "low_space", False)


def test_certificate_close_to_expiry_is_a_warning(tree, tmp_path: Path) -> None:
    import datetime as dt

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cfg = config.load(tree())
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])

    def write(days: int) -> None:
        now = dt.datetime.now(dt.UTC)
        cert = (
            x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(now + dt.timedelta(days=days)).sign(key, hashes.SHA256())
        )  # fmt: skip
        cfg.tls_cert.parent.mkdir(parents=True, exist_ok=True)
        cfg.tls_cert.write_bytes(cert.public_bytes(serialization.Encoding.PEM))

    assert health.check_tls(cfg)["code"] == "not_created"
    write(5)
    check = health.check_tls(cfg)
    assert (check["status"], check["code"], check["detail"]["days_left"]) == ("warn", "expires_soon", 4)
    write(100)
    assert health.check_tls(cfg)["status"] == "ok"
    cfg.tls_cert.write_text("not a certificate")
    assert health.check_tls(cfg)["code"] == "unreadable"


def test_the_c_library_is_in_the_report(pod, monkeypatch: pytest.MonkeyPatch) -> None:
    """Owner decision 67: detected on the pod and recorded; too old for the installed wheels is a failure."""
    cfg = pod()
    check = by_name(health.collect(cfg, database=False))["libc"]
    assert (check["status"], check["code"], check["required"]) == ("ok", "meets_wheels", True)
    assert check["detail"]["family"] in ("glibc", "musl")
    assert re.fullmatch(r"[0-9]+\.[0-9]+", check["detail"]["version"])
    assert re.fullmatch(r"[0-9]+\.[0-9]+", check["detail"]["minimum"])

    old = libc.judge(libc.Libc("glibc", (2, 17)), libc.need([["manylinux_2_34_x86_64"]]))
    monkeypatch.setattr(libc, "check", lambda: old)
    report = health.collect(cfg, database=False)
    jsonschema.validate(report, health.schema())
    check = by_name(report)["libc"]
    assert (check["status"], check["code"]) == ("fail", "too_old")
    assert check["detail"] == {
        "family": "glibc",
        "version": "2.17",
        "minimum": "2.34",
        "wheels": 1,
        "untagged": 0,
    }
    assert health.exit_code(report) == 1

    unknown = libc.judge(libc.Libc("unknown", None), libc.need([]))
    monkeypatch.setattr(libc, "check", lambda: unknown)
    report = health.collect(cfg, database=False)
    jsonschema.validate(report, health.schema())
    assert by_name(report)["libc"]["status"] == "warn" and health.exit_code(report) == 0


def test_table_owner_check_is_skipped_without_a_driver_or_a_server(
    pod, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = pod()
    cfg.path.write_text(re.sub(r"127\.0\.0\.1:5432(?!\d)", f"127.0.0.1:{free_port()}", cfg.path.read_text()))
    cfg = config.load(cfg.path)
    check = health.check_table_owner(cfg, "", 1.0)
    assert (check["name"], check["status"], check["code"], check["required"]) == (
        "database.owner", "skipped", "unreachable", False,
    )  # fmt: skip
    monkeypatch.setattr(health, "_load_driver", lambda: None)
    assert health.check_table_owner(cfg, "", 1.0)["code"] == "driver_missing"
    assert "database.owner" in by_name(health.collect(cfg, timeout=1.0))


def test_endpoints_follow_the_live_settings_table(pod, serve, monkeypatch: pytest.MonkeyPatch) -> None:
    """``onvizitctl settings set`` changes the running services within 15 s: health reads the same table,
    so an endpoint set there is checked, not the bootstrap file's stand-in or empty value."""
    port = serve({"/": (404, {}, b"{}")})  # a real service: answers, not a stand-in
    cfg = pod(phase="production")
    table = {
        "model.base_url": f"http://127.0.0.1:{port}",
        "stt.adapter": "http",
        "stt.url": f"http://127.0.0.1:{port}/v1/audio/transcriptions",
        "tts.adapter": "http",
        "tts.url": f"http://127.0.0.1:{port}/v1/audio/speech",
    }
    asked: list[str] = []

    def live(cfg_: config.Bootstrap, password: str, timeout: float) -> dict:
        asked.append(cfg_.dsn)
        return table

    monkeypatch.setattr(health, "live_endpoint_settings", live)
    for name in ("check_database", "check_table_owner", "check_department_routes"):
        monkeypatch.setattr(
            health, name, lambda *a, n=name, **k: health._check(n, "skipped", "test", required=False)
        )
    checks = by_name(health.collect(cfg, database=True))
    assert asked == [cfg.dsn]
    for name in ("model", "stt", "tts"):
        assert checks[f"endpoint.{name}"]["code"] == "reachable", name
        assert checks[f"endpoint.{name}"]["detail"]["source"] == "settings"
    assert checks["endpoint.appointments"]["detail"]["source"] == "bootstrap"
    assert checks["endpoint.appointments"]["status"] == "fail", "still the bootstrap file's fake"


def test_without_the_table_the_bootstrap_file_is_checked(pod) -> None:
    cfg = pod()
    endpoints = health.live_endpoints(cfg, None)
    assert {name: source for name, (_, source) in endpoints.items()} == dict.fromkeys(
        ("model", "stt", "tts", "appointments"), "bootstrap"
    )
    assert endpoints["stt"][0] == config.endpoints(cfg)["stt"]
    switched = health.live_endpoints(
        cfg, {"stt.adapter": "fake", "tts.url": "http://10.0.0.5:9/v1/audio/speech"}
    )
    assert switched["stt"] == (config.Endpoint("fake", config.endpoints(cfg)["stt"].url), "settings")
    assert switched["tts"][0].url == "http://10.0.0.5:9/v1/audio/speech" and switched["tts"][1] == "settings"


def test_every_content_process_gets_the_release_s_content_folders(pod) -> None:
    """On the pod the speech service had no ONVIZIT_PACKS_DIR / ONVIZIT_LEXICON_DIR and looked for the
    body-site lexicon relative to its working directory: extraction answered 500."""
    cfg = pod()
    secrets = config.read_secrets(cfg)
    for process in health.CONTENT_PROCESSES:
        env = config.render_env(cfg, process, secrets)
        assert env["ONVIZIT_LEXICON_DIR"] == str(cfg.knowledge / "content" / "lexicon"), process
        assert env["ONVIZIT_PACKS_DIR"] == str(cfg.knowledge / "content" / "packs"), process


def test_health_runs_each_service_s_content_self_check_from_another_directory(pod) -> None:
    cfg = pod()
    checks = by_name(health.collect(cfg, database=False))
    assert checks["content"]["status"] == "ok" and checks["content"]["detail"]["services"] == "api,inference"
    (cfg.knowledge / "content" / "lexicon" / "body_sites_tr.yaml").unlink()
    report = health.collect(cfg, database=False)
    content = by_name(report)["content"]
    assert content["status"] == "fail" and content["code"] == "content_unreadable" and content["required"]
    assert content["detail"]["file"] == "lexicon/body_sites_tr.yaml" and content["detail"]["service"] == "api"
    assert content["detail"]["error"] in {"FileNotFoundError", "OSError"}
    assert report["status"] == "fail"


def _tls_listener(tmp_path, days: float):
    """A TLS listener on loopback whose self-made certificate ends in ``days``; (port, key pin)."""
    import datetime as dt
    import hashlib
    import socket
    import ssl

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = dt.datetime.now(dt.UTC)
    after = now + dt.timedelta(days=days)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(min(after, now) - dt.timedelta(days=30))
        .not_valid_after(after).sign(key, hashes.SHA256())
    )  # fmt: skip
    crt, pem = tmp_path / f"c{days}.crt", tmp_path / f"c{days}.key"
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(crt, pem)
    listener = socket.create_server(("127.0.0.1", 0))

    def accept() -> None:
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            try:
                with context.wrap_socket(conn, server_side=True):
                    pass
            except (OSError, ssl.SSLError):
                pass

    threading.Thread(target=accept, daemon=True).start()
    spki = cert.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return listener.getsockname()[1], hashlib.sha256(spki).hexdigest()


@pytest.mark.parametrize(
    ("days", "pinned", "graded"),
    [
        (40, False, ("ok", "valid")),
        (18.5, False, ("warn", "expires_21d")),
        (6.5, False, ("warn", "expires_7d")),
        (0.5, False, ("warn", "expires_1d")),
        (-2, False, ("fail", "expired")),
        (-2, True, ("warn", "expired_pinned")),
    ],
)
def test_health_warns_21_7_1_days_before_an_endpoint_certificate_expires(
    tmp_path, days, pinned, graded
) -> None:
    port, pin = _tls_listener(tmp_path, days)
    check = health.check_endpoint_certificate("stt", f"https://localhost:{port}/v1/audio/transcriptions",
                                              pin if pinned else "", 3.0)  # fmt: skip
    assert (check["status"], check["code"]) == graded
    assert check["name"] == "certificate.stt" and check["required"] is False
    assert "localhost" not in repr(check) and str(port) not in repr(check)
    if graded[0] == "fail":
        assert check["detail"]["spki_sha256"] == pin, "the key to pin is shown"
    other = health.check_endpoint_certificate("stt", f"https://localhost:{port}/", "f" * 64, 3.0)["code"]
    assert other == (graded[1] if days > 0 else "pin_mismatch"), "a pin matters only past expiry"


def test_health_reads_the_panel_address_over_the_file_and_skips_http(tree, tmp_path) -> None:
    cfg = config.load(tree())
    port, pin = _tls_listener(tmp_path, -1)
    panel = {
        "stt.url": f"https://localhost:{port}/stt",
        "stt.tls_pin_sha256": pin,
        "model.base_url": "http://127.0.0.1:9",
    }
    checks = health.check_endpoint_certificates(cfg, panel, 3.0)
    assert [(c["name"], c["code"]) for c in checks] == [("certificate.stt", "expired_pinned")]
    jsonschema = pytest.importorskip("jsonschema")
    report = {"schema": health.SCHEMA_ID, "phase": "commissioning", "status": "warn",
              "generated_at": "2026-12-22T00:00:00Z", "checks": checks}  # fmt: skip
    jsonschema.validate(report, health.schema())


def test_a_model_endpoint_that_keeps_refusing_is_a_warning(tree, serve) -> None:
    """Sim review r31 F6: the inference service names the lanes whose model endpoint keeps answering 4xx
    (a wrong key, no credit, a wrong model name) on its readiness answer; health warns, never fails."""
    ports = {name: free_port() for name in ("api", "inference", "booth", "admin")}
    path = tree(
        scheme="http",
        ports={
            '"127.0.0.1:8000"': f'"127.0.0.1:{ports["api"]}"',
            '"127.0.0.1:8001"': f'"127.0.0.1:{ports["inference"]}"',
            "booth_port = 8443": f"booth_port = {ports['booth']}",
            "admin_port = 8444": f"admin_port = {ports['admin']}",
        },
    )
    cfg = config.load(path)
    keys.init(cfg)
    refusing = {"/readyz": (200, {}, b'{"status":"ready","model_client_errors":["extraction"]}')}
    for name, port in ports.items():
        serve(refusing if name == "inference" else READY, port)
    report = health.collect(cfg, database=False)
    jsonschema.validate(report, health.schema())
    check = by_name(report)["model.client_errors"]
    assert (check["status"], check["code"], check["required"]) == ("warn", "repeated_4xx", False)
    assert check["detail"]["lanes"] == "extraction"
    assert health.exit_code(report) == 0


def test_no_refusals_and_an_older_service_are_not_warnings(pod) -> None:
    report = health.collect(pod(), database=False)
    assert by_name(report)["model.client_errors"]["status"] == "skipped"  # READY names no lanes


def test_ready_gate_waits_on_own_checks_and_reports_the_outside_services(pod) -> None:
    """N8: in production an endpoint that does not answer is a required failure of the report, and the
    report fails; the installer's gate still opens, because every check of ours is fine."""
    cfg = pod(phase="production")  # the example model address: nothing listens there
    report = health.collect(cfg, database=False, timeout=0.5)
    checks = by_name(report)
    assert checks["endpoint.model"] == {**checks["endpoint.model"], "status": "fail", "code": "unreachable"}
    assert report["status"] == "fail" and health.exit_code(report) == 1
    gate = health.ready_gate(report)
    assert gate["ready"] is True and gate["blocked_by"] is None and gate["own_failing"] == []
    down = {e["name"]: e["code"] for e in gate["external_down"]}
    assert down["endpoint.model"] == "unreachable" and set(down) <= {
        "endpoint.model", "endpoint.stt", "endpoint.tts", "endpoint.appointments",
    }  # fmt: skip
    blocked = health.ready_gate(report, require_external=True)
    assert blocked["ready"] is False and blocked["blocked_by"] == "external"


def test_ready_gate_shuts_on_any_own_check(pod) -> None:
    report = health.collect(pod(ready=False, phase="production"), database=False, timeout=0.5)
    gate = health.ready_gate(report)
    assert gate["ready"] is False and gate["blocked_by"] == "own"
    assert {"name": "process.api", "status": "fail", "code": "unreachable"} in gate["own_failing"]
    assert gate["external_down"], "the outside services are still listed"
    for own in ("secrets", "database", "database.owner", "keys", "content", "knowledge"):
        doc = {"checks": [
            {"name": "process.api", "status": "ok", "code": "ready", "required": True},
            {"name": own, "status": "fail", "code": "x", "required": True},
        ]}  # fmt: skip
        assert health.ready_gate(doc)["blocked_by"] == "own", own
        doc["checks"][1]["status"] = "warn"
        assert health.ready_gate(doc)["ready"], f"{own}: a warning does not shut the gate"
    advisory = {"checks": [
        {"name": "process.api", "status": "ok", "code": "ready", "required": True},
        {"name": "clock_offset", "status": "fail", "code": "offset_not_applied", "required": True},
        {"name": "certificate.model", "status": "fail", "code": "expired", "required": False},
    ]}  # fmt: skip
    assert health.ready_gate(advisory)["ready"], "only the checks of our own processes and data gate"
    assert health.ready_gate({"checks": []})["own_failing"][0]["code"] == "no_process_reported"
    assert [health.scope(n) for n in ("process.api", "knowledge", "endpoint.tts", "tls")] == [
        "own", "own", "external", "other",
    ]  # fmt: skip


def _job(cfg, job: str, **doc) -> None:
    folder = cfg.run_dir / config.JOBS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{job}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_each_retention_round_s_last_run_is_a_check(pod) -> None:
    import datetime as dt

    cfg = pod()
    now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.UTC)
    # Never ran: a failure, advisory (it never stops the pod from serving patients).
    checks = {c["name"]: c for c in health.check_jobs(cfg, now)}
    assert set(checks) == {"retention.research", "retention.traces", "retention.session_clips"}
    never = ("fail", "never_ran", False)
    assert all((c["status"], c["code"], c["required"]) == never for c in checks.values())
    _job(
        cfg,
        "traces",
        scheduled=True,
        interval_s=3600,
        last_run_at="2026-12-23T11:30:00Z",
        last_ok_at="2026-12-23T11:30:00Z",
        last_outcome="ok",
        last_counts={"sealed": 1, "deleted": 4},
    )
    ok = health.check_job(cfg, "traces", now)
    assert (ok["status"], ok["code"]) == ("ok", "ran")
    assert ok["detail"] == {
        "interval_s": 3600,
        "outcome": "ok",
        "last_run_at": "2026-12-23T11:30:00Z",
        "last_ok_at": "2026-12-23T11:30:00Z",
        "hours_since": 0.5,
        "sealed": 1,
        "deleted": 4,
    }
    # Within its period plus the grace hour: still fine; past it: overdue.
    _job(cfg, "traces", scheduled=True, interval_s=3600, last_ok_at="2026-12-23T10:01:00Z", last_outcome="ok")
    assert health.check_job(cfg, "traces", now)["code"] == "ran"
    _job(cfg, "traces", scheduled=True, interval_s=3600, last_ok_at="2026-12-23T09:59:00Z", last_outcome="ok")
    late = health.check_job(cfg, "traces", now)
    assert (late["status"], late["code"], late["detail"]["hours_since"]) == ("warn", "overdue", 2.0)
    # A failed round after a recent good one; a round that never succeeded.
    _job(
        cfg,
        "research",
        scheduled=True,
        interval_s=21600,
        last_ok_at="2026-12-23T08:00:00Z",
        last_run_at="2026-12-23T11:00:00Z",
        last_outcome="failed",
        last_error="OSError",
    )
    failed = health.check_job(cfg, "research", now)
    assert (failed["status"], failed["code"]) == ("warn", "last_round_failed")
    assert failed["detail"]["error"] == "OSError"
    _job(cfg, "research", scheduled=True, interval_s=21600, last_outcome="failed", last_error="TimeoutError")
    assert health.check_job(cfg, "research", now)["code"] == "never_succeeded"
    # Not run in this configuration; an unreadable record.
    _job(cfg, "research", scheduled=False, reason="previsit_off")
    off = health.check_job(cfg, "research", now)
    assert (off["status"], off["code"]) == ("skipped", "not_scheduled")
    assert off["detail"] == {"reason": "previsit_off"}
    (cfg.run_dir / config.JOBS_DIR / "session_clips.json").write_text("{", encoding="utf-8")
    assert health.check_job(cfg, "session_clips", now)["code"] == "unreadable"


def test_the_report_carries_the_retention_checks_and_they_never_fail_the_exit_code(pod) -> None:
    cfg = pod()
    report = health.collect(cfg, database=False)
    jsonschema.validate(report, health.schema())
    checks = by_name(report)
    assert checks["retention.traces"]["code"] == "never_ran"
    assert health.scope("retention.traces") == "other"
    assert health.exit_code(report) == 0
    assert "retention.traces" in health.format_text(report)


@pytest.mark.parametrize(
    ("answer", "status", "code"),
    [
        ((200, {}, b'{"state":"set"}'), "ok", "set"),
        ((200, {}, b'{"state":"default"}'), "ok", "default"),
        ((200, {}, b'{"state":"missing"}'), "warn", "missing"),
        ((404, {}, b"{}"), "skipped", "unknown"),  # a speech service from before decision 202
    ],
)
def test_vida_on_prem_voice_row(pod, serve, answer, status, code) -> None:
    """Owner decision 202: Vida's male voice of the pod's text-to-speech is set, the service's default, or
    missing (his told confirmations are then Vela's). Advisory, never a voice name."""
    cfg = pod(ready=False)
    serve({**READY, "/voice/vida": answer}, cfg.inference.port)
    check = by_name(health.collect(cfg, database=False, timeout=1.0))["voice.vida_on_prem"]
    assert (check["status"], check["code"], check["required"]) == (status, code, False)
    assert check["detail"] == {}


def test_favicons_are_checked_on_both_gateways(pod, monkeypatch) -> None:
    """#444: ``/favicon.ico`` and ``/favicon.svg`` on the booth and the admin gateway, 200 with an image."""
    cfg = pod()
    asked: list[str] = []

    def fetch(url: str, timeout: float):
        asked.append(url)
        return (200, "image/svg+xml" if url.endswith(".svg") else "image/x-icon", 10)

    monkeypatch.setattr(health, "_fetch", fetch)
    check = health.check_favicons(cfg, 1.0)
    assert check["status"] == "ok" and len(asked) == 4
    assert {u.rsplit(":", 1)[1].split("/", 1)[0] for u in asked} == {str(cfg.booth_port), str(cfg.admin_port)}

    def half(url: str, timeout: float):
        return (404, "", 0) if "favicon.ico" in url else (200, "image/svg+xml", 9)

    monkeypatch.setattr(health, "_fetch", half)
    check = health.check_favicons(cfg, 1.0)
    assert check["status"] == "warn" and check["code"] == "favicon_not_served"
    assert check["detail"]["admin_favicon_ico"] == "http_404"


def test_the_consent_texts_check_is_ok_on_a_complete_knowledge_directory(tree) -> None:
    cfg = config.load(tree())
    assert health.check_consent_texts(cfg) == {
        "name": "consent_texts", "status": "ok", "required": True, "code": "readable", "ms": 0, "detail": {}
    }  # fmt: skip


def test_without_its_consent_texts_the_pod_is_reported_degraded_never_down(pod) -> None:
    """Owner decision 2026-12-26 (option B): the api starts, staff screens work, and health makes the
    degraded state obvious: check consent_texts (warn, degraded_missing, its reason), a DEGRADED line on
    standard error, and the installer's ready gate stays open."""
    cfg = pod()
    root = cfg.knowledge.resolve()
    (root / "content/consent/text_sha256.json").unlink()
    verify.write_manifest(root, pack_revision="1")  # a kit built without the folder: whole, only that missing
    report = health.collect(cfg, database=False)
    knowledge = by_name(report)["knowledge"]  # verify's finding: a warning, never a failure
    assert (knowledge["status"], knowledge["code"]) == ("warn", "consent_texts_missing"), knowledge
    jsonschema.validate(report, health.schema())
    check = by_name(report)["consent_texts"]
    assert (check["status"], check["code"]) == ("warn", "degraded_missing")
    assert check["detail"] == {
        "state": "degraded",
        "reason": "no consent can be taken; patients are sent to staff",
        "file": "content/consent/text_sha256.json",
    }
    assert report["status"] != "ok"
    assert health.ready_gate(report)["ready"], "never shuts the ready gate: the pod runs, degraded"
    loud = [line for line in health.attention(report) if line.startswith("DEGRADED:")]
    assert loud == [
        "DEGRADED: the consent texts (knowledge/content/consent/text_sha256.json) are missing: no consent "
        "can be taken and every patient is sent to staff; staff screens work. Install a complete kit."
    ]
