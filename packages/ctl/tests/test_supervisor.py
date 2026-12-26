"""The supervisor against real child processes (small Python one-liners)."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

from onvizit_ctl import supervisor
from onvizit_ctl.supervisor import Program, Supervisor

PY = sys.executable
# A child that ignores SIGTERM; it appends a line to `mark` each time it starts.
DEAF = (
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
    "open({mark!r}, 'a').write('x\\n'); time.sleep(60)"
)


def wait_for(check, timeout: float = 10.0, step: float = 0.02) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(step)
    raise AssertionError("condition not reached in time")


def lines(path: Path) -> list[str]:
    return path.read_text().split() if path.exists() else []


def make(tmp_path: Path, programs: list[Program], **options) -> Supervisor:
    defaults = {"backoff_initial": 0.05, "backoff_max": 0.4, "stable_after": 30.0, "grace": 5.0, "poll": 0.01}
    return Supervisor(programs, run_dir=tmp_path / "run", log_dir=tmp_path / "log", **{**defaults, **options})


class Running:
    """Runs a supervisor in a thread (no signal handlers) and stops it at the end of the block."""

    def __init__(self, sup: Supervisor) -> None:
        self.sup = sup
        self.code: int | None = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        self.code = self.sup.run()

    def __enter__(self) -> Supervisor:
        self.thread.start()
        return self.sup

    def __exit__(self, *exc: object) -> None:
        self.sup.request_stop()
        self.thread.join(timeout=20)
        assert not self.thread.is_alive()


def test_a_crashing_child_is_restarted_with_growing_backoff(tmp_path: Path) -> None:
    marks = tmp_path / "starts"
    crash = Program(
        "crasher",
        (
            PY,
            "-c",
            f"import time; t = str(time.monotonic()); open({str(marks)!r}, 'a').write(t + '\\n'); exit(7)",
        ),
    )
    sup = make(tmp_path, [crash])
    with Running(sup):
        wait_for(lambda: len(lines(marks)) >= 5)
        wait_for(lambda: sup.snapshot()["processes"]["crasher"]["restarts"] >= 5)
        state = sup.snapshot()["processes"]["crasher"]  # before the stop: that would record its own exit
    starts = [float(x) for x in lines(marks)]
    gaps = [b - a for a, b in zip(starts, starts[1:], strict=False)]
    # 0.05, 0.1, 0.2, 0.4 (cap): each wait is at least the configured backoff, and the waits grow.
    assert gaps[0] >= 0.05 and gaps[1] >= 0.1 and gaps[2] >= 0.2 and gaps[3] >= 0.4
    assert state["restarts"] >= 5
    assert state["last_exit"] == 7


def test_backoff_never_passes_the_cap_and_resets_after_a_stable_run() -> None:
    assert [supervisor.backoff_delay(n, 1.0, 30.0) for n in range(1, 8)] == [1, 2, 4, 8, 16, 30, 30]
    assert supervisor.backoff_delay(0, 1.0, 30.0) == 1.0


def test_a_stable_run_resets_the_backoff(tmp_path: Path) -> None:
    marks = tmp_path / "starts"
    code = f"open({str(marks)!r}, 'a').write('x\\n'); import time; time.sleep(0.3)"
    sup = make(tmp_path, [Program("steady", (PY, "-c", code))], stable_after=0.2, backoff_max=60.0)
    with Running(sup):
        wait_for(lambda: len(lines(marks)) >= 5)
        # Each run outlives `stable_after`, so the count of failures in a row never passes one and
        # every restart waits the initial 0.05 s (unreset it would be 0.05, 0.1, 0.2, 0.4, ... 60 s).
        assert sup._children["steady"].failures <= 1
        assert sup.snapshot()["processes"]["steady"]["restarts"] >= 4


def test_children_start_in_order_once_the_one_before_is_ready(tmp_path: Path) -> None:
    order = tmp_path / "order"
    flag = tmp_path / "first-ready"

    def child(name: str, touch: Path | None = None) -> tuple[str, ...]:
        body = f"open({str(order)!r}, 'a').write({name!r} + '\\n')\n"
        if touch:
            body += f"import time; time.sleep(0.3); open({str(touch)!r}, 'w').close()\n"
        return (PY, "-c", body + "import time; time.sleep(60)")

    programs = [
        Program("second", child("second"), after=("first",)),
        Program("first", child("first", flag), ready=flag.exists),
    ]
    with Running(make(tmp_path, programs)) as sup:
        wait_for(lambda: lines(order) == ["first", "second"])
        assert flag.exists()  # the second one was held back until the first reported ready
        wait_for(lambda: sup.snapshot()["processes"]["second"]["state"] == "running")
        assert sup.snapshot()["processes"]["first"]["ready"] is True


def test_a_dependency_that_never_gets_ready_does_not_block_for_ever(tmp_path: Path) -> None:
    order = tmp_path / "order"
    sleeper = (PY, "-c", "import time; time.sleep(60)")
    programs = [
        Program("first", sleeper, ready=lambda: False),
        Program(
            "second",
            (PY, "-c", f"open({str(order)!r}, 'a').write('second\\n'); import time; time.sleep(60)"),
            after=("first",),
        ),
    ]
    with Running(make(tmp_path, programs, ready_timeout=0.2)):
        wait_for(lambda: lines(order) == ["second"])


def test_stop_terminates_children_in_reverse_order_and_kills_the_deaf(tmp_path: Path) -> None:
    log = tmp_path / "stops"
    polite = textwrap.dedent(
        f"""
        import signal, sys, time
        def bye(*_):
            open({str(log)!r}, 'a').write(sys.argv[1] + '\\n'); sys.exit(0)
        signal.signal(signal.SIGTERM, bye)
        open({str(tmp_path)!r} + '/up-' + sys.argv[1], 'w').close()
        time.sleep(60)
        """
    )
    deaf = DEAF.format(mark=str(tmp_path / "up-deaf"))
    programs = [
        Program("a", (PY, "-c", polite, "a")),
        Program("b", (PY, "-c", polite, "b"), after=("a",)),
        Program("deaf", (PY, "-c", deaf), after=("b",)),
    ]
    sup = make(tmp_path, programs, grace=0.5)
    running = Running(sup)
    with running:
        wait_for(lambda: all((tmp_path / f"up-{n}").exists() for n in ("a", "b", "deaf")))
        pids = {name: entry["pid"] for name, entry in sup.snapshot()["processes"].items()}
    assert running.code == 0
    assert lines(log) == ["b", "a"]
    for pid in pids.values():
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
    assert not (tmp_path / "run" / "onvizitctl.pid").exists()
    assert not list((tmp_path / "run").glob("*.pid"))


SCRIPT = """
import sys
from pathlib import Path
from onvizit_ctl.supervisor import Program, Supervisor

