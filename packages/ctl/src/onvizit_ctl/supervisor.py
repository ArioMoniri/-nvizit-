"""A small supervisor for a machine with no service manager and no container runtime.

Standard library only. It starts the processes in order (a process waits until the ones named in
``after`` answer), restarts one that exits with a growing wait between tries, passes SIGTERM and SIGINT
on to the children and waits for them, keeps a pid file and a rotated log file per process, and writes
its state to ``<run>/supervisor.json`` for ``onvizitctl status``.

Jobs (``Job``): work the supervisor runs itself on a timer, in one thread, one after another (the scheduled
database backup, :mod:`onvizit_ctl.backups`). A job that raises is logged by name and tried again at its
next time; it never stops the supervisor or a child.

Liveness: once a child has been ready, its readiness probe is asked again every ``liveness_interval``
seconds; after ``liveness_failures`` misses in a row (90 s by default) the child is taken as hung (alive but
not answering, which no exit code shows) and restarted: its stop signal, SIGKILL after the grace, then the
same growing wait as after a crash.

Resources (:mod:`onvizit_ctl.resources`): every child's process group is sampled every 10 s (resident
memory, CPU use) for ``onvizitctl status`` and health; a child over its ``memory_mb`` for three samples
in a row is restarted (``child_over_memory``), with the growing wait of a crash.

``onvizitctl restart <name>`` leaves a request in ``<run>/restart.request`` and sends SIGHUP; the named
child is stopped and started again at once, and that is not counted as a crash.

Core dumps are switched off for the supervisor and so for every child: a dump of the API or the
inference service would hold patient text.
"""

from __future__ import annotations

import contextlib
import json
import os
import resource
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Any

from onvizit_ctl import resources

PID_FILE = "onvizitctl.pid"
STATE_FILE = "supervisor.json"
REQUEST_FILE = "restart.request"
#: Passed through from the supervisor's own environment; everything else a child sees is rendered.
BASE_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR", "SSL_CERT_FILE")


class AlreadyRunning(RuntimeError):
    """Another supervisor holds the run folder."""


@dataclass(frozen=True)
class Program:
    name: str
    argv: tuple[str, ...]
    env: Mapping[str, str] = field(default_factory=dict)
    after: tuple[str, ...] = ()
    #: Answers "is it serving yet?"; None means "as soon as it is started".
    ready: Callable[[], bool] | None = None
    cwd: Path | None = None
    #: Sent to stop it in an orderly way (a restart or the supervisor's own stop).
    stop_signal: int = signal.SIGTERM
    #: Builds the environment afresh at every start (``onvizitctl run``: from the bootstrap file as it is
    #: now), so a setting changed and followed by ``onvizitctl restart <name>`` reaches the new process;
    #: ``env`` is used when it fails or is not given.
    env_factory: Callable[[], Mapping[str, str]] | None = None
    #: Answers "is it still alive?" once ready (the liveness check); None: ``ready`` is asked instead.
    #: The api's ``/healthz`` rather than its ``/readyz``, so a database outage does not restart it.
    alive: Callable[[], bool] | None = None
    #: ``[limits.<name>]``: resident memory of the whole process group (restart above it) and CPU (100 =
    #: one core; reported, not enforced here); 0 = none.
    memory_mb: int = 0
    cpu_percent: int = 0


def backoff_delay(failures: int, initial: float, maximum: float) -> float:
    """Wait before the next start after ``failures`` exits in a row: initial, doubled each time, capped."""
    return min(maximum, initial * (2 ** max(0, failures - 1)))


def base_env(source: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if source is None else source
    env = {name: source[name] for name in BASE_ENV if name in source}
    env["PYTHONUNBUFFERED"] = "1"
    return env


def disable_core_dumps() -> None:
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


class RotatingLog:
    """An owner-only log file that is renamed to ``.1`` (``.1`` to ``.2``, ...) once it reaches the limit."""

    def __init__(self, path: Path, max_bytes: int, keep: int) -> None:
        self.path, self.max_bytes, self.keep = path, max_bytes, keep
        self._lock = threading.Lock()
        self._handle: IO[bytes] | None = None
        self._size = 0

    def _open(self) -> IO[bytes]:
        fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, 0o600)
        self._size = os.fstat(fd).st_size
        return os.fdopen(fd, "ab")

    def write(self, line: bytes) -> None:
        with self._lock:
            if self._handle is None:
                self._handle = self._open()
            if self._size and self._size + len(line) > self.max_bytes:
                self._handle.close()
                for index in range(self.keep, 0, -1):
                    older = self.path.with_name(f"{self.path.name}.{index}")
                    newer = self.path if index == 1 else self.path.with_name(f"{self.path.name}.{index - 1}")
                    if newer.exists():
                        os.replace(newer, older)
                self._handle = self._open()
            self._handle.write(line)
            self._handle.flush()
            self._size += len(line)

    def close(self) -> None:
        with self._lock:
            if self._handle is not None:
                self._handle.close()
                self._handle = None


