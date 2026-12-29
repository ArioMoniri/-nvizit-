"""The bundled PostgreSQL in the process table, the units and the supervisor; `onvizitctl boot`; and,
where a build of the bundled PostgreSQL is at hand (``ONVIZIT_TEST_POSTGRES_BIN``, as a non-root user),
the data directory from creation to backup and restore."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import free_port

from onvizit_ctl import cli, config, keys, localdb, processes, supervisor, systemd
from onvizit_ctl.config import ConfigError

PG_BIN = os.environ.get("ONVIZIT_TEST_POSTGRES_BIN", "")


def _bundled(tree, port: int | None = None, host: str = "127.0.0.1", **kw) -> Path:  # type: ignore[no-untyped-def]
    port = port or free_port()
    replace = {
        "bundled = false": "bundled = true",
        "postgresql://onvizit@127.0.0.1:5432/onvizit": f"postgresql://onvizit@{host}:{port}/onvizit",
    }
    if PG_BIN:
        replace['# bundled_bin = "current/postgres/bin"'] = f'bundled_bin = "{PG_BIN}"'
    return tree(ports={**replace, **kw.pop("ports", {})}, **kw)


def test_the_bundled_database_is_the_first_process_and_the_api_waits_for_it(tree) -> None:
    port = free_port()
    cfg = config.load(_bundled(tree, port))
    assert cfg.bundled_db is not None and cfg.bundled_db.port == port
    assert cfg.bundled_db.data == cfg.prefix / "var" / "pgdata"
    specs = processes.table(cfg)
    assert specs[0].name == "postgres"
    pg = specs[0]
    assert pg.argv[0].endswith("current/postgres/bin/postgres") or PG_BIN
    assert ["-p", str(port)] == list(pg.argv[3:5])
    assert "listen_addresses=127.0.0.1" in pg.argv and "unix_socket_directories=" in pg.argv
    assert pg.ready_command is not None and Path(pg.ready_command[0]).name == "pg_isready"
    assert pg.stop_signal == signal.SIGINT, "fast shutdown"
    api = next(s for s in specs if s.name == "api")
    assert "postgres" in api.after
    assert config.render_env(cfg, "postgres", {}) == {}
    units = systemd.templates(cfg)
    assert "KillSignal=SIGINT" in units["onvizit-postgres.service"]
    assert "After=network-online.target onvizit-postgres.service" in units["onvizit-api.service"]
    assert "onvizit-postgres.service" in units["onvizit.target"]


def test_without_bundled_the_table_is_unchanged(tree) -> None:
    cfg = config.load(tree())
    assert cfg.bundled_db is None
    assert [s.name for s in processes.table(cfg)] == ["api", "inference", "gateway-booth", "gateway-admin"]
    with pytest.raises(ConfigError, match="operator's PostgreSQL"):
        localdb.init_local(cfg)


def test_the_bundled_database_listens_on_loopback_and_on_its_own_port(tree, tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="must be 127.0.0.1"):
        config.load(_bundled(tree, host="db.example.org"))
    with pytest.raises(ConfigError, match="share a port"):
        config.load(_bundled(tree, port=8000))  # the API's port


def test_run_refuses_a_release_without_postgres(tree) -> None:
    path = _bundled(tree)
    if PG_BIN:
        pytest.skip("a PostgreSQL build is configured")
    keys.init(config.load(path))
    assert cli.main(["--config", str(path), "run"]) == 2


def test_a_stale_pid_file_names_no_supervisor(tmp_path: Path) -> None:
    pid_file = tmp_path / supervisor.PID_FILE
    pid_file.write_text(f"{os.getpid()}\n")
    os.utime(pid_file, (time.time(), time.time()))
    assert supervisor.supervisor_pid(tmp_path) == os.getpid(), "started before it wrote the file"
    # After a container restart the number belongs to a program started after the file was written.
    os.utime(pid_file, (time.time() - 3600, time.time() - 3600))
    late = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])  # noqa: S603
    try:
        pid_file.write_text(f"{late.pid}\n")
        os.utime(pid_file, (time.time() - 3600, time.time() - 3600))
        assert supervisor.supervisor_pid(tmp_path) is None
    finally:
        late.kill()
        late.wait()


def test_boot_starts_the_supervisor_once(tree, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree(service_manager="none")
    cfg = config.load(path)
    keys.init(cfg)
    monkeypatch.delenv("ONVIZIT_CONFIG_FILE", raising=False)
    try:
        assert cli.main(["--config", str(path), "boot"]) == 0
        pid = supervisor.supervisor_pid(cfg.run_dir)
        assert pid is not None
        assert cli.main(["--config", str(path), "boot"]) == 0
        assert supervisor.supervisor_pid(cfg.run_dir) == pid, "a second boot changes nothing"
    finally:
        cli.main(["--config", str(path), "stop"])
        deadline = time.monotonic() + 60
        while supervisor.supervisor_pid(cfg.run_dir) is not None and time.monotonic() < deadline:
            time.sleep(0.5)
    assert supervisor.supervisor_pid(cfg.run_dir) is None
    assert "supervisor started" in (cfg.log_dir / "supervisor.out").read_text()


def test_boot_reports_a_supervisor_that_cannot_start(tree) -> None:
    path = tree(service_manager="none")  # no key files: `run` refuses at once
    assert cli.main(["--config", str(path), "boot"]) == 1


def test_boot_leaves_a_systemd_pod_to_systemd(tree, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--config", str(tree(service_manager="systemd")), "boot"]) == 0
    assert "systemd starts this pod" in capsys.readouterr().out


def test_restore_needs_confirmation(tree, tmp_path: Path) -> None:
    dump = tmp_path / "x.dump"
    dump.write_bytes(b"PGDMP")
    assert cli.main(["--config", str(tree()), "db", "restore", str(dump)]) == 2


@pytest.mark.skipif(
    not PG_BIN or os.geteuid() == 0, reason="needs ONVIZIT_TEST_POSTGRES_BIN, as a non-root user"
)
def test_the_data_directory_from_creation_to_restore(tree, tmp_path: Path) -> None:
    import asyncio

    import asyncpg

    path = _bundled(tree)
    cfg = config.load(path)
    db = cfg.bundled_db
    assert db is not None
    made = localdb.init_local(cfg)
    # The test tree's secrets file has a database password already: it becomes the login's.
    assert made == ["superuser password", "data directory", "login", "database"]
    assert db.superuser_password_file.stat().st_mode & 0o777 == 0o600
    assert localdb.init_local(cfg) == [], "a second run makes nothing"
    hba = (db.data / "pg_hba.conf").read_text()
    assert "scram-sha-256" in hba and "trust" not in hba.split("# TYPE", 1)[1]
    password = config.read_secrets(cfg)["ONVIZIT_DATABASE_PASSWORD"]
    # The SQL explorer's own login: its password made here and kept in the secrets file; NOINHERIT, so it
    # reads nothing of its own (a member of onvizit_readonly only).
    explorer = config.read_secrets(cfg)[localdb.EXPLORER_SECRET]
    assert len(explorer) >= 32 and explorer != password

    async def sql(statement: str) -> object:
        connection = await asyncpg.connect(dsn=cfg.dsn, password=password)
        try:
            if statement.startswith("SELECT"):
                return await connection.fetchval(statement)
            return await connection.execute(statement)
        finally:
            await connection.close()

    async def as_explorer() -> tuple[object, object]:
        connection = await asyncpg.connect(dsn=cfg.dsn, user=localdb.EXPLORER_LOGIN, password=explorer)
        try:
            return await connection.fetchval("SELECT current_user"), await connection.fetchval(
                "SELECT rolinherit FROM pg_roles WHERE rolname = current_user"
            )
        finally:
            await connection.close()

    with localdb.running(cfg):
        assert localdb.ready(cfg)
        assert asyncio.run(as_explorer()) == (localdb.EXPLORER_LOGIN, False)
        localdb.ensure_explorer_login(cfg)  # what the installer runs on an upgrade: the same password, again
        assert config.read_secrets(cfg)[localdb.EXPLORER_SECRET] == explorer
        asyncio.run(sql("CREATE TABLE kept (n int); INSERT INTO kept VALUES (7)"))
        dump = localdb.backup(cfg, localdb.backup_path(cfg))
        assert dump.stat().st_mode & 0o777 == 0o600
        asyncio.run(sql("UPDATE kept SET n = 8"))
    assert not localdb.ready(cfg), "stopped again after the block"
    localdb.restore(cfg, dump)
    with localdb.running(cfg):
        assert asyncio.run(sql("SELECT n FROM kept")) == 7
    (db.data / "PG_VERSION").write_text("15\n")
    with pytest.raises(ConfigError, match="from PostgreSQL 15"):
        localdb.start(cfg)


def _wait(check, timeout: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.2)
    return bool(check())


def test_boot_in_the_foreground_keeps_a_container_up_and_stops_the_pod_on_sigterm(tree) -> None:
    """A container entrypoint: `onvizitctl boot --foreground` boots, stays up through a maintenance stop
    and a second boot, and on SIGTERM stops the pod in order and exits 0."""

    path = tree(service_manager="none")
    cfg = config.load(path)
    keys.init(cfg)
    env = {k: v for k, v in os.environ.items() if k != "ONVIZIT_CONFIG_FILE"}
    keeper = subprocess.Popen(  # noqa: S603 - this interpreter, this package
        [sys.executable, "-m", "onvizit_ctl", "--config", str(path), "boot", "--foreground"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )  # fmt: skip
    try:
        assert keeper.stdout is not None
        import threading

        box: list[str] = []
        reader = threading.Thread(target=lambda: box.append(keeper.stdout.readline()), daemon=True)
        reader.start()
        reader.join(timeout=120)
        if not box:
            _debug_dump(keeper, path, cfg)
            pytest.fail("DEBUG: no first line from boot --foreground within 120 s")
        said = box[0]  # the boot is done once it says so; then it keeps the container
        assert said.startswith("started (supervisor pid"), said
        first = supervisor.supervisor_pid(cfg.run_dir)
        assert cli.main(["--config", str(path), "stop"]) == 0  # maintenance: the pod stops ...
        assert _wait(lambda: supervisor.supervisor_pid(cfg.run_dir) is None)
        time.sleep(1.0)
        assert keeper.poll() is None  # ... the container does not
        assert cli.main(["--config", str(path), "boot"]) == 0
        assert _wait(lambda: supervisor.supervisor_pid(cfg.run_dir) not in (None, first))
        keeper.send_signal(signal.SIGTERM)
        assert keeper.wait(timeout=150) == 0
        assert supervisor.supervisor_pid(cfg.run_dir) is None
        assert "stopped" in keeper.stdout.read()
    finally:
        if keeper.poll() is None:
            keeper.kill()
        cli.main(["--config", str(path), "stop"])
        _wait(lambda: supervisor.supervisor_pid(cfg.run_dir) is None)
        _kill_leftover_supervisor(cfg)


def _kill_leftover_supervisor(cfg) -> None:  # type: ignore[no-untyped-def]
    pid_file = cfg.run_dir / supervisor.PID_FILE
    try:
        pid = int(pid_file.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _debug_dump(keeper, path, cfg) -> None:  # type: ignore[no-untyped-def]
    """DEBUG ONLY: what the child and the pod show when the first line does not come."""
    import shutil

    def say(title: str, body: object) -> None:
        sys.__stderr__.write(f"\n===== DEBUG {title} =====\n{body}\n")
        sys.__stderr__.flush()

    say("python", f"{sys.version} PYTHONUNBUFFERED={os.environ.get('PYTHONUNBUFFERED')!r}")
    say(
        "env facts",
        {
            k: os.environ.get(k)
            for k in ("CI", "PYTHONIOENCODING", "COVERAGE_PROCESS_START", "PYTEST_XDIST_WORKER")
        },
    )
    say("euid is root", os.geteuid() == 0)
    say("keeper poll before signal", keeper.poll())
    say("supervisor_pid(run_dir) at timeout", supervisor.supervisor_pid(cfg.run_dir))
    try:
        say("run_dir listing", sorted(p.name for p in cfg.run_dir.iterdir()))
    except OSError as exc:
        say("run_dir listing", exc)
    pid_file = cfg.run_dir / supervisor.PID_FILE
    say("pid file", pid_file.read_text() if pid_file.exists() else "(missing)")
    sup_out = cfg.log_dir / "supervisor.out"
    say(
        "supervisor.out (tail 80)",
        "\n".join(sup_out.read_text(errors="replace").splitlines()[-80:])
        if sup_out.exists()
        else "(missing)",
    )
    try:
        say("log_dir listing", sorted(p.name for p in cfg.log_dir.iterdir()))
    except OSError as exc:
        say("log_dir listing", exc)
    try:
        say(
            "ps",
            subprocess.run(  # noqa: S603
                [shutil.which("ps") or "/bin/ps", "-eo", "pid,ppid,pgid,stat,etime,args"],
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout,
        )
    except Exception as exc:  # noqa: BLE001
        say("ps", exc)
    if shutil.which("docker"):
        try:
            say(
                "docker ps -a",
                subprocess.run(  # noqa: S603
                    [shutil.which("docker") or "docker", "ps", "-a"],
                    capture_output=True,
                    text=True,
                    timeout=20,
                ).stdout,
            )
        except Exception as exc:  # noqa: BLE001
            say("docker ps -a", exc)
    else:
        say("docker", "not on PATH")
    say(
        "config used (non-secret lines)",
        "\n".join(
            ln
            for ln in path.read_text().splitlines()
            if ln.strip()
            and not ln.lstrip().startswith("#")
            and "secret" not in ln.lower()
            and "key" not in ln.lower()
        ),
    )
    # SIGTERM lets _keep exit normally, which flushes whatever stdout buffer the child held.
    keeper.send_signal(signal.SIGTERM)
    try:
        out, _ = keeper.communicate(timeout=150)
        say(f"keeper output after SIGTERM (exit {keeper.returncode})", out)
    except subprocess.TimeoutExpired:
        keeper.kill()
        out, _ = keeper.communicate()
        say("keeper output after SIGKILL", out)
    say("supervisor_pid(run_dir) after keeper exit", supervisor.supervisor_pid(cfg.run_dir))


@pytest.mark.skipif(not os.environ.get("ONVIZIT_TEST_PG"), reason="needs ONVIZIT_TEST_PG")
def test_the_explorer_login_is_made_with_a_password_kept_in_the_secrets_file(tree, monkeypatch) -> None:
    """``onvizitctl db explorer-login`` against a running server (the test server stands in for the bundled
    one): the password is made once and kept, the login can connect, and it is a reader of nothing."""
    import asyncio
    import contextlib

    import asyncpg

    admin = os.environ["ONVIZIT_TEST_PG"]
    cfg = config.load(_bundled(tree))
    real_connect = asyncpg.connect
    monkeypatch.setattr(localdb, "_bundled", lambda c: c.bundled_db)
    monkeypatch.setattr(localdb, "_no_root", lambda: None)
    monkeypatch.setattr(localdb, "_superuser_password", lambda db: "")
    monkeypatch.setattr(localdb, "_login", lambda c: ("onvizit", "postgres"))
    monkeypatch.setattr(localdb, "running", lambda c: contextlib.nullcontext())
    monkeypatch.setattr(asyncpg, "connect", lambda *a, **kw: real_connect(admin))
    assert localdb.EXPLORER_SECRET not in config.read_secrets(cfg)
    assert cli.main(["--config", str(cfg.path), "db", "explorer-login"]) == 0
    first = config.read_secrets(cfg)[localdb.EXPLORER_SECRET]
    localdb.ensure_explorer_login(cfg)
    assert config.read_secrets(cfg)[localdb.EXPLORER_SECRET] == first, "kept, not made again"
    host = admin.split("@", 1)[1]

    async def check() -> list[object]:
        conn = await real_connect(f"postgresql://{localdb.EXPLORER_LOGIN}:{first}@{host}")
        try:
            return [
                await conn.fetchval("SELECT current_user"),
                await conn.fetchval(
                    "SELECT rolinherit OR rolsuper FROM pg_roles WHERE rolname = current_user"
                ),
                await conn.fetchval("SHOW default_transaction_read_only"),
            ]
        finally:
            await conn.close()

    assert asyncio.run(check()) == [localdb.EXPLORER_LOGIN, False, "on"]
