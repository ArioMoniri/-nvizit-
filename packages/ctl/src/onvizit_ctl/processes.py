"""The process table: the one list the supervisor, the systemd units and the health check are built from.

Four processes run on the pod: the API, the inference service and one gateway per panel. PostgreSQL is
the one already on the machine and is not ours to start. In the commissioning phase the stand-in
servers named under ``commissioning.stubs`` are added in front; they never exist in production.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

from onvizit_ctl.config import STUB_KINDS, Bootstrap, ConfigError


@dataclass(frozen=True)
class ProcessSpec:
    name: str
    argv: tuple[str, ...]
    after: tuple[str, ...]
    host: str
    port: int
    scheme: str
    ready_path: str
    stand_in: bool = False

    @property
    def ready_url(self) -> str:
        return f"{self.scheme}://{self.host}:{self.port}{self.ready_path}"


def _uvicorn(python: str, target: str, host: str, port: int, *, factory: bool = False) -> tuple[str, ...]:
    return (
        python, "-m", "uvicorn", target, *(("--factory",) if factory else ()),
        "--host", host, "--port", str(port),
        # The gateway is the only caller and the API reads its forwarding headers itself (it must see
        # the loopback peer to believe them). The access log would print request paths.
        "--no-proxy-headers", "--no-server-header", "--no-access-log",
    )  # fmt: skip


def table(cfg: Bootstrap, python: str = sys.executable) -> tuple[ProcessSpec, ...]:
    """Every process in start order. ``python`` is the interpreter of the installed environment."""
    stubs = tuple(
        ProcessSpec(
            name=f"stub-{kind}",
            argv=(
                python,
                "-m",
                "onvizit_devtools",
                "serve",
                kind,
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ),
            after=(),
            host="127.0.0.1",
            port=port,
            scheme="http",
            ready_path="/_stub",
            stand_in=True,
        )
        for kind, port in ((k, cfg.stub_ports[k]) for k in STUB_KINDS if k in cfg.stubs)
    )
    gateways = tuple(
        ProcessSpec(
            name=f"gateway-{panel}",
            argv=(python, "-m", "onvizit_gateway.app", "--panel", panel),
            after=("api", "inference"),
            host="127.0.0.1",  # where the health check asks; the listener itself is `gateway.bind`
            port=port,
            scheme=cfg.scheme,
            ready_path="/readyz",
        )
        for panel, port in (("booth", cfg.booth_port), ("admin", cfg.admin_port))
    )
    api = ProcessSpec(
        name="api",
        argv=_uvicorn(python, "onvizit_api.main:app", cfg.api.host, cfg.api.port),
        after=tuple(s.name for s in stubs),
        host=cfg.api.host,
        port=cfg.api.port,
        scheme="http",
        ready_path="/readyz",
    )
    inference = ProcessSpec(
        name="inference",
        argv=_uvicorn(
            python, "onvizit_inference.app:create_app", cfg.inference.host, cfg.inference.port, factory=True
        ),
        after=("api",),
        host=cfg.inference.host,
        port=cfg.inference.port,
        scheme="http",
        ready_path="/readyz",
    )
    return (*stubs, api, inference, *gateways)


def find(cfg: Bootstrap, name: str, python: str = sys.executable) -> ProcessSpec:
    specs = table(cfg, python)
    for spec in specs:
        if spec.name == name:
            return spec
    raise ConfigError(f"unknown process {name!r}; choose one of {', '.join(s.name for s in specs)}")
