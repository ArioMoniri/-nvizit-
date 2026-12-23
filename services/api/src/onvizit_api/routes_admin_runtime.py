"""``/admin/v1`` routes of the connection pages (RB-38): the write-only secrets, the endpoint probes, the
endpoint telemetry ("Bağlantılar"), the access links ("Erişim") and the prompt versions ("İstemler"); and
the ``/internal`` routes the speech and model service reads the secrets and the active prompts from.

Mounted with the other admin routes (on-prem profile, local accounts). Reading is open to every signed-in
admin; a change needs ``platform_operator``. No value of a secret leaves through an admin route.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from onvizit_obs.endpoints import untracked
from pydantic import BaseModel, Field

from onvizit_api import (
    __version__,
    admin_runtime,
    audit,
    backup_status,
    booth_lookup,
    deid,
    endpoint_certs,
    endpoint_history,
    prompt_store,
    secrets_store,
    settings_store,
    slo_burn,
)
from onvizit_api.canonical import iso
from onvizit_api.deps import admin_principal, require_internal, services, tx

router = APIRouter(prefix="/admin/v1", tags=["admin"])
#: When this process started (the home page's "çalışıyor" line).
_STARTED_AT = datetime.now(UTC)
#: Who sees the pod's own health (the panel shows its banner to these roles only).
POD_HEALTH_ROLES = ("platform_operator", "auditor")
internal_router = APIRouter(prefix="/internal", tags=["internal"])


class SecretBody(BaseModel):
    value: str = Field(min_length=1, max_length=secrets_store.MAX_LENGTH + 64)


class DraftBody(BaseModel):
    text: str = Field(min_length=1, max_length=prompt_store.MAX_BODY + 1000)
    note: str = Field(default="", max_length=200)


class ActivateBody(BaseModel):
    version: int = Field(ge=1, le=1_000_000)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _keys(request: Request) -> Any:
    return services(request).vault.provider


# --- secrets ----------------------------------------------------------------------------------------------


@router.get("/secrets")
async def secrets_read(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    async with tx(request) as db:
        items = await secrets_store.status(db)
    _no_store(response)
    return {"items": items}


@router.put("/secrets/{name}")
async def secret_write(name: str, body: SecretBody, request: Request, response: Response) -> dict[str, Any]:
    who = await admin_principal(request, *secrets_store.WRITERS)
    async with tx(request) as db:
        view = await secrets_store.put(db, _keys(request), name, body.value, who)
    _no_store(response)
    return view


@router.delete("/secrets/{name}", status_code=204)
async def secret_delete(name: str, request: Request) -> Response:
    who = await admin_principal(request, *secrets_store.WRITERS)
    async with tx(request) as db:
        await secrets_store.remove(db, name, who)
    return Response(status_code=204)


@internal_router.get("/secrets")
async def secrets_for_inference(request: Request, response: Response) -> dict[str, Any]:
    """The values of the secrets the speech and model service uses; only to its own token."""
    require_internal(request, "inference")
    async with tx(request) as db:
        values = await secrets_store.values(db, _keys(request), "inference")
    _no_store(response)
    return {"values": values}


# --- probes and telemetry ---------------------------------------------------------------------------------


@router.post("/probe/{target}")
async def probe(target: str, request: Request) -> dict[str, Any]:
    """The "Test et" of an endpoint: a fixed request with no patient data (the appointment service's
    ``GET /health``, never a T.C. number; a second of silence to STT; a fixed word to TTS; the model's
    canary). Every probe is audited (``endpoint.probed``: who, which endpoint, the closed result). A probe
    is an active check: its calls are kept out of the endpoint's traffic statistics (``untracked``), so a
    refused "Test et" never turns the row red; the speech service does the same for its own probes."""
    who = await admin_principal(request, *secrets_store.WRITERS)
    if target not in admin_runtime.TARGETS:
        raise SafeError("unknown_target", "Böyle bir bağlantı yok.", status_code=404)
    with untracked():
        result = await _probe(target, request)
    async with tx(request) as db:
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="endpoint.probed",
            target_type="endpoint",
            target_id=target,
            details={
                "ok": result.get("ok"),
                "code": result.get("code"),
                "latency_ms": result.get("latency_ms"),
                **({"via": result["via"]} if result.get("via") else {}),
                **({"health_status": result["health_status"]} if result.get("health_status") else {}),
                "assertion": who.assertion(),
            },
        )
    return result


async def _probe(target: str, request: Request) -> dict[str, Any]:
    svc = services(request)
    if target == "database":
        return await admin_runtime.probe_database(svc.db_engine)
    if target == "inference":
        return await admin_runtime.probe_inference(svc.http, svc.settings.inference_url)
    if target == "deid":
        async with tx(request) as db:
            values = (await settings_store.snapshot(db)).values
        return await deid.probe(svc.http, values)
    if target == "appointments":
        async with tx(request) as db:
            values = booth_lookup.appointment_values(await settings_store.snapshot(db), svc.settings)
        key = ""
        if svc.secrets is not None:
            await svc.secrets.refresh()
            key = svc.secrets.get("appointments.api_key")
        return await admin_runtime.probe_appointments(svc.http, values, key)
    started = time.monotonic()
    answer = await svc.inference.admin("POST", f"/internal/endpoint-probe/{target}", timeout=60.0)
    return admin_runtime.remote_result(target, answer, started)


@router.get("/telemetry/endpoints")
async def telemetry(request: Request, response: Response) -> dict[str, Any]:
    """Every outbound endpoint of both services: state, last success and error, p50/p95, error rate and
    call counts over 1 h and 24 h, and the latest calls (time, route, status, ms; never content). The speech
    (TTS) row also carries the booth's "Ses yok" reports (:func:`admin_runtime.booth_sound_reports`)."""
    await admin_principal(request)
    _no_store(response)
    return await _endpoint_rows(request)


