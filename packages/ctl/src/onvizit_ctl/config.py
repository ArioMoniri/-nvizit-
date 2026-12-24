"""The bootstrap file (``etc/onvizit.toml``) and the environment each process gets from it.

The services keep reading the ``ONVIZIT_*`` variables they read today; this module is the one place
that turns the bootstrap file and the owner-only secrets file into those variables. Messages name the
key that is wrong and never repeat a value: a mistyped file can hold a password.
"""

from __future__ import annotations

import ipaddress
import os
import re
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import media, resources, sntp

PHASES = ("commissioning", "production")
ENVS = ("test", "dev", "staging", "production")
SCHEMES = ("https", "http")
SERVICE_MANAGERS = ("auto", "systemd", "none")
ADAPTERS = ("fake", "http")
#: ``defaults.model.api_style`` → the inference service's provider name.
API_STYLES = {"responses": "openai_responses", "chat_completions": "openai_compatible"}
#: Stand-in kind → (default loopback port, endpoint section, path the stand-in serves).
STUB_KINDS: dict[str, tuple[int, str, str]] = {
    "model": (8790, "model", ""),
    "stt": (8791, "stt", "/v1/audio/transcriptions"),
    "tts": (8792, "tts", "/v1/audio/speech"),
    "appointment": (8793, "appointments", "/v1/appointments/lookup"),
}
ALL_INTERFACES = "0.0.0.0"  # noqa: S104 - the panels face the hospital network
PROCESS_NAMES = ("api", "inference", "gateway-booth", "gateway-admin")
TOKEN_API = "ONVIZIT_INTERNAL_TOKEN_API"  # noqa: S105 - a variable name
TOKEN_INFERENCE = "ONVIZIT_INTERNAL_TOKEN_INFERENCE"  # noqa: S105 - a variable name
#: Names the secrets file may hold. Nothing else is read from it and nothing here is ever printed.
SECRET_NAMES = (
    "ONVIZIT_DATABASE_PASSWORD",
    # The SQL explorer's own database login (onvizit_explorer_login), made by the installer.
    "ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD",
    TOKEN_API,
    TOKEN_INFERENCE,
    "ONVIZIT_LLM_API_KEY",
    "ONVIZIT_STT_API_KEY",
    "ONVIZIT_TTS_API_KEY",
)
#: The admin panel's write-only secrets (contract section 9, ``runtime_secret``): ``onvizitctl secrets set``
#: hands them to the api's own tool, which seals and audits them as the panel does. The api's tests check
#: this list against its store.
RUNTIME_SECRET_NAMES = (
    "appointments.api_key",
    "previsit_query.token",
    "model.api_key",
    "stt.api_key",
    "tts.api_key",
    "mascot.generator_key",
    "elevenlabs.api_key",
    "higgsfield.api_key",
)
#: Rendered variables whose value is a secret; ``format_env`` prints ``<set>`` for them.
SECRET_VARS = frozenset(
    {*SECRET_NAMES, "ONVIZIT_INFERENCE_TOKEN", "ONVIZIT_INTERNAL_TOKEN", "ONVIZIT_INTERNAL_TOKENS"}
)
REDACTED = "<set>"
_SECRET_LINE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")


class ConfigError(ValueError):
    """A setting the tool cannot work with; the message names the key, never a value."""


@dataclass(frozen=True)
class Listener:
    host: str
    port: int

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"


def _limits(table: Mapping[str, Any]) -> Mapping[str, resources.Limit]:
    """``[limits.<process>]``: ``memory_mb`` (0-1048576) and ``cpu_percent`` (0-25600, 100 = one core) over
    the defaults of :data:`onvizit_ctl.resources.DEFAULTS`; 0 = no limit."""
    out: dict[str, resources.Limit] = {}
    known = (*PROCESS_NAMES, "postgres")
    for name, values in table.items():
        if name not in known and not name.startswith("stub-"):
            raise ConfigError(f"limits.{name}: not a process (one of {', '.join(known)}, or stub-<kind>)")
        if not isinstance(values, Mapping) or set(values) - {"memory_mb", "cpu_percent"}:
            raise ConfigError(f"limits.{name}: memory_mb and cpu_percent only")
        base = resources.default(name)
        fields = {}
        for key, high in (("memory_mb", 1_048_576), ("cpu_percent", 25_600)):
            value = values.get(key, getattr(base, key))
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= high:
                raise ConfigError(f"limits.{name}.{key}: a whole number from 0 to {high} (0 = none)")
            fields[key] = value
        out[name] = resources.Limit(**fields)
    return out


