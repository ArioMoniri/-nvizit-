"""What the admin panel's connection pages are built from (RB-38): endpoint telemetry of this process, the
"test connection" probe of every endpoint, and the access links the installer wrote.

Telemetry: :func:`outbound_names` names the hosts this process calls and :func:`record_database_calls`
times each database round trip; the speech and model service keeps its own and is asked for it. A
probe sends a fixed request with no patient-like text and answers one closed code (contract 6.3).
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from onvizit_obs import SafeError
from onvizit_obs.endpoints import EndpointTelemetry, address_of
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from onvizit_api.canonical import iso, utcnow
from onvizit_api.config import Settings
from onvizit_api.db import ping
from onvizit_api.models import LineReport
from onvizit_api.traces import NO_SOUND

#: The endpoints this process calls, in the order the page lists them.
API_ENDPOINTS = ("appointments", "database", "inference", "who_map", "tsa", "deid")
#: The endpoints the speech and model service calls (its ``/internal/telemetry``).
INFERENCE_ENDPOINTS = (
    "model",
    "stt",
    "tts",
    "tts_secondary",
    "elevenlabs",
    "higgsfield",
    "mascot_generator",
    "object_store",
    "lambda",
    "openbao",
)
LOCAL_TARGETS = ("appointments", "database", "deid", "inference")
REMOTE_TARGETS = ("model", "stt", "tts", "tts_secondary", "elevenlabs", "higgsfield", "mascot_generator")
#: The largest ``detail`` of a speech probe passed on (field names, kinds and paths only).
MAX_DETAIL_BYTES = 8192
TARGETS = LOCAL_TARGETS + REMOTE_TARGETS
CODES = frozenset(
    {
        "unreachable",
        "timeout",
        "http_4xx",
        "http_5xx",
        "bad_response",
        "not_audio",
        "language_unavailable",
        "quota",
        "unauthorized",
        "not_configured",
        "model_unknown",  # the cloud video key works; its lip-sync model path is not set yet
    }
)


def availability(name: str, values: dict[str, Any], settings: Settings) -> dict[str, str] | None:
    """What "Bağlantılar" says of an endpoint of this process that is off or not set on this install, with
    a closed reason the panel turns into one line (site N5): never "Çağrı yok" for something off on
    purpose. None: nothing to add, its calls say it all."""
    if name == "who_map":
        if not values.get("icd.enabled", False):
            return {"mode": "off", "reason": "icd_disabled"}
        return {"mode": "on_demand", "reason": "who_map_on_demand"}
    if name == "tsa" and not settings.tsa_url:
        return {"mode": "not_configured", "reason": "tsa_not_set"}
    if name == "deid":
        if values.get("research.deid_mode", "off") == "off":
            return {"mode": "off", "reason": "deid_off"}
        if not values.get("research.deid_url"):
            return {"mode": "not_configured", "reason": "deid_url_not_set"}
    return None


#: Site N7: the endpoints a visit needs; one failing for longer than this puts a banner on every page.
CORE_ENDPOINTS = ("model", "stt", "tts", "appointments", "database", "inference")
OUTAGE_AFTER_S = 300


def outages(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The core endpoints down for longer than :data:`OUTAGE_AFTER_S` (no success in between): endpoint,
    the closed code of its latest failure, since when and for how long. An endpoint switched off or not
    set is no outage."""
    out = []
    for row in rows:
        name = row.get("endpoint")
        if name not in CORE_ENDPOINTS or (row.get("availability") or {}).get("mode"):
            continue
        since, for_s = row.get("down_since"), row.get("down_for_s")
        if row.get("state") == "down" and isinstance(for_s, int) and for_s >= OUTAGE_AFTER_S:
            out.append({"endpoint": name, "code": row.get("down_code"), "since": since, "for_s": for_s})
    return out


def outbound_names(settings: Settings) -> dict[str, str]:
    """``host:port`` (or host) -> endpoint name for the fixed addresses of this process. The appointment
    service is tagged on its requests instead, because its address is a setting that changes while the
    process runs."""
    names = {address_of(settings.inference_url): "inference"}
    if settings.tsa_url:
        names[address_of(settings.tsa_url)] = "tsa"
    names.pop("", None)
    return names


