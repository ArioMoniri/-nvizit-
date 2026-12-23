"""Memory and CPU of the pod's processes, and their limits (``[limits]`` of the bootstrap file).

A container without systemd usually cannot write to its cgroups, so the supervisor enforces what it can
from user space and says the rest:

- **memory**: the resident memory of a process's whole group (PostgreSQL's backends, a uvicorn process and
  whatever it started) is sampled every :data:`SAMPLE_S` seconds; over ``memory_mb`` for
  :data:`OVER_SAMPLES` samples in a row, the process is restarted (``child_over_memory``), with the same
  growing wait as after a crash. A leak becomes a restart, not the kernel's OOM killer picking the
  database.
- **CPU**: ``cpu_percent`` (100 = one core) is reported against the measured use; health warns when a
  process stays over it. User space cannot cap it without cgroups.

Under systemd the same numbers become ``MemoryMax=`` and ``CPUQuota=`` in the units, which the kernel
enforces. Linux ``/proc`` only; elsewhere nothing is sampled.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

#: Seconds between two samples.
SAMPLE_S = 10.0
#: Samples in a row over the memory limit before the process is restarted.
OVER_SAMPLES = 3
_PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
_TICKS = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


@dataclass(frozen=True)
class Limit:
    """One process's limits; 0 = none."""

    memory_mb: int = 0
    cpu_percent: int = 0


#: The defaults: room for a day's peak on the hospital server, small enough that one leaking process
#: cannot take the machine. A stand-in (commissioning only) gets ``stub``.
DEFAULTS: dict[str, Limit] = {
    "postgres": Limit(memory_mb=4096, cpu_percent=800),
    "api": Limit(memory_mb=3072, cpu_percent=400),
    "inference": Limit(memory_mb=2048, cpu_percent=400),
    "gateway-booth": Limit(memory_mb=768, cpu_percent=200),
    "gateway-admin": Limit(memory_mb=512, cpu_percent=100),
    "stub": Limit(memory_mb=512, cpu_percent=100),
}


def default(process: str) -> Limit:
    return DEFAULTS.get(process) or (DEFAULTS["stub"] if process.startswith("stub-") else Limit())


@dataclass(frozen=True)
class Usage:
    rss_mb: int
    cpu_s: float  # user + system seconds of the group so far (with reaped children)


def sample(groups: set[int], proc: Path = Path("/proc")) -> dict[int, Usage]:
    """Resident memory and CPU time per process group in ``groups`` (one pass over /proc); empty without
    /proc. A group with no process left is missing."""
    if not groups or not proc.is_dir():
        return {}
    rss_pages: dict[int, int] = {}
    ticks: dict[int, int] = {}
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text(encoding="ascii", errors="replace")
        except OSError:
            continue
        # The command name in parentheses may hold spaces: the fields after the last ")" are fixed.
        fields = stat[stat.rfind(")") + 2 :].split()
        if len(fields) < 22 or not fields[2].isdigit() or int(fields[2]) not in groups:
            continue
        group = int(fields[2])
        # fields[0] is proc(5)'s field 3 (state): utime 14, stime 15, cutime 16, cstime 17, rss 24.
        ticks[group] = ticks.get(group, 0) + sum(int(fields[i]) for i in (11, 12, 13, 14))
        rss_pages[group] = rss_pages.get(group, 0) + int(fields[21])
    return {
        g: Usage(rss_mb=rss_pages[g] * _PAGE // (1024 * 1024), cpu_s=ticks[g] / _TICKS) for g in rss_pages
    }


def cpu_percent(before: Usage, after: Usage, seconds: float) -> int:
    """CPU use between two samples, 100 = one core busy."""
    if seconds <= 0:
        return 0
    return max(0, round((after.cpu_s - before.cpu_s) * 100 / seconds))