@dataclass(frozen=True)
class BackupPolicy:
    """``[backup]``: the scheduled database backups (:mod:`onvizit_ctl.backups`)."""

    enabled: bool = True
    #: Hours between two good backups (1-168).
    interval_hours: int = 24
    #: Scheduled dumps kept in ``var/backups`` and in ``copy_to`` (1-365).
    keep: int = 7
    #: A folder off this disk (another disk, a mounted share) each new dump is copied to; None: none.
    copy_to: Path | None = None


def _backup_policy(table: Mapping[str, Any], prefix: Path) -> BackupPolicy:
    enabled = table.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ConfigError("backup.enabled: true or false")
    numbers = {}
    for key, low, high, default in (("interval_hours", 1, 168, 24), ("keep", 1, 365, 7)):
        value = table.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ConfigError(f"backup.{key}: a whole number from {low} to {high}")
        numbers[key] = value
    copy_to = _text(table, "copy_to", "backup.copy_to", "").strip()
    target = (prefix / copy_to) if copy_to else None
    if target is not None and (target == prefix / "var" / "backups" or not Path(copy_to).is_absolute()):
        raise ConfigError("backup.copy_to: an absolute folder outside var/backups (another disk or share)")
    return BackupPolicy(enabled=enabled, copy_to=target, **numbers)


@dataclass(frozen=True)
class Endpoint:
    """An outside service the pod calls; ``adapter`` is ``http`` or ``fake`` (the model: always ``http``)."""

    adapter: str
    url: str


@dataclass(frozen=True)
class BundledDatabase:
    """The PostgreSQL the bundle carries, run by onvizitctl on this machine (``database.bundled``)."""

    bin_dir: Path
    data: Path
    port: int
    #: Owner-only file with the generated password of the database superuser (``postgres``).
    superuser_password_file: Path

    def program(self, name: str) -> Path:
        return self.bin_dir / name


@dataclass(frozen=True)
class Bootstrap:
    path: Path
    prefix: Path
    env: str
    phase: str
    service_manager: str  # auto | systemd | none, as install.sh chose it
    dsn: str
    scheme: str
    public_host: str
    booth_port: int
    admin_port: int
    api: Listener
    inference: Listener
    kek_file: Path
    signing_key: Path
    objects: Path
    knowledge: Path
    clips: Path
    media: Path  # var/media: an imported media pack (onvizit_ctl.media), used when it fits the release
    run_dir: Path
    log_dir: Path
    secrets_file: Path
    tls_cert: Path
    tls_key: Path
    model: Endpoint
    model_api_style: str
    model_name: str
    model_max_parallel: int
    stt: Endpoint
    tts: Endpoint
    appointments: Endpoint
    stubs: tuple[str, ...]
    stub_ports: Mapping[str, int]
    #: Set when the pod runs the bundled PostgreSQL (install.sh --local-db); None for the operator's own.
    bundled_db: BundledDatabase | None = None
    #: The folder the booth gateway serves at /media/mascot (``gateway.booth.mounts``); None: not mounted.
    booth_mascot: Path | None = None
    #: The panels' addresses as seen from outside (``access.public_booth_url`` / ``public_admin_url``):
    #: a container platform may map the inner port to another address and port. Empty: not set.
    public_booth_url: str = ""
    public_admin_url: str = ""
    #: The booth's plain-HTTP listener on 127.0.0.1 (``access.booth_loopback_port``): the far end of the
    #: kiosks' SSH tunnel to http://localhost (docs/handoff/kiosk-access.md). 0: off.
    booth_loopback_port: int = 8080
    #: The address both panels listen on (``gateway.bind``): every interface (``0.0.0.0``, the default)
    #: or one IPv4 address of this machine (``install.sh --bind``).
    bind: str = ALL_INTERFACES
    #: ``[defaults.model] allowed_names``: when set, the only model names the speech service may call (empty:
    #: no limit on the name); ``thinking``: ``off`` (default) or ``on``. First-start values, as the rest.
    model_allowed_names: tuple[str, ...] = ()
    model_thinking: str = "off"
    #: Seconds added to this machine's clock for one-time codes only (``auth.totp_clock_offset_s``): a
    #: server whose clock is behind and has no time server yet. Root sets it (``onvizitctl auth
    #: clock-offset``); 0 = none.
    totp_clock_offset_s: int = 0
    #: The hospital's time source (``auth.ntp_host``: ``host``, ``host:port`` or ``https://<host>``): the
    #: api measures the offset from it hourly and uses that (``onvizitctl auth clock-offset --from-ntp``).
    #: Empty: none.
    ntp_host: str = ""
    #: ``[network] allowed_hosts``: exact host names an endpoint address (``*.url``) may use. Empty: any name
    #: that resolves to loopback or private addresses only. Set: only these names, which may also resolve to
    #: link-local addresses. A public address is refused either way, at set time and on every connection.
    allowed_hosts: tuple[str, ...] = ()
    #: The api's log levels (``[logging] levels``, logger=LEVEL pairs), set with ``onvizitctl log-level``.
    log_levels: str = "onvizit=INFO"
    #: ``[backup]``: scheduled database backups (``onvizitctl db backup --scheduled``).
    backup: BackupPolicy = BackupPolicy()
    #: ``[limits.<process>]`` set in the file (the rest: :data:`onvizit_ctl.resources.DEFAULTS`).
    limit_overrides: Mapping[str, resources.Limit] = field(default_factory=dict)

    def limit(self, process: str) -> resources.Limit:
        """The memory and CPU limits of one process: the file's, else the default."""
        return self.limit_overrides.get(process) or resources.default(process)

    #: ``[booth] languages``: the patient languages the booth offers (Turkish always). Both the api and the
    #: speech service get them (``ONVIZIT_BOOTH_LANGUAGES``); a language is offered only when its pack
    #: translations and booth texts are installed and signed. Unset, Turkish only (site N6: the English
    #: shipped in the bundle was never offered because nothing here named it).
    booth_languages: tuple[str, ...] = ("tr",)

    @property
    def commissioning(self) -> bool:
        return self.phase == "commissioning"