def record_database_calls(engine: AsyncEngine, telemetry: EndpointTelemetry) -> None:
    """One call per statement, labelled with its first SQL word only (never the statement or values)."""
    sync = engine.sync_engine

    def label(statement: str) -> str:
        return "SQL " + (statement.split(None, 1) or ["?"])[0].upper()[:12]

    @event.listens_for(sync, "before_cursor_execute")
    def _start(conn: Any, _cursor: Any, _statement: str, _params: Any, _context: Any, _many: bool) -> None:
        conn.info.setdefault("onvizit_t0", []).append(time.monotonic())

    @event.listens_for(sync, "after_cursor_execute")
    def _end(conn: Any, _cursor: Any, statement: str, _params: Any, _context: Any, _many: bool) -> None:
        started = conn.info.get("onvizit_t0") or [time.monotonic()]
        telemetry.record("database", label(statement), 200, (time.monotonic() - started.pop()) * 1000)

    @event.listens_for(sync, "handle_error")
    def _error(context: Any) -> None:
        conn = context.connection
        started = (conn.info.get("onvizit_t0") if conn is not None else None) or [time.monotonic()]
        statement = context.statement or ""
        telemetry.record("database", label(statement), "error", (time.monotonic() - started.pop()) * 1000)


def _result(target: str, ok: bool, started: float, code: str | None) -> dict[str, Any]:
    return {
        "target": target,
        "ok": ok,
        "latency_ms": max(0, round((time.monotonic() - started) * 1000)),
        "code": None if ok else (code if code in CODES else "bad_response"),
        "checked_at": iso(utcnow()),
    }


async def probe_database(engine: AsyncEngine) -> dict[str, Any]:
    started = time.monotonic()
    try:
        await ping(engine)
    except Exception:  # any failure of the round trip is "unreachable"; the reason is never shown
        return _result("database", False, started, "unreachable")
    return _result("database", True, started, None)


def health_url(url: str) -> str:
    """``GET /health`` at the origin of a service's address (scheme, host and port; no path or query)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}/health"


async def probe_appointments(client: httpx.AsyncClient, values: dict[str, Any], key: str) -> dict[str, Any]:
    """``GET /health`` of the appointment service (no T.C. number, no body; the key header of the
    settings). A service without that route (404 or 405) is asked the lookup request without a number
    instead (the body template with ``{tc}`` empty): an answer that is not a refusal of the key or a server
    fault means the service is reached and accepts the key (a real lookup needs a number, so a 400 or 422
    is expected). A ``/health`` that refuses the key (401 or 403) is asked the same way: a health route
    may want another key than the lookups, so only the lookup's own answer says whether the key works;
    ``health_status`` then carries the health route's status for the panel ("Sağlık adresi anahtarı kabul
    etmedi (401); gerçek sorgular ayrıca izleniyor"). ``via`` says which was asked."""
    from onvizit_api.appointments import Wire

    started = time.monotonic()
    url = values["appointments.url"]
    if values["appointments.adapter"] != "http" or not url:
        return _result("appointments", False, started, "not_configured")
    try:
        wire = Wire.from_values(values)
    except ValueError:
        return _result("appointments", False, started, "bad_response")
    try:
        health = await client.get(
            health_url(url),
            headers=wire.headers(key),
            timeout=values["appointments.timeout_ms"] / 1000,
            extensions={"onvizit_endpoint": "appointments"},
        )
    except httpx.TimeoutException:
        return _result("appointments", False, started, "timeout") | {"via": "health"}
    except (httpx.HTTPError, httpx.InvalidURL):
        return _result("appointments", False, started, "unreachable") | {"via": "health"}
    refused = health.status_code in (401, 403)
    if health.status_code not in (404, 405) and not refused:
        return _closed("appointments", health.status_code, started) | {"via": "health"}
    lookup = await _lookup_probe(client, values, wire, key, started)
    return lookup | {"health_status": health.status_code} if refused else lookup


async def _lookup_probe(
    client: httpx.AsyncClient, values: dict[str, Any], wire: Any, key: str, started: float
) -> dict[str, Any]:
    """The lookup request without a number: reached and the key accepted unless refused or a fault."""
    from onvizit_api.appointments import render_request

    url = values["appointments.url"]
    try:
        resp = await client.request(
            wire.method,
            url,
            json=render_request(wire.request_template, "", utcnow().date()) if wire.request_template else {},
            headers=wire.headers(key),
            timeout=values["appointments.timeout_ms"] / 1000,
            extensions={"onvizit_endpoint": "appointments"},
        )
    except httpx.TimeoutException:
        return _result("appointments", False, started, "timeout") | {"via": "lookup"}
    except (httpx.HTTPError, httpx.InvalidURL):
        return _result("appointments", False, started, "unreachable") | {"via": "lookup"}
    if resp.status_code in (405, 415):  # the method or the media type is not the service's
        return _result("appointments", False, started, "http_4xx") | {"via": "lookup"}
    return _closed("appointments", resp.status_code, started, reached_4xx=True) | {"via": "lookup"}


def _closed(target: str, status: int, started: float, *, reached_4xx: bool = False) -> dict[str, Any]:
    """An HTTP status as the closed result: 401/403 a refused key, 429 the quota, 5xx a server fault;
    any other 4xx is reached only for a request that cannot succeed by design (``reached_4xx``)."""
    if status in (401, 403):
        return _result(target, False, started, "unauthorized")
    if status == 429:
        return _result(target, False, started, "quota")
    if status >= 500:
        return _result(target, False, started, "http_5xx")
    if status >= 400 and not reached_4xx:
        return _result(target, False, started, "http_4xx")
    return _result(target, True, started, None)


