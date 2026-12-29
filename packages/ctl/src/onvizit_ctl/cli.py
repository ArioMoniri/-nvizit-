"""``onvizitctl``: one command for the pod.

    onvizitctl preflight [--json]        the machine itself: C library against the installed wheels
    onvizitctl config check              read the bootstrap file and list the processes
    onvizitctl env <process>             the environment a process gets (secret values shown as <set>)
    onvizitctl keys init|check|export    key files and internal tokens, made on this machine
    onvizitctl secrets set <NAME> [--from-file F]
                                         one entry of the secrets file, from a prompt or a file; a dotted
                                         name (appointments.api_key, ...) is the admin panel's write-only
                                         store instead, audited as the panel's change. F is opened by the
                                         one who runs the command (root's 0600 file works: the machine's
                                         onvizitctl opens it before it switches to the service account);
                                         - reads standard input
    onvizitctl settings get [KEY]        the admin panel's runtime settings (all, or one as JSON)
    onvizitctl settings set KEY VALUE | KEY --from-file F
                                         one runtime setting, checked and audited as the panel does it
                                         (text as typed; other kinds as JSON: 5000, true, {"a": "b"})
    onvizitctl migrate                   apply the database migrations
    onvizitctl db backup [--to FILE]     pg_dump of the pod's database (default: var/backups, owner-only)
    onvizitctl db restore FILE --yes     pg_restore of such a dump, with the services stopped
    onvizitctl db drill --yes            the restore drill on a test pod: canary rows, backup, restore,
                                         checks; a pass/fail table (refused in production without --force)
    onvizitctl db init-local | explorer-login | start-local | stop-local
                                         the bundled PostgreSQL (install.sh --local-db uses these)
    onvizitctl run                       start everything and keep it running (no service manager needed)
    onvizitctl boot                      start `run` in the background unless it runs already (container
                                         start, @reboot, a login hook); safe to call any number of times
    onvizitctl status | stop | restart [process]
    onvizitctl systemd render --out DIR  unit files, where the operator has systemd
    onvizitctl exec <process>            become one process (what a systemd unit runs)
    onvizitctl health [--json]           exit 0 unless a required check fails
    onvizitctl health --ready [--require-external]
                                         exit 0 once our own processes and data are ready (the installer's
                                         gate); outside endpoints are listed, and block only when required
    onvizitctl slo [--json]              the model and speech lanes' service-level burn over 1 h and 6 h
                                         (from the MEDLOG table); exit 1 when one burns at its paging rate
    onvizitctl verify [--json]           the knowledge directory against its index
    onvizitctl release list | prune [--keep N] | rollback [--to V]
                                         the installed releases; prune removes the old ones (default: keep
                                         1 previous for rollback), audited in var/log/release-audit.jsonl
    onvizitctl media import FILE|-       voice clips and line videos from a media pack (hash-checked;
                                         the same pack again changes nothing); media status: what is used
    onvizitctl media apply-delta FILE|-  new clips, or mouth envelopes, added to the pack in use
                                         (onvizit-media-delta-*.tar; hash-checked, all or nothing, the same
                                         delta again changes nothing)
    onvizitctl selfcheck [--json]        configuration, keys, knowledge and health in one go
    onvizitctl acceptance [--identities F] the go-live check: health, both panels, a scripted interview per
                                         department through the booth, the written rows; a pass/fail table
    onvizitctl latency-sim [--identities F] [--visits N] [--think-s S] [--steps] [--json-out F]
                                         the booth's wait per step (answer → next screen, → its audio)
                                         over scripted visits, p50/p90/p95/p99 per department, by cause
    onvizitctl ports assign              free ports for the two panels and the two inner processes
    onvizitctl access links [--write]    the two access links (and the kiosk command line)
    onvizitctl kiosk add NAME --pubkey LINE | list [--json] | remove NAME
                                         the kiosks' SSH keys for the tunnel to http://localhost:8080,
                                         each limited to that one forward (docs/handoff/kiosk-access.md)
    onvizitctl admin ... | device ...    local admin accounts and kiosk tokens (the api's own tool);
                                         `admin reset --username A` restarts an account's enrolment;
                                         `admin enrol --username A` finishes it at this terminal (root)
    onvizitctl department-route set --match CODE|NAME --pack P | list | discovered | remove --match CODE|NAME
                                         department routing from the appointment service, and the
                                         departments that reached the general pack in the last 7 days
    onvizitctl department-route import FILE [--dry-run] [--columns code=C,id=I,name=N,active=A]
                                         [--pack-column P]
                                         the appointment service's department list (CSV): a route per
                                         department in use, its pack, its numeric id and its form
    onvizitctl ops red [--since 24h]     the red sessions by department (clinical severity), from the database
    onvizitctl acceptance-patient add --label L --tc-file F --department CODE [--time HH:MM]
        [--sex F|M] [--age N | --birth-date YYYY-MM-DD] | list | remove
                                         acceptance test patients (owner decision 99); F holds the T.C.
                                         number (- reads it from standard input); remove also deletes
                                         that patient's test rows
    onvizitctl test-data purge [--before DATE] [--label PREFIX] [--dry-run]
                                         delete the acceptance test rows (is_test pre-visits, their
                                         revisions and sessions) a simulation round left; never a real
                                         row (refused, nothing changed); counts only
    onvizitctl log-level [LOGGER LEVEL]  the api's application log levels (default onvizit=INFO, in
                                         var/log/api.log); setting one restarts the api
    onvizitctl auth clock-offset [S | --from-browser | --from-ntp [HOST]] [--yes]
                                         root only: seconds added to this clock for one-time codes on a
                                         server whose clock is behind; --from-browser measures it from a
                                         browser, --from-ntp from a time server (SNTP, UDP 123; HOST
                                         defaults to auth.ntp_host), and both ask before applying it
                                         (y or yes, typed or piped); --yes applies it without asking

The bootstrap file is ``--config``, else ``ONVIZIT_CONFIG_FILE``, else ``etc/onvizit.toml``.
A secret is never an argument: it is typed at a prompt or read from a file.

Exit codes: 0 fine, 1 a check failed, 2 a setting or the command line is wrong, 3 nothing is running
(or a supervisor already is).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import getpass
import importlib.util
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from onvizit_ctl import (
    acceptance,
    access,
    backups,
    chaos,
    config,
    drill,
    health,
    keys,
    kiosk,
    lane_eval,
    latency,
    libc,
    loadtest,
    localdb,
    media,
    ports,
    processes,
    releases,
    sntp,
    supervisor,
    systemd,
    verify,
)
from onvizit_ctl.config import Bootstrap, ConfigError

DEFAULT_CONFIG = "etc/onvizit.toml"
#: Off only in tests that run stand-in commands instead of the real services.
READY_PROBE = True
_ADMIN_TOOL = "from onvizit_api.cli import admin_main; raise SystemExit(admin_main())"
_ADMIN_COMMANDS = {
    ("admin", "create-first"): "create-first-admin",
    ("admin", "create"): "create-admin",
    ("admin", "reset"): "reset-admin",
    ("admin", "enrol"): "enrol-admin",
    ("admin", "disable"): "disable-admin",
    ("device", "add"): "device-add",
    ("device", "revoke"): "device-revoke",
}


def _module_installed(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _say(text: str) -> None:
    # Flushed: under a pipe (a container log, a supervisor, a test) stdout is block-buffered, and
    # `boot --foreground` then stays up, so an unflushed "started" line would never be seen.
    sys.stdout.write(text if text.endswith("\n") else text + "\n")
    sys.stdout.flush()


def _warn(text: str) -> None:
    sys.stderr.write(f"onvizitctl: {text}\n")


def _user_units() -> bool:
    return os.geteuid() != 0


def _run_by_systemd(cfg: Bootstrap) -> bool:
    """Whether this pod's processes are systemd units, so that systemd knows about a stack with no
    supervisor. The installer's choice wins over what the machine offers: a pod installed for the
    built-in supervisor on a machine booted by systemd has no units to ask about."""
    if cfg.service_manager == "auto":
        return systemd.available()
    return cfg.service_manager == "systemd"


# ── commands ─────────────────────────────────────────────────────────────────────────────────────────


def cmd_config_check(cfg: Bootstrap, _args: argparse.Namespace) -> int:
    _say(f"config: ok ({cfg.phase})")
    for spec in processes.table(cfg):
        _say(f"  {spec.name:<16} port {spec.port}" + ("  (stand-in)" if spec.stand_in else ""))
    return 0


def cmd_env(cfg: Bootstrap, args: argparse.Namespace) -> int:
    sys.stdout.write(config.format_env(config.render_env(cfg, args.process, config.read_secrets(cfg))))
    return 0


def _process_env(cfg: Bootstrap, name: str, secrets: dict[str, str]) -> dict[str, str]:
    return {**supervisor.base_env(), **config.render_env(cfg, name, secrets)}


def cmd_exec(cfg: Bootstrap, args: argparse.Namespace) -> int:
    spec = processes.find(cfg, args.process)
    env = _process_env(cfg, spec.name, config.read_secrets(cfg))
    supervisor.disable_core_dumps()
    os.chdir(cfg.prefix)
    os.execve(spec.argv[0], list(spec.argv), env)  # noqa: S606 - the command comes from the process table
    return 0  # not reached


def cmd_run(cfg: Bootstrap, _args: argparse.Namespace) -> int:
    specs = processes.table(cfg)
    if any(s.stand_in for s in specs) and not _module_installed("onvizit_devtools"):
        raise ConfigError(
            "commissioning.stubs: the stand-in servers (onvizit_devtools) are not installed here; "
            "empty the list or install them"
        )
    problems = keys.check(cfg)
    if problems:
        raise ConfigError(
            f"{problems[0][0]}: {problems[0][1]}; create the key files with `onvizitctl keys init`"
        )
    if cfg.bundled_db is not None and not cfg.bundled_db.program("postgres").is_file():
        raise ConfigError(
            "database.bundled_bin: this release carries no PostgreSQL (built --without-postgres)"
        )
    secrets = config.read_secrets(cfg)

    def ready(spec: processes.ProcessSpec) -> Any:
        return (lambda: health.probe(spec)) if READY_PROBE else None

    def alive(spec: processes.ProcessSpec) -> Any:
        return (lambda: health.probe_alive(spec)) if READY_PROBE else None

    def fresh_env(name: str) -> Any:
        # Read at every start: `auth clock-offset`, `log-level` and the like change the file, then restart.
        def build() -> dict[str, str]:
            now = config.load(cfg.path)
            return config.render_env(now, name, config.read_secrets(now))

        return build

    programs = [
        supervisor.Program(
            name=spec.name,
            argv=spec.argv,
            env=config.render_env(cfg, spec.name, secrets),
            env_factory=fresh_env(spec.name),
            after=spec.after,
            ready=ready(spec),
            alive=alive(spec),
            cwd=cfg.prefix,
            stop_signal=spec.stop_signal,
            memory_mb=cfg.limit(spec.name).memory_mb,
            cpu_percent=cfg.limit(spec.name).cpu_percent,
        )
        for spec in specs
    ]
    if any(s.stand_in for s in specs):
        _warn("commissioning: stand-in servers are being started; this is not a production start")
    # The scheduled database backup (backups.scheduled_round takes one only when it is due); the first
    # look five minutes after the start, so the services are up and an install's own backup is not doubled.
    jobs = [supervisor.Job("backup", 3600.0, lambda: _scheduled_backup(cfg), first_after_s=300.0)]
    sup = supervisor.Supervisor(programs, run_dir=cfg.run_dir, log_dir=cfg.log_dir, out=sys.stdout, jobs=jobs)
    sup.install_signals()
    try:
        return sup.run()
    except supervisor.AlreadyRunning as exc:
        _warn(str(exc))
        return 3


def _scheduled_backup(cfg: Bootstrap) -> dict[str, Any] | None:
    """One scheduled round with the bootstrap file as it is now (``[backup]`` may have been edited)."""
    state = backups.scheduled_round(config.load(cfg.path))
    if state is not None:
        detail = state.get("file") if state["status"] == "ok" else state.get("reason")
        print(f"backup {state['status']} {detail}", file=sys.stdout, flush=True)
    return state


#: The longest ``boot`` waits for the supervisor it started to claim the run folder.
BOOT_WAIT_S = 120.0
#: How often ``boot --foreground`` wakes up while it keeps the container alive.
KEEP_POLL_S = 2.0


def _reap_orphans() -> None:
    with contextlib.suppress(ChildProcessError):
        reaped = os.waitpid(-1, os.WNOHANG)[0]
        while reaped > 0:
            reaped = os.waitpid(-1, os.WNOHANG)[0]


def _keep(cfg: Bootstrap) -> int:
    """``boot --foreground`` after the boot: stay in the foreground (a container lives as long as its
    entrypoint) until SIGTERM or SIGINT, the platform stopping the container; then stop the pod in order
    and exit 0. ``onvizitctl stop`` for maintenance (a restore) stops the pod but not this, so the
    container stays up; ``onvizitctl boot`` starts the pod again."""
    stopping = threading.Event()

    def stop(_signum: int, _frame: Any) -> None:
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    while not stopping.wait(KEEP_POLL_S):
        _reap_orphans()  # as a container's PID 1, whatever exits under it is ours to collect
    supervisor.request_stop(cfg.run_dir)
    deadline = time.monotonic() + 120
    while supervisor.supervisor_pid(cfg.run_dir) is not None and time.monotonic() < deadline:
        time.sleep(0.5)
    _say("stopped")
    return 0


def _start_supervisor(cfg: Bootstrap) -> int | None:
    """The supervisor's pid: the running one, or one started now in the background; None when it did not
    start. Under a lock, so two boots at once start one supervisor."""
    cfg.run_dir.mkdir(parents=True, exist_ok=True)
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    lock_fd = os.open(cfg.run_dir / "boot.lock", os.O_WRONLY | os.O_CREAT | os.O_CLOEXEC, 0o600)
    with os.fdopen(lock_fd, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # two boots at once: the second waits and then finds it running
        pid = supervisor.supervisor_pid(cfg.run_dir)
        if pid is not None:
            _say(f"already running (supervisor pid {pid})")
            return pid
        out = os.open(
            cfg.log_dir / "supervisor.out", os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, 0o600
        )
        try:
            child = subprocess.Popen(  # noqa: S603 - this interpreter, this package
                [sys.executable, "-m", "onvizit_ctl", "--config", str(cfg.path), "run"],
                stdin=subprocess.DEVNULL, stdout=out, stderr=out, cwd=cfg.prefix,
                start_new_session=True,  # outlives the shell, the login or the cron job that called boot
            )  # fmt: skip
        finally:
            os.close(out)
        # A busy machine may take a while to bring Python up: wait while the child still runs.
        deadline = time.monotonic() + BOOT_WAIT_S
        while time.monotonic() < deadline:
            pid = supervisor.supervisor_pid(cfg.run_dir)
            if pid is not None or child.poll() is not None:
                break
            time.sleep(0.2)
    if pid is None:
        _warn("the supervisor did not start; see var/log/supervisor.out")
        return None
    _say(f"started (supervisor pid {pid}); `onvizitctl status` shows the processes")
    return pid


def cmd_boot(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """Starts the supervisor in the background when none holds the run folder. For a machine without a
    service manager: a container's start command, an ``@reboot`` crontab line or a login hook calls it,
    as often as it likes; a second call while the stack runs changes nothing.

    ``--foreground`` is for a container entrypoint (run as root through bin/onvizitctl): the same boot,
    then it stays in the foreground until the container is stopped (:func:`_keep`); exit 1 at once when
    the supervisor did not start, so the platform's restart policy tries again."""
    if _run_by_systemd(cfg):
        _say("systemd starts this pod (onvizit.target); nothing to do")
        return 0
    if _start_supervisor(cfg) is None:
        return 1
    return _keep(cfg) if getattr(args, "foreground", False) else 0