def _table(doc: Mapping[str, Any], *keys: str) -> Mapping[str, Any]:
    node: Any = doc
    for key in keys:
        node = node.get(key, {}) if isinstance(node, Mapping) else {}
    if not isinstance(node, Mapping):
        raise ConfigError(f"{'.'.join(keys)}: expected a table")
    return node


def _text(table: Mapping[str, Any], key: str, name: str, default: str) -> str:
    value = table.get(key, default)
    if not isinstance(value, str):
        raise ConfigError(f"{name}: expected text in quotes")
    return value


def _choice(table: Mapping[str, Any], key: str, name: str, default: str, allowed: tuple[str, ...]) -> str:
    value = _text(table, key, name, default)
    if value not in allowed:
        raise ConfigError(f"{name}: choose one of {', '.join(allowed)}")
    return value


def _port(value: object, name: str, low: int = 1024) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= 65535:
        raise ConfigError(f"{name}: the port must be a number between {low} and 65535")
    return value


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _listener(table: Mapping[str, Any], key: str, default: str) -> Listener:
    name = f"services.{key}"
    host, sep, port = _text(table, key, name, default).rpartition(":")
    if not sep or not port.isdigit() or not is_loopback(host):
        # The API and the inference service carry patient text and are never reachable from outside.
        raise ConfigError(f"{name}: expected a loopback address and a port, for example 127.0.0.1:8000")
    return Listener(host, _port(int(port), name))


def _url(value: str, name: str, *, path_allowed: bool) -> str:
    if not value:
        return ""
    parts = urlsplit(value)
    bad_path = not path_allowed and parts.path not in ("", "/")
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or bad_path:
        hint = "http(s)://host:port/path" if path_allowed else "http(s)://host:port with no path"
        raise ConfigError(f"{name}: expected {hint} and no user name or password in it")
    return value.rstrip("/") if not path_allowed else value


#: The largest clock offset for one-time codes, either way (an hour).
MAX_CLOCK_OFFSET_S = 3600


#: The patient languages a booth may offer, in display order.
BOOTH_LANGUAGES = ("tr", "en", "ar", "ru")


def booth_languages(value: Any, name: str = "booth.languages") -> tuple[str, ...]:
    """A list of language codes (``["tr", "en"]``); Turkish is always first and always offered."""
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f'{name}: expected a list of language codes, e.g. ["tr", "en"]')
    codes = {v.strip().lower() for v in value if v.strip()}
    unknown = sorted(codes - set(BOOTH_LANGUAGES))
    if unknown:
        raise ConfigError(
            f"{name}: unknown language(s) {', '.join(unknown)}; one of {', '.join(BOOTH_LANGUAGES)}"
        )
    return tuple(c for c in BOOTH_LANGUAGES if c == "tr" or c in codes)


def ntp_host(value: Any, name: str = "auth.ntp_host") -> str:
    """A time source: a time server as ``host``, ``host:port`` or an address (SNTP, UDP 123), or an
    ``http(s)://host[:port]`` address whose ``Date`` header is read (the appointment service's own, where UDP
    123 is closed); empty = none."""
    if not isinstance(value, str):
        raise ConfigError(f"{name}: expected text in quotes")
    if value.strip() == "":
        return ""
    try:
        return sntp.check_server(value)
    except ValueError:
        raise ConfigError(
            f"{name}: a host name or an address, optionally with :port, or http(s)://host[:port]"
        ) from None


