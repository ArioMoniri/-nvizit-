"""Gateway settings: the bootstrap file (`ONVIZIT_CONFIG_FILE`) with `ONVIZIT_GATEWAY_*` variables on top.

The gateway starts before the database can be read, so it takes the mirrored `access.*` keys from the
bootstrap file (docs/contracts/onprem-v1.md, sections 2 and 8). A change of port or scheme in the admin
panel rewrites that file and restarts the two gateways; nothing here is read again while running.
"""

from __future__ import annotations

import ipaddress
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

Panel = Literal["booth", "admin"]
Scheme = Literal["https", "http"]

PANELS: tuple[str, ...] = ("booth", "admin")
SCHEMES: tuple[str, ...] = ("https", "http")
DEFAULT_PORT = {"booth": 8443, "admin": 8444}
DEFAULT_WEB_ROOT = {"booth": "web/patient", "admin": "web/admin"}
# Each panel reaches only its own part of the API, so the admin port can be firewalled on its own.
DEFAULT_PREFIXES: dict[str, tuple[str, ...]] = {"booth": ("/api/v1/",), "admin": ("/admin/v1/",)}
DEFAULT_API_URL = "http://127.0.0.1:8000"
# The panel is reached from other machines by address and port, so the listener is on every interface
# unless `gateway.bind` narrows it; the optional address list below limits who may use it.
ALL_INTERFACES = "0.0.0.0"  # noqa: S104
# The booth also answers plain HTTP on the pod's loopback address, for the kiosks' SSH tunnel: the browser
# opens http://localhost:<port>, which every browser treats as a secure context (microphone, no
# certificate), and SSH encrypts the way to the pod. Never on another address, never for the admin panel.
DEFAULT_LOOPBACK_HTTP_PORT = {"booth": 8080, "admin": 0}
LOOPBACK_HTTP_BIND = "127.0.0.1"


class ConfigError(ValueError):
    """A setting the gateway cannot start with; the message names the key."""


@dataclass(frozen=True)
class GatewaySettings:
    panel: Panel
    port: int
    web_root: Path
    scheme: Scheme = "https"
    bind: str = ALL_INTERFACES
    public_host: str = ""
    api_url: str = DEFAULT_API_URL
    tls_cert: Path = Path("etc/tls/server.crt")
    tls_key: Path = Path("etc/tls/server.key")
    tls_valid_days: int = 825
    allowed_cidrs: tuple[str, ...] = ()
    proxy_prefixes: tuple[str, ...] = ()
    mounts: Mapping[str, Path] = field(default_factory=dict)
    upstream_timeout_s: float = 60.0
    hsts_max_age: int = 0
    #: The booth's plain-HTTP listener on loopback (the kiosk tunnel's end); 0: off.
    loopback_http_port: int = 0
    loopback_http_bind: str = LOOPBACK_HTTP_BIND

    @property
    def prefixes(self) -> tuple[str, ...]:
        """The prefixes handed to the API: the panel's own unless `gateway.<panel>.proxy` names others."""
        return self.proxy_prefixes or DEFAULT_PREFIXES[self.panel]


def _table(data: Mapping[str, Any], *keys: str) -> Mapping[str, Any]:
    node: Any = data
    for key in keys:
        node = node.get(key, {}) if isinstance(node, Mapping) else {}
    return node if isinstance(node, Mapping) else {}


def _read_file(env: Mapping[str, str]) -> dict[str, Any]:
    name = env.get("ONVIZIT_CONFIG_FILE", "")
    if not name:
        return {}
    try:
        with open(name, "rb") as handle:
            return tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(
            f"ONVIZIT_CONFIG_FILE: cannot read the bootstrap file ({type(exc).__name__})"
        ) from None


def _port(value: object, key: str) -> int:
    try:
        port = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        raise ConfigError(f"{key}: the port must be a number between 1024 and 65535") from None
    if not 1024 <= port <= 65535:
        raise ConfigError(f"{key}: the port must be a number between 1024 and 65535")
    return port


def _cidrs(value: object) -> tuple[str, ...]:
    items = [v.strip() for v in value.split(",")] if isinstance(value, str) else list(value or [])  # type: ignore[call-overload]
    out = []
    for item in items:
        if not item:
            continue
        try:
            out.append(str(ipaddress.ip_network(str(item), strict=False)))
        except ValueError:
            raise ConfigError(
                "allowed_cidrs: each entry must be an address or a network such as 192.0.2.0/24"
            ) from None
    return tuple(out)


def _api_url(value: str) -> str:
    parts = urlsplit(value)
    if (
        parts.scheme != "http"
        or not parts.hostname
        or parts.path not in ("", "/")
        or parts.query
        or parts.username
    ):
        raise ConfigError("api_url: expected http://<loopback address>:<port> with no path")
    host = parts.hostname
    try:
        loopback = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        # Patient traffic is only ever handed to a process on this machine.
        raise ConfigError("api_url: the API must be on a loopback address (127.0.0.1, ::1 or localhost)")
    return value.rstrip("/")


def loopback_bind(value: str) -> str:
    """The plain-HTTP listener's address: a loopback address and nothing else (127.0.0.1 or ::1)."""
    try:
        loopback = ipaddress.ip_address(value).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise ConfigError(
            "gateway.booth.loopback_http_bind: the plain-HTTP listener only ever binds a loopback address "
            "(127.0.0.1 or ::1); the kiosks reach it through the SSH tunnel"
        )
    return value


