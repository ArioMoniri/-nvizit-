"""``onvizitctl health``: one report of whether the pod can serve patients.

Each check is a name, a status (``ok``, ``warn``, ``fail``, ``skipped``), a code and a few numbers.
The report never holds an address, a path, a secret or anything a patient said: probes send nothing
but a ``GET``. The exit code is 0 unless a *required* check fails.

Stand-ins: an endpoint served by a stand-in server (it answers ``GET /_stub`` with the
``x-onvizit-stub`` header) or by the built-in ``fake`` adapter is a warning in the commissioning phase
and a failure in production. The same holds for an endpoint that is not set or does not answer, because
while commissioning the hospital's services have not been handed over yet.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import ipaddress
import json
import shutil
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from functools import partial
from importlib import resources
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import urlsplit

from onvizit_ctl import backups, config, keys, libc, processes, sntp, supervisor, verify
from onvizit_ctl.config import Bootstrap, ConfigError, Endpoint

SCHEMA_ID = "onvizit.health/1"
STUB_HEADER = "x-onvizit-stub"
CERT_WARN_DAYS = 14
DISK_WARN_PERCENT = 10
#: This machine's clock may be this many seconds from the reference before health warns.
CLOCK_SKEW_WARN_S = 5
#: From here on the warning is also written to standard error, as an ATTENTION line: one-time codes,
#: the appointment day near midnight and every time stamp the pod writes are off by that much.
CLOCK_SKEW_LOUD_S = 60
#: An offset in use this close to the measured skew covers it (the one-time code window is 30 s).
CLOCK_COVERED_S = 30
#: The outside services whose ``Date`` header is the reference when ``auth.ntp_host`` is not set, in order.
CLOCK_REFERENCES = ("appointments", "stt", "tts", "model")

Check = dict[str, Any]


def schema() -> dict[str, Any]:
    text = resources.files("onvizit_ctl").joinpath("health_report.schema.json").read_text(encoding="utf-8")
    return dict(json.loads(text))


def _check(name: str, status: str, code: str, *, required: bool = True, **detail: Any) -> Check:
    return {"name": name, "status": status, "required": required, "code": code, "ms": 0, "detail": detail}


def _timed(make: Callable[[], Check]) -> Check:
    start = time.monotonic()
    check = make()
    check["ms"] = int((time.monotonic() - start) * 1000)
    return check


def _get(url: str, timeout: float) -> tuple[int, str] | None:
    """Status and the stand-in header of a ``GET``; None when nothing answered. No proxy is used: every
    address asked here is on the pod or on the hospital's own network."""
    context = None
    if url.startswith("https://"):
        # Reachability only, and nothing is sent: the certificate may be self-signed or issued for the
        # address the kiosks use, not for the loopback address asked here.
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
    )
    try:
        with opener.open(url, timeout=timeout) as response:  # http(s) only, checked at load
            return int(response.status), response.headers.get(STUB_HEADER, "")
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.headers.get(STUB_HEADER, "")
    except (OSError, ValueError):
        return None


def probe_ready(url: str, timeout: float = 2.0) -> bool:
    """True when the process answers 200 on its readiness address (used by the supervisor too)."""
    answer = _get(url, timeout)
    return answer is not None and answer[0] == 200