_HOST_LABEL = re.compile(r"^[A-Za-z0-9_]([A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?$")


def allowed_hosts(value: Any, name: str = "network.allowed_hosts") -> tuple[str, ...]:
    """Exact host names (no scheme, port or wildcard), lower case; an empty list = none."""
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f'{name}: expected a list of host names in quotes, such as ["stt.example"]')
    out: list[str] = []
    for raw in value:
        host = raw.strip().lower().rstrip(".")
        if not host or len(host) > 253 or not all(_HOST_LABEL.match(label) for label in host.split(".")):
            raise ConfigError(f"{name}: {raw!r} is not a host name (no scheme, port, path or wildcard)")
        out.append(host)
    return tuple(dict.fromkeys(out))


def clock_offset(value: Any, name: str = "auth.totp_clock_offset_s") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or abs(value) > MAX_CLOCK_OFFSET_S:
        raise ConfigError(
            f"{name}: a whole number of seconds between -{MAX_CLOCK_OFFSET_S} and {MAX_CLOCK_OFFSET_S}"
        )
    return value


LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_LOGGER = re.compile(r"^onvizit(\.[a-z0-9_]+)*$")


def log_levels(text: str, name: str = "logging.levels") -> dict[str, str]:
    """``logger=LEVEL`` pairs for the api's loggers (``onvizit`` and below), checked."""
    found: dict[str, str] = {}
    for part in (p.strip() for p in text.split(",")):
        if not part:
            continue
        logger, _, level = part.partition("=")
        logger, level = logger.strip(), level.strip().upper()
        if not _LOGGER.match(logger) or level not in LOG_LEVELS:
            raise ConfigError(
                f"{name}: expected onvizit[.name]=DEBUG|INFO|WARNING|ERROR|CRITICAL, comma separated"
            )
        found[logger] = level
    return found


def format_log_levels(levels: dict[str, str]) -> str:
    return ",".join(f"{k}={v}" for k, v in sorted(levels.items()))


def bind_address(value: str, name: str = "gateway.bind") -> str:
    """The panels' listen address: ``0.0.0.0`` (every interface) or one IPv4 address."""
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        raise ConfigError(f"{name}: 0.0.0.0 (every interface) or one IPv4 address of this machine") from None
    if address.version != 4:
        raise ConfigError(f"{name}: 0.0.0.0 (every interface) or one IPv4 address of this machine")
    return str(address)


def public_url(value: str, name: str) -> str:
    """A panel's outside address: ``http(s)://host[:port]`` with no path, user or query; ``""`` stays."""
    url = _url(value.strip(), name, path_allowed=False)
    if url:
        parts = urlsplit(url)
        try:
            port = parts.port
        except ValueError:
            port = -1
        if parts.query or parts.fragment or port == -1 or (port is not None and not 1 <= port <= 65535):
            raise ConfigError(f"{name}: expected http(s)://host:port with no path, query or bad port")
    return url


