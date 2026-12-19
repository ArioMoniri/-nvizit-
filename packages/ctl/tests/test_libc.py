"""Owner decision 67: the pod's C library is not known in advance. It is detected on the pod and compared
with what the wheels installed there were built for; nothing about it is assumed."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from onvizit_ctl import libc

REPO = Path(__file__).resolve().parents[3]


def _raises(*_a: object) -> str:
    raise ValueError("unrecognized configuration name")


def test_glibc_is_read_from_the_running_process() -> None:
    assert libc.detect(confstr=lambda _n: "glibc 2.28") == libc.Libc("glibc", (2, 28))
    assert libc.detect(confstr=lambda _n: "glibc 2.39.9000") == libc.Libc("glibc", (2, 39))


def test_musl_is_read_from_its_loader(tmp_path: Path) -> None:
    loader = tmp_path / "ld-musl-x86_64.so.1"
    loader.write_text("")
    banner = (
        "musl libc (x86_64)\nVersion 1.2.5\nDynamic Program Loader\nUsage: ld-musl [options] [--] pathname\n"
    )

    def run(argv: list[str]) -> str:
        assert argv == [str(loader)]
        return banner

    found = libc.detect(confstr=_raises, loaders=lambda: [loader], run=run)
    assert found == libc.Libc("musl", (1, 2))


def test_nothing_detected_is_said_so_and_never_guessed(tmp_path: Path) -> None:
    assert libc.detect(confstr=_raises, loaders=lambda: []) == libc.Libc("unknown", None)
    assert libc.detect(confstr=lambda _n: "", loaders=lambda: []) == libc.Libc("unknown", None)
    loader = tmp_path / "ld-musl-x86_64.so.1"

    def broken(_argv: list[str]) -> str:
        raise OSError("cannot run")

    assert libc.detect(confstr=_raises, loaders=lambda: [loader], run=broken) == libc.Libc("musl", None)
    verdict = libc.judge(libc.Libc("unknown", None), libc.need([["manylinux_2_28_x86_64"]]))
    assert (verdict.status, verdict.code) == ("warn", "not_detected")


def test_the_minimum_comes_from_the_wheel_tags() -> None:
    wheels = [
        ["any"],  # pure Python: needs no C library
        ["manylinux_2_17_x86_64", "manylinux2014_x86_64", "manylinux_2_28_x86_64"],  # runs from 2.17 up
        ["manylinux_2_34_x86_64"],
        ["manylinux1_x86_64", "manylinux_2_5_x86_64"],
        ["manylinux2010_x86_64"],
        ["linux_x86_64"],  # built on some machine: says nothing about the C library
    ]
    need = libc.need(wheels)
    assert need.minimum == {"glibc": (2, 34)}
    assert (need.wheels, need.untagged) == (5, 1)
    assert libc.need([["musllinux_1_1_x86_64"], ["musllinux_1_2_x86_64"]]).minimum == {"musl": (1, 2)}
    assert libc.need([["any"], ["linux_x86_64"]]).minimum == {}


OLD, NEW = "manylinux_2_17_x86_64", "manylinux_2_28_x86_64"


@pytest.mark.parametrize(
    ("found", "tags", "status", "code"),
    [
        (libc.Libc("glibc", (2, 34)), [["manylinux_2_34_x86_64"]], "ok", "meets_wheels"),
        (libc.Libc("glibc", (2, 39)), [["manylinux_2_34_x86_64"]], "ok", "meets_wheels"),
        (libc.Libc("glibc", (2, 28)), [["manylinux_2_34_x86_64"]], "fail", "too_old"),
        (libc.Libc("glibc", (2, 17)), [[OLD], [NEW]], "fail", "too_old"),
        (libc.Libc("musl", (1, 2)), [["manylinux_2_28_x86_64"]], "fail", "wrong_family"),
        (libc.Libc("glibc", (2, 39)), [["musllinux_1_2_x86_64"]], "fail", "wrong_family"),
        (libc.Libc("musl", (1, 1)), [["musllinux_1_2_x86_64"]], "fail", "too_old"),
        # No wheel says what it needs: the version is reported and nothing is judged.
        (libc.Libc("glibc", (2, 12)), [["any"], ["linux_x86_64"]], "ok", "reported"),
        (libc.Libc("musl", None), [["musllinux_1_2_x86_64"]], "warn", "version_unknown"),
    ],
)  # fmt: skip
def test_verdict(found: libc.Libc, tags: list[list[str]], status: str, code: str) -> None:
    verdict = libc.judge(found, libc.need(tags))
    assert (verdict.status, verdict.code) == (status, code)


def test_a_failure_says_what_was_found_what_is_needed_and_what_to_do() -> None:
    old = libc.judge(libc.Libc("glibc", (2, 28)), libc.need([["manylinux_2_34_x86_64"]]))
    text = libc.message(old)
    assert "glibc 2.28" in text and "glibc 2.34 or newer" in text and "bundle" in text
    assert old.detail() == {
        "family": "glibc",
        "version": "2.28",
        "minimum": "2.34",
        "wheels": 1,
        "untagged": 0,
    }
    other = libc.judge(libc.Libc("musl", (1, 2)), libc.need([["manylinux_2_28_x86_64"]]))
    assert "musl 1.2" in libc.message(other) and "glibc" in libc.message(other)
    fine = libc.judge(libc.Libc("glibc", (2, 39)), libc.need([["manylinux_2_34_x86_64"]]))
    assert libc.message(fine) == "C library: glibc 2.39; the installed wheels need glibc 2.34 or newer"
    bare = libc.judge(libc.Libc("glibc", (2, 39)), libc.need([]))
    assert libc.message(bare) == "C library: glibc 2.39; no installed wheel states a minimum"


def test_this_machine_and_its_installed_wheels() -> None:
    """The real thing: the test environment is an installed set of wheels on a Linux machine."""
    found = libc.detect()
    assert found.family in ("glibc", "musl") and found.version is not None
    tags = libc.installed_wheel_tags()
    assert any(t != ["any"] for t in tags)  # cryptography at least is compiled
    verdict = libc.check()
    assert (verdict.status, verdict.code) == ("ok", "meets_wheels")
    assert verdict.minimum is not None and verdict.minimum <= found.version


def test_the_minimum_is_never_below_what_the_lock_file_offers() -> None:
    """Every compiled wheel of the lock has an x86-64 build for some glibc; the oldest glibc that still
    has a build of each of them bounds the answer from below, whatever machine the bundle is built on."""
    lock = (REPO / "uv.lock").read_text(encoding="utf-8")
    per_file = [
        libc.need([re.findall(r"(?:many|musl)linux[0-9_]+x86_64", name.replace(".", " "))]).minimum
        for name in re.findall(r"/([A-Za-z0-9_.+-]+x86_64[A-Za-z0-9_.]*\.whl)", lock)
    ]
    glibc = [m["glibc"] for m in per_file if "glibc" in m]
    assert glibc and min(glibc) >= (2, 5)
    assert libc.check().minimum in set(glibc)  # what is installed here is one of the lock's builds


def test_running_the_loader_never_hangs_or_raises(tmp_path: Path) -> None:
    assert libc._run([str(tmp_path / "missing")]) == ""
    script = tmp_path / "loader"
    script.write_text("#!/bin/sh\necho 'musl libc (x86_64)' >&2\necho 'Version 1.2.4' >&2\nexit 1\n")
    script.chmod(0o755)
    assert "Version 1.2.4" in libc._run([str(script)])
    assert libc.detect(confstr=_raises, loaders=lambda: [script]) == libc.Libc("musl", (1, 2))
