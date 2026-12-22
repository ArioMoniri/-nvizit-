"""``onvizitctl ports assign``: free ports for the four listeners, written to the bootstrap file.

The two gateways (patient booth, admin panel) listen on the pod's network address; the API and the
inference service on loopback. A port is free when it can be bound. Each listener keeps the port the
bootstrap file already names when that port is free or is held by our own process (it answers
``/readyz``), so a second run changes nothing; otherwise the next free port above the preferred one is
taken. A port forced on the command line that another program holds is an error, never a silent move.
"""

from __future__ import annotations

import os
import re
import socket
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from onvizit_ctl import health
from onvizit_ctl.config import Bootstrap, ConfigError, bind_address, public_url

#: Listener → (preferred port, address it binds, setting it is stored under).
LISTENERS: dict[str, tuple[int, str, str]] = {
    "booth": (8443, "0.0.0.0", "access.booth_port"),  # noqa: S104 - the gateways face the network
    "admin": (8444, "0.0.0.0", "access.admin_port"),  # noqa: S104
    "api": (8000, "127.0.0.1", "services.api"),
    "inference": (8001, "127.0.0.1", "services.inference"),
}
_SECTION = re.compile(r"^\s*\[([^\]]+)\]\s*(#.*)?$")
_HOST = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


@dataclass(frozen=True)
class Assignment:
    ports: dict[str, int]
    changed: tuple[str, ...]  # listeners whose port differs from the bootstrap file


def can_bind(host: str, port: int) -> bool:
    """True when ``host:port`` can be bound now. A port in TIME_WAIT counts as free, as for a server."""
    hosts = [host] if host == "127.0.0.1" else [host, "127.0.0.1"]
    for address in hosts:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((address, port))
            except OSError:
                return False
    return True


def current(cfg: Bootstrap) -> dict[str, int]:
    return {
        "booth": cfg.booth_port,
        "admin": cfg.admin_port,
        "api": cfg.api.port,
        "inference": cfg.inference.port,
    }


def _ours(cfg: Bootstrap, name: str, port: int) -> bool:
    scheme = cfg.scheme if name in ("booth", "admin") else "http"
    return health.probe_ready(f"{scheme}://127.0.0.1:{port}/readyz", timeout=1.0)


def assign(
    cfg: Bootstrap,
    forced: Mapping[str, int] | None = None,
    *,
    free: Callable[[str, int], bool] = can_bind,
    ours: Callable[[Bootstrap, str, int], bool] = _ours,
    bind: str = "",
) -> Assignment:
    """Picks a port for every listener. ``forced`` maps ``booth``/``admin`` to a port the operator chose;
    ``bind`` is the panels' listen address about to be written (default: the bootstrap file's)."""
    forced = dict(forced or {})
    for name, port in forced.items():
        if name not in LISTENERS:
            raise ConfigError(f"ports: unknown listener {name!r}")
        if not 1024 <= port <= 65535:
            raise ConfigError(f"{LISTENERS[name][2]}: the port must be a number between 1024 and 65535")
    if len(set(forced.values())) != len(forced):
        raise ConfigError("access.booth_port and access.admin_port: the two panels need different ports")
    taken = set(cfg.stub_ports.values())  # stand-in servers keep theirs
    if cfg.booth_loopback_port:
        taken.add(cfg.booth_loopback_port)  # the kiosk tunnel's end: the kiosks' scripts name this port
    now = current(cfg)
    chosen: dict[str, int] = {}

    def usable(name: str, port: int) -> bool:
        host = LISTENERS[name][1]
        if name in ("booth", "admin"):
            host = bind or cfg.bind
        return port not in taken and (free(host, port) or (port == now[name] and ours(cfg, name, port)))

    for name, port in forced.items():
        if not usable(name, port):
            raise ConfigError(
                f"{LISTENERS[name][2]}: port {port} is held by another program; choose another port "
                "or leave the option out to have a free one picked"
            )
        chosen[name] = port
        taken.add(port)
    for name, (preferred, _host, setting) in LISTENERS.items():
        if name in chosen:
            continue
        candidates = [now[name], *range(preferred, 65536)]
        port = next((p for p in candidates if 1024 <= p <= 65535 and usable(name, p)), None)
        if port is None:
            raise ConfigError(f"{setting}: no free port was found")
        chosen[name] = port
        taken.add(port)
    return Assignment(chosen, tuple(n for n in LISTENERS if chosen[n] != now[n]))


def _toml_value(value: int | str) -> str:
    if isinstance(value, int):
        return str(value)
    if any(c in value for c in '"\\\n\r'):
        raise ConfigError("a value written to the bootstrap file must not hold quotes or line breaks")
    return f'"{value}"'


def update_file(
    path: Path, values: Mapping[tuple[str, str], int | str], *, add_sections: bool = False
) -> None:
    """Sets ``[section] key = value`` lines in a TOML file, keeping comments and layout; a key the
    section lacks is added under its header (a missing section is added at the end with
    ``add_sections``). The file is replaced atomically with the same mode."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    pending = dict(values)
    section = ""
    headers: dict[str, int] = {}
    for index, line in enumerate(lines):
        if match := _SECTION.match(line):
            section = match[1].strip()
            headers[section] = index
            continue
        key = line.split("=", 1)[0].strip().strip('"')
        if "=" in line and (section, key) in pending:
            value = _toml_value(pending.pop((section, key)))
            comment = ""
            rest = line.split("=", 1)[1]
            if "#" in rest and rest.count('"') % 2 == 0:
                comment = "   #" + rest.split("#", 1)[1].rstrip("\n")
            lines[index] = f"{line.split('=', 1)[0].rstrip()} = {value}{comment}\n"
    for (section, key), value in pending.items():
        if section not in headers and add_sections:
            if lines and not lines[-1].endswith("\n"):
                lines[-1] += "\n"
            lines += ["\n", f"[{section}]\n"]
            headers[section] = len(lines) - 1
        if section not in headers:
            raise ConfigError(f"[{section}]: the bootstrap file has no such section")
        lines.insert(headers[section] + 1, f"{key} = {_toml_value(value)}\n")
        headers = {s: (i + 1 if i > headers[section] else i) for s, i in headers.items()}
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text("".join(lines), encoding="utf-8")
    os.chmod(tmp, path.stat().st_mode & 0o777)
    os.replace(tmp, path)


def write(
    cfg: Bootstrap,
    assignment: Assignment,
    *,
    scheme: str = "",
    public_host: str = "",
    public_booth_url: str = "",
    public_admin_url: str = "",
    bind: str = "",
) -> None:
    ports = assignment.ports
    api, inference = f"127.0.0.1:{ports['api']}", f"127.0.0.1:{ports['inference']}"
    values: dict[tuple[str, str], int | str] = {
        ("access", "booth_port"): ports["booth"],
        ("access", "admin_port"): ports["admin"],
        ("services", "api"): api,
        ("services", "inference"): inference,
        ("api", "inference_url"): f"http://{inference}",
        ("gateway", "api_url"): f"http://{api}",
    }
    if scheme:
        values[("access", "scheme")] = scheme
    if public_host:
        if not _HOST.match(public_host):
            raise ConfigError("access.public_host: an IPv4 address or a host name, at most 253 characters")
        values[("access", "public_host")] = public_host
    if bind:
        values[("gateway", "bind")] = bind_address(bind, "--bind")
    for key, url in (("public_booth_url", public_booth_url), ("public_admin_url", public_admin_url)):
        if url:
            values[("access", key)] = public_url(url, f"access.{key}")
    update_file(cfg.path, values)