@router.get("/telemetry/alerts")
async def telemetry_alerts(request: Request, response: Response) -> dict[str, Any]:
    """Site N7: the core endpoints that have failed for longer than
    :data:`admin_runtime.OUTAGE_AFTER_S` with no success in between (the red banner of every page)."""
    await admin_principal(request)
    _no_store(response)
    doc = await _endpoint_rows(request)
    return {"outages": admin_runtime.outages(doc["endpoints"])}


@router.get("/telemetry/backfill")
async def telemetry_backfill(request: Request, response: Response) -> dict[str, Any]:
    """Site N7: the visits completed while the model did not answer that wait for its note and story,
    those skipped (opened by staff, or their appointment has begun), and the rounds so far. Counts only."""
    await admin_principal(request)
    _no_store(response)
    flow = services(request).previsit
    if flow is None or not flow.enabled:
        return {"pending": 0, "skipped": 0, "done": 0, "last_round_at": None, "last_outcome": "none"}
    return await flow.backfill_status()


async def _endpoint_rows(request: Request) -> dict[str, Any]:
    return await endpoint_rows(services(request))


async def endpoint_rows(svc: Any) -> dict[str, Any]:
    """Both services' endpoint rows with the persisted history merged in (:mod:`endpoint_history`):
    read by the page and, every minute, by the api's history round."""
    async with svc.sessionmaker() as db, db.begin():
        values = (await settings_store.snapshot(db)).values
    telemetry = svc.telemetry
    rows = [{"service": "api"} | s for s in telemetry.report(admin_runtime.API_ENDPOINTS)]
    for row in rows:
        row["hourly"] = telemetry.hourly(str(row["endpoint"]))
        row["process_started_at"] = iso(datetime.fromtimestamp(telemetry.started_at, UTC))
        note = admin_runtime.availability(str(row["endpoint"]), values, svc.settings)
        if note is not None:
            row["availability"] = note
    boots = {"api": telemetry.boot}
    answer = await svc.inference.admin("GET", "/internal/telemetry", timeout=5.0)
    remote = answer[1] if answer is not None and answer[0] == 200 and isinstance(answer[1], dict) else None
    reported = remote.get("endpoints") if remote else None
    if isinstance(reported, list):
        started = remote.get("started_at") if remote else None
        since = iso(datetime.fromtimestamp(started, UTC)) if isinstance(started, int | float) else None
        rows += [
            {"service": "inference", "process_started_at": since} | s
            for s in reported
            if isinstance(s, dict) and "endpoint" in s
        ]
        if remote and isinstance(remote.get("boot"), str) and remote["boot"]:
            boots["inference"] = remote["boot"]
    else:
        empty = admin_runtime.EndpointTelemetry().report(admin_runtime.INFERENCE_ENDPOINTS)
        rows += [{"service": "inference"} | s for s in empty]
    async with svc.sessionmaker() as db, db.begin():
        booth = await admin_runtime.booth_sound_reports(db)
    for row in rows:
        if row.get("endpoint") == "tts":
            row["booth_reports"] = booth
    warnings = []
    if svc.lookup.warning() == booth_lookup.PAS_MISSING:
        # The service sends no appointment number: the records carry the synthesised OV1- id.
        warnings.append(
            {"endpoint": "appointments", "code": booth_lookup.PAS_MISSING, "text_tr": "PAS no gelmiyor"}
        )
    # Sim review r31 F6: the model endpoint's 4xx answers per lane (counts and closed codes only).
    model = remote.get("model") if remote else None
    await endpoint_history.merge(svc.sessionmaker, rows, boots)
    return {
        "inference_reachable": isinstance(reported, list),
        "endpoints": rows,
        "warnings": warnings,
        "booth_reports": booth,
        "model": model if isinstance(model, dict) else {"client_errors": {}, "warnings": []},
    }


@router.get("/telemetry/incidents")
async def telemetry_incidents(request: Request, response: Response) -> dict[str, Any]:
    """ "Olay kaydı": every endpoint failure longer than five minutes, newest first (start, end, code)."""
    await admin_principal(request)
    _no_store(response)
    async with tx(request) as db:
        return {"incidents": await endpoint_history.incidents(db)}


