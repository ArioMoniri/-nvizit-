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
from pathlib import Path
from typing import Any

import httpx
from onvizit_obs import SafeError
from onvizit_obs.endpoints import EndpointTelemetry, address_of
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

from onvizit_api.canonical import iso, utcnow
from onvizit_api.config import Settings
from onvizit_api.db import ping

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
LOCAL_TARGETS = ("appointments", "database", "deid")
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


async def probe_appointments(client: httpx.AsyncClient, values: dict[str, Any], key: str) -> dict[str, Any]:
    """An empty JSON body to the lookup address: an answer that is not a refusal of the key or a server
    fault means the service is reached and accepts the key (a real lookup needs a number)."""
    started = time.monotonic()
    url = values["appointments.url"]
    if values["appointments.adapter"] != "http" or not url:
        return _result("appointments", False, started, "not_configured")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        resp = await client.post(
            url,
            json={},
            headers=headers,
            timeout=values["appointments.timeout_ms"] / 1000,
            extensions={"onvizit_endpoint": "appointments"},
        )
    except httpx.TimeoutException:
        return _result("appointments", False, started, "timeout")
    except (httpx.HTTPError, httpx.InvalidURL):
        return _result("appointments", False, started, "unreachable")
    if resp.status_code in (401, 403):
        return _result("appointments", False, started, "unauthorized")
    if resp.status_code == 429:
        return _result("appointments", False, started, "quota")
    if resp.status_code >= 500:
        return _result("appointments", False, started, "http_5xx")
    return _result("appointments", True, started, None)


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