base = Path(sys.argv[1])
child = '''
import signal, sys, time
def bye(*_):
    open(sys.argv[1], 'w').write('term'); sys.exit(0)
signal.signal(signal.SIGTERM, bye)
open(sys.argv[2], 'w').close()
time.sleep(60)
'''
sup = Supervisor(
    [Program("child", (sys.executable, "-c", child, str(base / "got"), str(base / "up")))],
    run_dir=base / "run", log_dir=base / "log",
)
sup.install_signals()
raise SystemExit(sup.run())
"""


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_sigterm_to_the_supervisor_reaches_the_child(tmp_path: Path, signum: int) -> None:
    proc = subprocess.Popen([PY, "-c", SCRIPT, str(tmp_path)])  # noqa: S603
    try:
        wait_for((tmp_path / "up").exists)
        proc.send_signal(signum)
        assert proc.wait(timeout=20) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    assert (tmp_path / "got").read_text() == "term"


def _read_logs(folder: Path, pattern: str) -> str:
    """All rotated log files as one text; a file renamed away mid-read (rotation) is skipped."""
    out = []
    for p in folder.glob(pattern):
        try:
            out.append(p.read_text())
        except FileNotFoundError:
            continue
    return "".join(out)


def test_child_output_goes_to_a_rotated_log_file(tmp_path: Path) -> None:
    noisy = "import sys, time\nfor i in range(400): print('line', i, 'x' * 40, flush=True)\ntime.sleep(60)"
    sup = make(tmp_path, [Program("noisy", (PY, "-c", noisy))], log_max_bytes=4096, log_keep=2)
    with Running(sup):
        wait_for(lambda: (tmp_path / "log" / "noisy.log.1").exists())
        wait_for(lambda: "line 399" in _read_logs(tmp_path / "log", "noisy.log*"))
    files = sorted(p.name for p in (tmp_path / "log").glob("noisy.log*"))
    assert files == ["noisy.log", "noisy.log.1", "noisy.log.2"]
    assert all(p.stat().st_size <= 4096 + 100 for p in (tmp_path / "log").glob("noisy.log*"))
    assert (tmp_path / "log" / "noisy.log").stat().st_mode & 0o077 == 0


def test_restart_request_restarts_one_child_without_backoff(tmp_path: Path) -> None:
    marks = tmp_path / "starts"
    code = "import sys, time; open(sys.argv[1], 'a').write(sys.argv[2] + '\\n'); time.sleep(60)"
    programs = [Program(n, (PY, "-c", code, str(marks), n)) for n in ("api", "gateway-booth")]
    sup = make(tmp_path, programs, backoff_initial=30.0, backoff_max=30.0)
    with Running(sup):
        wait_for(lambda: sorted(lines(marks)) == ["api", "gateway-booth"])
        before = sup.snapshot()["processes"]
        supervisor.request_restart(tmp_path / "run", ["gateway-booth"], signal_supervisor=False)
        sup.reload_requests()
        wait_for(lambda: lines(marks).count("gateway-booth") == 2, timeout=5)
        after = sup.snapshot()["processes"]
    assert after["api"]["pid"] == before["api"]["pid"]
    assert after["gateway-booth"]["pid"] != before["gateway-booth"]["pid"]
    assert after["gateway-booth"]["restarts"] == 0  # asked for, not a crash


def test_state_file_and_status(tmp_path: Path) -> None:
    sup = make(tmp_path, [Program("api", (PY, "-c", "import time; time.sleep(60)"))])
    assert supervisor.status(tmp_path / "run") is None
    with Running(sup):
        wait_for(
            lambda: (
                (supervisor.status(tmp_path / "run") or {}).get("processes", {}).get("api", {}).get("state")
                == "running"
            )
        )
        state = supervisor.status(tmp_path / "run")
        assert state["supervisor_pid"] == os.getpid()
        assert state["processes"]["api"]["pid"] == int((tmp_path / "run" / "api.pid").read_text())
        json.dumps(state)
    assert supervisor.status(tmp_path / "run") is None  # stopped: the pid file is gone


def test_a_second_supervisor_is_refused(tmp_path: Path) -> None:
    sup = make(tmp_path, [Program("api", (PY, "-c", "import time; time.sleep(60)"))])
    with Running(sup):
        wait_for(lambda: supervisor.status(tmp_path / "run") is not None)
        with pytest.raises(supervisor.AlreadyRunning):
            make(tmp_path, [Program("api", (PY, "-c", "pass"))]).run()


def test_a_command_that_cannot_start_is_retried_not_fatal(tmp_path: Path) -> None:
    sup = make(tmp_path, [Program("ghost", (str(tmp_path / "no-such-binary"),))])
    with Running(sup):
        wait_for(lambda: sup.snapshot()["processes"]["ghost"]["restarts"] >= 2)
        assert sup.snapshot()["processes"]["ghost"]["state"] in ("backoff", "starting")


def test_child_gets_only_the_given_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONVIZIT_LEAK_CANARY", "from-parent")
    out = tmp_path / "env"
    code = (
        f"import os, json, time; open({str(out)!r}, 'w').write(json.dumps(dict(os.environ))); time.sleep(60)"
    )
    sup = make(tmp_path, [Program("child", (PY, "-c", code), env={"ONVIZIT_ENV": "production"})])
    with Running(sup):
        wait_for(lambda: out.exists() and out.read_text().endswith("}"))
    seen = json.loads(out.read_text())
    assert seen["ONVIZIT_ENV"] == "production"
    assert "ONVIZIT_LEAK_CANARY" not in seen
    assert "PATH" in seen


def test_core_dumps_are_off_in_children(tmp_path: Path) -> None:
    out = tmp_path / "core"
    code = (
        "import resource, time; limit = resource.getrlimit(resource.RLIMIT_CORE)[0]; "
        f"open({str(out)!r}, 'w').write(str(limit)); time.sleep(60)"
    )
    with Running(make(tmp_path, [Program("child", (PY, "-c", code))])):
        wait_for(lambda: out.exists() and out.read_text() != "")
    assert out.read_text() == "0"


def test_a_restart_request_kills_a_child_that_ignores_it(tmp_path: Path) -> None:
    up = tmp_path / "up"
    deaf = DEAF.format(mark=str(up))
    sup = make(tmp_path, [Program("deaf", (PY, "-c", deaf))], grace=0.3)
    with Running(sup):
        wait_for(lambda: lines(up) == ["x"])
        supervisor.request_restart(tmp_path / "run", ["deaf", "no-such-process"], signal_supervisor=False)
        sup.reload_requests()
        wait_for(lambda: lines(up) == ["x", "x"])
        assert sup.snapshot()["processes"]["deaf"]["restarts"] == 0


def test_a_restart_request_for_a_waiting_child_starts_it_now(tmp_path: Path) -> None:
    marks = tmp_path / "starts"
    code = f"open({str(marks)!r}, 'a').write('x\\n'); raise SystemExit(1)"
    sup = make(tmp_path, [Program("flaky", (PY, "-c", code))], backoff_initial=60.0, backoff_max=60.0)
    with Running(sup):
        wait_for(lambda: sup.snapshot()["processes"]["flaky"]["state"] == "backoff")
        supervisor.request_restart(tmp_path / "run", ["flaky"], signal_supervisor=False)
        sup.reload_requests()
        wait_for(lambda: len(lines(marks)) >= 2, timeout=5)


def test_table_mistakes_are_refused(tmp_path: Path) -> None:
    sleeper = (PY, "-c", "import time; time.sleep(1)")
    with pytest.raises(ValueError, match="unique"):
        make(tmp_path, [Program("a", sleeper), Program("a", sleeper)])
    with pytest.raises(ValueError, match="not in the table"):
        make(tmp_path, [Program("a", sleeper, after=("b",))])
    with pytest.raises(ValueError, match="loop"):
        make(tmp_path, [Program("a", sleeper, after=("b",)), Program("b", sleeper, after=("a",))])


def test_control_calls_without_a_supervisor(tmp_path: Path) -> None:
    assert supervisor.request_restart(tmp_path, ["api"]) is False
    assert supervisor.request_stop(tmp_path) is False
    (tmp_path / "onvizitctl.pid").write_text("not a number")
    assert supervisor.supervisor_pid(tmp_path) is None


def test_events_are_one_line_each_with_names_and_codes_only(tmp_path: Path) -> None:
    import io

    out = io.StringIO()
    sup = make(
        tmp_path,
        [Program("crasher", (PY, "-c", "print('child says canary-output'); raise SystemExit(3)"))],
        out=out,
    )
    with Running(sup):
        wait_for(lambda: "child_exited" in out.getvalue())
    text = out.getvalue()
    assert " supervisor child_started name=crasher pid=" in text
    assert "child_exited name=crasher code=3 reason=exited retry_in_s=0.05" in text
    assert "canary-output" not in text  # child output goes to its log file, not to the supervisor's lines
    assert "canary-output" in (tmp_path / "log" / "crasher.log").read_text()


def test_a_restart_builds_the_environment_afresh(tmp_path: Path) -> None:
    """`onvizitctl auth clock-offset 633` writes the file and asks for `restart api`: the new process must
    get the new value, not the one the supervisor read when it started (the hospital's sign-in failure)."""
    marks = tmp_path / "env"
    code = "import os, sys, time; open(sys.argv[1], 'a').write(os.environ['OFFSET'] + '\\n'); time.sleep(60)"
    current = {"OFFSET": "0"}
    program = Program(
        "api", (PY, "-c", code, str(marks)), env={"OFFSET": "stale"}, env_factory=lambda: dict(current)
    )
    sup = make(tmp_path, [program], backoff_initial=30.0, backoff_max=30.0)
    with Running(sup):
        wait_for(lambda: lines(marks) == ["0"])
        current["OFFSET"] = "633"
        supervisor.request_restart(tmp_path / "run", ["api"], signal_supervisor=False)
        sup.reload_requests()
        wait_for(lambda: lines(marks) == ["0", "633"], timeout=5)


def test_a_failing_environment_reload_keeps_the_last_one(tmp_path: Path) -> None:
    marks = tmp_path / "env"
    code = "import os, sys, time; open(sys.argv[1], 'a').write(os.environ['OFFSET'] + '\\n'); time.sleep(60)"

    def broken() -> dict[str, str]:
        raise ValueError("a bad edit")

    program = Program("api", (PY, "-c", code, str(marks)), env={"OFFSET": "kept"}, env_factory=broken)
    with Running(make(tmp_path, [program])):
        wait_for(lambda: lines(marks) == ["kept"])


def test_a_ready_child_that_stops_answering_is_restarted_as_hung(tmp_path: Path) -> None:
    """Alive but not answering (no exit code shows it): after the misses in a row, stop and start again."""
    answering = {"ok": True}
    sleeper = Program("api", (PY, "-c", "import time; time.sleep(600)"), ready=lambda: answering["ok"])
    sup = make(tmp_path, [sleeper], liveness_interval=0.05, liveness_failures=3)
    with Running(sup):
        wait_for(lambda: sup.snapshot()["processes"]["api"]["ready"])
        first = sup.snapshot()["processes"]["api"]["pid"]
        time.sleep(0.3)  # answering: nothing happens
        assert sup.snapshot()["processes"]["api"]["pid"] == first
        answering["ok"] = False
        wait_for(lambda: sup.snapshot()["processes"]["api"]["restarts"] >= 1)
        answering["ok"] = True
        wait_for(lambda: sup.snapshot()["processes"]["api"]["ready"])
        state = sup.snapshot()["processes"]["api"]
    assert state["pid"] != first and state["restarts"] == 1


def test_liveness_can_be_switched_off(tmp_path: Path) -> None:
    answering = {"ok": True}
    sleeper = Program("api", (PY, "-c", "import time; time.sleep(600)"), ready=lambda: answering["ok"])
    sup = make(tmp_path, [sleeper], liveness_interval=0.02, liveness_failures=0)
    with Running(sup):
        wait_for(lambda: sup.snapshot()["processes"]["api"]["ready"])
        answering["ok"] = False
        time.sleep(0.4)
        assert sup.snapshot()["processes"]["api"]["restarts"] == 0


def test_liveness_asks_alive_not_ready_so_a_database_outage_restarts_nothing(tmp_path: Path) -> None:
    ready, alive = {"ok": True}, {"ok": True}
    api = Program(
        "api",
        (PY, "-c", "import time; time.sleep(600)"),
        ready=lambda: ready["ok"],
        alive=lambda: alive["ok"],
    )
    sup = make(tmp_path, [api], liveness_interval=0.02, liveness_failures=3)
    with Running(sup):
        wait_for(lambda: sup.snapshot()["processes"]["api"]["ready"])
        ready["ok"] = False  # /readyz fails while the database is down; /healthz still answers
        time.sleep(0.4)
        assert sup.snapshot()["processes"]["api"]["restarts"] == 0
        alive["ok"] = False
        wait_for(lambda: sup.snapshot()["processes"]["api"]["restarts"] >= 1)