async def probe_inference(client: httpx.AsyncClient, base_url: str) -> dict[str, Any]:
    """The speech and model service's readiness (``GET /readyz``): no lane is called."""
    started = time.monotonic()
    try:
        resp = await client.get(f"{base_url.rstrip('/')}/readyz", timeout=5.0)
    except httpx.TimeoutException:
        return _result("inference", False, started, "timeout")
    except (httpx.HTTPError, httpx.InvalidURL):
        return _result("inference", False, started, "unreachable")
    return _closed("inference", resp.status_code, started)


def remote_result(target: str, answer: tuple[int, Any] | None, started: float) -> dict[str, Any]:
    """The speech and model service's probe answer as a closed result."""
    if answer is None:
        return _result(target, False, started, "unreachable")
    status, body = answer
    if status != 200 or not isinstance(body, dict) or type(body.get("ok")) is not bool:
        return _result(target, False, started, "bad_response")
    out = _result(target, body["ok"], started, body.get("code"))
    if isinstance(body.get("latency_ms"), int) and body["latency_ms"] >= 0:
        out["latency_ms"] = body["latency_ms"]
    detail = body.get("detail")
    if isinstance(detail, dict) and len(json.dumps(detail)) <= MAX_DETAIL_BYTES:
        out["detail"] = detail
    if target in ("tts", "tts_secondary"):
        out |= _voices(body)
    return out


_BOOTH = ("tr", "en", "ar", "ru")


def _voices(body: Mapping[str, Any]) -> dict[str, Any]:
    """The text-to-speech probe's voice and code per booth language and its notes (a language with no
    voice of its own), kept only in their closed shape."""
    found = body.get("languages")
    languages = {
        lang: {
            "voice": str(entry["voice"])[:64],
            "own_voice": entry["own_voice"],
            "language": str(entry["language"])[:12],
        }
        for lang, entry in (found.items() if isinstance(found, dict) else ())
        if lang in _BOOTH
        and isinstance(entry, dict)
        and isinstance(entry.get("voice"), str)
        and isinstance(entry.get("language"), str)
        and type(entry.get("own_voice")) is bool
    }
    notes = body.get("notes")
    kept = [n[:200] for n in notes[:8] if isinstance(n, str)] if isinstance(notes, list) else []
    return {"languages": languages, "notes": kept} if languages or kept else {}


def access_links(path: str) -> dict[str, Any]:
    """The links the installer wrote for every address of the pod (``access-links.hosts.json``)."""
    unavailable = SafeError(
        "access_links_unavailable",
        "Erişim bağlantıları henüz yazılmadı. Kurulum aracında `onvizitctl ports assign` çalıştırın.",
        status_code=503,
    )
    if not path:
        raise unavailable
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise unavailable from None
    if not isinstance(doc, dict) or not isinstance(doc.get("links"), list) or not doc["links"]:
        raise unavailable
    return {"links": doc["links"], "kiosk_command": doc.get("kiosk_command")}


# --- the booth's "Ses yok" reports on the speech row ------------------------------------------------------

#: "Ses yok" reports in the last hour that turn the speech (TTS) row to a warning, and to an alarm.
NO_SOUND_WARN_1H, NO_SOUND_ALARM_1H = 1, 3


async def booth_sound_reports(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    """The booth's "Ses yok" line reports (``line_report.category = no_sound``) over 1 h and 24 h, the
    lines they name and the last one's time, with the alert they raise on the speech (TTS) row: ``warn``
    from :data:`NO_SOUND_WARN_1H` in an hour, ``alarm`` from :data:`NO_SOUND_ALARM_1H`. Counts only."""
    now = now or utcnow()
    since = now - timedelta(hours=24)
    hour = now - timedelta(hours=1)
    row = (
        await db.execute(
            select(
                func.count().filter(LineReport.reported_at >= hour),
                func.count(),
                func.count(func.distinct(LineReport.line_key)),
                func.max(LineReport.reported_at),
            ).where(LineReport.category == NO_SOUND, LineReport.reported_at >= since)
        )
    ).one()
    last_1h, last_24h, lines, latest = int(row[0]), int(row[1]), int(row[2]), row[3]
    alert = "alarm" if last_1h >= NO_SOUND_ALARM_1H else "warn" if last_1h >= NO_SOUND_WARN_1H else None
    return {
        "no_sound_1h": last_1h,
        "no_sound_24h": last_24h,
        "lines_24h": lines,
        "last_at": iso(latest) if latest else None,
        "alert": alert,
    }
