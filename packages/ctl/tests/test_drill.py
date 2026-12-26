"""Issue 15: ``onvizitctl db drill`` (backup, canaries, restore, checks) and ``onvizitctl slo``."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from onvizit_ctl import cli, drill, health


def run(capsys: pytest.CaptureFixture[str], *argv: str | Path) -> tuple[int, str, str]:
    code = cli.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


def tc_ok(tc: str) -> bool:
    d = [int(c) for c in tc]
    return (
        len(d) == 11
        and d[0] != 0
        and ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10 == d[9]
        and sum(d[:10]) % 10 == d[10]
    )


def test_synthetic_tc_has_valid_check_digits_and_the_test_prefix() -> None:
    for seed in range(50):
        digits = iter([(seed * 7 + i) % 10 for i in range(6)])
        tc = drill.synthetic_tc(lambda _n, it=digits: next(it))
        assert tc.startswith("990") and tc_ok(tc), tc
    assert tc_ok(drill.synthetic_tc())


class FakeConn:
    """The statements :class:`drill.Db` sends, over a dict of tables (a "database")."""

    def __init__(self, store: dict[str, Any]) -> None:
        self.store = store
        self.closed = False

    async def execute(self, sql: str, *args: Any) -> None:
        patients = self.store["tables"]["acceptance_patient"]
        if sql.startswith("DELETE"):
            labels = args[0] if isinstance(args[0], list) else [args[0]]
            patients[:] = [p for p in patients if p["label"] not in labels]
        else:
            assert tc_ok(args[1]) and args[1].startswith("990")
            patients.append({"label": args[0], "tc": args[1]})

    async def fetch(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        if "pg_tables" in sql:
            return [{"tablename": t} for t in sorted(self.store["tables"])]
        return [p for p in self.store["tables"]["acceptance_patient"] if p["label"] in args[0]]

    async def fetchval(self, sql: str) -> Any:
        if "alembic_version" in sql:
            return self.store["revision"]
        name = sql.split('"')[1]
        return len(self.store["tables"][name])

    async def close(self) -> None:
        self.closed = True


class FakePod:
    def __init__(self, *, restore_fails: bool = False, busy: bool = False, lose_rows: bool = False) -> None:
        self.store: dict[str, Any] = {
            "tables": {"acceptance_patient": [], "events": [1, 2, 3], "medlog": [1]},
            "revision": "0019_eval_runs",
        }
        self.dumps: dict[Path, Any] = {}
        self.restore_fails, self.busy, self.lose_rows = restore_fails, busy, lose_rows
        self.running = True
        self.log: list[str] = []

    async def connect(self) -> FakeConn:
        return FakeConn(self.store)

    def backup(self, dest: Path) -> Path:
        dest.write_bytes(b"PGDMP")
        self.dumps[dest] = json.loads(json.dumps(self.store))
        if self.busy:
            self.store["tables"]["events"].append(4)
        self.log.append("backup")
        return dest

    def stop(self) -> bool:
        self.running = False
        self.log.append("stop")
        return True

    def restore(self, source: Path) -> None:
        assert not self.running
        if self.restore_fails:
            raise RuntimeError("pg_restore failed")
        self.store.clear()
        self.store.update(json.loads(json.dumps(self.dumps[source])))
        if self.lose_rows:
            self.store["tables"]["events"].pop()
        self.log.append("restore")

    def boot(self) -> bool:
        self.running = True
        self.log.append("boot")
        return True

    def steps(self, said: list[str]) -> drill.Steps:
        return drill.Steps(self.backup, self.stop, self.restore, self.boot, lambda: (True, "ok"), said.append)


def test_the_drill_restores_the_backup_and_checks_it(tmp_path: Path, capsys) -> None:
    pod, said = FakePod(), []
    dump = tmp_path / "d.dump"
    rows = drill.run(drill.Db(pod.connect), pod.steps(said), dump)
    assert pod.log == ["backup", "stop", "restore", "boot"]
    assert all(r.ok for r in rows), rows
    names = [r.name for r in rows]
    assert names[:3] == ["backup", "stop", "restore"] and names[-1] == "total"
    assert "canary written after the backup" in names and "hash chains" in names
    assert pod.store["tables"]["acceptance_patient"] == []  # canary A deleted again
    assert not dump.exists()  # removed without --keep-dump
    assert drill.main_output(rows) == 0
    assert capsys.readouterr().out.rstrip().endswith("restore drill: PASS")
    assert any("restore" in line for line in said)


def test_a_restore_that_loses_rows_or_fails_is_reported(tmp_path: Path) -> None:
    pod = FakePod(lose_rows=True)
    rows = drill.run(drill.Db(pod.connect), pod.steps([]), tmp_path / "d.dump", keep_dump=True)
    counts = next(r for r in rows if r.name == "row counts")
    assert not counts.ok and counts.code == "differ: events"
    assert (tmp_path / "d.dump").exists()
    assert drill.main_output(rows) == 1

    pod = FakePod(restore_fails=True)
    rows = drill.run(drill.Db(pod.connect), pod.steps([]), tmp_path / "e.dump")
    assert [(r.name, r.ok) for r in rows][-2:] == [("restore", False), ("start", True)]
    assert pod.running  # started again after the failed restore


def test_a_busy_pod_is_not_drilled(tmp_path: Path) -> None:
    pod = FakePod(busy=True)
    rows = drill.run(drill.Db(pod.connect), pod.steps([]), tmp_path / "d.dump")
    assert rows[-1].name == "idle" and not rows[-1].ok
    assert pod.log == ["backup"]  # nothing stopped


def test_a_failed_stop_ends_the_drill(tmp_path: Path) -> None:
    pod = FakePod()
    steps = pod.steps([])
    steps.stop = lambda: False
    rows = drill.run(drill.Db(pod.connect), steps, tmp_path / "d.dump")
    assert rows[-1].name == "stop" and not rows[-1].ok
    assert "restore" not in pod.log


# --- the command ------------------------------------------------------------------------------------------


def test_db_drill_needs_yes_commissioning_and_running_services(tree, capsys, monkeypatch) -> None:
    path = tree()
    assert run(capsys, "--config", path, "db", "drill")[0] == 2
    prod = tree(phase="production")
    code, _, err = run(capsys, "--config", prod, "db", "drill", "--yes")
    assert code == 2 and "production phase" in err
    path = tree()  # the same pod folder, commissioning again
    monkeypatch.setattr(health, "probe_ready", lambda url, timeout=2.0: False)
    code, _, err = run(capsys, "--config", path, "db", "drill", "--yes")
    assert code == 2 and "must be running" in err
    monkeypatch.setattr(health, "_load_driver", lambda: None)
    code, _, err = run(capsys, "--config", tree(phase="production"), "db", "drill", "--yes", "--force")
    assert code == 2 and "asyncpg" in err


def test_db_drill_wires_the_pod_operations(tree, capsys, monkeypatch, tmp_path: Path) -> None:
    path = tree(service_manager="none")
    pod = FakePod()
    ready = {"up": True}
    monkeypatch.setattr(
        health, "_load_driver", lambda: type("D", (), {"connect": lambda **kw: pod.connect()})
    )
    monkeypatch.setattr(health, "probe_ready", lambda url, timeout=2.0: ready["up"])
    monkeypatch.setattr(cli.localdb, "backup", lambda cfg, dest: pod.backup(dest))
    monkeypatch.setattr(cli.localdb, "restore", lambda cfg, source: pod.restore(source))

    def stop(run_dir: Path) -> bool:
        ready["up"] = False
        return pod.stop()

    monkeypatch.setattr(cli.supervisor, "request_stop", stop)
    monkeypatch.setattr(cli.supervisor, "supervisor_pid", lambda run_dir: None)

    def boot(cfg: Any, args: Any) -> int:
        ready["up"] = pod.boot()
        return 0

    monkeypatch.setattr(cli, "cmd_boot", boot)
    verified = json.dumps({"admin": {"ok": True}, "medlog": {"ok": True}, "events": {"ok": True}})
    monkeypatch.setattr(
        cli.subprocess, "run", lambda argv, **kw: type("R", (), {"stdout": verified, "returncode": 0})()
    )
    dump = tmp_path / "drill.dump"
    code, out, _ = run(capsys, "--config", path, "db", "drill", "--yes", "--to", dump, "--keep-dump")
    assert code == 0, out
    assert "PASS  hash chains" in out and out.rstrip().endswith("restore drill: PASS")
    assert dump.exists() and pod.log == ["backup", "stop", "restore", "boot"]

    monkeypatch.setattr(
        cli.subprocess, "run", lambda argv, **kw: type("R", (), {"stdout": "not json", "returncode": 1})()
    )
    code, out, _ = run(capsys, "--config", path, "db", "drill", "--yes", "--to", dump)
    assert code == 1 and "FAIL  hash chains" in out and "verify_failed" in out


def test_wait_gives_up_after_its_timeout(monkeypatch) -> None:
    monkeypatch.setattr(cli.time, "sleep", lambda s: None)
    ticks = iter(range(100))
    monkeypatch.setattr(cli.time, "monotonic", lambda: next(ticks))
    assert cli._wait(lambda: False, 3) is False
    assert cli._wait(lambda: True, 3) is True


def test_slo_runs_the_api_tool(tree, capsys, monkeypatch) -> None:
    path = tree()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: calls.append(argv) or 1)
    assert run(capsys, "--config", path, "slo")[0] == 1
    assert run(capsys, "--config", path, "slo", "--json", "--min-calls", "3")[0] == 1
    assert calls[0][0] == sys.executable and calls[0][-3:] == ["slo", "--min-calls", "10"]
    assert calls[1][-4:] == ["slo", "--min-calls", "3", "--json"]


def test_trace_explain_runs_the_api_tool(tree, capsys, monkeypatch) -> None:
    path = tree()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: calls.append(argv) or 3)
    trace = "0af7651916cd43dd8448eb211c80319c"
    assert run(capsys, "--config", path, "trace", "explain", trace)[0] == 3
    assert run(capsys, "--config", path, "trace", "explain", trace, "--json")[0] == 3
    assert calls[0][1:] == ["-m", "onvizit_api.step_spans", "explain", trace]
    assert calls[1][-1] == "--json"