def probe_command(argv: tuple[str, ...], timeout: float = 5.0) -> bool:
    """True when the readiness command (the bundled ``pg_isready``) exits 0."""
    try:
        done = subprocess.run(  # noqa: S603 - the command comes from the process table
            argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def probe(spec: processes.ProcessSpec, timeout: float = 2.0) -> bool:
    """Is this process serving? The supervisor asks this before it starts what comes after it."""
    if spec.ready_command is not None:
        return probe_command(spec.ready_command, timeout + 3.0)
    return probe_ready(spec.ready_url, timeout)


def probe_alive(spec: processes.ProcessSpec, timeout: float = 2.0) -> bool:
    """Is this ready process still alive? Its liveness address (``/healthz``: no database needed), or the
    readiness command where it has one (the bundled database)."""
    if spec.ready_command is not None:
        return probe_command(spec.ready_command, timeout + 3.0)
    return probe_ready(spec.live_url, timeout)


def check_process(spec: processes.ProcessSpec, timeout: float) -> Check:
    name = f"process.{spec.name}"
    if spec.ready_command is not None:
        if probe_command(spec.ready_command, timeout + 3.0):
            return _check(name, "ok", "ready", port=spec.port)
        return _check(name, "fail", "unreachable", port=spec.port)
    answer = _get(spec.ready_url, timeout)
    if answer is None:
        return _check(name, "fail", "unreachable", port=spec.port)
    if answer[0] != 200:
        return _check(name, "fail", "not_ready", port=spec.port, http_status=answer[0])
    return _check(name, "ok", "ready", port=spec.port)


def check_endpoint(
    name: str, endpoint: Endpoint, *, commissioning: bool, timeout: float, source: str = "bootstrap"
) -> Check:
    """One outside service. Anything short of a real, answering endpoint is ``warn`` while
    commissioning and ``fail`` in production. ``source``: where the address came from (``settings``: the
    live settings table, as the running services use it; ``bootstrap``: the bootstrap file)."""
    short = "warn" if commissioning else "fail"
    label = f"endpoint.{name}"
    if endpoint.adapter == "fake":
        return _check(label, short, "stand_in", adapter="fake", source=source)
    if not endpoint.url:
        return _check(label, short, "not_configured", source=source)
    parts = urlsplit(endpoint.url)
    answer = _get(f"{parts.scheme}://{parts.netloc}/_stub", timeout)
    if answer is None:
        return _check(label, short, "unreachable", source=source)
    if answer[1]:
        return _check(label, short, "stand_in", adapter="http", source=source)
    return _check(label, "ok", "reachable", source=source)


#: The runtime settings that say where each outside service is (``onvizitctl settings set`` or the panel).
ENDPOINT_SETTINGS = {
    "model": (None, "model.base_url"),
    "stt": ("stt.adapter", "stt.url"),
    "tts": ("tts.adapter", "tts.url"),
    "appointments": ("appointments.adapter", "appointments.url"),
}
SETTINGS_SQL = "SELECT key, value FROM runtime_settings WHERE key = ANY($1::text[])"


def live_endpoint_settings(cfg: Bootstrap, password: str, timeout: float) -> dict[str, Any] | None:
    """The endpoint keys set in the live settings table (as the running api and speech service read
    them); None when the database cannot be asked."""
    driver = _load_driver()
    if driver is None:
        return None
    wanted = [k for pair in ENDPOINT_SETTINGS.values() for k in pair if k]

    async def rows() -> Any:
        connection = await driver.connect(dsn=cfg.dsn, password=password or None, timeout=timeout)
        try:
            return await connection.fetch(SETTINGS_SQL, wanted, timeout=timeout)
        finally:
            await connection.close()

    try:
        found = asyncio.run(rows())
    except (OSError, TimeoutError, driver.PostgresError, driver.InterfaceError):
        return None
    out: dict[str, Any] = {}
    for row in found:
        value = row["value"]
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                continue
        out[str(row["key"])] = value
    return out


def live_endpoints(cfg: Bootstrap, values: dict[str, Any] | None) -> dict[str, tuple[Endpoint, str]]:
    """Each outside endpoint as the services use it now: a key set in the settings table wins over the
    bootstrap file (and its stand-ins), as it does in the running processes."""
    out: dict[str, tuple[Endpoint, str]] = {}
    for name, endpoint in config.endpoints(cfg).items():
        adapter_key, url_key = ENDPOINT_SETTINGS.get(name, (None, None))
        adapter, url, source = endpoint.adapter, endpoint.url, "bootstrap"
        if values:
            if adapter_key and isinstance(values.get(adapter_key), str):
                adapter, source = values[adapter_key], "settings"
            if url_key and isinstance(values.get(url_key), str):
                url, source = values[url_key], "settings"
        out[name] = (Endpoint(adapter, url), source)
    return out


#: The processes that load the release's content (lexicons, packs) at run time.
CONTENT_PROCESSES = ("api", "inference")


def check_content(cfg: Bootstrap, secrets: dict[str, str], timeout: float = 60.0) -> Check:
    """Each content-loading process's self-check (``onvizit_protocols.content_check``), run with that
    process's own environment and from another working directory, as the service starts it: a lexicon it
    cannot read fails here (``content_unreadable``) instead of as an HTTP 500 in a visit. The packs are
    the api's own start check and ``onvizitctl verify``'s."""
    import sys

    for process in CONTENT_PROCESSES:
        try:
            env = config.render_env(cfg, process, secrets)
        except ConfigError:
            return _check("content", "fail", "content_unreadable", service=process, file="environment")
        try:
            done = subprocess.run(  # noqa: S603 - our interpreter, a fixed module
                [sys.executable, "-I", "-m", "onvizit_protocols.content_check", "--no-packs", "--json"],
                env={**env, "PATH": "/usr/bin:/bin"},
                cwd="/",
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            doc = json.loads(done.stdout.strip().splitlines()[-1]) if done.stdout.strip() else {}
        except (OSError, subprocess.TimeoutExpired, ValueError):
            return _check("content", "fail", "content_unreadable", service=process, file="self_check")
        problems = doc.get("problems") if isinstance(doc, dict) else None
        if not isinstance(problems, list) or done.returncode not in (0, 1):
            return _check("content", "fail", "content_unreadable", service=process, file="self_check")
        if problems:
            first = problems[0]
            return _check("content", "fail", "content_unreadable", service=process,
                          file=str(first.get("file")), error=str(first.get("error")),
                          problems=len(problems))  # fmt: skip
    return _check("content", "ok", "readable", services=",".join(CONTENT_PROCESSES))


def _fetch(url: str, timeout: float) -> tuple[int, str, int] | None:
    """(status, content type, body bytes) of a ``GET`` on the pod; None when nothing answered."""
    context = None
    if url.startswith("https://"):  # the pod's own certificate, asked on the loopback address
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
    )
    try:
        with opener.open(url, timeout=timeout) as response:  # http(s) on loopback only
            return int(response.status), response.headers.get_content_type(), len(response.read())
    except urllib.error.HTTPError as exc:
        return int(exc.code), "", 0
    except (OSError, ValueError):
        return None


def _servable(url: str, kind: str, timeout: float) -> str:
    """``ok`` or the closed reason a file is not served as the page needs it."""
    answer = _fetch(url, timeout)
    if answer is None:
        return "unreachable"
    status, content_type, size = answer
    if status != 200:
        return f"http_{status}"
    if not content_type.startswith(f"{kind}/"):
        return "wrong_type"
    return "ok" if size > 0 else "empty"


def check_favicons(cfg: Bootstrap, timeout: float) -> Check:
    """#444: do both gateways (booth and admin) answer ``/favicon.ico`` and ``/favicon.svg`` with 200, an
    image type and a body? The pages also carry the orb inline, so a missing file is a warning only."""
    detail: dict[str, Any] = {}
    for panel, port in (("booth", cfg.booth_port), ("admin", cfg.admin_port)):
        for name in ("favicon.ico", "favicon.svg"):
            detail[f"{panel}_{name.replace('.', '_')}"] = _servable(
                f"{cfg.scheme}://127.0.0.1:{port}/{name}", "image", timeout
            )
    if all(v == "ok" for v in detail.values()):
        return _check("web.favicons", "ok", "served", required=False, **detail)
    return _check("web.favicons", "warn", "favicon_not_served", required=False, **detail)


def check_keys(cfg: Bootstrap) -> Check:
    problems = keys.check(cfg)
    if problems:
        return _check("keys", "fail", problems[0][1], problems=len(problems))
    return _check("keys", "ok", "usable")


def check_knowledge(cfg: Bootstrap) -> Check:
    result = verify.knowledge(
        cfg.knowledge, cfg.clips, phase=cfg.phase, prompts_dir=verify.installed_prompts_dir()
    )
    errors = [f for f in result.findings if f.severity == "error"]
    warnings = len(result.findings) - len(errors)
    detail = {"findings": len(errors), "warnings": warnings, "knowledge_hash": result.knowledge_hash}
    if errors:
        return _check("knowledge", "fail", errors[0].code, **detail)
    if warnings:
        return _check("knowledge", "warn", result.findings[0].code, **detail)
    return _check("knowledge", "ok", "verified", **detail)


#: The plain reason ``onvizitctl health`` and the installer give for a pod without its consent texts.
CONSENT_DEGRADED = (
    "DEGRADED: the consent texts (knowledge/content/consent/text_sha256.json) are {problem}: no consent "
    "can be taken and every patient is sent to staff; staff screens work. Install a complete kit."
)


def check_consent_texts(cfg: Bootstrap) -> Check:
    """Owner decision 2026-12-26 (option B): the api starts without its consent texts, so the pod runs
    degraded rather than down; this check makes it obvious (never part of the installer's ready gate)."""
    problem = verify.consent_texts_problem(cfg.knowledge.resolve())
    if problem:
        reason = "no consent can be taken; patients are sent to staff"
        return _check("consent_texts", "warn", f"degraded_{problem}", state="degraded", reason=reason,
                      file=verify.CONSENT_TEXTS)  # fmt: skip
    return _check("consent_texts", "ok", "readable")


def _load_driver() -> ModuleType | None:
    try:
        import asyncpg
    except ImportError:
        return None
    return asyncpg  # type: ignore[no-any-return]


def _expected_head(cfg: Bootstrap) -> str:
    """The schema revision the installed release was built for (``BUNDLE.json``), when one is there."""
    for path in (cfg.prefix / "current" / "BUNDLE.json", cfg.prefix / "BUNDLE.json"):
        try:
            return str(json.loads(path.read_text(encoding="utf-8")).get("schema_head", ""))
        except (OSError, ValueError, AttributeError):
            continue
    return ""


def check_database(cfg: Bootstrap, password: str, timeout: float) -> Check:
    driver = _load_driver()
    if driver is None:
        # The API's own readiness check (process.api) still covers "can the database be reached".
        return _check("database", "skipped", "driver_missing", required=False)

    async def revision() -> str:
        connection = await driver.connect(dsn=cfg.dsn, password=password or None, timeout=timeout)
        try:
            return str(await connection.fetchval("SELECT version_num FROM alembic_version", timeout=timeout))
        finally:
            await connection.close()

    try:
        found = asyncio.run(revision())
    except driver.UndefinedTableError:
        return _check("database", "fail", "not_migrated")
    except driver.InvalidPasswordError:
        return _check("database", "fail", "login_refused")
    except (OSError, TimeoutError, driver.PostgresError, driver.InterfaceError):
        return _check("database", "fail", "unreachable")
    expected = _expected_head(cfg)
    if expected and found != expected:
        return _check("database", "fail", "schema_differs", revision=found, expected=expected)
    return _check("database", "ok", "reachable", revision=found)


#: Every table of ours, and apart from them the pre-visit tables: erasing one person
#: (``onvizit-admin previsit erase``) needs the owner's rights on those. The installer's database steps
#: (scripts/bundle/install_helper.py) count with the same query.
OWNER_SQL = """
SELECT count(*) AS tables,
       count(*) FILTER (WHERE tableowner <> current_user) AS not_owned,
       count(*) FILTER (WHERE tablename LIKE 'previsit\\_%') AS previsit,
       count(*) FILTER (
         WHERE tablename LIKE 'previsit\\_%' AND tableowner <> current_user
       ) AS previsit_not_owned
  FROM pg_tables
 WHERE schemaname = ANY (current_schemas(false))
"""


def check_table_owner(cfg: Bootstrap, password: str, timeout: float) -> Check:
    """Whether the login this pod runs as owns the tables. We create every database object ourselves
    (owner decision 67), so it does on a pod installed from scratch; erasing one person needs it."""
    name = "database.owner"
    driver = _load_driver()
    if driver is None:
        return _check(name, "skipped", "driver_missing", required=False)

    async def counts() -> Any:
        connection = await driver.connect(dsn=cfg.dsn, password=password or None, timeout=timeout)
        try:
            return await connection.fetchrow(OWNER_SQL, timeout=timeout)
        finally:
            await connection.close()

    try:
        row = asyncio.run(counts())
    except (OSError, TimeoutError, driver.PostgresError, driver.InterfaceError):
        # The database check says why; this one has nothing to add.
        return _check(name, "skipped", "unreachable", required=False)
    if not row["previsit"]:
        return _check(name, "skipped", "not_migrated", required=False)
    detail = {"tables": int(row["tables"]), "not_owned": int(row["not_owned"])}
    if row["previsit_not_owned"]:
        return _check(name, "fail", "not_table_owner", **detail)
    if row["not_owned"]:
        return _check(name, "warn", "other_owner", **detail)
    return _check(name, "ok", "owns_tables", **detail)


MISSES_SQL = """
SELECT match_key, max(code) AS code, sum(count)::int AS count
  FROM department_route_misses
 WHERE seen_on >= current_date - 6
 GROUP BY match_key
 ORDER BY count DESC, match_key
"""


def check_department_routes(cfg: Bootstrap, password: str, timeout: float) -> Check:
    """Departments of the appointment service that matched no route, alias or pack in the last 7 days and
    were interviewed with the general pack (codes and counts only; map them in Bölüm formları or with
    ``onvizitctl department-route set``)."""
    name = "department_routes"
    driver = _load_driver()
    if driver is None:
        return _check(name, "skipped", "driver_missing", required=False)

    async def rows() -> Any:
        connection = await driver.connect(dsn=cfg.dsn, password=password or None, timeout=timeout)
        try:
            return await connection.fetch(MISSES_SQL, timeout=timeout)
        finally:
            await connection.close()

    try:
        found = asyncio.run(rows())
    except driver.UndefinedTableError:
        return _check(name, "skipped", "not_migrated", required=False)
    except (OSError, TimeoutError, driver.PostgresError, driver.InterfaceError):
        return _check(name, "skipped", "unreachable", required=False)
    if not found:
        return _check(name, "ok", "all_mapped", required=False, days=7)
    listed = ", ".join(f"{r['code'] or r['match_key']} ({r['count']})" for r in found[:10])
    more = f" and {len(found) - 10} more" if len(found) > 10 else ""
    return _check(name, "warn", "unmapped_codes", required=False, days=7, codes=len(found),
                  unmapped=listed + more)  # fmt: skip


#: Endpoint -> its address key and pin key in the admin panel's settings (``runtime_settings``).
CERT_KEYS = {
    "model": ("model.base_url", "model.tls_pin_sha256"),
    "stt": ("stt.url", "stt.tls_pin_sha256"),
    "tts": ("tts.url", "tts.tls_pin_sha256"),
    "appointments": ("appointments.url", "appointments.tls_pin_sha256"),
}
CERT_WARN = (21, 7, 1)
PANEL_SQL = "SELECT key, value::text AS value FROM runtime_settings WHERE key = ANY($1::text[])"


def panel_values(cfg: Bootstrap, password: str, timeout: float) -> dict[str, Any]:
    """The endpoint addresses and pins set in the admin panel; empty when the database cannot say."""
    driver = _load_driver()
    if driver is None:
        return {}
    wanted = [k for pair in CERT_KEYS.values() for k in pair]

    async def rows() -> Any:
        connection = await driver.connect(dsn=cfg.dsn, password=password or None, timeout=timeout)
        try:
            return await connection.fetch(PANEL_SQL, wanted, timeout=timeout)
        finally:
            await connection.close()

    try:
        return {r["key"]: json.loads(r["value"]) for r in asyncio.run(rows())}
    except (
        OSError,
        TimeoutError,
        ValueError,
        KeyError,
        TypeError,
        driver.PostgresError,
        driver.InterfaceError,
    ):
        return {}  # an older schema or no database: the file's addresses alone


def peer_certificate(url: str, timeout: float) -> tuple[dt.datetime, str] | None:
    """(expiry, SHA-256 of the public key) of an https endpoint's certificate, read without trusting it
    (nothing is sent); None when it does not answer."""
    import hashlib

    parts = urlsplit(url)
    try:
        host, port = parts.hostname or "", parts.port or 443
    except ValueError:
        return None
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # the dates and the key only
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                der = tls.getpeercert(binary_form=True)
    except (OSError, ValueError):
        return None
    if not der:
        return None
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    cert = x509.load_der_x509_certificate(der)
    spki = cert.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return cert.not_valid_after_utc, hashlib.sha256(spki).hexdigest()


def check_endpoint_certificate(name: str, url: str, pin: str, timeout: float) -> Check:
    """An https endpoint's certificate: a warning 21, 7 and 1 days before it expires; once expired a
    fail (the endpoint is refused) unless the admin pinned the very key it still presents. Advisory:
    the booth goes on without the service (typing instead of speech)."""
    label = f"certificate.{name}"
    found = peer_certificate(url, timeout)
    if found is None:
        return _check(label, "skipped", "unreachable", required=False)
    not_after, spki = found
    now = dt.datetime.now(dt.UTC)
    days = (not_after - now).days
    if not_after <= now:
        if pin and pin == spki:
            return _check(label, "warn", "expired_pinned", required=False, days_left=days,
                          note="in use past expiry with the pinned key; ask for a new one")  # fmt: skip
        code = "pin_mismatch" if pin else "expired"
        return _check(label, "fail", code, required=False, days_left=days, spki_sha256=spki,
                      note="refused; pin this key in the admin panel to keep using it")  # fmt: skip
    for limit in sorted(CERT_WARN):
        if days < limit:
            return _check(
                label, "warn", f"expires_{limit}d", required=False, days_left=days, spki_sha256=spki
            )
    return _check(label, "ok", "valid", required=False, days_left=days)


def check_endpoint_certificates(cfg: Bootstrap, panel: dict[str, Any], timeout: float) -> list[Check]:
    """One check per endpoint set to an https address (the panel's value wins over the file's)."""
    files = config.endpoints(cfg)
    checks = []
    for name, (url_key, pin_key) in CERT_KEYS.items():
        url = str(panel.get(url_key) or files[name].url or "")
        if url.startswith("https://"):
            checks.append(
                _timed(partial(check_endpoint_certificate, name, url, str(panel.get(pin_key) or ""), timeout))
            )
    return checks


#: Owner decision 202: what the speech service says of Vida's on-prem voice, and the row it gives.
VIDA_STATES = {"set": "ok", "default": "ok", "missing": "warn"}


def check_vida_voice(cfg: Bootstrap, timeout: float) -> Check:
    """``voice.vida_on_prem`` (owner decision 202): Vida says the told confirmations live on the pod, in a
    male voice of its text-to-speech. ``set``: ``voices.vida.on_prem_voice`` is used; ``default``: it is
    empty (or not one the service lists) and the service's default male voice is used; ``missing``: no male
    voice is known and those lines are Vela's (a warning: set ``voices.vida.on_prem_voice``). Advisory; asked
    of the speech service's ``GET /voice/vida`` (a state only, never a voice name)."""
    spec = next((s for s in processes.table(cfg) if s.name == "inference"), None)
    if spec is None:
        return _check("voice.vida_on_prem", "skipped", "unknown", required=False)
    url = f"{spec.scheme}://{spec.host}:{spec.port}/voice/vida"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as response:  # the pod's own loopback service
            state = json.loads(response.read(4096) or b"{}").get("state")
    except (OSError, ValueError, AttributeError):
        state = None
    if state not in VIDA_STATES:
        return _check("voice.vida_on_prem", "skipped", "unknown", required=False)
    return _check("voice.vida_on_prem", VIDA_STATES[state], state, required=False)


def check_libc() -> Check:
    """The pod's C library against what the installed wheels were built for (:mod:`onvizit_ctl.libc`)."""
    verdict = libc.check()
    return _check("libc", verdict.status, verdict.code, **verdict.detail())


def check_tls(cfg: Bootstrap) -> Check:
    if cfg.scheme != "https":
        return _check("tls", "skipped", "plain_http", required=False)
    if not cfg.tls_cert.is_file():
        # The booth gateway creates a self-signed pair at its first start.
        return _check("tls", "skipped", "not_created", required=False)
    try:
        from cryptography import x509

        certificate = x509.load_pem_x509_certificate(cfg.tls_cert.read_bytes())
    except (OSError, ValueError):
        return _check("tls", "warn", "unreadable", required=False)
    days = (certificate.not_valid_after_utc - dt.datetime.now(dt.UTC)).days
    if days < CERT_WARN_DAYS:
        return _check("tls", "warn", "expires_soon", required=False, days_left=days)
    return _check("tls", "ok", "valid", required=False, days_left=days)


#: The backup line while no copy folder is set (``backup.copy_to`` in the admin panel or the file).
NO_COPY_NOTE = "kopya yok: yedekler yalnızca sunucuda (backup.copy_to: Ayarlar › Yedekler)"


def check_backup(cfg: Bootstrap, now: float | None = None) -> Check:
    """The scheduled database backup (``var/backups/last.json``): a warning when there is none yet, when the
    last round failed, when the last good one is older than the interval plus two hours, or when its copy
    off the machine failed; advisory, so an upgrade is never rolled back for it."""
    if not cfg.backup.enabled:
        note = "backup.enabled = false: take backups yourself (onvizitctl db backup)"
        return _check("backup", "warn", "scheduling_off", required=False, note=note)
    state = backups.read_state(cfg)
    if state is None:
        note = "no scheduled backup yet (the first comes within the hour of the start)"
        return _check("backup", "warn", "none_yet", required=False, note=note)
    ok_at = backups._epoch(state.get("ok_at"))  # noqa: SLF001 - the module's own time format
    age_h = round(((now or time.time()) - ok_at) / 3600, 1) if ok_at is not None else None
    seen = {k: state[k] for k in ("kept", "tables", "bytes") if isinstance(state.get(k), int)}
    if age_h is not None:
        seen["age_h"] = age_h
    if state.get("status") == "failed":
        note = "the last scheduled backup failed: onvizitctl db backup --scheduled shows why"
        reason = str(state.get("reason", ""))[:120]
        return _check("backup", "warn", "failed", required=False, reason=reason, note=note, **seen)
    if age_h is None or age_h > cfg.backup.interval_hours + 2:
        note = "no good backup within the interval: is the supervisor (or onvizit-backup.timer) running?"
        return _check("backup", "warn", "stale", required=False, note=note, **seen)
    copied = state.get("copied", "off")
    source = state.get("copy_source")
    if isinstance(source, str) and source in ("settings", "file", "none"):
        seen["copy_source"] = source
    if isinstance(copied, str) and copied.startswith("failed"):
        note = "the copy to backup.copy_to failed; the dump on this machine is good"
        return _check("backup", "warn", "copy_failed", required=False, note=note, **seen)
    if copied == "off":  # owner decision 186: the default, said plainly
        seen["note"] = NO_COPY_NOTE
    return _check("backup", "ok", "recent", required=False, copied=str(copied), **seen)


#: A process at this share of its memory limit is reported before the supervisor restarts it.
MEMORY_WARN_SHARE = 0.9


def check_resources(cfg: Bootstrap, state: dict[str, Any] | None = None) -> Check:
    """Memory and CPU of each process against ``[limits]``, as the supervisor last sampled them: a warning
    at 90 % of a memory limit (the supervisor restarts it above the limit) or over the CPU figure. Under
    systemd the kernel enforces the limits and this is skipped."""
    state = state if state is not None else supervisor.status(cfg.run_dir)
    if state is None:
        return _check("resources", "skipped", "no_supervisor", required=False)
    detail: dict[str, Any] = {}
    near, busy = [], []
    for name, entry in sorted((state.get("processes") or {}).items()):
        rss, cpu = entry.get("rss_mb"), entry.get("cpu_percent")
        mem_limit, cpu_limit = entry.get("memory_limit_mb") or 0, entry.get("cpu_limit_percent") or 0
        if isinstance(rss, int):
            detail[f"{name}_rss_mb"] = rss
            if mem_limit and rss >= mem_limit * MEMORY_WARN_SHARE:
                near.append(name)
        if isinstance(cpu, int):
            detail[f"{name}_cpu_percent"] = cpu
            if cpu_limit and cpu > cpu_limit:
                busy.append(name)
    if not detail:
        return _check("resources", "skipped", "not_sampled_yet", required=False)
    if near:
        note = f"near the memory limit (restarted above it): {', '.join(near)}; see [limits] in onvizit.toml"
        return _check("resources", "warn", "near_memory_limit", required=False, note=note, **detail)
    if busy:
        note = f"over the CPU figure of [limits]: {', '.join(busy)}"
        return _check("resources", "warn", "over_cpu", required=False, note=note, **detail)
    return _check("resources", "ok", "within_limits", required=False, **detail)


def check_disk(cfg: Bootstrap) -> Check:
    folder: Path = cfg.objects if cfg.objects.is_dir() else cfg.prefix
    try:
        usage = shutil.disk_usage(folder)
    except OSError:
        return _check("disk", "warn", "unreadable", required=False)
    free = int(usage.free * 100 / usage.total) if usage.total else 0
    if free < DISK_WARN_PERCENT:
        return _check("disk", "warn", "low_space", required=False, free_percent=free)
    return _check("disk", "ok", "enough_space", required=False, free_percent=free)


#: The pod's retention rounds (``onvizit_obs.jobruns``): job -> the process that runs it. Each leaves
#: ``<run>/jobs/<job>.json`` after every round; the ``retention.<job>`` check reads it.
RETENTION_JOBS = {"research": "api", "traces": "api", "session_clips": "inference"}
#: How long past its period a round may be late before the check warns.
JOB_GRACE_S = 3600


def _parse_at(value: Any) -> dt.datetime | None:
    try:
        return dt.datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC)
    except ValueError:
        return None