def cmd_db(cfg: Bootstrap, args: argparse.Namespace) -> int:
    action = args.action
    if action == "init-local":
        made = localdb.init_local(cfg)
        _say("created: " + ", ".join(made) if made else "nothing to create: the bundled database is there")
        return 0
    if action == "explorer-login":
        localdb.ensure_explorer_login(cfg)
        _say("the SQL explorer's database login is ready (password in the secrets file)")
        return 0
    if action == "start-local":
        _say("started" if localdb.start(cfg) else "running already")
        return 0
    if action == "stop-local":
        _say("stopped" if localdb.stop(cfg) else "not running")
        return 0
    if action == "backup":
        if args.scheduled:  # the timer's call: a verified, pruned backup when one is due
            state = backups.scheduled_round(cfg)
            if state is None:
                _say("backup: not due (backup.interval_hours) or scheduling is off (backup.enabled)")
                return 0
            _say(f"backup: {state['status']} {state.get('file') or state.get('reason')}")
            return 0 if state["status"] == "ok" else 1
        dest = args.to or localdb.backup_path(cfg)
        _say(f"backup: {localdb.backup(cfg, dest)}")
        if args.verify:
            _say(f"verified: {backups.verify(cfg, dest)} tables with data")
        return 0
    if action == "verify":
        if args.file is None:
            raise ConfigError("db verify needs the dump file")
        tables = backups.verify(cfg, args.file)
        _say(f"verified: {tables} tables with data, sha256 {backups.sha256(args.file)}")
        return 0
    if action == "drill":
        return _restore_drill(cfg, args)
    if args.file is None:
        raise ConfigError("db restore needs the dump file")
    if not args.yes:
        raise ConfigError("db restore replaces every table of the pod: give --yes to confirm")
    localdb.restore(cfg, args.file)
    _say("restored; start the services again (onvizitctl boot, or systemctl start onvizit.target)")
    return 0