@dataclass(frozen=True)
class Job:
    """``run`` every ``every_s`` seconds, the first time ``first_after_s`` after the supervisor starts."""

    name: str
    every_s: float
    run: Callable[[], object]
    first_after_s: float = 0.0


@dataclass
class _Child:
    program: Program
    state: str = "waiting"  # waiting | running | backoff | stopped
    proc: subprocess.Popen[bytes] | None = None
    started_at: float = 0.0
    waiting_since: float = 0.0
    next_start: float = 0.0
    failures: int = 0
    restarts: int = 0
    last_exit: int | None = None
    ready: bool = False
    asked: bool = False  # the stop in progress was requested (restart), not a crash
    asked_at: float = 0.0
    last_probe: float = 0.0  # liveness: when the readiness probe was last asked once ready
    unanswered: int = 0  # liveness: probes in a row that got no answer
    hung: bool = False  # stopped by the liveness check: its exit counts as a failure
    rss_mb: int | None = None  # resources: the group's resident memory at the last sample
    cpu_pct: int | None = None  # resources: its CPU use since the sample before
    cpu_seen: resources.Usage | None = None
    over_memory: int = 0  # samples in a row over memory_mb
    restarting_for_memory: bool = False
    log: RotatingLog | None = None
    pump: threading.Thread | None = None


