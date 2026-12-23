"""``/admin/v1/forms``: the department examination forms in the admin panel (owner decisions 88, 89, 91).

A platform operator uploads the owner's department-forms export; sees every service code with its
route to a question pack, its versions and the active one; activates a version or rolls back; changes a
route; and reads the JSON Schema of a department's ``content_json``. When a department's form becomes
active, the voice clips and videos its questions still lack are planned with the catalogue's media jobs
(owner decision 88): on a free (on-prem) provider the job is queued at once; on a paid provider the
answer carries the quote and its confirm token, and nothing is spent until the admin confirms it with
the catalogue's own confirm call. Mounted only in the on-prem profile, with the other admin routes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from onvizit_protocols.form_map import FieldMapError
from onvizit_protocols.registry import FALLBACK_DEPARTMENT
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from onvizit_api import (
    department_discovery,
    department_routes,
    department_services,
    forms_admin,
    media,
    settings_store,
)
from onvizit_api.catalogue import VIDEO, VOICE
from onvizit_api.deps import admin_principal, services, tx
from onvizit_api.engine_adapter import departments_list

router = APIRouter(prefix="/admin/v1/forms", tags=["admin"])

FORM_SLACK = 1 << 16


class ActivateBody(BaseModel):
    version: str | None = Field(default=None, max_length=48)


class RouteBody(BaseModel):
    department: str = Field(min_length=1, max_length=48)


def _flow(request: Request) -> Any:
    flow = services(request).previsit
    if flow is None:
        raise SafeError("not_found", "Bulunamadı.", status_code=404)
    return flow


def _general(flow: Any) -> Any:
    try:
        return flow.maps().general
    except (FieldMapError, OSError):
        raise SafeError(
            "form_map_unavailable", "Genel muayene formu haritası yüklenemedi.", status_code=409
        ) from None


def _packs(request: Request) -> dict[str, str]:
    return {str(d["code"]): str(d["name_tr"]) for d in departments_list(services(request).registry)}


async def _upload(request: Request) -> tuple[Any, bytes]:
    declared = request.headers.get("content-length", "")
    if not declared.isascii() or not declared.isdigit():
        raise SafeError("length_required", "Dosya boyutu bildirilmedi.", status_code=411)
    too_large = SafeError("file_too_large", "Dosya çok büyük.", status_code=413)
    if int(declared) > forms_admin.MAX_BYTES + FORM_SLACK:
        raise too_large
    form = await request.form(max_files=1, max_fields=4)
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise SafeError("forms_invalid", "Dosya seçilmedi.", status_code=422)
    if Path((upload.filename or "").replace("\\", "/")).suffix.lower() != ".json":
        raise forms_admin.refused("upload the department-forms export as a .json file")
    chunks, total = [], 0
    while chunk := await upload.read(1 << 20):
        total += len(chunk)
        if total > forms_admin.MAX_BYTES:
            raise too_large
        chunks.append(chunk)
    return form, b"".join(chunks)


async def _media(
    request: Request, who: Any, activated: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[Any]]:
    """Plan the missing voice clips and videos of the newly active departments (one plan per pack and
    kind). Returns what the panel shows and the jobs to start after the commit."""
    catalogue, runner = services(request).catalogue, services(request).media
    # On-site P0: on the pod a paid provider is never quoted; such a plan says "cloud_media_off".
    paid_allowed = services(request).settings.paid_media_allowed
    departments = sorted({str(entry["department"]) for entry in activated if entry.get("department")})
    if catalogue is None or not catalogue.enabled or runner is None or not departments:
        return [], []
    planned: list[dict[str, Any]] = []
    jobs: list[Any] = []
    for department in departments:
        for kind in (VOICE, VIDEO):
            entry: dict[str, Any] = {"department": department, "kind": kind}
            try:
                async with tx(request) as db:
                    values = (await settings_store.snapshot(db)).values
                    quote = await media.quote(
                        db, catalogue, runner.backend, values, who,
                        kind=kind, department=department, language="tr", keys=None, stale_only=True,
                        paid_allowed=paid_allowed,
                    )  # fmt: skip
                    if quote["confirm_token"] and not quote["paid"]:
                        job = await media.confirm(
                            db, runner.backend, values, who, quote["confirm_token"], paid_allowed=paid_allowed
                        )
                        jobs.append(job.id)
                        entry.update(state="queued", job=media.job_view(job))
                    else:
                        entry.update(
                            state="needs_confirm" if quote["confirm_token"] else "over_cap", quote=quote
                        )
            except SafeError as exc:  # nothing to render, no provider: shown, never an error of the import
                entry.update(state=exc.code)
            planned.append(entry)
    return planned, jobs


def _start(request: Request, jobs: list[Any]) -> None:
    runner = services(request).media
    for job_id in jobs:
        if runner is not None:
            runner.start(job_id)


@router.get("")
async def forms_read(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    async with tx(request) as db:
        out = await forms_admin.view(db, _packs(request))
        out["aliases"] = await department_routes.list_aliases(db)
        out["unmapped"] = await department_routes.unmapped(db)
        out["discovered"] = await department_discovery.listing(db, _packs(request))
        out["service_import"] = await department_services.last_import(db)
    response.headers["Cache-Control"] = "no-store"
    return out


class AliasBody(BaseModel):
    label: str = Field(min_length=1, max_length=department_routes.MAX_LABEL)
    department: str = Field(min_length=1, max_length=48)


class AliasRemoveBody(BaseModel):
    label: str = Field(min_length=1, max_length=department_routes.MAX_LABEL)


@router.put("/aliases")
async def forms_alias_set(body: AliasBody, request: Request) -> dict[str, Any]:
    """A code or a name the appointment service sends, and the question pack it is routed to."""
    who = await admin_principal(request, *forms_admin.WRITERS)
    async with tx(request) as db:
        return await department_routes.set_alias(
            db, body.label, body.department, _packs(request), actor_sub=who.sub, actor_realm=who.realm
        )


@router.post("/aliases/remove")
async def forms_alias_remove(body: AliasRemoveBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *forms_admin.WRITERS)
    async with tx(request) as db:
        removed = await department_routes.remove_alias(
            db, body.label, actor_sub=who.sub, actor_realm=who.realm
        )
    if not removed:
        raise SafeError("not_found", "Bulunamadı.", status_code=404)
    return {"removed": True}


class DiscoveredMapBody(BaseModel):
    match_key: str = Field(min_length=1, max_length=department_routes.MAX_LABEL)
    department: str = Field(min_length=1, max_length=48)


class DiscoveredKeyBody(BaseModel):
    match_key: str = Field(min_length=1, max_length=department_routes.MAX_LABEL)


@router.post("/discovered/map")
async def forms_discovered_map(body: DiscoveredMapBody, request: Request) -> dict[str, Any]:
    """One click on *Yeni görülen bölümler*: the department seen in the appointment service -> a pack."""
    who = await admin_principal(request, *forms_admin.WRITERS)
    async with tx(request) as db:
        return await department_discovery.map_to(
            db, body.match_key, body.department, _packs(request), actor_sub=who.sub, actor_realm=who.realm
        )


@router.post("/discovered/revert")
async def forms_discovered_revert(body: DiscoveredKeyBody, request: Request) -> dict[str, Any]:
    """Takes back an automatic route; the department gets the general pack until it is mapped."""
    who = await admin_principal(request, *forms_admin.WRITERS)
    async with tx(request) as db:
        return await department_discovery.revert(db, body.match_key, actor_sub=who.sub, actor_realm=who.realm)


@router.post("/import")
async def forms_import(request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *forms_admin.WRITERS)
    flow = _flow(request)
    form, data = await _upload(request)
    activate_all = str(form.get("activate") or "").lower() in ("1", "true", "on", "yes")
    async with tx(request) as db:
        result = await forms_admin.import_export(
            db,
            who,
            data,
            base=_general(flow),
            packs=_packs(request),
            fallback=FALLBACK_DEPARTMENT,
            activate_all=activate_all,
        )
    result["media"], jobs = await _media(request, who, result["activated"])
    _start(request, jobs)
    return result


@router.post("/{service_code}/activate")
async def forms_activate(service_code: str, body: ActivateBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *forms_admin.WRITERS)
    async with tx(request) as db:
        result = await forms_admin.activate(db, who, service_code, body.version)
    planned, jobs = await _media(request, who, [result] if result["changed"] and result["active"] else [])
    _start(request, jobs)
    return {**result, "media": planned}


@router.post("/{service_code}/rollback")
async def forms_rollback(service_code: str, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *forms_admin.WRITERS)
    async with tx(request) as db:
        return await forms_admin.rollback(db, who, service_code)


@router.put("/{service_code}/route")
async def forms_route(service_code: str, body: RouteBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *forms_admin.WRITERS)
    async with tx(request) as db:
        out = await forms_admin.set_route(db, who, service_code, body.department, _packs(request))
        await department_routes.clear_misses(db, [service_code])
        return out


@router.get("/{service_code}/schema")
async def forms_schema(service_code: str, request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    flow = _flow(request)
    async with tx(request) as db:
        out = await forms_admin.schema(db, flow.forms, service_code)
    response.headers["Cache-Control"] = "no-store"
    return out