def _loopback_port(value: object, panel: str, port: int) -> int:
    try:
        number = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        raise ConfigError("access.booth_loopback_port: 0 (off) or a port between 1024 and 65535") from None
    if number == 0:
        return 0
    if panel != "booth":
        raise ConfigError("--loopback-http-port: the plain-HTTP loopback listener is for the booth only")
    if not 1024 <= number <= 65535:
        raise ConfigError("access.booth_loopback_port: 0 (off) or a port between 1024 and 65535")
    if number == port:
        raise ConfigError("access.booth_loopback_port: it needs a port of its own, not access.booth_port")
    return number


def _prefixes(value: object, panel: str) -> tuple[str, ...]:
    items = tuple(str(v) for v in (value or ()))  # type: ignore[union-attr]
    for item in items:
        if not (item.startswith("/") and item.endswith("/") and len(item) > 2):
            raise ConfigError(f"gateway.{panel}.proxy: each prefix looks like /api/v1/")
    return items


def load_settings(
    panel: str | None = None, env: Mapping[str, str] | None = None, *, loopback_http_port: int | None = None
) -> GatewaySettings:
    """Builds the settings for one panel. `panel` and `loopback_http_port` (the command line) win over
    `ONVIZIT_GATEWAY_PANEL` and `ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT`."""
    env = os.environ if env is None else env
    panel = panel or env.get("ONVIZIT_GATEWAY_PANEL", "")
    if panel not in PANELS:
        raise ConfigError("panel: choose booth or admin (--panel or ONVIZIT_GATEWAY_PANEL)")
    data = _read_file(env)
    access, gateway, mine, tls = (
        _table(data, "access"),
        _table(data, "gateway"),
        _table(data, "gateway", panel),
        _table(data, "tls"),
    )
    prefix = Path(str(_table(data, "deployment").get("prefix", ".")))

    def located(value: object) -> Path:
        path = Path(str(value))
        return path if path.is_absolute() else prefix / path

    def pick(name: str, *fallbacks: object) -> object:
        """The environment variable, else the first value set in the file, else the default (last)."""
        if env.get(f"ONVIZIT_GATEWAY_{name}"):
            return env[f"ONVIZIT_GATEWAY_{name}"]
        return next((v for v in fallbacks[:-1] if v not in (None, "")), fallbacks[-1])

    scheme = str(pick("SCHEME", access.get("scheme"), "https"))
    if scheme not in SCHEMES:
        raise ConfigError("access.scheme: choose https or http")
    web_root = located(pick("WEB_ROOT", mine.get("web_root"), DEFAULT_WEB_ROOT[panel]))
    if not (web_root / "index.html").is_file():
        raise ConfigError(f"gateway.{panel}.web_root: no index.html in the static export folder ({web_root})")
    try:
        timeout = float(pick("UPSTREAM_TIMEOUT_S", gateway.get("upstream_timeout_s"), 60.0))  # type: ignore[arg-type]
        hsts = int(pick("HSTS_MAX_AGE", gateway.get("hsts_max_age"), 0))  # type: ignore[call-overload]
        valid_days = int(tls.get("valid_days", 825))
    except (TypeError, ValueError):
        raise ConfigError(
            "gateway: upstream_timeout_s, hsts_max_age and tls.valid_days must be numbers"
        ) from None
    if timeout <= 0 or hsts < 0 or valid_days < 1:
        raise ConfigError("gateway: upstream_timeout_s, hsts_max_age and tls.valid_days must be positive")
    mounts = {str(url).rstrip("/"): located(folder) for url, folder in _table(mine, "mounts").items()}
    for url in mounts:
        if not url.startswith("/") or len(url) < 2:
            raise ConfigError(f"gateway.{panel}.mounts: each address looks like /media/mascot")
    if env.get("ONVIZIT_GATEWAY_MASCOT_DIR") and "/media/mascot" in mounts:
        # An imported media pack (onvizitctl media import) that fits the release: its line videos win.
        mounts["/media/mascot"] = located(env["ONVIZIT_GATEWAY_MASCOT_DIR"])
    port = _port(pick("PORT", access.get(f"{panel}_port"), DEFAULT_PORT[panel]), f"access.{panel}_port")
    if loopback_http_port is not None:
        loopback = _loopback_port(loopback_http_port, panel, port)
    else:
        mirrored = access.get("booth_loopback_port") if panel == "booth" else None
        loopback = _loopback_port(
            pick("LOOPBACK_HTTP_PORT", mirrored, DEFAULT_LOOPBACK_HTTP_PORT[panel]), panel, port
        )
    return GatewaySettings(
        panel=panel,  # type: ignore[arg-type]
        scheme=scheme,  # type: ignore[arg-type]
        port=port,
        bind=str(pick("BIND", gateway.get("bind"), ALL_INTERFACES)),
        public_host=str(pick("PUBLIC_HOST", access.get("public_host"), "")),
        web_root=web_root,
        api_url=_api_url(str(pick("API_URL", gateway.get("api_url"), DEFAULT_API_URL))),
        tls_cert=located(pick("TLS_CERT", tls.get("cert"), "etc/tls/server.crt")),
        tls_key=located(pick("TLS_KEY", tls.get("key"), "etc/tls/server.key")),
        tls_valid_days=valid_days,
        allowed_cidrs=_cidrs(pick("ALLOWED_CIDRS", mine.get("allowed_cidrs"), ())),
        proxy_prefixes=_prefixes(mine.get("proxy"), panel),
        mounts=mounts,
        upstream_timeout_s=timeout,
        hsts_max_age=hsts,
        loopback_http_port=loopback,
        loopback_http_bind=loopback_bind(
            str(pick("LOOPBACK_HTTP_BIND", mine.get("loopback_http_bind"), LOOPBACK_HTTP_BIND))
        ),
    )
