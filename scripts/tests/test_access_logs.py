"""Every process is started with the web server's access log off (RB-06).

The access log prints the path of every request: session ids today, and whatever a later route puts in
a path. Request counts and timings come from the route-templated metrics instead
(``onvizit_obs.http_metrics``). This test reads every place a server is started (container commands,
compose and Kubernetes files, units and scripts, ``uvicorn.run`` and ``uvicorn.Config`` calls) and fails
on one that leaves the access log on.

Run: uv run pytest -q -o addopts="" scripts/tests/test_access_logs.py
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OFF_FLAG = "--no-access-log"
# A command line that starts the server: the program name followed by its options or an app path.
COMMAND = re.compile(r"""(?:^|[\s"'\[,=/])uvicorn["']?[\s,]+["']?(?:--|[\w.]+:[\w.]+)""")
TEXT_SUFFIXES = {
    ".yml",
    ".yaml",
    ".sh",
    ".service",
    ".toml",
    ".json",
    ".conf",
    ".tmpl",
    ".j2",
    ".ini",
    ".cfg",
}
TEXT_NAMES = {"Dockerfile", "Makefile", "Procfile", "Caddyfile"}


def _tracked() -> list[Path]:
    out = subprocess.run(  # noqa: S603
        ["git", "ls-files", "-co", "--exclude-standard"],  # noqa: S607
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [ROOT / line for line in out.splitlines() if (ROOT / line).is_file()]


def _is_test(path: Path) -> bool:
    parts = path.relative_to(ROOT).parts
    return "tests" in parts or "node_modules" in parts


def command_lines(text: str) -> list[tuple[int, str]]:
    """(line number, logical line) of each server command; a trailing backslash joins lines."""
    out, buffer, start = [], "", 0
    for number, line in enumerate(text.splitlines(), start=1):
        if not buffer:
            start = number
        buffer += line
        if line.rstrip().endswith("\\"):
            buffer = buffer.rstrip()[:-1] + " "
            continue
        if COMMAND.search(buffer) and not buffer.lstrip().startswith("#"):
            out.append((start, buffer))
        buffer = ""
    return out


def calls_with_access_log_on(source: str) -> list[int]:
    """Line numbers of ``uvicorn.run(...)`` / ``uvicorn.Config(...)`` calls without ``access_log=False``."""
    bad = []
    for node in ast.walk(ast.parse(source)):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        func = node.func
        if not (
            isinstance(func.value, ast.Name) and func.value.id == "uvicorn" and func.attr in ("run", "Config")
        ):
            continue
        off = any(
            kw.arg == "access_log" and isinstance(kw.value, ast.Constant) and kw.value.value is False
            for kw in node.keywords
        )
        if not off:
            bad.append(node.lineno)
    return bad


def test_every_server_command_turns_the_access_log_off() -> None:
    bad, seen = [], 0
    for path in _tracked():
        if _is_test(path) or not (path.suffix in TEXT_SUFFIXES or path.name.split(".")[0] in TEXT_NAMES):
            continue
        for number, line in command_lines(path.read_text(encoding="utf-8", errors="replace")):
            seen += 1
            if OFF_FLAG not in line:
                bad.append(f"{path.relative_to(ROOT)}:{number}")
    assert seen >= 6, (
        "the api, inference and metrics services each have an image command and a compose command"
    )
    assert not bad, "server started with the access log on: " + ", ".join(bad)


def test_every_server_started_from_python_turns_the_access_log_off() -> None:
    bad, seen = [], 0
    for path in _tracked():
        if path.suffix != ".py" or _is_test(path):
            continue
        source = path.read_text(encoding="utf-8")
        if "uvicorn." not in source:
            continue
        seen += 1
        bad += [f"{path.relative_to(ROOT)}:{line}" for line in calls_with_access_log_on(source)]
    assert seen >= 3
    assert not bad, "uvicorn.run or uvicorn.Config without access_log=False: " + ", ".join(bad)


def test_the_checks_see_a_planted_server_with_the_access_log_on() -> None:
    planted = (
        'CMD ["uvicorn", "onvizit_api.main:app", "--host", "0.0.0.0"]\n'
        "ExecStart=/opt/onvizit/venv/bin/uvicorn onvizit_api.main:app \\\n"
        "    --port 8000\n"
        'command: ["sh", "-c", "exec uvicorn onvizit_api.main:app --no-access-log"]\n'
        "# uvicorn onvizit_api.main:app is the entry point\n"
        '  "uvicorn>=0.30",\n'
    )
    found = command_lines(planted)
    assert [number for number, _ in found] == [1, 2, 4]
    assert [OFF_FLAG in line for _, line in found] == [False, False, True]
    source = (
        "import uvicorn\n"
        "uvicorn.run(app, host='127.0.0.1')\n"
        "uvicorn.Config(app, access_log=True)\n"
        "uvicorn.Config(app, access_log=False)\n"
        "server = uvicorn.Server(config)\n"
    )
    assert calls_with_access_log_on(source) == [2, 3]


def test_the_proxy_request_log_carries_no_path() -> None:
    """Today's proxy logs requests as method, host, status and duration only; the URI is deleted."""
    caddyfile = (ROOT / "infra" / "caddy" / "Caddyfile").read_text(encoding="utf-8")
    if re.search(r"^\s*log\s*\{", caddyfile, re.M):
        assert re.search(r"request>uri\s+delete", caddyfile), "the proxy's request log keeps the request path"