def check_job(cfg: Bootstrap, job: str, now: dt.datetime | None = None) -> Check:
    """Whether the retention round ``job`` ran within its period plus :data:`JOB_GRACE_S`: ``fail`` when
    it never ran (or never without an error), ``warn`` when it is overdue or its last round failed.
    Advisory: a late deletion is the operator's to fix, not a reason to stop serving patients."""
    name = f"retention.{job}"
    path = cfg.run_dir / config.JOBS_DIR / f"{job}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _check(name, "fail", "never_ran", required=False, process=RETENTION_JOBS.get(job, ""))
    except (OSError, ValueError):
        return _check(name, "warn", "unreadable", required=False)
    if not isinstance(doc, dict):
        return _check(name, "warn", "unreadable", required=False)
    if doc.get("scheduled") is False:
        reason = str(doc.get("reason", ""))[:64]
        return _check(name, "skipped", "not_scheduled", required=False, reason=reason)
    now = now or dt.datetime.now(dt.UTC)
    interval = int(doc.get("interval_s") or 0)
    detail: dict[str, Any] = {"interval_s": interval, "outcome": str(doc.get("last_outcome", ""))[:16]}
    if doc.get("last_run_at"):
        detail["last_run_at"] = str(doc["last_run_at"])[:20]
    if doc.get("last_error"):
        detail["error"] = str(doc["last_error"])[:64]
    last_ok = _parse_at(doc.get("last_ok_at"))
    if last_ok is None:
        return _check(name, "fail", "never_succeeded", required=False, **detail)
    detail["last_ok_at"] = str(doc["last_ok_at"])[:20]
    age_s = max(0, int((now - last_ok).total_seconds()))
    detail["hours_since"] = round(age_s / 3600, 1)
    counts = doc.get("last_counts")
    if isinstance(counts, dict):  # what the last round removed: "deleted", "sealed"
        for key in ("deleted", "sealed"):
            if isinstance(counts.get(key), int) and not isinstance(counts.get(key), bool):
                detail[key] = counts[key]
    if age_s > interval + JOB_GRACE_S:
        return _check(name, "warn", "overdue", required=False, **detail)
    if doc.get("last_outcome") == "failed":
        return _check(name, "warn", "last_round_failed", required=False, **detail)
    return _check(name, "ok", "ran", required=False, **detail)