class Supervisor:
    def __init__(
        self,
        programs: Sequence[Program],
        *,
        run_dir: Path,
        log_dir: Path,
        backoff_initial: float = 1.0,
        backoff_max: float = 30.0,
        stable_after: float = 60.0,
        grace: float = 15.0,
        ready_timeout: float = 60.0,
        poll: float = 0.2,
        log_max_bytes: int = 10 * 1024 * 1024,
        log_keep: int = 3,
        out: IO[str] | None = None,
        jobs: Sequence[Job] = (),
        liveness_interval: float = 15.0,
        liveness_failures: int = 6,
        sample_s: float = resources.SAMPLE_S,
    ) -> None:
        names = [p.name for p in programs]
        if len(set(names)) != len(names):
            raise ValueError("process names must be unique")
        for program in programs:
            if set(program.after) - set(names):
                raise ValueError(f"{program.name}: `after` names a process that is not in the table")
        self.run_dir, self.log_dir = Path(run_dir), Path(log_dir)
        self.backoff_initial, self.backoff_max, self.stable_after = backoff_initial, backoff_max, stable_after
        self.grace, self.ready_timeout, self.poll = grace, ready_timeout, poll
        self.log_max_bytes, self.log_keep = log_max_bytes, log_keep
        self.out = out
        self.jobs = tuple(jobs)
        self.liveness_interval, self.liveness_failures = liveness_interval, liveness_failures
        self.sample_s, self._sampled_at = sample_s, 0.0
        self._children = {p.name: _Child(p) for p in self._ordered(programs)}
        self._stop = threading.Event()
        self._reload = threading.Event()
        self._lock = threading.Lock()
        self._last_state = ""

    @staticmethod
    def _ordered(programs: Sequence[Program]) -> list[Program]:
        """Start order: a process comes after everything it names in ``after`` (table order otherwise)."""
        placed: list[Program] = []
        left = list(programs)
        while left:
            ready = [p for p in left if all(a in {q.name for q in placed} for a in p.after)]
            if not ready:
                raise ValueError("the `after` entries of the process table form a loop")
            placed.append(ready[0])
            left.remove(ready[0])
        return placed

    # ── outside controls ─────────────────────────────────────────────────────────────────────────────

    def request_stop(self) -> None:
        self._stop.set()

    def reload_requests(self) -> None:
        self._reload.set()

    def install_signals(self) -> None:
        """SIGTERM and SIGINT stop everything; SIGHUP reads the restart requests. Main thread only."""
        signal.signal(signal.SIGTERM, lambda *_: self.request_stop())
        signal.signal(signal.SIGINT, lambda *_: self.request_stop())
        signal.signal(signal.SIGHUP, lambda *_: self.reload_requests())

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "supervisor_pid": os.getpid(),
                "processes": {
                    name: {
                        "state": child.state,
                        "pid": child.proc.pid if child.proc and child.state == "running" else None,
                        "ready": child.ready,
                        "restarts": child.restarts,
                        "last_exit": child.last_exit,
                        "rss_mb": child.rss_mb if child.state == "running" else None,
                        "cpu_percent": child.cpu_pct if child.state == "running" else None,
                        "memory_limit_mb": child.program.memory_mb,
                        "cpu_limit_percent": child.program.cpu_percent,
                    }
                    for name, child in self._children.items()
                },
            }

    # ── the loop ─────────────────────────────────────────────────────────────────────────────────────

    def run(self) -> int:
        """Runs until asked to stop. Returns 0 after an orderly stop."""
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._claim()
        disable_core_dumps()
        now = time.monotonic()
        for child in self._children.values():
            child.waiting_since = now
            child.log = RotatingLog(
                self.log_dir / f"{child.program.name}.log", self.log_max_bytes, self.log_keep
            )
        if self.jobs:
            threading.Thread(target=self._run_jobs, name="supervisor-jobs", daemon=True).start()
        try:
            self._say("started", processes=len(self._children))
            while not self._stop.is_set():
                if self._reload.is_set():
                    self._reload.clear()
                    self._restart_requested()
                self._tick()
                self._write_state()
                self._stop.wait(self.poll)
        finally:
            self._shutdown()
            for name in (PID_FILE, STATE_FILE, REQUEST_FILE):
                with contextlib.suppress(FileNotFoundError):
                    (self.run_dir / name).unlink()
            self._say("stopped")
        return 0

    def _run_jobs(self) -> None:
        start = time.monotonic()
        due = {job.name: start + job.first_after_s for job in self.jobs}
        while not self._stop.is_set():
            now = time.monotonic()
            for job in self.jobs:
                if now < due[job.name] or self._stop.is_set():
                    continue
                due[job.name] = now + job.every_s
                try:
                    job.run()
                except Exception as exc:  # noqa: BLE001 - a job must never take the supervisor down
                    self._say("job_failed", name=job.name, reason=type(exc).__name__)
            wait = min(due.values()) - time.monotonic()
            self._stop.wait(max(self.poll, min(wait, 60.0)))

    def _claim(self) -> None:
        path = self.run_dir / PID_FILE
        other = _read_pid(path)
        if other is not None and _is_supervisor(other, path):
            raise AlreadyRunning(f"a supervisor is already running (pid {other})")
        _write_atomic(path, f"{os.getpid()}\n")

    def _sample(self, now: float) -> None:
        """Memory and CPU of each running child's group; a child over its memory limit long enough is
        stopped, and its exit counts as a failure."""
        if now - self._sampled_at < self.sample_s:
            return
        elapsed, self._sampled_at = now - self._sampled_at, now
        running = {c.proc.pid: c for c in self._children.values() if c.state == "running" and c.proc}
        found = resources.sample(set(running))
        for pid, child in running.items():
            usage = found.get(pid)
            if usage is None:
                continue
            with self._lock:
                if child.cpu_seen is not None:
                    child.cpu_pct = resources.cpu_percent(child.cpu_seen, usage, elapsed)
                child.cpu_seen, child.rss_mb = usage, usage.rss_mb
            limit = child.program.memory_mb
            child.over_memory = child.over_memory + 1 if limit and usage.rss_mb > limit else 0
            if child.over_memory >= resources.OVER_SAMPLES and not child.asked:
                self._say("child_over_memory", name=child.program.name, rss_mb=usage.rss_mb, limit_mb=limit)
                child.over_memory, child.restarting_for_memory = 0, True
                child.asked, child.asked_at = True, now  # SIGKILL after the grace if it does not leave
                _signal_group(child.proc, child.program.stop_signal)  # type: ignore[arg-type]

    def _tick(self) -> None:
        now = time.monotonic()
        self._sample(now)
        for child in self._children.values():
            if child.state == "running":
                self._watch(child, now)
            elif child.state == "waiting" and self._may_start(child, now):
                self._start(child, now)
            elif child.state == "backoff" and now >= child.next_start:
                self._start(child, now)

    def _may_start(self, child: _Child, now: float) -> bool:
        waited = now - child.waiting_since
        for name in child.program.after:
            other = self._children[name]
            if not (other.state == "running" and other.ready) and waited < self.ready_timeout:
                return False
        if child.program.after and waited >= self.ready_timeout:
            self._say("start_without_dependencies", name=child.program.name)
        return True

    def _env(self, program: Program) -> Mapping[str, str]:
        if program.env_factory is None:
            return program.env
        try:
            return program.env_factory()
        except Exception as exc:  # noqa: BLE001 - a bad edit of the file must not stop a restart
            self._say("env_reload_failed", name=program.name, reason=type(exc).__name__)
            return program.env

    def _start(self, child: _Child, now: float) -> None:
        program = child.program
        try:
            proc = subprocess.Popen(  # noqa: S603 - the command comes from the process table
                program.argv,
                env={**base_env(), **self._env(program)},
                cwd=program.cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,  # its own group: a terminal's Ctrl-C reaches it through us only
            )
        except OSError as exc:
            self._failed(child, now, exit_code=None, reason=type(exc).__name__)
            return
        with self._lock:
            child.proc, child.state, child.started_at = proc, "running", now
            child.ready = program.ready is None
            child.unanswered, child.hung = 0, False
            child.cpu_seen = child.cpu_pct = child.rss_mb = None
            child.over_memory = 0
            child.asked = False
        _write_atomic(self.run_dir / f"{program.name}.pid", f"{proc.pid}\n")
        child.pump = threading.Thread(target=self._pump, args=(proc, child.log), daemon=True)
        child.pump.start()
        self._say("child_started", name=program.name, pid=proc.pid)

    @staticmethod
    def _pump(proc: subprocess.Popen[bytes], log: RotatingLog | None) -> None:
        if proc.stdout is None or log is None:
            return
        for line in proc.stdout:
            log.write(line)

    def _watch(self, child: _Child, now: float) -> None:
        if child.proc is None:
            return
        code = child.proc.poll()
        if code is None:
            if not child.ready and child.program.ready is not None:
                try:
                    child.ready = bool(child.program.ready())
                except Exception:  # a probe that raises means "not yet"
                    child.ready = False
                if child.ready:
                    child.last_probe, child.unanswered = now, 0
                    self._say("child_ready", name=child.program.name)
            elif child.ready and not child.asked:
                self._check_alive(child, now)
            if child.asked and now - child.asked_at > self.grace:
                _signal_group(child.proc, signal.SIGKILL)  # asked to restart and did not leave in time
            return
        self._reap(child)
        if child.hung:  # stopped by the liveness check: a failure, with the growing wait
            child.asked = child.hung = False
            if now - child.started_at >= self.stable_after:
                child.failures = 0
            self._failed(child, now, exit_code=code, reason="unresponsive")
            return
        if child.restarting_for_memory:  # stopped for its memory: a failure, with the growing wait
            child.asked = child.restarting_for_memory = False
            if now - child.started_at >= self.stable_after:
                child.failures = 0
            self._failed(child, now, exit_code=code, reason="over_memory")
            return
        if child.asked:
            with self._lock:
                child.state, child.waiting_since, child.asked = "waiting", now, False
            self._say("child_restarting", name=child.program.name)
            return
        if now - child.started_at >= self.stable_after:
            child.failures = 0  # it ran long enough: the next wait starts from the beginning again
        self._failed(child, now, exit_code=code, reason="exited")

    def _check_alive(self, child: _Child, now: float) -> None:
        """Liveness of a ready child: its readiness probe again every ``liveness_interval`` seconds."""
        probe = child.program.alive or child.program.ready
        if probe is None or self.liveness_failures <= 0 or now - child.last_probe < self.liveness_interval:
            return
        child.last_probe = now
        try:
            alive = bool(probe())
        except Exception:  # noqa: BLE001 - a probe that raises got no answer
            alive = False
        child.unanswered = 0 if alive else child.unanswered + 1
        if child.unanswered < self.liveness_failures or child.proc is None:
            return
        self._say("child_unresponsive", name=child.program.name, probes=child.unanswered)
        child.unanswered, child.hung = 0, True
        child.asked, child.asked_at = True, now  # SIGKILL after the grace if it does not leave
        _signal_group(child.proc, child.program.stop_signal)

    def _failed(self, child: _Child, now: float, *, exit_code: int | None, reason: str) -> None:
        with self._lock:
            child.failures += 1
            child.restarts += 1
            child.last_exit = exit_code
            delay = backoff_delay(child.failures, self.backoff_initial, self.backoff_max)
            child.state, child.next_start, child.ready = "backoff", now + delay, False
        self._say(
            "child_exited", name=child.program.name, code=exit_code, reason=reason, retry_in_s=round(delay, 2)
        )

    def _reap(self, child: _Child) -> None:
        if child.pump is not None:
            child.pump.join(timeout=2)
        if child.proc is not None and child.proc.stdout is not None:
            child.proc.stdout.close()
        with contextlib.suppress(FileNotFoundError):
            (self.run_dir / f"{child.program.name}.pid").unlink()

    def _restart_requested(self) -> None:
        path = self.run_dir / REQUEST_FILE
        try:
            names = path.read_text(encoding="utf-8").split()
            path.unlink()
        except OSError:
            return
        for name in names:
            child = self._children.get(name)
            if child is None:
                continue
            if child.state == "running" and child.proc is not None:
                child.asked, child.asked_at = True, time.monotonic()
                _signal_group(child.proc, child.program.stop_signal)
                self._say("restart_requested", name=name)
            elif child.state == "backoff":
                child.next_start = 0.0
                child.failures = 0

    def _shutdown(self) -> None:
        """Each child's stop signal, last started first; SIGKILL for what is still there after the grace."""
        running = [
            c for c in reversed(self._children.values()) if c.state == "running" and c.proc is not None
        ]
        for child in running:
            assert child.proc is not None
            _signal_group(child.proc, child.program.stop_signal)
            # One at a time, so a gateway is gone before the API it calls goes away.
            try:
                child.proc.wait(timeout=self.grace)
            except subprocess.TimeoutExpired:
                self._say("child_killed", name=child.program.name)
                _signal_group(child.proc, signal.SIGKILL)
                child.proc.wait()
            self._reap(child)
            with self._lock:
                child.state, child.ready, child.last_exit = "stopped", False, child.proc.returncode
        for child in self._children.values():
            if child.log is not None:
                child.log.close()

    def _write_state(self) -> None:
        text = json.dumps(self.snapshot())
        if text != self._last_state:
            _write_atomic(self.run_dir / STATE_FILE, text + "\n")
            self._last_state = text

    def _say(self, event: str, **fields: object) -> None:
        """One line per event: names, pids and exit codes only."""
        if self.out is None:
            return
        parts = " ".join(f"{k}={v}" for k, v in fields.items())
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        print(f"{stamp} supervisor {event} {parts}".rstrip(), file=self.out, flush=True)


