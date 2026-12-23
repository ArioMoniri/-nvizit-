from __future__ import annotations

import json
import os
import resource
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import SECRETS

from onvizit_ctl import cli, config, health, keys, libc, supervisor


def run(capsys: pytest.CaptureFixture[str], *argv: str | Path) -> tuple[int, str, str]:
    code = cli.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def test_env_prints_the_redacted_environment(tree, capsys) -> None:
    path = tree()
    code, out, _ = run(capsys, "--config", path, "env", "api")
    assert code == 0
    assert f"ONVIZIT_CONFIG_FILE={path}\n" in out
    assert "ONVIZIT_DATABASE_PASSWORD=<set>\n" in out
    for value in SECRETS.values():
        assert value not in out


def test_config_file_from_the_environment(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONVIZIT_CONFIG_FILE", str(tree()))
    assert run(capsys, "env", "gateway-booth")[0] == 0


def test_config_check_and_mistakes_exit_2(tree, capsys, tmp_path: Path) -> None:
    path = tree()
    code, out, _ = run(capsys, "--config", path, "config", "check")
    assert (code, out.splitlines()[0]) == (0, "config: ok (commissioning)")
    assert "api" in out and "gateway-admin" in out
    code, _, err = run(capsys, "--config", tmp_path / "missing.toml", "env", "api")
    assert code == 2 and err.startswith("onvizitctl: ")
    code, _, err = run(capsys, "--config", path, "env", "metrics")
    assert code == 2 and "unknown process" in err


def test_no_command_takes_a_secret_as_an_argument() -> None:
    """Secrets come from a prompt or a file: no option anywhere is named like a secret value."""
    parser = cli.build_parser()

    def options(p) -> list[str]:
        found = []
        for action in p._actions:
            found += list(action.option_strings) + ([action.dest] if not action.option_strings else [])
            for sub in (
                (getattr(action, "choices", None) or {}).values()
                if hasattr(action, "choices") and isinstance(action.choices, dict)
                else ()
            ):
                found += options(sub)
        return found

    names = options(parser)
    assert "--from-file" in names and "--passphrase-file" in names
    for name in names:
        assert not any(word in name.lower() for word in ("password", "token", "secret-value")), name
        assert name.lower() not in ("--passphrase", "--value", "--key", "value")


def test_secrets_set_reads_a_file_or_a_prompt(
    tree, capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    source = tmp_path / "pw"
    source.write_text("from-file-canary\n")
    code, out, err = run(
        capsys, "--config", path, "secrets", "set", "ONVIZIT_DATABASE_PASSWORD", "--from-file", source
    )
    assert code == 0 and "from-file-canary" not in out + err
    assert config.read_secrets(config.load(path))["ONVIZIT_DATABASE_PASSWORD"] == source.read_text().strip()
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": "from-prompt-canary")
    code, out, err = run(capsys, "--config", path, "secrets", "set", "ONVIZIT_LLM_API_KEY")
    assert code == 0 and "from-prompt-canary" not in out + err
    assert config.read_secrets(config.load(path))["ONVIZIT_LLM_API_KEY"] == "from-prompt-canary"


def test_secrets_set_from_file_dash_reads_standard_input(
    tree, capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``--from-file -``: what the machine's onvizitctl hands over after it opened the file itself (as
    root), so a root-owned 0600 file works although the command runs as the service account."""
    import io

    path = tree()
    monkeypatch.setattr(sys, "stdin", io.StringIO("stdin-canary\n"))
    code, out, err = run(
        capsys, "--config", path, "secrets", "set", "ONVIZIT_LLM_API_KEY", "--from-file", "-"
    )
    assert code == 0 and "stdin-canary" not in out + err
    assert config.read_secrets(config.load(path))["ONVIZIT_LLM_API_KEY"] == "stdin-canary"
    unreadable = tmp_path / "missing"
    code, _, err = run(
        capsys, "--config", path, "secrets", "set", "ONVIZIT_LLM_API_KEY", "--from-file", unreadable
    )
    assert code == 2 and "--from-file - < FILE" in err and "machine's onvizitctl" in err


def test_the_help_says_who_opens_the_file(capsys) -> None:
    assert "root's 0600 file works" in (cli.__doc__ or "")
    with pytest.raises(SystemExit):
        cli.main(["secrets", "--help"])
    assert "root-owned 0600" in " ".join(capsys.readouterr().out.split())


def test_keys_init_check_export(tree, capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree(secrets=False)
    code, _, err = run(capsys, "--config", path, "keys", "check")
    assert code == 1 and "keys.kek_file: key_file_missing" in err
    code, out, _ = run(capsys, "--config", path, "keys", "init")
    assert code == 0 and "created keys.kek_file" in out
    cfg = config.load(path)
    for value in config.read_secrets(cfg).values():
        assert value not in out
    assert run(capsys, "--config", path, "keys", "check")[0] == 0
    phrase = tmp_path / "phrase"
    phrase.write_text("correct horse battery\n")
    out_file = tmp_path / "escrow.json"
    code, out, _ = run(
        capsys, "--config", path, "keys", "export", "--to", out_file, "--passphrase-file", phrase
    )
    assert code == 0 and "correct horse" not in out
    assert keys.read_export(out_file, "correct horse battery")["kek.bin"] == cfg.kek_file.read_bytes()
    answers = iter(["typed passphrase 1", "typed passphrase 2"])
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": next(answers))
    code, _, err = run(capsys, "--config", path, "keys", "export", "--to", tmp_path / "other.json")
    assert code == 2 and "do not match" in err


def test_verify_exit_codes_and_json(tree, capsys) -> None:
    path = tree()
    code, out, _ = run(capsys, "--config", path, "verify")
    assert code == 0 and out.startswith("verify: ok")
    cfg = config.load(path)
    (cfg.clips / "aa11.mp3").unlink()
    code, out, _ = run(capsys, "--config", path, "verify", "--json")
    assert code == 1
    doc = json.loads(out)
    assert doc["ok"] is False and doc["findings"] == [
        {"code": "clip_missing", "path": "aa11.mp3", "severity": "error"}
    ]
    code, out, _ = run(capsys, "--config", path, "verify")
    assert code == 1 and "error clip_missing aa11.mp3" in out


def test_knowledge_manifest_writes_the_index(tmp_path: Path, capsys) -> None:
    root = tmp_path / "k"
    (root / "content/packs").mkdir(parents=True)
    (root / "content/packs/a.yaml").write_text("id: a\n")
    code, out, _ = run(capsys, "knowledge", "manifest", root, "--pack-revision", "20")
    assert code == 0
    doc = json.loads((root / "KNOWLEDGE.json").read_text())
    assert doc["pack_revision"] == "20" and out.strip() == doc["knowledge_hash"]


def test_health_json_and_exit_code(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree()
    report = {
        "schema": "onvizit.health/1",
        "phase": "commissioning",
        "status": "fail",
        "generated_at": "x",
        "checks": [],
    }
    monkeypatch.setattr(health, "collect", lambda cfg, **_: report)
    code, out, _ = run(capsys, "--config", path, "health", "--json")
    assert code == 1 and json.loads(out) == report
    report["status"] = "warn"
    code, out, _ = run(capsys, "--config", path, "health")
    assert code == 0 and out.startswith("health: warn")


def _production_report(*, api: str = "ok") -> dict:
    def check(name: str, status: str, code: str, required: bool = True) -> dict:
        return {"name": name, "status": status, "required": required, "code": code, "ms": 0, "detail": {}}

    return {
        "schema": "onvizit.health/1",
        "phase": "production",
        "status": "fail",
        "generated_at": "2026-12-23T08:00:00Z",
        "checks": [
            check("secrets", "ok", "readable"),
            check("process.api", api, "ready" if api == "ok" else "unreachable"),
            check("process.gateway-booth", "ok", "ready"),
            check("database", "ok", "reachable"),
            check("keys", "ok", "usable"),
            check("knowledge", "ok", "verified"),
            check("content", "ok", "readable"),
            check("endpoint.model", "fail", "unreachable"),
            check("endpoint.stt", "ok", "reachable"),
        ],
    }


def test_health_ready_waits_on_our_own_processes_only(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    """N8: the hospital's model service refusing connections in the production phase fails `health`
    (exit 1) but not the installer's ready gate (`health --ready`); --require-external brings it back."""
    path = tree()
    report = _production_report()
    monkeypatch.setattr(health, "collect", lambda cfg, **_: report)
    code, _, _ = run(capsys, "--config", path, "health", "--json")
    assert code == 1, "plain health still fails on a required endpoint"
    code, out, _ = run(capsys, "--config", path, "health", "--ready")
    assert code == 0, out
    assert "ready: yes (own processes and data)" in out
    assert "outside service: endpoint.model fail (unreachable); not waited on" in out
    code, out, _ = run(capsys, "--config", path, "health", "--ready", "--json")
    assert code == 0 and json.loads(out) == report, "the JSON stays the schema's report"
    code, out, _ = run(capsys, "--config", path, "health", "--ready", "--require-external")
    assert code == 1 and "waited on: --require-external" in out
    monkeypatch.setattr(health, "collect", lambda cfg, **_: _production_report(api="fail"))
    code, out, _ = run(capsys, "--config", path, "health", "--ready")
    assert code == 1 and "  not ready: process.api fail (unreachable)" in out


def test_selfcheck_runs_every_part_and_says_what_is_not_run(
    tree, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    keys.init(config.load(path))
    ok = {
        "schema": "onvizit.health/1",
        "phase": "commissioning",
        "status": "ok",
        "generated_at": "x",
        "checks": [],
    }
    monkeypatch.setattr(health, "collect", lambda cfg, **_: ok)
    code, out, _ = run(capsys, "--config", path, "selfcheck", "--json")
    doc = json.loads(out)
    assert code == 0
    assert [p["name"] for p in doc["parts"]] == ["config", "keys", "knowledge", "health", "lanes"]
    assert doc["parts"][-1] == {"name": "lanes", "status": "not_run", "code": "see_onvizitctl_eval"}
    assert doc["status"] == "ok"
    config.load(path).kek_file.chmod(0o644)
    code, out, _ = run(capsys, "--config", path, "selfcheck")
    assert code == 1 and "fail keys" in out


def test_exec_replaces_the_process_with_the_rendered_environment(
    tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    seen: dict[str, object] = {}

    def fake_execve(program: str, argv: list[str], env: dict[str, str]) -> None:
        seen.update(program=program, argv=argv, env=env, core=resource.getrlimit(resource.RLIMIT_CORE)[0])
        raise SystemExit(0)

    monkeypatch.setattr(os, "execve", fake_execve)
    monkeypatch.setenv("ONVIZIT_LEAK_CANARY", "from-parent")
    with pytest.raises(SystemExit):
        cli.main(["--config", str(path), "exec", "gateway-admin"])
    assert seen["program"] == sys.executable
    assert seen["argv"][1:] == ["-m", "onvizit_gateway.app", "--panel", "admin"]
    assert seen["env"]["ONVIZIT_GATEWAY_PANEL"] == "admin"
    assert "ONVIZIT_LEAK_CANARY" not in seen["env"] and "PATH" in seen["env"]
    assert seen["core"] == 0


def test_status_stop_restart_without_a_running_stack(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree()
    monkeypatch.setattr(cli.systemd, "available", lambda **_: False)
    code, out, _ = run(capsys, "--config", path, "status")
    assert code == 3 and "not running" in out
    assert run(capsys, "--config", path, "stop")[0] == 3
    code, _, err = run(capsys, "--config", path, "restart", "api")
    assert code == 3 and "not running" in err
    code, _, err = run(capsys, "--config", path, "restart", "metrics")
    assert code == 2 and "unknown process" in err


def test_restart_goes_to_systemd_when_no_supervisor_runs(
    tree, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.systemd, "available", lambda **_: True)
    monkeypatch.setattr(cli.subprocess, "call", lambda argv: calls.append(argv) or 0)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert run(capsys, "--config", path, "restart", "gateway-booth")[0] == 0
    assert calls == [["systemctl", "restart", "onvizit-gateway-booth.service"]]


def test_a_pod_installed_for_the_supervisor_never_asks_systemd(
    tree, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Installed with `--service-manager none` on a machine booted by systemd: no supervisor means the
    stack is down. Asking systemd would report a pattern that matches no unit as fine, and the installer
    would wait for a stop that never comes."""
    path = tree(service_manager="none")
    monkeypatch.setattr(cli.systemd, "available", lambda **_: True)

    def no_systemd(argv: list[str]) -> int:
        raise AssertionError(f"asked systemd: {argv}")

    monkeypatch.setattr(cli.subprocess, "call", no_systemd)
    code, out, _ = run(capsys, "--config", path, "status")
    assert code == 3 and "not running" in out
    assert run(capsys, "--config", path, "stop")[0] == 3
    code, _, err = run(capsys, "--config", path, "restart", "api")
    assert code == 3 and "not running" in err


def test_a_pod_installed_for_systemd_asks_systemd(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree(service_manager="systemd")
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.systemd, "available", lambda **_: False)
    monkeypatch.setattr(cli.subprocess, "call", lambda argv: calls.append(argv) or 0)
    monkeypatch.setattr(os, "geteuid", lambda: 0)
    assert run(capsys, "--config", path, "stop")[0] == 0
    assert calls == [["systemctl", "stop", "onvizit.target"]]


def test_systemd_render_writes_units(tree, capsys, tmp_path: Path) -> None:
    path = tree()
    out_dir = tmp_path / "units"
    code, out, _ = run(
        capsys, "--config", path, "systemd", "render", "--out", out_dir, "--service-user", "onvizit"
    )
    assert code == 0
    assert sorted(p.name for p in out_dir.iterdir()) == [
        "onvizit-api.service", "onvizit-backup.service", "onvizit-backup.timer",
        "onvizit-gateway-admin.service", "onvizit-gateway-booth.service",
        "onvizit-inference.service", "onvizit.target",
    ]  # fmt: skip
    assert "User=onvizit" in (out_dir / "onvizit-api.service").read_text()
    assert "systemctl" in out  # the next step is printed, not run


def test_admin_and_device_commands_run_the_api_tool_with_the_api_environment(
    tree, capsys, monkeypatch
) -> None:
    path = tree()
    calls: list[tuple[list[str], dict[str, str]]] = []
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: calls.append((argv, env)) or 0)
    assert run(capsys, "--config", path, "admin", "create-first", "--username", "ops-admin-1")[0] == 0
    assert run(capsys, "--config", path, "device", "add", "--label", "kiosk-1")[0] == 0
    assert run(capsys, "--config", path, "migrate")[0] == 0
    (argv, env), (argv2, _), (argv3, _) = calls
    assert argv[0] == sys.executable and argv[-3:] == ["create-first-admin", "--username", "ops-admin-1"]
    assert env["ONVIZIT_DATABASE_PASSWORD"] == SECRETS["ONVIZIT_DATABASE_PASSWORD"]
    assert env["ONVIZIT_DEPLOYMENT"] == "onprem"
    assert argv2[-3:] == ["device-add", "--label", "kiosk-1"]
    assert argv3[1:] == ["-m", "onvizit_api.migrate"]


def test_ops_red_runs_the_api_tool_with_the_since(tree, capsys, monkeypatch) -> None:
    """`onvizitctl ops red --since 24h`: the dashboard's red counts from the database (no caller token)."""
    path = tree()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: calls.append(argv) or 0)
    assert run(capsys, "--config", path, "ops", "red")[0] == 0
    assert run(capsys, "--config", path, "ops", "red", "--since", "7d")[0] == 0
    assert calls[0][-4:] == ["ops", "red", "--since", "24h"] and calls[1][-1] == "7d"


def test_run_refuses_stand_ins_that_are_not_installed(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree(stubs=("model",))
    monkeypatch.setattr(cli, "_module_installed", lambda name: name != "onvizit_devtools")
    code, _, err = run(capsys, "--config", path, "run")
    assert code == 2 and "onvizit_devtools" in err


def test_run_and_control_commands_end_to_end(tree, tmp_path: Path) -> None:
    """`run` as a real process with stand-in commands: status, restart and stop reach it."""
    path = tree()
    cfg = config.load(path)
    keys.init(cfg)
    script = f"""
import dataclasses, sys, time
from onvizit_ctl import cli, processes
real = processes.table
def table(cfg, python=sys.executable):
    return tuple(
        dataclasses.replace(s, argv=(sys.executable, "-c", "import time; time.sleep(120)"))
        for s in real(cfg, python)
    )
processes.table = table
cli.READY_PROBE = False
raise SystemExit(cli.main(["--config", {str(path)!r}, "run"]))
"""
    proc = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", script], stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT
    )
    try:
        from test_supervisor import wait_for

        def all_running() -> bool:
            state = supervisor.status(cfg.run_dir) or {"processes": {}}
            return len(state["processes"]) == 4 and all(
                p["state"] == "running" for p in state["processes"].values()
            )

        wait_for(all_running, timeout=20)
        first = supervisor.status(cfg.run_dir)["processes"]
        base = [sys.executable, "-m", "onvizit_ctl", "--config", str(path)]
        status = subprocess.run([*base, "status", "--json"], capture_output=True, text=True, check=False)  # noqa: S603
        assert status.returncode == 0 and set(json.loads(status.stdout)["processes"]) == set(first)
        assert subprocess.run([*base, "restart", "gateway-booth"], check=False).returncode == 0  # noqa: S603
        wait_for(
            lambda: (
                all_running()
                and supervisor.status(cfg.run_dir)["processes"]["gateway-booth"]["pid"]
                != first["gateway-booth"]["pid"]
            )
        )
        assert supervisor.status(cfg.run_dir)["processes"]["api"]["pid"] == first["api"]["pid"]
        assert subprocess.run([*base, "stop"], check=False).returncode == 0  # noqa: S603
        assert proc.wait(timeout=30) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    assert supervisor.status(cfg.run_dir) is None


def test_preflight_reports_the_c_library_and_needs_no_bootstrap_file(
    capsys, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Owner decision 67: the first installer step. It runs before any file of ours exists on the pod."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ONVIZIT_CONFIG_FILE", raising=False)
    code, out, err = run(capsys, "preflight")
    assert code == 0 and err == ""
    lines = out.splitlines()
    assert lines[0].startswith("C library: ") and "the installed wheels need" in lines[0]
    assert lines[1] in ("root: yes", "root: no (not needed)")
    assert lines[2].startswith("service manager: ")

    code, out, _ = run(capsys, "preflight", "--json")
    doc = json.loads(out)
    assert code == 0 and doc["schema"] == "onvizit.preflight/1"
    assert doc["libc"]["code"] == "meets_wheels" and set(doc) == {"schema", "libc", "root", "service_manager"}

    old = libc.judge(libc.Libc("glibc", (2, 17)), libc.need([["manylinux_2_34_x86_64"]]))
    monkeypatch.setattr(libc, "check", lambda: old)
    code, out, err = run(capsys, "preflight")
    assert code == 1
    assert "glibc 2.17" in err and "glibc 2.34 or newer" in err


def test_migrate_fails_when_the_tables_belong_to_another_login(
    tree, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: 0)
    verdict = {"status": "ok", "code": "owns_tables"}
    monkeypatch.setattr(health, "check_table_owner", lambda cfg, password, timeout: dict(verdict))
    assert run(capsys, "--config", path, "migrate")[0] == 0
    verdict.update(status="fail", code="not_table_owner")
    code, _, err = run(capsys, "--config", path, "migrate")
    assert code == 1 and "owner of the pre-visit tables" in err
    verdict.update(status="skipped", code="driver_missing")
    assert run(capsys, "--config", path, "migrate")[0] == 0
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: 5)
    assert run(capsys, "--config", path, "migrate")[0] == 5


class _Ran:
    """subprocess.run as the ctl calls the api's tool: the command line and what goes on its stdin."""

    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[tuple[list[str], str | None, dict[str, str]]] = []

    def __call__(self, argv, env, input=None, text=None, check=None):  # noqa: A002
        self.calls.append((argv, input, env))
        return type("Done", (), {"returncode": self.code})()


def test_settings_get_and_set_run_the_api_tool_with_the_value_on_stdin(
    tree, capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    ran, called = _Ran(), []
    monkeypatch.setattr(cli.subprocess, "run", ran)
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: called.append(argv) or 0)
    assert run(capsys, "--config", path, "settings", "get")[0] == 0
    assert run(capsys, "--config", path, "settings", "get", "appointments.url")[0] == 0
    assert called[0][-2:] == ["settings", "get"] and called[1][-3:] == ["settings", "get", "appointments.url"]
    assert (
        run(capsys, "--config", path, "settings", "set", "appointments.url", "http://10.0.0.5:8090/r")[0] == 0
    )
    template = tmp_path / "template.json"
    template.write_text('{"sorgu": {"kimlikNo": "{tc}"}}\n')
    argv = ["settings", "set", "appointments.request_template", "--from-file", str(template)]
    assert run(capsys, "--config", path, *argv)[0] == 0
    monkeypatch.setattr(sys, "stdin", type("In", (), {"read": staticmethod(lambda: "GET\n")})())
    assert run(capsys, "--config", path, "settings", "set", "appointments.method", "--from-file", "-")[0] == 0
    (first, url, env), (second, body, _), (third, method, _) = ran.calls
    assert first[-3:] == ["settings", "set", "appointments.url"] and url == "http://10.0.0.5:8090/r"
    assert "http://10.0.0.5:8090/r" not in first  # the value goes on standard input
    assert second[-1] == "appointments.request_template" and body == template.read_text()
    assert (third[-1], method) == ("appointments.method", "GET\n")
    assert env["ONVIZIT_DEPLOYMENT"] == "onprem" and env["ONVIZIT_DATABASE_PASSWORD"]
    for bad in (
        ["settings", "set", "appointments.url"],
        ["settings", "set", "appointments.url", "x", "--from-file", str(template)],
        ["settings", "get", "appointments.url", "x"],
        ["settings", "set", "appointments.url", "--from-file", str(tmp_path / "missing")],
    ):
        code, _, err = run(capsys, "--config", path, *bad)
        assert code == 2 and err.startswith("onvizitctl: "), bad
    failed = _Ran(code=2)
    monkeypatch.setattr(cli.subprocess, "run", failed)
    assert run(capsys, "--config", path, "settings", "set", "appointments.timeout_ms", "1")[0] == 2


def test_a_panel_secret_goes_to_the_api_tool_and_a_file_secret_stays_in_the_file(
    tree, capsys, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    ran = _Ran()
    monkeypatch.setattr(cli.subprocess, "run", ran)
    source = tmp_path / "key"
    source.write_text("panel-key-canary\n")
    code, out, err = run(
        capsys, "--config", path, "secrets", "set", "appointments.api_key", "--from-file", source
    )
    assert code == 0 and "panel-key-canary" not in out + err
    ((argv, stdin, env),) = ran.calls
    assert argv[-3:] == ["secret", "set", "appointments.api_key"] and "panel-key-canary" not in " ".join(argv)
    assert stdin == "panel-key-canary\n" and env["ONVIZIT_DEPLOYMENT"] == "onprem"
    before = config.read_secrets(config.load(path))
    monkeypatch.setattr("getpass.getpass", lambda _prompt="": "typed-canary")
    assert run(capsys, "--config", path, "secrets", "set", "model.api_key")[0] == 0
    assert ran.calls[-1][1] == "typed-canary\n"
    assert config.read_secrets(config.load(path)) == before  # the bootstrap secrets file is untouched
    with pytest.raises(SystemExit):
        cli.main(["--config", str(path), "secrets", "set", "unknown.api_key"])