def check_jobs(cfg: Bootstrap, now: dt.datetime | None = None) -> list[Check]:
    return [_timed(partial(check_job, cfg, job, now)) for job in RETENTION_JOBS]


def _auth_info(cfg: Bootstrap, timeout: float) -> dict[str, Any] | None:
    """``GET /admin/v1/auth/info`` of the running api on its loopback address; None without an answer."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{cfg.api.url}/admin/v1/auth/info", timeout=timeout) as answer:  # noqa: S310
            doc = json.loads(answer.read(65536))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def running_clock_offset(cfg: Bootstrap, timeout: float) -> int | None:
    """The clock offset the running api uses for one-time codes; None when it does not answer or say."""
    value = (_auth_info(cfg, timeout) or {}).get("totp_clock_offset_s")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def running_clock_source(cfg: Bootstrap, timeout: float) -> dict[str, str]:
    """Where the running api's offset comes from (``none``, ``bootstrap`` or ``ntp``) and how its last
    time-server check went (``off``, ``ok``, ``failed``, ``out_of_range``); empty when it does not say."""
    doc = _auth_info(cfg, timeout) or {}
    found = {"source": doc.get("clock_offset_source"), "ntp": doc.get("ntp_status")}
    return {k: v for k, v in found.items() if isinstance(v, str)}


def check_clock_offset(cfg: Bootstrap, timeout: float = 3.0) -> Check:
    """The clock offset for one-time codes: a FAIL when the running api uses another one than the
    bootstrap file says (it was not restarted, or the value did not reach it), a warning while one is in
    use (the clock itself needs fixing) or while the time server does not answer. With ``auth.ntp_host``
    the api takes the offset from the time server, so it may differ from the file's: the source says so."""
    running = running_clock_offset(cfg, timeout)
    source = running_clock_source(cfg, timeout)
    seen: dict[str, Any] = {"running_offset_s": running} if running is not None else {}
    if "source" in source:
        seen["source"] = source["source"]
    if "ntp" in source:
        seen["ntp_status"] = source["ntp"]
    if source.get("ntp") in ("failed", "out_of_range"):
        server = cfg.ntp_host or "auth.ntp_host"
        return _check("clock_offset", "warn", f"ntp_{source['ntp']}", required=False,
                      offset_s=running if running is not None else cfg.totp_clock_offset_s,
                      note=f"time server {server} gave no usable time; the last offset is kept",
                      **seen)  # fmt: skip
    if source.get("source") == "ntp" and running is not None:
        if running:
            note = "clock offset from the time server in use; fix the clock (NTP)"
            return _check("clock_offset", "warn", "offset_in_use", required=False, offset_s=running,
                          note=note, **seen)  # fmt: skip
        return _check("clock_offset", "ok", "none", required=False, offset_s=0, **seen)
    if running is not None and running != cfg.totp_clock_offset_s:
        return _check("clock_offset", "fail", "offset_not_applied", required=True,
                      offset_s=cfg.totp_clock_offset_s,
                      note="the running api uses another offset: onvizitctl restart api", **seen)  # fmt: skip
    if cfg.totp_clock_offset_s:
        note = "clock offset in use; fix NTP"
        return _check("clock_offset", "warn", "offset_in_use", required=False,
                      offset_s=cfg.totp_clock_offset_s, note=note, **seen)  # fmt: skip
    return _check("clock_offset", "ok", "none", required=False, offset_s=0, **seen)