def _signal_group(proc: subprocess.Popen[bytes], signum: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signum)


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(tmp, path)


def _read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _start_time(pid: int) -> float | None:
    """When the process started (seconds since the epoch), from /proc; None where that cannot be read."""
    try:
        stat_line = Path(f"/proc/{pid}/stat").read_text(encoding="ascii")
        ticks = int(stat_line.rsplit(")", 1)[1].split()[19])
        boot = next(
            int(line.split()[1])
            for line in Path("/proc/stat").read_text(encoding="ascii").splitlines()
            if line.startswith("btime ")
        )
        return boot + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def _is_supervisor(pid: int, pid_file: Path) -> bool:
    """Alive, and started before it wrote the pid file. After a container restart the file of the last
    run names a number that a newer, unrelated program may have now: that one started after the file."""
    if not _alive(pid):
        return False
    started = _start_time(pid)
    try:
        written = pid_file.stat().st_mtime
    except OSError:
        return True
    return started is None or started <= written + 2.0


# ── used by `onvizitctl status | stop | restart` from another process ──────────────────────────────────


def supervisor_pid(run_dir: Path) -> int | None:
    """The pid of the supervisor that holds ``run_dir``, or None when none is running."""
    path = Path(run_dir) / PID_FILE
    pid = _read_pid(path)
    return pid if pid is not None and _is_supervisor(pid, path) else None


def status(run_dir: Path) -> dict[str, Any] | None:
    if supervisor_pid(run_dir) is None:
        return None
    try:
        return dict(json.loads((Path(run_dir) / STATE_FILE).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {"supervisor_pid": supervisor_pid(run_dir), "processes": {}}


def request_restart(run_dir: Path, names: Iterable[str], *, signal_supervisor: bool = True) -> bool:
    """Asks the running supervisor to restart ``names``. False when no supervisor is running."""
    pid = supervisor_pid(run_dir)
    if pid is None:
        return False
    path = Path(run_dir) / REQUEST_FILE
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("".join(f"{name}\n" for name in names))
    if signal_supervisor:
        os.kill(pid, signal.SIGHUP)
    return True


def request_stop(run_dir: Path) -> bool:
    pid = supervisor_pid(run_dir)
    if pid is None:
        return False
    os.kill(pid, signal.SIGTERM)
    return True