def _dsn(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in ("postgresql", "postgres") or not parts.hostname:
        raise ConfigError("database.dsn: expected postgresql://user@host:port/database")
    if parts.password is not None:
        raise ConfigError(
            "database.dsn: leave the password out; it belongs in the secrets file "
            "(onvizitctl secrets set ONVIZIT_DATABASE_PASSWORD)"
        )
    return value


def _bundled_db(table: Mapping[str, Any], dsn: str, located: Any) -> BundledDatabase | None:
    bundled = table.get("bundled", False)
    if not isinstance(bundled, bool):
        raise ConfigError("database.bundled: true or false")
    if not bundled:
        return None
    parts = urlsplit(dsn)
    if not is_loopback(parts.hostname or ""):
        # The bundled database listens on the loopback address only.
        raise ConfigError("database.dsn: with database.bundled the address must be 127.0.0.1")
    return BundledDatabase(
        bin_dir=located(table, "bundled_bin", "database.bundled_bin", "current/postgres/bin"),
        data=located(table, "bundled_data", "database.bundled_data", "var/pgdata"),
        port=_port(parts.port or 5432, "database.dsn port"),
        superuser_password_file=located(
            table, "bundled_superuser_password_file", "database.bundled_superuser_password_file",
            "etc/postgres-superuser.secret",
        ),
    )  # fmt: skip


def load(path: Path | str) -> Bootstrap:
    """Reads and checks the bootstrap file. Raises :class:`ConfigError` naming the first wrong key."""
    path = Path(path)
    try:
        with path.open("rb") as handle:
            doc = tomllib.load(handle)
    except OSError as exc:
        raise ConfigError(f"cannot read the bootstrap file {path} ({type(exc).__name__})") from None
    except tomllib.TOMLDecodeError:
        # No parser detail: the offending text could be a secret pasted into the wrong file.
        raise ConfigError(f"the bootstrap file {path} is not valid TOML") from None

    deployment = _table(doc, "deployment")
    if _text(deployment, "mode", "deployment.mode", "onprem") != "onprem":
        raise ConfigError("deployment.mode: onvizitctl runs the on-prem profile only; set it to onprem")
    prefix = Path(_text(deployment, "prefix", "deployment.prefix", "") or path.resolve().parent)

    def located(table: Mapping[str, Any], key: str, name: str, default: str) -> Path:
        return prefix / _text(table, key, name, default)  # an absolute value stays as it is

    access, keys, paths, tls = (_table(doc, n) for n in ("access", "keys", "paths", "tls"))
    services, defaults = _table(doc, "services"), _table(doc, "defaults")
    booth_port = _port(access.get("booth_port", 8443), "access.booth_port")
    admin_port = _port(access.get("admin_port", 8444), "access.admin_port")
    api = _listener(services, "api", "127.0.0.1:8000")
    inference = _listener(services, "inference", "127.0.0.1:8001")
    loopback_value = access.get("booth_loopback_port", 8080)
    booth_loopback_port = 0 if loopback_value == 0 else _port(loopback_value, "access.booth_loopback_port")
    listeners = [("access.booth_port", booth_port), ("access.admin_port", admin_port)]
    listeners += [("services.api", api.port), ("services.inference", inference.port)]
    if booth_loopback_port:
        listeners.append(("access.booth_loopback_port", booth_loopback_port))

    phase = _choice(deployment, "phase", "deployment.phase", "production", PHASES)
    commissioning = _table(doc, "commissioning")
    stubs = commissioning.get("stubs", [])
    if (
        not isinstance(stubs, list)
        or any(s not in STUB_KINDS for s in stubs)
        or len(set(stubs)) != len(stubs)
    ):
        raise ConfigError(f"commissioning.stubs: a list of {', '.join(STUB_KINDS)}, each at most once")
    if stubs and phase == "production":
        raise ConfigError(
            "commissioning.stubs: stand-in servers are refused in the production phase; empty the list"
        )
    stub_ports = {
        kind: _port(
            _table(commissioning, "ports").get(kind, STUB_KINDS[kind][0]), f"commissioning.ports.{kind}"
        )
        for kind in stubs
    }
    listeners += [(f"commissioning.ports.{kind}", port) for kind, port in stub_ports.items()]
    seen: dict[int, str] = {}
    for name, port in listeners:
        if port in seen:
            raise ConfigError(f"{name} and {seen[port]} share a port; every listener needs its own")
        seen[port] = name

    model = _table(defaults, "model")
    names = model.get("allowed_names", [])
    if not isinstance(names, list) or not all(
        isinstance(n, str) and 0 < len(n) <= 128 and not re.search(r"[\s{}<>,]", n) for n in names
    ):
        raise ConfigError(
            'defaults.model.allowed_names: a list of model names in quotes, such as ["<model-name>"] '
            "(no spaces or commas)"
        )
    max_parallel = model.get("max_parallel", 64)
    if isinstance(max_parallel, bool) or not isinstance(max_parallel, int) or not 1 <= max_parallel <= 256:
        raise ConfigError("defaults.model.max_parallel: a number between 1 and 256")

    def endpoint(section: str) -> Endpoint:
        table = _table(defaults, section)
        adapter = _choice(table, "adapter", f"defaults.{section}.adapter", "fake", ADAPTERS)
        name = f"defaults.{section}.url"
        return Endpoint(adapter, _url(_text(table, "url", name, ""), name, path_allowed=True))

    if "kek_file" in keys:
        kek_file = located(keys, "kek_file", "keys.kek_file", "")
    else:
        kek_file = located(keys, "kek_dir", "keys.kek_dir", "etc/keys") / "kek.bin"
    database = _table(doc, "database")
    dsn = _dsn(_text(database, "dsn", "database.dsn", ""))
    bundled_db = _bundled_db(database, dsn, located)
    if bundled_db is not None and bundled_db.port in seen:
        raise ConfigError(
            f"database.dsn and {seen[bundled_db.port]} share a port; every listener needs its own"
        )
    base_url = _url(
        _text(model, "base_url", "defaults.model.base_url", ""), "defaults.model.base_url", path_allowed=False
    )
    return Bootstrap(
        path=path,
        prefix=prefix,
        env=_choice(deployment, "env", "deployment.env", "production", ENVS),
        phase=phase,
        service_manager=_choice(
            deployment, "service_manager", "deployment.service_manager", "auto", SERVICE_MANAGERS
        ),
        dsn=dsn,
        scheme=_choice(access, "scheme", "access.scheme", "https", SCHEMES),
        public_host=_text(access, "public_host", "access.public_host", ""),
        totp_clock_offset_s=clock_offset(_table(doc, "auth").get("totp_clock_offset_s", 0)),
        ntp_host=ntp_host(_table(doc, "auth").get("ntp_host", "")),
        booth_languages=booth_languages(_table(doc, "booth").get("languages", ["tr"])),
        allowed_hosts=allowed_hosts(_table(doc, "network").get("allowed_hosts", [])),
        log_levels=format_log_levels(
            {"onvizit": "INFO", **log_levels(_text(_table(doc, "logging"), "levels", "logging.levels", ""))}
        ),
        public_booth_url=public_url(
            _text(access, "public_booth_url", "access.public_booth_url", ""), "access.public_booth_url"
        ),
        public_admin_url=public_url(
            _text(access, "public_admin_url", "access.public_admin_url", ""), "access.public_admin_url"
        ),
        bind=bind_address(_text(_table(doc, "gateway"), "bind", "gateway.bind", ALL_INTERFACES)),
        backup=_backup_policy(_table(doc, "backup"), prefix),
        limit_overrides=_limits(_table(doc, "limits")),
        booth_port=booth_port,
        admin_port=admin_port,
        booth_loopback_port=booth_loopback_port,
        api=api,
        inference=inference,
        kek_file=kek_file,
        signing_key=located(keys, "signing_key", "keys.signing_key", "etc/keys/signing.pem"),
        objects=located(_table(doc, "storage"), "objects", "storage.objects", "var/objects"),
        knowledge=located(paths, "knowledge", "paths.knowledge", "knowledge/current"),
        clips=located(paths, "clips", "paths.clips", "media/clips"),
        media=located(paths, "media", "paths.media", "var/media"),
        run_dir=located(paths, "run", "paths.run", "var/run"),
        log_dir=located(paths, "log", "paths.log", "var/log"),
        secrets_file=located(_table(doc, "secrets"), "file", "secrets.file", "etc/secrets.env"),
        tls_cert=located(tls, "cert", "tls.cert", "etc/tls/server.crt"),
        tls_key=located(tls, "key", "tls.key", "etc/tls/server.key"),
        model=Endpoint("http", base_url),
        model_api_style=_choice(
            model, "api_style", "defaults.model.api_style", "responses", tuple(API_STYLES)
        ),
        # No built-in name: empty means the speech service calls no model at all (the rules path).
        model_name=_text(model, "name", "defaults.model.name", ""),
        model_allowed_names=tuple(dict.fromkeys(names)),
        model_thinking=_choice(model, "thinking", "defaults.model.thinking", "off", ("off", "on")),
        model_max_parallel=max_parallel,
        stt=endpoint("stt"),
        tts=endpoint("tts"),
        appointments=endpoint("appointments"),
        stubs=tuple(stubs),
        stub_ports=stub_ports,
        bundled_db=bundled_db,
        booth_mascot=_booth_mascot(doc, prefix),
    )


def _booth_mascot(doc: Mapping[str, Any], prefix: Path) -> Path | None:
    """``gateway.booth.mounts["/media/mascot"]``, as the gateway locates it (relative to the prefix)."""
    folder = _table(doc, "gateway", "booth", "mounts").get("/media/mascot")
    return prefix / str(folder) if isinstance(folder, str) and folder else None


def endpoints(cfg: Bootstrap) -> dict[str, Endpoint]:
    """The four outside endpoints as the processes will use them at first start.

    A stand-in server listed under ``commissioning.stubs`` fills an endpoint the file leaves empty; an
    address typed in the file always wins.
    """
    out = {"model": cfg.model, "stt": cfg.stt, "tts": cfg.tts, "appointments": cfg.appointments}
    for kind in cfg.stubs:
        _, section, route = STUB_KINDS[kind]
        if not out[section].url:
            out[section] = Endpoint("http", f"http://127.0.0.1:{cfg.stub_ports[kind]}{route}")
    return out


def read_secrets(cfg: Bootstrap) -> dict[str, str]:
    """The secrets file: ``NAME=value`` lines, owner-only. Values are never part of an error."""
    path = cfg.secrets_file
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        raise ConfigError(
            "secrets.file: the secrets file is missing or unreadable; create it with `onvizitctl keys init`"
        ) from None
    with os.fdopen(fd, encoding="utf-8") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o177:
            raise ConfigError("secrets.file: the secrets file must be a regular file with mode 0600")
        if info.st_uid != os.geteuid():
            raise ConfigError("secrets.file: the secrets file must be owned by the user running onvizitctl")
        out: dict[str, str] = {}
        for number, raw in enumerate(handle.read().splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            match = _SECRET_LINE.match(line)
            if not match or match.group(1) not in SECRET_NAMES:
                raise ConfigError(
                    f"secrets.file: line {number} is not NAME=value for one of {', '.join(SECRET_NAMES)}"
                )
            out[match.group(1)] = match.group(2)
    return out


def _need(secrets: Mapping[str, str], name: str) -> str:
    value = secrets.get(name, "")
    if not value:
        raise ConfigError(f"secrets.file: {name} is not set; create it with `onvizitctl keys init`")
    return value


#: Where `onvizitctl auth clock-offset --from-browser` and the api meet (in the run folder).
CLOCK_PROBE_FILE = "clock-probe.json"
#: Where the api and the inference service record the last run of each retention round (in the run
#: folder; ``onvizit_obs.jobruns``), and `onvizitctl health` reads it.
JOBS_DIR = "jobs"


def render_env(cfg: Bootstrap, process: str, secrets: Mapping[str, str]) -> dict[str, str]:
    """The ``ONVIZIT_*`` variables of one process. Environment variables win over the bootstrap file in
    every service, so what is rendered here is what the process runs with."""
    if process.startswith("stub-") and process.removeprefix("stub-") in cfg.stubs:
        return {}
    if process == "postgres" and cfg.bundled_db is not None:
        return {}  # its settings are in the data directory and on its command line
    if process not in PROCESS_NAMES:
        raise ConfigError(f"unknown process {process!r}; choose one of {', '.join(PROCESS_NAMES)}")
    if process.startswith("gateway-"):
        env = {
            "ONVIZIT_CONFIG_FILE": str(cfg.path),
            "ONVIZIT_GATEWAY_PANEL": process.removeprefix("gateway-"),
            "ONVIZIT_GATEWAY_API_URL": cfg.api.url,
        }
        pack = media.pack_mascot(cfg)
        if pack is not None:
            env["ONVIZIT_GATEWAY_MASCOT_DIR"] = str(pack)
        return env
    if process == "api":
        env = {
            "ONVIZIT_CONFIG_FILE": str(cfg.path),  # for the [api] table; everything below wins over it
            "ONVIZIT_DEPLOYMENT": "onprem",
            "ONVIZIT_ENV": cfg.env,
            "ONVIZIT_DATABASE_URL": cfg.dsn,
            "ONVIZIT_LOCAL_KEK_FILE": str(cfg.kek_file),
            "ONVIZIT_LOCAL_SIGNING_KEY_FILE": str(cfg.signing_key),
            "ONVIZIT_STORAGE_ROOT": str(cfg.objects),
            "ONVIZIT_PACKS_DIR": str(cfg.knowledge / "content" / "packs"),
            "ONVIZIT_LEXICON_DIR": str(cfg.knowledge / "content" / "lexicon"),
            # Only clips the folder holds are offered (media.api_manifest): none, when it lacks any.
            "ONVIZIT_CLIPS_MANIFEST": str(media.api_manifest(cfg)),
            # The committed WHO ICD-11 list and the side list: the built-in ICD table set of the admin panel.
            "ONVIZIT_ICD_CODES_DIR": str(cfg.knowledge / "codes"),
            "ONVIZIT_ACCESS_SCHEME": cfg.scheme,
            "ONVIZIT_ACCESS_LINKS_FILE": str(cfg.run_dir.parent / "access-links.hosts.json"),
            # The admin panel's pod alerts: the api runs `onvizitctl health` on this file every 15 min.
            "ONVIZIT_POD_BOOTSTRAP_FILE": str(cfg.path),
            "ONVIZIT_POD_HEALTH_FILE": str(cfg.run_dir / "health.json"),
            # The retention rounds' last runs, read by `onvizitctl health` (retention.* checks).
            "ONVIZIT_JOB_STATE_DIR": str(cfg.run_dir / JOBS_DIR),
            # One-time codes on a server whose clock is behind (root's `onvizitctl auth clock-offset`).
            "ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S": str(cfg.totp_clock_offset_s),
            # The application's own log lines (why a sign-in step failed, ...) in var/log/api.log.
            "ONVIZIT_LOG_LEVELS": cfg.log_levels,
            "ONVIZIT_ADMIN_CLOCK_PROBE_FILE": str(cfg.run_dir / CLOCK_PROBE_FILE),
            # The scheduled backups' folder: the panel's backup view and the check of `backup.copy_to`.
            "ONVIZIT_BACKUP_DIR": str(cfg.prefix / "var" / "backups"),
            # Over plain HTTP a Secure cookie is never sent back, and the booth would lose its session.
            "ONVIZIT_COOKIE_SECURE": "true" if cfg.scheme == "https" else "false",
            "ONVIZIT_INFERENCE_URL": cfg.inference.url,
            "ONVIZIT_INFERENCE_TOKEN": _need(secrets, TOKEN_API),
            "ONVIZIT_INTERNAL_TOKENS": f"inference={_need(secrets, TOKEN_INFERENCE)}",
            "ONVIZIT_BOOTH_LANGUAGES": ",".join(cfg.booth_languages),
        }
        if cfg.ntp_host:  # the api's hourly offset from the hospital's time server
            env["ONVIZIT_ADMIN_NTP_HOST"] = cfg.ntp_host
        if cfg.allowed_hosts:  # the only host names an endpoint address may use
            env["ONVIZIT_NETWORK_ALLOWED_HOSTS"] = ",".join(cfg.allowed_hosts)
        if secrets.get("ONVIZIT_DATABASE_PASSWORD"):
            env["ONVIZIT_DATABASE_PASSWORD"] = secrets["ONVIZIT_DATABASE_PASSWORD"]
        if secrets.get("ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD"):
            env["ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD"] = secrets["ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD"]
        return env
    used = endpoints(cfg)
    env = {
        "ONVIZIT_DEPLOYMENT": "onprem",
        "ONVIZIT_API_BASE_URL": cfg.api.url,
        "ONVIZIT_INTERNAL_TOKEN": _need(secrets, TOKEN_INFERENCE),
        "ONVIZIT_INTERNAL_TOKENS": f"api={_need(secrets, TOKEN_API)}",
        "ONVIZIT_LLM_PROVIDER": API_STYLES[cfg.model_api_style],
        "ONVIZIT_LLM_MODEL": cfg.model_name,
        "ONVIZIT_LLM_THINKING": cfg.model_thinking,
        "ONVIZIT_LLM_MAX_PARALLEL": str(cfg.model_max_parallel),
        "ONVIZIT_STT_ADAPTER": used["stt"].adapter,
        "ONVIZIT_TTS_ADAPTER": used["tts"].adapter,
        "ONVIZIT_CLIP_STORE": "fs",
        "ONVIZIT_CLIP_FS_ROOT": str(media.clip_paths(cfg)[0]),
        # Who speaks each shipped clip (owner decision 103): a line with no speaker named is Viva's where her
        # clip of it is here, Vela's only where none is.
        "ONVIZIT_CLIPS_MANIFEST": str(media.clip_paths(cfg)[1]),
        "ONVIZIT_GPU_STATE_PATH": str(cfg.run_dir / "gpu-state.json"),
        "ONVIZIT_JOB_STATE_DIR": str(cfg.run_dir / JOBS_DIR),
        # Where the ICD tables activated in the admin panel are kept after they were fetched from the API.
        "ONVIZIT_ICD_CACHE_DIR": str(cfg.run_dir / "icd-tables"),
        # The release's content, as the api has it: the lexicons the extraction and medicine readers load
        # (body sites, medicines, allergens), never a path relative to the working directory.
        "ONVIZIT_PACKS_DIR": str(cfg.knowledge / "content" / "packs"),
        "ONVIZIT_LEXICON_DIR": str(cfg.knowledge / "content" / "lexicon"),
        # The same patient languages as the api: speech is refused in any other.
        "ONVIZIT_BOOTH_LANGUAGES": ",".join(cfg.booth_languages),
    }
    if cfg.allowed_hosts:
        env["ONVIZIT_NETWORK_ALLOWED_HOSTS"] = ",".join(cfg.allowed_hosts)
    if cfg.model_allowed_names:
        env["ONVIZIT_LLM_ALLOWED_NAMES"] = ",".join(cfg.model_allowed_names)
    lines = media.booth_lines(cfg)
    if lines is not None:
        # The booth's line videos: a voice regenerated in the admin panel marks its old video stale there.
        env["ONVIZIT_MEDIA_BOOTH_LINES_DIR"] = str(lines)
    if used["model"].url:
        env["ONVIZIT_LLM_BASE_URL"] = used["model"].url + "/v1"
    for kind in ("stt", "tts"):
        if used[kind].url:
            env[f"ONVIZIT_{kind.upper()}_URL"] = used[kind].url
    for name in ("ONVIZIT_LLM_API_KEY", "ONVIZIT_STT_API_KEY", "ONVIZIT_TTS_API_KEY"):
        if secrets.get(name):
            env[name] = secrets[name]
    return env


def format_env(env: Mapping[str, str]) -> str:
    """``NAME=value`` lines, sorted, with every secret value replaced by ``<set>``."""
    return "".join(f"{name}={REDACTED if name in SECRET_VARS else env[name]}\n" for name in sorted(env))