@router.get("/telemetry/certificates")
async def telemetry_certificates(request: Request, response: Response) -> dict[str, Any]:
    """The certificate of each https endpoint: days left, warnings 21/7/1 days before expiry, whether a
    pin keeps an expired one in use, and its key's SHA-256 to pin (never an address)."""
    await admin_principal(request)
    async with tx(request) as db:
        values = (await settings_store.snapshot(db)).values
    _no_store(response)
    return await endpoint_certs.report(values)


@router.get("/about")
async def about(request: Request, response: Response) -> dict[str, Any]:
    """The installed release for the panel's home page (Genel bakış): its version, the build it was made
    from, the profile and when this process started. Every signed-in admin; nothing else is said."""
    await admin_principal(request)
    _no_store(response)
    settings = services(request).settings
    return {
        "version": __version__,
        "commit": (settings.commit or "")[:12] or None,
        "deployment": settings.deployment,
        "started_at": iso(_STARTED_AT),
    }


@router.get("/telemetry/pod-health")
async def telemetry_pod_health(request: Request, response: Response) -> dict[str, Any]:
    """The pod's last ``onvizitctl health`` as alerts (disk, backups, clock, certificates, a process down,
    a migration pending...), renewed every 15 minutes; codes, numbers and short notes only. An operator's
    concern: the platform operator and the auditor see it, other roles get 403."""
    await admin_principal(request, *POD_HEALTH_ROLES)
    _no_store(response)
    pod = services(request).pod_health
    return pod.view() if pod is not None else {"configured": False, "alerts": []}


@router.get("/telemetry/slo")
async def telemetry_slo(request: Request, response: Response) -> dict[str, Any]:
    """The lanes' service-level burn over 1 h and 6 h from the MEDLOG table (no Prometheus on the pod):
    counts, burn rates and pass/fail only (:mod:`onvizit_api.slo_burn`)."""
    await admin_principal(request)
    async with tx(request) as db:
        doc = await slo_burn.report(db)
    _no_store(response)
    return doc


@router.get("/access")
async def access(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    _no_store(response)
    return admin_runtime.access_links(services(request).settings.access_links_file)


@router.get("/backups")
async def backups(request: Request, response: Response) -> dict[str, Any]:
    """The backup view (owner decision 186): the last scheduled backup, the copy folder ``backup.copy_to``
    and the last copy's result. Every signed-in admin reads it; the folder is changed through
    ``PUT /settings/backup.copy_to`` (``platform_operator``)."""
    await admin_principal(request)
    async with tx(request) as db:
        snap = await settings_store.snapshot(db)
    _no_store(response)
    return backup_status.view(services(request).settings.backup_dir, snap.values, snap.changed)


# --- prompts ----------------------------------------------------------------------------------------------


async def _baselines(request: Request) -> dict[str, dict[str, Any]]:
    answer = await services(request).inference.admin("GET", "/internal/prompts", timeout=10.0)
    found = prompt_store.parse_baselines(answer[1]) if answer is not None and answer[0] == 200 else {}
    if not found:
        raise SafeError(
            "inference_unavailable",
            "Konuşma ve model hizmetine ulaşılamadı; istemler şimdi okunamıyor.",
            status_code=503,
            retryable=True,
        )
    return found


@router.get("/prompts")
async def prompts(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    baselines = await _baselines(request)
    async with tx(request) as db:
        items = await prompt_store.overview(db, baselines)
    _no_store(response)
    return {"items": items}


@router.get("/prompts/{prompt_id}")
async def prompt(prompt_id: str, request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    baselines = await _baselines(request)
    async with tx(request) as db:
        out = await prompt_store.detail(db, baselines, prompt_id)
    _no_store(response)
    return out


@router.post("/prompts/{prompt_id}/drafts", status_code=201)
async def prompt_draft(prompt_id: str, body: DraftBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *prompt_store.WRITERS)
    baselines = await _baselines(request)
    async with tx(request) as db:
        return await prompt_store.save_draft(db, baselines, prompt_id, body.text, body.note, who)


@router.delete("/prompts/{prompt_id}/drafts/{version}", status_code=204)
async def prompt_discard(prompt_id: str, version: int, request: Request) -> Response:
    who = await admin_principal(request, *prompt_store.WRITERS)
    async with tx(request) as db:
        await prompt_store.discard_draft(db, prompt_id, version, who)
    return Response(status_code=204)


@router.post("/prompts/{prompt_id}/activate")
async def prompt_activate(prompt_id: str, body: ActivateBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *prompt_store.WRITERS)
    baselines = await _baselines(request)
    async with tx(request) as db:
        return await prompt_store.activate(db, baselines, prompt_id, body.version, who)


@internal_router.get("/prompts/active")
async def prompts_active(request: Request, response: Response) -> dict[str, Any]:
    require_internal(request, "inference")
    async with tx(request) as db:
        out = await prompt_store.active(db)
    _no_store(response)
    return {"prompts": out}