def _wait(check: Any, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(1.0)
    return bool(check())


def _restore_drill(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """Issue 15: backup, restore and checks with canary rows (:mod:`onvizit_ctl.drill`)."""
    if not args.yes:
        raise ConfigError("db drill stops the services and restores a backup it takes: give --yes")
    if not cfg.commissioning and not args.force:
        raise ConfigError(
            "db drill: refused in the production phase (rows written meanwhile are lost); --force"
        )
    driver = health._load_driver()  # noqa: SLF001 - the same optional driver as the health check
    if driver is None:
        raise ConfigError("db drill needs asyncpg (the api's environment has it)")
    secrets = config.read_secrets(cfg)
    password = secrets.get("ONVIZIT_DATABASE_PASSWORD") or None
    ready_url = f"http://{cfg.api.host}:{cfg.api.port}/readyz"
    if not health.probe_ready(ready_url):
        raise ConfigError("db drill: the services must be running (onvizitctl boot)")
    systemd_pod = _run_by_systemd(cfg)

    def stop() -> bool:
        if systemd_pod:
            subprocess.call(systemd.stop_command(user_units=_user_units()))  # noqa: S603
        else:
            supervisor.request_stop(cfg.run_dir)
        return _wait(
            lambda: supervisor.supervisor_pid(cfg.run_dir) is None and not health.probe_ready(ready_url), 180
        )

    def boot() -> bool:
        if systemd_pod:
            subprocess.call([*systemd.stop_command(user_units=_user_units())[:-2], "start", systemd.TARGET])  # noqa: S603
        elif cmd_boot(cfg, args) != 0:
            return False
        return _wait(lambda: health.probe_ready(ready_url), 300)

    def chains_ok() -> tuple[bool, str]:
        done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module
            [sys.executable, "-m", "onvizit_api.cli"], env=_process_env(cfg, "api", secrets),
            capture_output=True, text=True, check=False, timeout=3600,
        )  # fmt: skip
        try:
            report = json.loads(done.stdout)
        except ValueError:
            return False, "verify_failed"
        bad = sorted(name for name, part in report.items() if not part.get("ok"))
        return (not bad and done.returncode == 0), (
            "audit, medlog, events verify" if not bad else "broken: " + ",".join(bad)
        )

    db = drill.Db(lambda: driver.connect(dsn=cfg.dsn, password=password, timeout=10))
    steps = drill.Steps(
        backup=lambda dest: localdb.backup(cfg, dest),
        stop=stop,
        restore=lambda source: localdb.restore(cfg, source),
        boot=boot,
        chains_ok=chains_ok,
        say=_say,
    )
    dump = args.to or localdb.backup_path(
        cfg, "restore-drill-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    )
    _say(f"restore drill ({cfg.phase}); the services stop for the restore")
    return drill.main_output(drill.run(db, steps, dump, keep_dump=args.keep_dump))


def cmd_slo(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """Issue 15: the lanes' service-level burn (``onvizit-admin slo``, the admin panel's Bağlantılar)."""
    argv = [sys.executable, "-c", _ADMIN_TOOL, "slo", "--min-calls", str(args.min_calls)]
    return _api_tool(cfg, argv + (["--json"] if args.json else []))


def cmd_trace(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """Where a trace broke: its step chain and first failing verifier (``python -m onvizit_api.step_spans``,
    the admin panel's Hata kaynağı). Exit 0: nothing failed, 1: no spans kept, 3: a failing step named."""
    argv = [sys.executable, "-m", "onvizit_api.step_spans", args.action, args.trace_id]
    return _api_tool(cfg, argv + (["--json"] if args.json else []))


def cmd_status(cfg: Bootstrap, args: argparse.Namespace) -> int:
    state = supervisor.status(cfg.run_dir)
    if state is None:
        if _run_by_systemd(cfg):
            return subprocess.call(systemd.status_command(user_units=_user_units()))  # noqa: S603
        _say("not running (no supervisor holds the run folder)")
        return 3
    if args.json:
        _say(json.dumps(state, sort_keys=True))
        return 0
    _say(f"supervisor pid {state['supervisor_pid']}")
    for name, entry in state["processes"].items():
        ready = "ready" if entry["ready"] else "not ready"
        pid = entry["pid"] or "-"
        use = ""
        if entry.get("rss_mb") is not None:
            mem_limit = entry.get("memory_limit_mb") or "-"
            use = f", {entry['rss_mb']}/{mem_limit} MB, CPU {entry.get('cpu_percent', '-')}%"
        _say(f"  {name:<16} {entry['state']:<8} pid {pid:<8} {ready}, restarts {entry['restarts']}{use}")
    return 0


def cmd_stop(cfg: Bootstrap, _args: argparse.Namespace) -> int:
    if supervisor.request_stop(cfg.run_dir):
        return 0
    if _run_by_systemd(cfg):
        return subprocess.call(systemd.stop_command(user_units=_user_units()))  # noqa: S603
    _warn("not running")
    return 3


def cmd_restart(cfg: Bootstrap, args: argparse.Namespace) -> int:
    names = (
        [processes.find(cfg, args.process).name] if args.process else [s.name for s in processes.table(cfg)]
    )
    if supervisor.request_restart(cfg.run_dir, names):
        return 0
    if _run_by_systemd(cfg):
        return subprocess.call(systemd.restart_command(args.process, user_units=_user_units()))  # noqa: S603
    _warn("not running: there is no supervisor and no systemd to ask")
    return 3


def cmd_health(cfg: Bootstrap, args: argparse.Namespace) -> int:
    report = health.collect(cfg)
    if not getattr(args, "ready", False):
        _say(json.dumps(report, indent=1) if args.json else health.format_text(report))
        for line in health.attention(report):
            print(line, file=sys.stderr)
        return health.exit_code(report)
    # --ready: the installer's gate. Our own processes and data decide; the hospital's services are
    # reported and decide only with --require-external.
    gate = health.ready_gate(report, require_external=args.require_external)
    if args.json:
        _say(json.dumps(report, indent=1))
    else:
        text = health.format_text(report)
        lines = [f"ready: {'yes' if gate['ready'] else 'no'} (own processes and data"
                 f"{', and the outside services' if args.require_external else ''})"]  # fmt: skip
        lines += [f"  not ready: {e['name']} {e['status']} ({e['code']})" for e in gate["own_failing"]]
        waited = "waited on: --require-external" if args.require_external else "not waited on"
        lines += [f"  outside service: {e['name']} {e['status']} ({e['code']}); {waited}"
                  for e in gate["external_down"]]  # fmt: skip
        _say(text + "\n".join(lines) + "\n")
    return 0 if gate["ready"] else 1


def _verify(cfg: Bootstrap) -> verify.Result:
    clips, manifest = media.clip_paths(cfg)
    return verify.knowledge(
        cfg.knowledge,
        clips,
        phase=cfg.phase,
        prompts_dir=verify.installed_prompts_dir(),
        clip_manifest=manifest if clips != cfg.clips else None,
    )


def cmd_verify(cfg: Bootstrap, args: argparse.Namespace) -> int:
    result = _verify(cfg)
    if args.json:
        _say(json.dumps(result.as_dict(), indent=1))
    else:
        counts = ", ".join(f"{name} {count}" for name, count in result.counts.items())
        _say(f"verify: {'ok' if result.ok else 'FAILED'} {result.knowledge_hash[:12]} ({counts})")
        for finding in result.findings:
            _say(f"  {finding.severity} {finding.code} {finding.path}".rstrip())
    return 0 if result.ok else 1


def cmd_media(cfg: Bootstrap, args: argparse.Namespace) -> int:
    if args.action == "status":
        now = media.active(cfg)
        if now is None:
            _say("media: none for this release (the release's own clips; text-to-speech for the rest)")
        else:
            _say(f"media: {now.clip_manifest_sha256[:12]} ({now.clips} clips, {now.videos} videos)")
        return 0
    if args.file is None:
        _warn(f"media {args.action} needs FILE (or - for standard input)")
        return 2
    try:
        handle = sys.stdin.buffer if str(args.file) == "-" else args.file.open("rb")
    except OSError as exc:
        hint = f"; use: onvizitctl media {args.action} - < FILE" if isinstance(exc, PermissionError) else ""
        _warn(f"cannot read {args.file} ({type(exc).__name__}){hint}")
        return 1
    if args.action == "apply-delta":
        try:
            with handle:
                applied = media.apply_delta(cfg, handle)
        except (OSError, media.MediaError) as exc:
            _warn(f"media apply-delta refused: {exc}")
            return 1
        now = applied.media
        parts = [f"{applied.clips} clips added"] if applied.clips else []
        parts += [f"{applied.mouths} mouth envelopes added"] if applied.mouths else []
        state = ", ".join(parts) if applied.changed else "unchanged (already applied)"
        _say(f"media: {state}; now {now.clip_manifest_sha256[:12]} ({now.clips} clips, {now.videos} videos)")
        if applied.changed:
            _say("media: restart to use it: onvizitctl restart")
        return 0
    try:
        with handle:
            changed, now = media.import_pack(cfg, handle)
    except (OSError, media.MediaError) as exc:
        _warn(f"media import refused: {exc}")
        return 1
    state = "imported" if changed else "unchanged"
    counts = f"{now.clips} clips, {now.videos} videos, {now.masters} masters"
    _say(f"media: {state} {now.clip_manifest_sha256[:12]} ({counts})")
    if changed:
        _say("media: restart to use it: onvizitctl restart")
    return 0


def cmd_selfcheck(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """Configuration, keys, knowledge and health in one report. The per-lane model evaluation needs the
    model and minutes: it is ``onvizitctl eval --lane all`` (or ``acceptance --evals``), reported here as
    ``not_run``, never as passed."""
    problems = keys.check(cfg)
    knowledge = _verify(cfg)
    report = health.collect(cfg)
    errors = [f for f in knowledge.findings if f.severity == "error"]
    parts = [
        {"name": "config", "status": "ok", "code": cfg.phase},
        {
            "name": "keys",
            "status": "fail" if problems else "ok",
            "code": problems[0][1] if problems else "usable",
        },
        {
            "name": "knowledge",
            "status": "fail" if errors else "ok",
            "code": errors[0].code if errors else "verified",
        },
        {"name": "health", "status": report["status"], "code": "see_health"},
        {"name": "lanes", "status": "not_run", "code": "see_onvizitctl_eval"},
    ]
    status = "fail" if any(p["status"] == "fail" for p in parts) else "ok"
    if args.json:
        _say(json.dumps({"schema": "onvizit.selfcheck/1", "status": status, "parts": parts}, indent=1))
    else:
        _say(f"selfcheck: {status}")
        for part in parts:
            _say(f"  {part['status']} {part['name']} {part['code']}")
    return 1 if status == "fail" else 0


def cmd_acceptance(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """RB-40: the pod's go-live check as one pass/fail table (see :mod:`onvizit_ctl.acceptance`)."""
    env = _process_env(cfg, "api", config.read_secrets(cfg))
    argv_for = lambda a: [sys.executable, "-c", _ADMIN_TOOL, *a]  # noqa: E731
    try:
        if args.identities:
            identities = acceptance.load_identities(args.identities)
        else:  # the admin panel's acceptance test patients (owner decision 99)
            identities = acceptance.db_identities(argv_for, env)
    except (OSError, ValueError) as exc:
        _warn(f"acceptance: {exc}")
        return 2
    check = acceptance.api_row_check(argv_for, env)
    started = time.time()
    rows = acceptance.run(cfg, identities, check)
    rows.append(acceptance.voice_row(argv_for, env))
    if args.evals:  # RB-40, optional: every model lane against its thresholds
        try:
            _, doc = _lane_runs(cfg, "all", None)
            rows += [
                acceptance.Row(f"eval {r['lane']}", r["passed"], acceptance.eval_code(r)) for r in doc["runs"]
            ]
        except lane_eval.EvalError as exc:
            rows.append(acceptance.Row("eval", False, str(exc)))
    # Issue 396: the run on the admin panel's "Test ve kabul" page.
    doc = acceptance.run_document("acceptance", acceptance.kit_version(cfg.prefix), cfg.phase, started, rows)
    if not acceptance.record(argv_for, env, doc):
        _warn("acceptance: the result was not stored for the admin panel")
    return acceptance.main_output(rows)


def _tool_settings(cfg: Bootstrap) -> chaos.Settings:
    """``settings get/set`` through the api's own tool (bounds, rules, audit), for the chaos drill."""
    env = _process_env(cfg, "api", config.read_secrets(cfg))
    argv = [sys.executable, "-c", _ADMIN_TOOL, "settings"]

    def get(key: str) -> str:
        done = subprocess.run([*argv, "get", key], env=env, capture_output=True, text=True, check=False)  # noqa: S603
        if done.returncode != 0:
            raise ConfigError(f"drill: cannot read setting {key}")
        return done.stdout.strip()

    def put(key: str, text: str) -> bool:
        done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module
            [*argv, "set", key], env=env, input=text, capture_output=True, text=True, check=False
        )
        return done.returncode == 0

    return chaos.Settings(get=get, set=put)


def cmd_drill(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """Issue 15: the chaos drill (:mod:`onvizit_ctl.chaos`): model, STT, TTS and appointments down one at
    a time; the booth must degrade as designed. Test patients only; production needs --force."""
    if not cfg.commissioning and not args.force:
        raise ConfigError(
            "drill: in the production phase the booth really loses each service for a while; run it "
            "outside clinic hours and give --force"
        )
    if not health.probe_ready(f"http://{cfg.api.host}:{cfg.api.port}/readyz"):
        raise ConfigError("drill: the services must be running (onvizitctl boot)")
    outages = [o.strip() for o in args.only.split(",") if o.strip()] if args.only else list(chaos.OUTAGES)
    unknown = sorted(set(outages) - set(chaos.OUTAGES))
    if unknown:
        raise ConfigError(f"drill: --only takes {', '.join(chaos.OUTAGES)}; not {', '.join(unknown)}")
    secrets = config.read_secrets(cfg)
    env = _process_env(cfg, "api", secrets)
    argv_for = lambda a: [sys.executable, "-c", _ADMIN_TOOL, *a]  # noqa: E731
    try:
        identities = (
            acceptance.load_identities(args.identities)
            if args.identities
            else acceptance.db_identities(argv_for, env)
        )
    except (OSError, ValueError) as exc:
        _warn(f"drill: {exc}")
        return 2
    if not identities:
        _warn("drill: no acceptance test patient (onvizitctl acceptance-patient add)")
        return 2
    tc = str(next(iter(identities.values())).get("tc") or "")
    run = chaos.Drill(
        cfg, _tool_settings(cfg), tc, password=secrets.get("ONVIZIT_DATABASE_PASSWORD", ""),
        settle_s=args.settle, max_answer_ms=args.max_answer_ms, say=_say,
    )  # fmt: skip
    _say(f"chaos drill ({cfg.phase}): {', '.join(outages)} down one at a time")
    started = time.time()
    rows = run.run(outages)
    _say(chaos.table(rows).rstrip())
    doc = acceptance.run_document("drill", acceptance.kit_version(cfg.prefix), cfg.phase, started, rows)
    if not acceptance.record(argv_for, env, doc):
        _warn("drill: the result was not stored for the admin panel")
    return 0 if all(r.ok for r in rows) else 1


#: The labels of the load test's own test patients (``load-01``, ...): a run removes what an interrupted
#: one left behind.
LOAD_LABEL = "load-{:02d}"


def _load_patients(
    argv_for: Callable[[list[str]], list[str]], env: dict[str, str], kiosks: int, department: str
) -> tuple[list[str], list[str]]:
    """Adds one temporary acceptance test patient per kiosk; returns (labels added, their numbers). A
    number another test patient has already is drawn again; anything else stops the run."""
    labels, numbers = [], []
    try:
        for index in range(1, kiosks + 1):
            label = LOAD_LABEL.format(index)
            _remove_load_patient(argv_for, env, label)  # left by an interrupted run, if any
            for _ in range(5):
                number = drill.synthetic_tc()
                argv = argv_for(["acceptance", "add", "--label", label, "--department", department])
                done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module
                    argv, env=env, input=number + "\n", capture_output=True, text=True, check=False
                )
                if done.returncode == 0:
                    labels.append(label)
                    numbers.append(number)
                    break
                if "taken" not in done.stdout + done.stderr:
                    said = (done.stdout or done.stderr).strip()
                    raise ConfigError(f"load-test: test patient {label}: {said}")
            else:
                raise ConfigError(f"load-test: test patient {label}: no free made-up number")
    except BaseException:
        for label in labels:
            _remove_load_patient(argv_for, env, label)
        raise
    return labels, numbers


def _remove_load_patient(argv_for: Callable[[list[str]], list[str]], env: dict[str, str], label: str) -> None:
    subprocess.run(  # noqa: S603 - this interpreter, a fixed module
        argv_for(["acceptance", "remove", "--label", label]), env=env, capture_output=True, check=False
    )


def cmd_load_test(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """Issue 15: ``--kiosks`` virtual kiosks run whole visits for ``--duration`` seconds; p50/p95 per route
    (see :mod:`onvizit_ctl.loadtest`). Only temporary test patients, removed again at the end."""
    if not 1 <= args.kiosks <= loadtest.MAX_KIOSKS:
        raise ConfigError(f"load-test: --kiosks is 1-{loadtest.MAX_KIOSKS}")
    if not 10 <= args.duration <= 3600:
        raise ConfigError("load-test: --duration is 10-3600 seconds")
    if not cfg.commissioning and not args.force:
        raise ConfigError(
            "load-test: in the production phase the hospital's model takes the load too; run it outside "
            "clinic hours and give --force (the visits are still test patients' only)"
        )
    ready = f"http://{cfg.api.host}:{cfg.api.port}/readyz"
    if not health.probe_ready(ready):
        raise ConfigError("load-test: the services must be running (onvizitctl boot)")
    env = _process_env(cfg, "api", config.read_secrets(cfg))
    argv_for = lambda a: [sys.executable, "-c", _ADMIN_TOOL, *a]  # noqa: E731
    host = cfg.bind if cfg.bind != config.ALL_INTERFACES else "127.0.0.1"
    base = f"{cfg.scheme}://{host}:{cfg.booth_port}"
    sources = None if host == "127.0.0.1" else [None] * args.kiosks  # off loopback: one address only
    _say(f"load test: {args.kiosks} kiosks for {args.duration} s; adding {args.kiosks} test patients")
    labels, numbers = _load_patients(argv_for, env, args.kiosks, args.department)
    try:
        report = loadtest.run(
            base, numbers, duration_s=args.duration, think_s=args.think_ms / 1000,
            lookups_per_min=args.lookups_per_min, timeout_s=args.timeout, sources=sources,
        )  # fmt: skip
    finally:
        for label in labels:
            _remove_load_patient(argv_for, env, label)
    bad = loadtest.verdict(report, args.max_error_ratio, args.max_p95_ms)
    report["verdict"] = {"passed": not bad, "failures": bad}
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    _say(json.dumps(report, indent=1) if args.json else loadtest.table(report, bad, args.max_error_ratio,
                                                                       args.max_p95_ms))  # fmt: skip
    return 0 if not bad else 1


def _lane_runs(cfg: Bootstrap, lane: str, thresholds: Path | None) -> tuple[int, dict[str, Any]]:
    """RB-40: one lane (or ``all``) against the model endpoint the inference process uses (its runtime
    settings; the operator's ONVIZIT_LLM_* win), stored for the panel."""
    secrets = config.read_secrets(cfg)
    # The inference process's environment is rendered from the bootstrap file alone, so the operator's own
    # ONVIZIT_LLM_* (this shell's, or handed over by bin/onvizitctl) are put back over it for this run.
    env = lane_eval.with_overrides(_process_env(cfg, "inference", secrets), lane_eval.shell_overrides())
    code, doc = lane_eval.run(lane, env, lane_eval.evals_dir(cfg.knowledge), thresholds)
    argv_for = lambda a: [sys.executable, "-c", _ADMIN_TOOL, *a]  # noqa: E731
    if not lane_eval.record(argv_for, _process_env(cfg, "api", secrets), doc):
        _warn("eval: the result was not stored for the admin panel")
    return code, doc


def cmd_eval(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """RB-40: the eval set of a model lane against the configured endpoint, as a pass/fail table."""
    try:
        code, doc = _lane_runs(cfg, args.lane, args.thresholds)
    except lane_eval.EvalError as exc:
        _warn(f"eval: {exc}")
        return 2
    shown = lane_eval.printable(doc)
    _say(json.dumps(shown, indent=1, sort_keys=True) if args.json else lane_eval.table(shown).rstrip("\n"))
    return code


def _api_tool(cfg: Bootstrap, argv: list[str]) -> int:
    env = _process_env(cfg, "api", config.read_secrets(cfg))
    return subprocess.call(argv, env=env)  # noqa: S603 - this interpreter, a fixed module


def cmd_migrate(cfg: Bootstrap, _args: argparse.Namespace) -> int:
    """Applies the migrations, then checks that the login they ran as owns the tables. On a database we
    fill from scratch it does (owner decision 67); if it does not, erasing one person would be refused."""
    code = _api_tool(cfg, [sys.executable, "-m", "onvizit_api.migrate"])
    if code:
        return code
    password = config.read_secrets(cfg).get("ONVIZIT_DATABASE_PASSWORD", "")
    owner = health.check_table_owner(cfg, password, 5.0)
    if owner["status"] == "fail":
        _warn(
            "the database login of this pod is not the owner of the pre-visit tables, so `previsit erase` "
            "would be refused. Run the migrations as the login the pod uses, on an empty database, or have "
            "a database administrator give that login the tables (ALTER TABLE ... OWNER TO ...)."
        )
        return 1
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    """What can be known about the machine before anything of ours is set up: the C library against
    the installed wheels, and whether root and a service manager are there (neither is needed)."""
    verdict = libc.check()
    root = os.geteuid() == 0
    manager = "systemd" if systemd.available() else "none"
    if args.json:
        doc = {
            "schema": "onvizit.preflight/1",
            "libc": {"status": verdict.status, "code": verdict.code, **verdict.detail()},
            "root": root,
            "service_manager": manager,
        }
        _say(json.dumps(doc, indent=1))
    else:
        if verdict.status != "fail":
            _say(libc.message(verdict))
        _say("root: yes" if root else "root: no (not needed)")
        _say(f"service manager: {manager}" + ("" if manager != "none" else " (not needed: `onvizitctl run`)"))
    if verdict.status == "fail":
        _warn(libc.message(verdict))
        return 1
    return 0


def cmd_admin(cfg: Bootstrap, args: argparse.Namespace) -> int:
    argv = [sys.executable, "-c", _ADMIN_TOOL, _ADMIN_COMMANDS[(args.command, args.action)]]
    for option in ("username", "label", "id"):
        if getattr(args, option, None):
            argv += [f"--{option}", getattr(args, option)]
    for role in getattr(args, "role", None) or []:
        argv += ["--role", role]
    if getattr(args, "valid_hours", None):
        argv += ["--valid-hours", str(args.valid_hours)]
    if getattr(args, "new_code", False):
        argv.append("--new-code")
    if (args.command, args.action) == ("admin", "enrol") and not _as_root(cfg):
        raise ConfigError("admin enrol is for root: run it as root")
    return _api_tool(cfg, argv)


def _read_tc_file(source: str) -> str:
    """The T.C. number from a file (``-``: standard input, e.g. ``< /root/tc.txt`` as root): one line,
    never a command-line argument, so it stays out of the shell history and the process list."""
    try:
        text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    except OSError:
        raise ConfigError(
            "--tc-file cannot be read by the service account; give it as `--tc-file - < FILE`"
        ) from None
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 1:
        raise ConfigError("--tc-file: one line with the T.C. number")
    return lines[0]


def cmd_latency_sim(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """The booth's wait per step over scripted visits, split by cause (see :mod:`onvizit_ctl.latency`)."""
    env = _process_env(cfg, "api", config.read_secrets(cfg))
    argv_for = lambda a: [sys.executable, "-c", _ADMIN_TOOL, *a]  # noqa: E731
    try:
        if args.identities:
            identities = acceptance.load_identities(args.identities)
        else:  # the admin panel's acceptance test patients (owner decision 99)
            identities = acceptance.db_identities(argv_for, env)
    except (OSError, ValueError) as exc:
        _warn(f"latency-sim: {exc}")
        return 2
    if not identities:
        _warn("latency-sim: no identities (add acceptance test patients, or pass --identities)")
        return 2
    booth_url = f"{cfg.scheme}://127.0.0.1:{cfg.booth_port}"
    report = latency.run(
        lambda: acceptance.Booth(booth_url),
        identities,
        args.visits,
        args.think_s,
        confirm_s=args.confirm_think_s,
    )
    return latency.main_output(report, args.steps, args.json_out)


def cmd_acceptance_patient(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """The admin panel's acceptance test patients (owner decision 99) from the shell: the booth answers
    their T.C. number from this table and never asks the appointment service."""
    argv = [sys.executable, "-c", _ADMIN_TOOL, "acceptance", args.action]
    if args.action in ("add", "remove"):
        if not args.label:
            raise ConfigError(f"acceptance-patient {args.action} needs --label")
        argv += ["--label", args.label]
    if args.action != "add":
        return _api_tool(cfg, argv)
    if not (args.tc_file and args.department):
        raise ConfigError("acceptance-patient add needs --tc-file and --department")
    number = _read_tc_file(args.tc_file)
    argv += ["--department", args.department]
    for option in ("time", "first_name", "last_name", "doctor", "department_name", "sex", "birth_date"):
        if getattr(args, option):
            argv += [f"--{option.replace('_', '-')}", getattr(args, option)]
    if args.age is not None:
        argv += ["--age", str(args.age)]
    env = _process_env(cfg, "api", config.read_secrets(cfg))
    done = subprocess.run(argv, env=env, input=number + "\n", text=True, check=False)  # noqa: S603
    return done.returncode


def cmd_ops(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """The dashboard's counts from the database (``onvizitctl ops red --since 24h``): no caller token."""
    return _api_tool(cfg, [sys.executable, "-c", _ADMIN_TOOL, "ops", args.action, "--since", args.since])


def cmd_test_data(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """After a simulation round (on-site request): the acceptance test rows go, so a re-run of the same
    appointment starts fresh. The api refuses, and changes nothing, when a real row would be touched."""
    argv = [sys.executable, "-c", _ADMIN_TOOL, "test-data", args.action]
    if args.before:
        argv += ["--before", args.before]
    if args.label:
        argv += ["--label", args.label]
    if args.dry_run:
        argv.append("--dry-run")
    return _api_tool(cfg, argv)


def cmd_department_route(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """The "Bölüm formları" routing from the shell: a code or name of the appointment service -> a pack;
    ``import FILE``: the service's whole department list (read here and passed on standard input, so the
    service account needs no access to the file)."""
    argv = [sys.executable, "-c", _ADMIN_TOOL, "department-route", args.action]
    if args.action == "import":
        if not args.file:
            raise ConfigError("department-route import needs the CSV file (- for standard input)")
        try:
            data = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
        except OSError:
            raise ConfigError("the department list cannot be read; give it as `import - < FILE`") from None
        if args.dry_run:
            argv.append("--dry-run")
        for option in ("columns", "pack_column"):
            if getattr(args, option):
                argv += [f"--{option.replace('_', '-')}", getattr(args, option)]
        env = _process_env(cfg, "api", config.read_secrets(cfg))
        return subprocess.run(argv, env=env, input=data, check=False).returncode  # noqa: S603
    if args.action in ("set", "remove"):
        if not args.match or (args.action == "set" and not args.pack):
            raise ConfigError("department-route set needs --match and --pack; remove needs --match")
        argv += ["--match", args.match]
        if args.action == "set":
            argv += ["--pack", args.pack]
    return _api_tool(cfg, argv)


def _secret_input(source: Path | str | None, prompt: str) -> str:
    """A secret from ``source`` (``-``: standard input), else from a prompt.

    The machine's ``onvizitctl`` opens a ``--from-file`` file as the one who runs it (root included) and
    hands it over on standard input, so a root-owned 0600 file works although this process runs as the
    service account. Run directly as the service account, the file must be readable by it."""
    if source is not None:
        if str(source) == "-":
            return sys.stdin.read().rstrip("\r\n")
        try:
            return Path(source).read_text(encoding="utf-8").rstrip("\r\n")
        except OSError:
            raise ConfigError(
                "the file to read the value from cannot be read by the account this runs as; run it "
                "through the machine's onvizitctl (it opens the file first), or give it as "
                "`--from-file - < FILE`"
            ) from None
    return getpass.getpass(prompt)


def cmd_keys(cfg: Bootstrap, args: argparse.Namespace) -> int:
    if args.action == "init":
        made = keys.init(cfg)
        for setting in made:
            _say(f"created {setting}")
        if not made:
            _say("nothing to create: the key files and the internal tokens are already there")
        return 0
    if args.action == "check":
        problems = keys.check(cfg)
        for setting, code in problems:
            _warn(f"{setting}: {code}")
        if not problems:
            _say("keys: ok")
        return 1 if problems else 0
    passphrase = _secret_input(args.passphrase_file, "Passphrase for the export: ")
    if args.passphrase_file is None and passphrase != getpass.getpass("Again: "):
        raise ConfigError("the two passphrases do not match; nothing was exported")
    keys.export(cfg, args.to, passphrase)
    _say("exported: keep the file and the passphrase apart, and off this machine")
    return 0


def cmd_secrets(cfg: Bootstrap, args: argparse.Namespace) -> int:
    value = _secret_input(args.from_file, f"Value for {args.name}: ")
    if args.name in config.RUNTIME_SECRET_NAMES:
        # The panel's store: sealed with the installation key and audited by the api's own tool; the
        # value goes on standard input, never on a command line.
        argv = [sys.executable, "-c", _ADMIN_TOOL, "secret", "set", args.name]
        env = _process_env(cfg, "api", config.read_secrets(cfg))
        done = subprocess.run(argv, env=env, input=value + "\n", text=True, check=False)  # noqa: S603
        return done.returncode
    keys.set_secret(cfg, args.name, value)
    _say(f"set {args.name}; restart the processes that use it")
    return 0


def _value_text(source: str) -> str:
    """A setting's value from a file (``-``: standard input), for a JSON template or a long address."""
    try:
        return sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    except OSError:
        raise ConfigError(
            "--from-file cannot be read by the service account; give it as `--from-file - < FILE`"
        ) from None


def cmd_settings(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """``onvizitctl settings get [KEY] | set KEY VALUE``: the admin panel's runtime settings from the shell,
    through the api's own tool, which applies the panel's bounds and rules and writes its audit row."""
    argv = [sys.executable, "-c", _ADMIN_TOOL, "settings", args.action]
    if args.action == "get":
        if args.new_value is not None or args.from_file is not None:
            raise ConfigError("settings get takes a KEY only")
        return _api_tool(cfg, argv + ([args.setting] if args.setting else []))
    if not args.setting or (args.new_value is None) == (args.from_file is None):
        raise ConfigError("settings set needs a KEY and either a VALUE or --from-file FILE")
    text = args.new_value if args.new_value is not None else _value_text(args.from_file)
    env = _process_env(cfg, "api", config.read_secrets(cfg))
    done = subprocess.run([*argv, args.setting], env=env, input=text, text=True, check=False)  # noqa: S603
    return done.returncode


def cmd_systemd(cfg: Bootstrap, args: argparse.Namespace) -> int:
    user_units = args.user
    if not user_units and not args.service_user:
        raise ConfigError("give --service-user NAME, or --user for units of your own account")
    ctl = (
        Path(sys.argv[0]).resolve()
        if Path(sys.argv[0]).name == "onvizitctl"
        else Path(sys.executable).with_name("onvizitctl")
    )
    units = systemd.render(cfg, ctl=ctl, service_user=args.service_user, user_units=user_units)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, text in units.items():
        (args.out / name).write_text(text, encoding="utf-8")
    where = "~/.config/systemd/user" if user_units else "/etc/systemd/system"
    tool = "systemctl --user" if user_units else "systemctl"
    _say(f"wrote {len(units)} unit files to {args.out}")
    _say(
        f"next: copy them to {where}, then `{tool} daemon-reload` and `{tool} enable --now {systemd.TARGET}`"
    )
    return 0


def cmd_ports(cfg: Bootstrap, args: argparse.Namespace) -> int:
    forced = {name: port for name, port in (("booth", args.booth_port), ("admin", args.admin_port)) if port}
    bind = config.bind_address(args.bind, "--bind") if args.bind else ""
    assignment = ports.assign(cfg, forced, bind=bind)
    ports.write(
        cfg,
        assignment,
        bind=bind,
        scheme=args.scheme or "",
        public_host=args.public_host or "",
        public_booth_url=args.public_booth_url or "",
        public_admin_url=args.public_admin_url or "",
    )
    for name, port in assignment.ports.items():
        moved = (
            "  (moved: the previous port is held by another program)" if name in assignment.changed else ""
        )
        _say(f"  {name:<10} {port}{moved}")
    return 0


def cmd_access(cfg: Bootstrap, args: argparse.Namespace) -> int:
    if args.action == "ca":
        pem, fingerprint = access.kit_ca(cfg)
        sys.stdout.write(pem)
        sys.stderr.write(
            f"SHA-256 fingerprint: {fingerprint}\n(trust it on each kiosk: docs/handoff/kiosk-access.md)\n"
        )
        return 0
    addresses = access.hosts(cfg)
    if args.write:
        access.write(cfg, addresses)
    if args.json:
        _say(json.dumps(access.document(cfg, addresses[0]), indent=1))
    else:
        sys.stdout.write(access.text(cfg, addresses))
    return 0


def cmd_kiosk(cfg: Bootstrap, args: argparse.Namespace) -> int:
    path = args.authorized_keys or kiosk.default_file()
    if args.action == "list":
        found = kiosk.kiosks(path)
        if args.json:
            _say(json.dumps([k.__dict__ for k in found], indent=1))
            return 0
        if not found:
            _say(f"no kiosk keys in {path}")
        for k in found:
            _say(f"{k.name:<20} {k.key_type:<12} {k.fingerprint}  permitopen={k.permitopen}")
        return 0
    if not args.name:
        raise ConfigError(f"kiosk {args.action} needs the kiosk's name")
    if args.action == "remove":
        if not kiosk.remove(path, args.name):
            _warn(f"kiosk {args.name}: not in {path}")
            return 1
        _say(f"kiosk {args.name} removed from {path}; its tunnel stops at its next connection")
        return 0
    if bool(args.pubkey) == bool(args.pubkey_file):
        raise ConfigError("kiosk add needs --pubkey LINE or --pubkey-file FILE (the kiosk's .pub file)")
    public_key = args.pubkey or args.pubkey_file.read_text(encoding="utf-8").strip()
    if args.print:
        _say(kiosk.authorized_line(args.name, public_key, cfg.booth_loopback_port))
        return 0
    kiosk.add(path, args.name, public_key, cfg.booth_loopback_port)
    account = getpass.getuser()
    _say(f"kiosk {args.name} added to {path}")
    _say(f"it may only open the booth's tunnel (127.0.0.1:{cfg.booth_loopback_port}); on the kiosk use")
    _say(f"  the account {account}@<pod address> (the address and SSH port you reach this machine on)")
    return 0


PROBE_SECONDS = 600


def _as_root(cfg: Bootstrap) -> bool:
    """Root, or root through the machine's ``onvizitctl`` wrapper (which runs us as the service account
    and says so), or the owner of a pod installed without root (the prefix is theirs)."""
    if os.geteuid() == 0 or os.environ.get("ONVIZIT_INVOKED_AS_ROOT") == "1":
        return True
    try:
        return cfg.prefix.stat().st_uid == os.geteuid() != 0 and cfg.path.stat().st_uid == os.geteuid()
    except OSError:
        return False


def _apply_clock_offset(cfg: Bootstrap, seconds: int) -> int:
    config.clock_offset(seconds, "the offset")
    ports.update_file(cfg.path, {("auth", "totp_clock_offset_s"): seconds}, add_sections=True)
    _say(f"auth.totp_clock_offset_s = {seconds} written to {cfg.path.name}")
    if seconds:
        _say(
            "one-time codes are checked at this clock plus the offset; fix the clock (NTP), then set it to 0"
        )
    if supervisor.request_restart(cfg.run_dir, ["api"]):
        _say("the api restarts with it")
        return 0
    if _run_by_systemd(cfg):
        return subprocess.call(systemd.restart_command("api", user_units=_user_units()))  # noqa: S603
    _say("nothing runs now: it applies at the next start (onvizitctl boot)")
    return 0


def _probe_link(cfg: Bootstrap, token: str) -> str:
    if cfg.public_admin_url:
        base = access.with_port(cfg.public_admin_url)
    else:
        base = access.document(cfg, access.hosts(cfg)[0])["admin_url"]
    return f"{base}/giris/?saat={token}"


def _measure_from_browser(cfg: Bootstrap, wait_s: float) -> int | None:
    """Writes a one-time token, prints the sign-in link that reports the browser's time once, and waits for
    it. Returns the measured offset in seconds (browser minus this machine), or None."""
    import hashlib
    import secrets as token_source

    token = token_source.token_urlsafe(24)
    probe = cfg.run_dir / config.CLOCK_PROBE_FILE
    probe.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
        "expires_at": int(time.time()) + int(wait_s),
    }
    tmp = probe.with_name(probe.name + ".tmp")
    tmp.write_text(json.dumps(doc), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, probe)
    _say("Open this link once, in a browser on a computer whose clock is right (the phone with the")
    _say("authenticator app shows the same time), and leave the page open until this command answers:")
    _say(f"    {_probe_link(cfg, token)}")
    deadline = time.monotonic() + wait_s
    try:
        while time.monotonic() < deadline:
            try:
                seen = json.loads(probe.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                seen = {}
            if "browser_time_ms" in seen:
                return round((int(seen["browser_time_ms"]) - int(seen["server_time_ms"])) / 1000)
            time.sleep(1)
        return None
    finally:
        probe.unlink(missing_ok=True)


def _clock_reference(cfg: Bootstrap) -> str:
    """Without a time server: the outside service health measures this clock against (its Date header)."""
    password = config.read_secrets(cfg).get("ONVIZIT_DATABASE_PASSWORD", "")
    live = health.live_endpoints(cfg, health.live_endpoint_settings(cfg, password, 3.0))
    reference = health.clock_reference(cfg, live)
    if reference is None:
        return ""
    _say(f"time reference: {reference[0]} (its Date header)")
    return reference[1]


def cmd_auth(cfg: Bootstrap, args: argparse.Namespace) -> int:
    if not _as_root(cfg):
        _warn(
            "auth clock-offset is for root: run it as root "
            "(`onvizitctl` on the machine switches account itself)"
        )
        return 2
    if [args.seconds is not None, args.from_browser, args.from_ntp is not None].count(True) != 1:
        _warn("give the offset in seconds, --from-browser or --from-ntp HOST to measure it")
        return 2
    if args.seconds is not None:
        return _apply_clock_offset(cfg, args.seconds)
    if args.from_ntp is not None:
        server = args.from_ntp or cfg.ntp_host or _clock_reference(cfg)
        if not server:
            _warn(
                "--from-ntp needs a HOST (or https://<host>), auth.ntp_host in the bootstrap file, or an "
                "appointment, speech or voice service address off this machine"
            )
            return 2
        try:
            seconds = sntp.offset(server, timeout=args.ntp_timeout)
        except ValueError as exc:
            _warn(f"--from-ntp: {exc}")
            return 2
        except sntp.SntpError as exc:
            _warn(f"the time server gave no usable time ({exc}); nothing was changed")
            return 1
        measured, against = round(seconds), f"the time server's ({server})"
        _say(f"measured: {seconds:+.3f} s from the time server {server}")
    else:
        found = _measure_from_browser(cfg, args.wait)
        if found is None:
            _warn("no browser answered in time; nothing was changed")
            return 1
        measured, against = found, "the browser's"
    side = "behind" if measured >= 0 else "ahead of"
    _say(f"measured: this machine's clock is {abs(measured)} s {side} {against}")
    _say(f"current offset: {cfg.totp_clock_offset_s} s; proposed: {measured} s")
    try:
        config.clock_offset(measured, "the measured offset")
    except ConfigError as exc:
        _warn(f"{exc}: set the clock instead; nothing was changed")
        return 1
    if args.yes:
        return _apply_clock_offset(cfg, measured)
    # A terminal is asked; a pipe is read the same way (`echo y | onvizitctl auth clock-offset --from-ntp`).
    # Nothing on standard input (a timer, a script) applies nothing.
    prompt = f"Apply {measured} s for one-time codes? Type y or yes to confirm: "
    if sys.stdin.isatty():
        answer = input(prompt)
    else:
        try:
            answer = sys.stdin.readline()
        except (OSError, ValueError):  # no standard input at all
            answer = ""
        if not answer:
            _say(f"nothing applied. To apply it: onvizitctl auth clock-offset {measured} (or add --yes)")
            return 0
    if answer.strip().lower() not in ("y", "yes"):
        _say(f"nothing applied. Later: onvizitctl auth clock-offset {measured} (or add --yes)")
        return 0
    return _apply_clock_offset(cfg, measured)


def cmd_log_level(cfg: Bootstrap, args: argparse.Namespace) -> int:
    """``onvizitctl log-level [LOGGER LEVEL]``: show, or set one of, the api's application log levels."""
    levels = config.log_levels(cfg.log_levels)
    if args.logger is None:
        for name, level in sorted(levels.items()):
            _say(f"{name:<32} {level}")
        return 0
    if args.level is None:
        raise ConfigError(
            "log-level needs a LOGGER and a LEVEL, e.g. onvizitctl log-level onvizit.local_auth DEBUG"
        )
    levels.update(config.log_levels(f"{args.logger}={args.level}", "the log level"))
    text = config.format_log_levels(levels)
    ports.update_file(cfg.path, {("logging", "levels"): text}, add_sections=True)
    _say(f"logging.levels = {text}")
    if supervisor.request_restart(cfg.run_dir, ["api"]):
        _say("the api restarts with it")
        return 0
    if _run_by_systemd(cfg):
        return subprocess.call(systemd.restart_command("api", user_units=_user_units()))  # noqa: S603
    _say("nothing runs now: it applies at the next start (onvizitctl boot)")
    return 0


def cmd_knowledge_manifest(args: argparse.Namespace) -> int:
    doc = verify.write_manifest(args.dir, pack_revision=args.pack_revision, requires_app=args.requires_app)
    _say(doc["knowledge_hash"])
    return 0


# ── command line ─────────────────────────────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="onvizitctl", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--config", type=Path, default=None, help="the bootstrap file (etc/onvizit.toml)")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, handler: Any, text: str) -> argparse.ArgumentParser:
        p = sub.add_parser(name, help=text)
        p.set_defaults(handler=handler)
        return p

    p = add("config", cmd_config_check, "check the bootstrap file")
    p.add_argument("action", choices=["check"])
    add("env", cmd_env, "print a process's environment, secrets hidden").add_argument("process")
    add("exec", cmd_exec, "become one process (for a service manager)").add_argument("process")
    add("run", cmd_run, "start every process and keep it running, in the foreground")
    p = add("boot", cmd_boot, "start `run` in the background unless it is running (idempotent)")
    p.add_argument(
        "--foreground",
        action="store_true",
        help="for a container entrypoint: boot, then stay in the foreground until SIGTERM (stops the pod)",
    )
    add("status", cmd_status, "what is running").add_argument("--json", action="store_true")
    add("stop", cmd_stop, "stop every process")
    add("restart", cmd_restart, "restart one process, or all").add_argument("process", nargs="?")
    p = add("health", cmd_health, "the health report")
    p.add_argument("--json", action="store_true")
    p.add_argument(
        "--ready",
        action="store_true",
        help="exit by the installer's ready gate: our own processes and data only (process.*, secrets, "
        "database, database.owner, keys, content, knowledge); outside endpoints are reported, not waited on",
    )
    p.add_argument(
        "--require-external",
        action="store_true",
        help="with --ready: an outside endpoint (model, stt, tts, appointments) that fails also blocks",
    )
    add("verify", cmd_verify, "check the knowledge directory").add_argument("--json", action="store_true")
    add("selfcheck", cmd_selfcheck, "every check in one report").add_argument("--json", action="store_true")
    p = add("acceptance", cmd_acceptance, "the go-live check: a pass/fail table")
    p.add_argument(
        "--identities",
        type=Path,
        help='JSON outside the bundle: {"<label>": {"tc": "..."}}; default: the admin panel\'s test patients',
    )
    p.add_argument("--evals", action="store_true", help="also every model lane against evals/thresholds.yaml")
    p = add("drill", cmd_drill, "chaos drill: model, STT, TTS, appointments down one at a time")
    p.add_argument("--only", help="a comma list of model, stt, tts, appointments (default: all four)")
    p.add_argument("--settle", type=float, default=20.0, help="seconds for a setting to reach the services")
    p.add_argument("--max-answer-ms", type=float, default=2000.0, help="slowest answer allowed, model down")
    p.add_argument("--identities", type=Path, help="as for acceptance; default: the panel's test patients")
    p.add_argument("--force", action="store_true", help="run in the production phase too")
    p = add("latency-sim", cmd_latency_sim, "the booth's wait per step by cause, over scripted visits")
    p.add_argument(
        "--identities",
        type=Path,
        help='JSON outside the bundle: {"<department>": {"tc": "..."}}; default: the admin test patients',
    )
    p.add_argument("--visits", type=int, default=1, help="visits per identity, one after another (default 1)")
    p.add_argument(
        "--think-s", type=float, default=3.0, help="seconds a patient reads each screen (default 3)"
    )
    p.add_argument("--confirm-think-s", type=float, help="seconds on the end check (default 4 x --think-s)")
    p.add_argument("--steps", action="store_true", help="also one line per step")
    p.add_argument("--json-out", type=Path, help="write every step and the percentiles as JSON")
    p = add("load-test", cmd_load_test, "N virtual kiosks run whole visits at once: p50/p95 per route")
    p.add_argument("--kiosks", type=int, default=10, help="virtual kiosks, each its own test patient")
    p.add_argument("--duration", type=int, default=120, help="seconds of new visits (10-3600)")
    p.add_argument("--think-ms", type=int, default=500, help="a kiosk's wait after each call")
    p.add_argument("--lookups-per-min", type=float, default=4.0, help="T.C. lookups a kiosk makes a minute")
    p.add_argument("--department", default="dahiliye", help="the question pack of the test patients")
    p.add_argument("--max-p95-ms", type=float, default=1000.0, help="the interactive routes' p95 target")
    p.add_argument("--max-error-ratio", type=float, default=0.01)
    p.add_argument("--timeout", type=float, default=30.0, help="seconds one call may take")
    p.add_argument("--json", action="store_true")
    p.add_argument("--json-out", type=Path, help="also write the report here")
    p.add_argument("--force", action="store_true", help="run in the production phase too")
    p = add("media", cmd_media, "voice clips and line videos from a media pack")
    p.add_argument("action", choices=["import", "apply-delta", "status"])
    p.add_argument(
        "file",
        nargs="?",
        type=Path,
        help="import: the pack (onvizit-media-*.tar); apply-delta: onvizit-media-delta-*.tar; - for stdin",
    )
    p = add("eval", cmd_eval, "a model lane's eval set against its thresholds: a pass/fail table")
    p.add_argument("--lane", choices=[*lane_eval.LANES, "all"], required=True)
    p.add_argument("--thresholds", type=Path, help="another thresholds file (default: the bundle's)")
    p.add_argument("--json", action="store_true")
    add("migrate", cmd_migrate, "apply the database migrations")
    p = add("db", cmd_db, "backup and restore; the bundled PostgreSQL")
    p.add_argument(
        "action",
        choices=[
            "backup",
            "verify",
            "restore",
            "drill",
            "init-local",
            "explorer-login",
            "start-local",
            "stop-local",
        ],
    )
    p.add_argument("file", nargs="?", type=Path, help="restore, verify: the dump file")
    p.add_argument(
        "--scheduled", action="store_true", help="backup: when due, verified, copied and pruned ([backup])"
    )
    p.add_argument("--verify", action="store_true", help="backup: read the dump back (pg_restore --list)")
    p.add_argument("--to", type=Path, help="backup, drill: the file to write")
    p.add_argument("--yes", action="store_true", help="restore, drill: confirm that every table is replaced")
    p.add_argument("--force", action="store_true", help="drill: run in the production phase too")
    p.add_argument("--keep-dump", action="store_true", help="drill: keep the drill's dump")
    p = add("release", releases.command, "the installed releases: list, prune old ones, roll back")
    p.add_argument("action", choices=["list", "prune", "rollback"])
    p.add_argument("--keep", type=int, default=1, help="prune: previous releases to keep (default 1)")
    p.add_argument("--dry-run", action="store_true", help="prune: only show what would go")
    p.add_argument("--to", help="rollback: an installed version other than the previous one")
    p.add_argument("--json", action="store_true")
    p = add("trace", cmd_trace, "where a trace broke: its step chain and first failing check")
    p.add_argument("action", choices=["explain"])
    p.add_argument("trace_id", help="32 hex characters (the traceresponse header, Hata kaynağı)")
    p.add_argument("--json", action="store_true")
    p = add("slo", cmd_slo, "the lanes' service-level burn over 1 h and 6 h: pass/fail")
    p.add_argument("--json", action="store_true")
    p.add_argument("--min-calls", type=int, default=10, help="fewer calls in a window: no_data")

    p = add("admin", cmd_admin, "local admin accounts")
    p.add_argument("action", choices=["create-first", "create", "reset", "enrol", "disable"])
    p.add_argument("--username", required=True, help="a work alias, not a person's name")
    p.add_argument("--role", action="append", help="repeatable")
    p.add_argument("--valid-hours", type=int, help="how long the one-time password works")
    p.add_argument("--new-code", action="store_true", help="enrol: a new authenticator secret")
    p = add("log-level", cmd_log_level, "the api's application log levels (var/log/api.log)")
    p.add_argument("logger", nargs="?", help="onvizit, or a logger below it such as onvizit.local_auth")
    p.add_argument("level", nargs="?", help="DEBUG, INFO, WARNING, ERROR or CRITICAL")
    p = add("auth", cmd_auth, "admin sign-in: the clock offset for one-time codes (root only)")
    p.add_argument("action", choices=["clock-offset"])
    p.add_argument("seconds", nargs="?", type=int, help="seconds added to this clock (-3600..3600; 0 = none)")
    p.add_argument(
        "--from-browser", action="store_true", help="measure it from a browser; asks before applying"
    )
    p.add_argument("--wait", type=float, default=PROBE_SECONDS, help="how long the link works (seconds)")
    p.add_argument(
        "--from-ntp",
        nargs="?",
        const="",
        metavar="HOST",
        help="measure it from a time server (UDP 123) or an https://<host> address (its Date header; "
        "default auth.ntp_host); asks before applying",
    )
    p.add_argument(
        "--yes",
        action="store_true",
        help="--from-ntp, --from-browser: apply the measured offset without asking",
    )
    p.add_argument("--ntp-timeout", type=float, default=3.0, help="seconds to wait for the time server")
    p = add(
        "acceptance-patient",
        cmd_acceptance_patient,
        "acceptance test patients (never the appointment service)",
    )
    p.add_argument("action", choices=["add", "list", "remove"])
    p.add_argument("--label", help="add, remove: a-z, 0-9 and - (the appointment is TEST-<label>)")
    p.add_argument("--tc-file", help="add: a file with the T.C. number (- for standard input)")
    p.add_argument("--department", help="add: the question pack's code")
    p.add_argument("--department-name", help="add: default the pack's Turkish name")
    p.add_argument("--time", help="add: HH:MM of today's appointment")
    p.add_argument("--first-name", help="add: default Deneme")
    p.add_argument("--last-name", help="add: default Kabuloğlu (not a word a note uses, such as Hasta)")
    p.add_argument("--doctor", help="add: default Test Hekim")
    p.add_argument("--sex", choices=["F", "M"], help="add: the patient's sex (default: none, the booth asks)")
    when = p.add_mutually_exclusive_group()
    when.add_argument(
        "--age", type=int, help="add: age in years (under 18: a child's visit, a parent answers)"
    )
    when.add_argument("--birth-date", help="add: YYYY-MM-DD; the age in years as of today")
    p = add("ops", cmd_ops, "the dashboard's counts: red sessions by department (clinical severity)")
    p.add_argument("action", choices=["red"])
    p.add_argument("--since", default="24h", help="how far back: <N>h or <N>d (default 24h)")
    p = add("test-data", cmd_test_data, "the acceptance test rows a simulation round left (never real rows)")
    p.add_argument("action", choices=["purge"])
    p.add_argument("--before", help="only rows whose visit date is before this day (YYYY-MM-DD)")
    p.add_argument("--label", help="only the test patients whose label starts with this")
    p.add_argument("--dry-run", action="store_true", help="count what would be deleted, change nothing")
    p = add("department-route", cmd_department_route, "department routing: code or name -> question pack")
    p.add_argument("action", choices=["set", "list", "discovered", "remove", "import"])
    p.add_argument("file", nargs="?", help="import: the department list (CSV; - for standard input)")
    p.add_argument("--dry-run", action="store_true", help="import: print the table, change nothing")
    p.add_argument(
        "--columns", help="import: code=SERVISKODU,id=ID,name=SERVISADI,active=AKTIF (the default)"
    )
    p.add_argument("--pack-column", help="import: a column holding each department's pack")
    p.add_argument(
        "--match", help="set, remove: the department code or name as the appointment service sends it"
    )
    p.add_argument("--pack", help="set: the question pack's code")
    p = add("device", cmd_admin, "kiosk device tokens")
    p.add_argument("action", choices=["add", "revoke"])
    p.add_argument("--label", help="for add")
    p.add_argument("--id", help="for revoke")

    p = add("keys", cmd_keys, "key files and internal tokens")
    p.add_argument("action", choices=["init", "check", "export"])
    p.add_argument("--to", type=Path, help="export: the file to write")
    p.add_argument("--passphrase-file", type=Path, help="export: read the passphrase from this file")
    p = add("secrets", cmd_secrets, "the owner-only secrets file, or the admin panel's secrets store")
    p.add_argument("action", choices=["set"])
    p.add_argument("name", choices=config.SECRET_NAMES + config.RUNTIME_SECRET_NAMES, metavar="NAME")
    p.add_argument(
        "--from-file",
        help="read the value from this file instead of a prompt (- for standard input). The machine's "
        "onvizitctl opens it as you, before it switches to the service account, so a root-owned 0600 "
        "file works",
    )
    p = add("settings", cmd_settings, "the admin panel's runtime settings: get, or set one (audited)")
    p.add_argument("action", choices=["get", "set"])
    p.add_argument("setting", nargs="?", metavar="KEY", help="a key of the settings registry")
    p.add_argument(
        "new_value", nargs="?", metavar="VALUE", help="set: text as typed; other kinds as JSON (5000, true)"
    )
    p.add_argument(
        "--from-file",
        help="set: read the value from this file (- for standard input); opened as you, like secrets set",
    )

    p = add("systemd", cmd_systemd, "unit files for a machine with systemd")
    p.add_argument("action", choices=["render"])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--user", action="store_true", help="units for `systemctl --user` (no root)")
    p.add_argument("--service-user", help="the account the processes run as (root-managed units)")

    p = sub.add_parser("preflight", help="the machine's C library against the installed wheels")
    p.add_argument("--json", action="store_true")
    p.set_defaults(handler=None)

    p = add("ports", cmd_ports, "pick free ports and write them to the bootstrap file")
    p.add_argument("action", choices=["assign"])
    p.add_argument("--booth-port", type=int, help="force this port for the patient booth")
    p.add_argument("--admin-port", type=int, help="force this port for the admin panel")
    p.add_argument("--scheme", choices=config.SCHEMES, help="https (default) or http")
    p.add_argument("--public-host", help="the address shown in the links (default: every interface)")
    p.add_argument(
        "--public-booth-url",
        help="the booth's address as seen from outside (https://<address>:<port>) where a platform maps it",
    )
    p.add_argument("--public-admin-url", help="the admin panel's address as seen from outside")
    p.add_argument(
        "--bind",
        help="the panels' listen address: 0.0.0.0 (every interface, the default) or one IPv4 address",
    )
    p = add("access", cmd_access, "the two access links; `ca` prints the kit CA the kiosks trust")
    p.add_argument("action", choices=["links", "ca"])
    p.add_argument("--write", action="store_true", help="also write var/access-links.txt and .json")
    p.add_argument("--json", action="store_true")

    p = add("kiosk", cmd_kiosk, "the kiosks' SSH keys for the tunnel to the booth (no certificate)")
    p.add_argument("action", choices=["list", "add", "remove"])
    p.add_argument("name", nargs="?", help="add, remove: the kiosk's name, such as kiosk-3")
    p.add_argument("--pubkey", help="add: the public key line the kiosk's setup printed")
    p.add_argument("--pubkey-file", type=Path, help="add: or the kiosk's .pub file")
    p.add_argument(
        "--authorized-keys",
        type=Path,
        help="the file to change (default: ~/.ssh/authorized_keys of the account running this)",
    )
    p.add_argument("--print", action="store_true", help="add: print the line only, change nothing")
    p.add_argument("--json", action="store_true", help="list: as JSON")

    p = sub.add_parser("knowledge", help="build-machine helper for the knowledge directory")
    p.add_argument("action", choices=["manifest"])
    p.add_argument("dir", type=Path)
    p.add_argument("--pack-revision", default="")
    p.add_argument("--requires-app", default="")
    p.set_defaults(handler=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "keys" and args.action == "export" and args.to is None:
        parser.error("keys export needs --to FILE")
    if args.command == "device" and not (args.label if args.action == "add" else args.id):
        parser.error("device add needs --label, device revoke needs --id")
    try:
        if args.command == "knowledge":
            return cmd_knowledge_manifest(args)
        if args.command == "preflight":
            return cmd_preflight(args)
        path = args.config or Path(os.environ.get("ONVIZIT_CONFIG_FILE") or DEFAULT_CONFIG)
        return int(args.handler(config.load(path), args))
    except ConfigError as exc:
        _warn(str(exc))
        return 2
