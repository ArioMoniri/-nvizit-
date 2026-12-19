"""The pod's C library, and whether the installed wheels can run on it.

The pod's C library is not known before the move (owner decision 67), so nothing here assumes one. It is
read on the machine itself: glibc tells its version to the running process; musl prints it when its
loader is started with no argument. What is needed is read from the wheels that are installed beside this
tool: a compiled wheel records the platform it was built for (``manylinux_2_28_x86_64`` runs on glibc 2.28
or newer, ``musllinux_1_2_x86_64`` on musl 1.2 or newer) in its ``WHEEL`` file. A wheel with several such
tags runs on the oldest of them, and the installation needs the newest of those per-wheel minimums. A
wheel that names no C library (``linux_x86_64``) is counted and says nothing. With no minimum to compare
with, the version is reported and nothing is judged.
"""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

Version = tuple[int, int]

_GLIBC = re.compile(r"glibc\s+(\d+)\.(\d+)")
_MUSL = re.compile(r"Version\s+(\d+)\.(\d+)")
_TAG = re.compile(r"^(many|musl)linux_(\d+)_(\d+)_")
#: The older names of three glibc baselines.
_LEGACY = {"manylinux1": (2, 5), "manylinux2010": (2, 12), "manylinux2014": (2, 17)}
_FAMILY = {"many": "glibc", "musl": "musl"}


@dataclass(frozen=True)
class Libc:
    family: str  # glibc | musl | unknown
    version: Version | None


@dataclass(frozen=True)
class Need:
    """What the installed wheels need: per C library the oldest version all of them run on."""

    minimum: dict[str, Version]
    wheels: int  # compiled wheels seen
    untagged: int  # compiled wheels that name no C library


@dataclass(frozen=True)
class Verdict:
    status: str  # ok | warn | fail
    code: str
    found: Libc
    needs: str  # the C library the wheels were built for, "" when none says
    minimum: Version | None
    wheels: int
    untagged: int

    def detail(self) -> dict[str, str | int]:
        """For the health report: names and numbers only."""
        out: dict[str, str | int] = {"family": self.found.family}
        if self.found.version is not None:
            out["version"] = _dotted(self.found.version)
        if self.minimum is not None:
            out["minimum"] = _dotted(self.minimum)
        if self.needs and self.needs != self.found.family:
            out["wheels_for"] = self.needs
        return {**out, "wheels": self.wheels, "untagged": self.untagged}


def _dotted(version: Version) -> str:
    return f"{version[0]}.{version[1]}"


def _run(argv: list[str]) -> str:
    """Everything a command prints; empty when it cannot be run. The musl loader exits non-zero here."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=5, check=False)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout + done.stderr


def _musl_loaders() -> list[Path]:
    return sorted(Path("/lib").glob("ld-musl-*.so.1"))


def detect(
    *,
    confstr: Callable[[str], str | None] = os.confstr,
    loaders: Callable[[], list[Path]] = _musl_loaders,
    run: Callable[[list[str]], str] = _run,
) -> Libc:
    """The C library of this machine. ``unknown`` when neither way of asking gives an answer."""
    try:
        told = confstr("CS_GNU_LIBC_VERSION") or ""
    except (OSError, ValueError):
        told = ""
    if match := _GLIBC.search(told):
        return Libc("glibc", (int(match[1]), int(match[2])))
    for loader in loaders():
        try:
            banner = run([str(loader)])
        except (OSError, subprocess.SubprocessError):
            banner = ""
        match = _MUSL.search(banner)
        return Libc("musl", (int(match[1]), int(match[2])) if match else None)
    return Libc("unknown", None)


def installed_wheel_tags() -> list[list[str]]:
    """The platform tags of every installed distribution, one list per distribution."""
    found = []
    for dist in metadata.distributions():
        try:
            text = dist.read_text("WHEEL") or ""
        except OSError:
            text = ""
        tags = [
            line.split(":", 1)[1].strip().rsplit("-", 1)[-1]
            for line in text.splitlines()
            if line.startswith("Tag:")
        ]
        if tags:
            found.append(tags)
    return found


def _requirement(tag: str) -> tuple[str, Version] | None:
    for name, version in _LEGACY.items():
        if tag.startswith(name + "_"):
            return "glibc", version
    if match := _TAG.match(tag):
        return _FAMILY[match[1]], (int(match[2]), int(match[3]))
    return None


def need(wheels: Iterable[Iterable[str]]) -> Need:
    minimum: dict[str, Version] = {}
    compiled = untagged = 0
    for tags in wheels:
        tags = [t for t in tags if t != "any"]
        if not tags:
            continue  # pure Python
        compiled += 1
        lowest: dict[str, Version] = {}
        for tag in tags:
            if (requirement := _requirement(tag)) is not None:
                family, version = requirement
                lowest[family] = min(version, lowest.get(family, version))
        if not lowest:
            untagged += 1
        for family, version in lowest.items():
            minimum[family] = max(version, minimum.get(family, version))
    return Need(minimum, compiled, untagged)


def judge(found: Libc, needed: Need) -> Verdict:
    def verdict(status: str, code: str, needs: str = "", minimum: Version | None = None) -> Verdict:
        return Verdict(status, code, found, needs, minimum, needed.wheels, needed.untagged)

    if found.family == "unknown":
        return verdict("warn", "not_detected")
    if not needed.minimum:
        return verdict("ok", "reported")
    if found.family not in needed.minimum:
        other = sorted(needed.minimum)[0]
        return verdict("fail", "wrong_family", other, needed.minimum[other])
    minimum = needed.minimum[found.family]
    if found.version is None:
        return verdict("warn", "version_unknown", found.family, minimum)
    if found.version < minimum:
        return verdict("fail", "too_old", found.family, minimum)
    return verdict("ok", "meets_wheels", found.family, minimum)


def check() -> Verdict:
    return judge(detect(), need(installed_wheel_tags()))


def message(verdict: Verdict) -> str:
    """One line for the operator: what was found, what the wheels need, and what to do when they differ."""
    found = verdict.found.family
    if verdict.found.version is not None:
        found += f" {_dotted(verdict.found.version)}"
    wanted = f"{verdict.needs} {_dotted(verdict.minimum)} or newer" if verdict.minimum else ""
    if verdict.code == "not_detected":
        return "C library: not detected (neither glibc nor musl answered); nothing was compared"
    if verdict.code == "reported":
        return f"C library: {found}; no installed wheel states a minimum"
    if verdict.code == "version_unknown":
        return f"C library: {found}, version not readable; the installed wheels need {wanted}"
    if verdict.code == "meets_wheels":
        return f"C library: {found}; the installed wheels need {wanted}"
    return (
        f"C library: this machine has {found}, but the installed wheels need {wanted}. The compiled "
        "packages will not load here. Use a bundle built for this machine's C library, or a system image "
        f"with {wanted}."
    )