def _get_json(url: str, timeout: float) -> dict[str, Any] | None:
    """The JSON object a ``GET`` answers with 200 on the pod's loopback address; None otherwise."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as answer:  # noqa: S310 - http on loopback, from the table
            if int(answer.status) != 200:
                return None
            doc = json.loads(answer.read(65536))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def check_model_client_errors(cfg: Bootstrap, timeout: float) -> Check:
    """Sim review r31 F6: the model lanes whose endpoint keeps answering 4xx (a wrong key, no credit, a wrong
    model name, a quota). The booth goes on with the rules and the signed templates, so it is a warning; the
    inference service names the lanes on its readiness answer (counts in the admin panel's Bağlantılar)."""
    spec = next((p for p in processes.table(cfg) if p.name == "inference"), None)
    doc = _get_json(spec.ready_url, timeout) if spec is not None else None
    lanes = doc.get("model_client_errors") if doc is not None else None
    if not isinstance(lanes, list):
        return _check("model.client_errors", "skipped", "not_reported", required=False)
    named = sorted(str(lane) for lane in lanes if isinstance(lane, str))
    if named:
        note = "the model endpoint refuses these lanes again and again: check its key, quota and model name"
        return _check("model.client_errors", "warn", "repeated_4xx", required=False,
                      lanes=",".join(named), note=note)  # fmt: skip
    return _check("model.client_errors", "ok", "none", required=False)


def _on_this_machine(host: str) -> bool:
    """A stand-in on loopback shares this machine's clock: it is no reference."""
    if host.lower() in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def clock_reference(cfg: Bootstrap, live: dict[str, tuple[Endpoint, str]]) -> tuple[str, str] | None:
    """(label, source) of the time reference: ``auth.ntp_host`` when set, else the first outside service
    (appointments, speech, voice, model) that is a real ``http(s)`` address off this machine, whose
    ``Date`` header is read. The label names the setting, never the address."""
    if cfg.ntp_host:
        return "auth.ntp_host", cfg.ntp_host
    for name in CLOCK_REFERENCES:
        endpoint = live.get(name, (Endpoint("fake", ""), ""))[0]
        if endpoint.adapter == "fake" or not sntp.is_url(endpoint.url):
            continue
        if _on_this_machine(urlsplit(endpoint.url).hostname or ""):
            continue
        return f"endpoint.{name}", endpoint.url
    return None


def check_host_clock(
    cfg: Bootstrap,
    live: dict[str, tuple[Endpoint, str]],
    timeout: float = 3.0,
    *,
    measure: Callable[..., float] = sntp.offset,
) -> Check:
    """This machine's clock against the hospital's (the on-site pod was 634 s behind). Measured here, not
    taken from the api: the clock itself is what is wrong. ``ok`` within :data:`CLOCK_SKEW_WARN_S`; else a
    warning that says whether the clock offset in use covers it (one-time codes and the appointment day
    follow the offset; log lines and stored time stamps keep this machine's time)."""
    reference = clock_reference(cfg, live)
    if reference is None:
        note = "no time reference: set auth.ntp_host (a time server or https://<host>)"
        return _check("host_clock", "skipped", "no_reference", required=False, note=note)
    label, source = reference
    try:
        seconds = measure(source, timeout=timeout)
    except sntp.SntpError as exc:
        return _check("host_clock", "warn", "reference_unanswered", required=False, reference=label,
                      reason=str(exc))  # fmt: skip
    except ValueError:
        return _check("host_clock", "warn", "reference_unanswered", required=False, reference=label,
                      reason="bad_address")  # fmt: skip
    skew = round(seconds)
    if abs(skew) <= CLOCK_SKEW_WARN_S:
        return _check("host_clock", "ok", "in_sync", required=False, skew_s=skew, reference=label)
    running = running_clock_offset(cfg, timeout)
    in_use = running if running is not None else cfg.totp_clock_offset_s
    side = "behind" if skew > 0 else "ahead of"
    head = f"this machine's clock is {abs(skew)} s {side} {label}"
    if abs(skew - in_use) <= CLOCK_COVERED_S:
        note = (f"{head}; the offset in use ({in_use} s) covers one-time codes and the appointment "
                "day. Set the clock (NTP), then: onvizitctl auth clock-offset 0")  # fmt: skip
        return _check("host_clock", "warn", "skew_covered", required=False, skew_s=skew,
                      offset_s=in_use, reference=label, note=note)  # fmt: skip
    note = (f"{head} and the offset in use ({in_use} s) does not cover it: one-time codes are refused "
            "and the appointment day is wrong near midnight. Now: "
            f"onvizitctl auth clock-offset {skew}")  # fmt: skip
    return _check("host_clock", "warn", "skew", required=False, skew_s=skew, offset_s=in_use,
                  reference=label, note=note)  # fmt: skip


def attention(report: dict[str, Any]) -> list[str]:
    """The findings ``onvizitctl health`` repeats on standard error, so that a skewed clock is not one quiet
    advisory line among twenty."""
    lines: list[str] = []
    for check in report["checks"]:
        detail = check["detail"]
        if check["name"] == "consent_texts" and check["status"] != "ok":
            lines.append(CONSENT_DEGRADED.format(problem=str(check["code"]).removeprefix("degraded_")))
        skew = detail.get("skew_s")
        if check["name"] == "host_clock" and isinstance(skew, int) and abs(skew) >= CLOCK_SKEW_LOUD_S:
            lines.append(f"ATTENTION: {detail.get('note', '')}")
    return lines


def overall(checks: list[Check]) -> str:
    if any(c["status"] == "fail" and c["required"] for c in checks):
        return "fail"
    if any(c["status"] in ("warn", "fail") for c in checks):
        return "warn"
    return "ok"


def collect(cfg: Bootstrap, *, database: bool = True, timeout: float = 3.0) -> dict[str, Any]:
    """Runs every check and returns the report (``health_report.schema.json``)."""
    checks: list[Check] = []
    try:
        secrets = config.read_secrets(cfg)
        checks.append(_check("secrets", "ok", "readable"))
    except ConfigError:
        secrets = {}
        checks.append(_check("secrets", "fail", "unreadable"))
    checks += [_timed(partial(check_process, spec, timeout)) for spec in processes.table(cfg)]
    if database:
        password = secrets.get("ONVIZIT_DATABASE_PASSWORD", "")
        checks.append(_timed(partial(check_database, cfg, password, timeout)))
        checks.append(_timed(partial(check_table_owner, cfg, password, timeout)))
        checks.append(_timed(partial(check_department_routes, cfg, password, timeout)))
    panel = panel_values(cfg, secrets.get("ONVIZIT_DATABASE_PASSWORD", ""), timeout) if database else {}
    checks.append(_timed(partial(check_keys, cfg)))
    checks.append(_timed(partial(check_knowledge, cfg)))
    checks.append(_timed(partial(check_consent_texts, cfg)))
    checks.append(_timed(partial(check_favicons, cfg, timeout)))
    if secrets:
        checks.append(_timed(partial(check_content, cfg, secrets)))
    live = (
        live_endpoint_settings(cfg, secrets.get("ONVIZIT_DATABASE_PASSWORD", ""), timeout)
        if database
        else None
    )
    endpoints = live_endpoints(cfg, live)
    for name, (endpoint, source) in endpoints.items():
        probe = partial(
            check_endpoint, name, endpoint, commissioning=cfg.commissioning, timeout=timeout, source=source
        )
        checks.append(_timed(probe))
    checks += check_endpoint_certificates(cfg, panel, timeout)
    checks.append(_timed(partial(check_vida_voice, cfg, timeout)))
    checks += [_timed(check_libc), _timed(partial(check_tls, cfg)), _timed(partial(check_disk, cfg))]
    checks.append(_timed(partial(check_backup, cfg)))
    checks.append(_timed(partial(check_resources, cfg)))
    checks.append(_timed(partial(check_clock_offset, cfg, timeout)))
    checks.append(_timed(partial(check_model_client_errors, cfg, timeout)))
    checks.append(_timed(partial(check_host_clock, cfg, endpoints, timeout)))
    checks += check_jobs(cfg)
    return {
        "schema": SCHEMA_ID,
        "phase": cfg.phase,
        "status": overall(checks),
        "generated_at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "checks": checks,
    }


def exit_code(report: dict[str, Any]) -> int:
    return 1 if report["status"] == "fail" else 0


#: The checks of our own processes and data. The installer's ready gate (``install.sh`` switching to a
#: release, or back) waits on these alone: every ``process.*`` answers, and none of the others fails.
OWN_CHECKS = ("secrets", "database", "database.owner", "keys", "content", "knowledge")
OWN_PREFIXES = ("process.",)
#: The hospital's services, run by other teams. Reported, never waited on unless asked for.
EXTERNAL_PREFIXES = ("endpoint.",)


def scope(name: str) -> str:
    """``own``, ``external`` or ``other`` (advisory checks such as ``tls``, ``disk``, ``certificate.*``)."""
    if name in OWN_CHECKS or name.startswith(OWN_PREFIXES):
        return "own"
    if name.startswith(EXTERNAL_PREFIXES):
        return "external"
    return "other"


def ready_gate(report: dict[str, Any], *, require_external: bool = False) -> dict[str, Any]:
    """Is the release ready to keep? Our own processes and data only (an outage of the hospital's model,
    speech or appointment service is the booth's to ride out, not a reason to switch back); with
    ``require_external`` the endpoints must not fail either. Works on any release's report: it goes by
    the check names alone.

    ``{"ready": bool, "blocked_by": "own" | "external" | None, "own_failing": [...],
    "external_down": [...]}``; each entry is ``{"name", "status", "code"}``. ``external_down`` lists every
    endpoint that is not ``ok``, whether or not it blocks."""
    checks = [c for c in report.get("checks", []) if isinstance(c, dict) and "name" in c]

    def entry(check: dict[str, Any]) -> dict[str, str]:
        return {
            "name": str(check["name"]),
            "status": str(check.get("status")),
            "code": str(check.get("code")),
        }

    processes = [c for c in checks if str(c["name"]).startswith(OWN_PREFIXES)]
    own_failing = [entry(c) for c in processes if c.get("status") != "ok"]
    own_failing += [
        entry(c)
        for c in checks
        if c["name"] in OWN_CHECKS and c.get("status") == "fail" and c.get("required", True)
    ]
    if not processes:
        own_failing.insert(0, {"name": "process.*", "status": "fail", "code": "no_process_reported"})
    external_down = [
        entry(c) for c in checks if scope(str(c["name"])) == "external" and c.get("status") != "ok"
    ]
    blocked_by = None
    if own_failing:
        blocked_by = "own"
    elif require_external and any(e["status"] == "fail" for e in external_down):
        blocked_by = "external"
    return {
        "ready": blocked_by is None,
        "blocked_by": blocked_by,
        "own_failing": own_failing,
        "external_down": external_down,
    }


def format_text(report: dict[str, Any]) -> str:
    lines = [f"health: {report['status']} ({report['phase']})"]
    for check in report["checks"]:
        detail = " ".join(f"{k}={v}" for k, v in check["detail"].items())
        optional = "" if check["required"] else " (advisory)"
        lines.append(f"{check['status']:<7} {check['name']:<24} {check['code']}{optional} {detail}".rstrip())
    return "\n".join(lines) + "\n"
