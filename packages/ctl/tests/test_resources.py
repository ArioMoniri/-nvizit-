"""Memory and CPU per process (``[limits]``): the /proc sample, the supervisor's restart of a process over
its memory limit, the defaults and overrides, the systemd units' MemoryMax/CPUQuota, `status` and the
health line."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path

import pytest

from onvizit_ctl import config, health, resources, supervisor, systemd
from onvizit_ctl.config import ConfigError

PY = sys.executable


def test_the_sample_reads_this_process_group() -> None:
    group = os.getpgid(0)
    found = resources.sample({group})
    assert found[group].rss_mb > 0 and found[group].cpu_s > 0
    assert resources.sample({2**22 + 7}) == {}  # no such group
    before, after = resources.Usage(10, 1.0), resources.Usage(10, 3.0)
    assert resources.cpu_percent(before, after, 4.0) == 50


def test_a_process_over_its_memory_limit_is_restarted_and_counted(tmp_path: Path) -> None:
    grow = "import time; b = bytearray(80 * 1024 * 1024); b[::4096] = b'x' * len(b[::4096]); time.sleep(600)"
    hog = supervisor.Program("api", (PY, "-c", grow), memory_mb=40)
    out = tmp_path / "out.txt"
    with out.open("w") as handle:
        sup = supervisor.Supervisor(
            [hog], run_dir=tmp_path / "run", log_dir=tmp_path / "log", poll=0.01, sample_s=0.1,
            backoff_initial=0.05, backoff_max=0.2, out=handle,
        )  # fmt: skip
        thread = threading.Thread(target=sup.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 30
        while sup.snapshot()["processes"]["api"]["restarts"] < 1 and time.monotonic() < deadline:
            time.sleep(0.05)
        state = sup.snapshot()["processes"]["api"]
        sup.request_stop()
        thread.join(timeout=20)
    assert state["restarts"] >= 1 and state["memory_limit_mb"] == 40
    assert "child_over_memory name=api" in out.read_text()


def test_a_process_within_its_limit_reports_its_use(tmp_path: Path) -> None:
    calm = supervisor.Program(
        "api", (PY, "-c", "import time; time.sleep(600)"), memory_mb=2048, cpu_percent=400
    )
    sup = supervisor.Supervisor(
        [calm], run_dir=tmp_path / "run", log_dir=tmp_path / "log", poll=0.01, sample_s=0.1
    )
    thread = threading.Thread(target=sup.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 20
        while sup.snapshot()["processes"]["api"]["cpu_percent"] is None and time.monotonic() < deadline:
            time.sleep(0.05)
        state = sup.snapshot()["processes"]["api"]
    finally:
        sup.request_stop()
        thread.join(timeout=20)
    assert state["restarts"] == 0 and 0 < state["rss_mb"] < 2048 and state["cpu_limit_percent"] == 400


def test_defaults_and_overrides(tree) -> None:
    cfg = config.load(tree())
    assert cfg.limit("api") == resources.Limit(memory_mb=3072, cpu_percent=400)
    assert cfg.limit("stub-model") == resources.DEFAULTS["stub"]
    path = tree()
    path.write_text(
        path.read_text() + "\n[limits.api]\nmemory_mb = 6000\n\n[limits.postgres]\ncpu_percent = 0\n"
    )
    cfg = config.load(path)
    assert cfg.limit("api") == resources.Limit(memory_mb=6000, cpu_percent=400)
    assert cfg.limit("postgres") == resources.Limit(memory_mb=4096, cpu_percent=0)
    for bad in (
        "[limits.mailer]\nmemory_mb = 1\n",
        "[limits.api]\nmemory_mb = -1\n",
        "[limits.api]\nswap_mb = 1\n",
    ):
        path.write_text(tree().read_text() + "\n" + bad)
        with pytest.raises(ConfigError, match="limits"):
            config.load(path)


def test_systemd_units_carry_the_limits(tree) -> None:
    cfg = config.load(tree())
    units = systemd.render(cfg, service_user="onvizit", ctl=Path("/opt/x/bin/onvizitctl"))
    api = units["onvizit-api.service"]
    assert "MemoryHigh=2764M\nMemoryMax=3072M\nCPUQuota=400%\n" in api


def test_health_warns_near_the_memory_limit_and_over_cpu(tree) -> None:
    cfg = config.load(tree())
    entry = {"rss_mb": 500, "cpu_percent": 20, "memory_limit_mb": 3072, "cpu_limit_percent": 400}
    check = health.check_resources(cfg, {"processes": {"api": entry}})
    assert (check["status"], check["code"]) == ("ok", "within_limits")
    assert check["detail"] == {"api_rss_mb": 500, "api_cpu_percent": 20}
    check = health.check_resources(cfg, {"processes": {"api": {**entry, "rss_mb": 2900}}})
    assert (check["status"], check["code"]) == ("warn", "near_memory_limit") and "api" in check["detail"][
        "note"
    ]
    check = health.check_resources(cfg, {"processes": {"api": {**entry, "cpu_percent": 650}}})
    assert check["code"] == "over_cpu"
    assert health.check_resources(cfg, None)["code"] == "no_supervisor"  # nothing runs in this tree
