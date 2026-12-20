"""``/admin/v1/icd``: the ICD code tables in the admin panel (owner decision 65).

A platform operator uploads the ICD-10 list, the ICD-11 list and the ICD-10 to ICD-11 map (or has the
map fetched from WHO with its pinned sha256), each with a source statement; sees the versions with
their row counts and map coverage; activates one or rolls back; runs the self-check; and only then can
switch ``icd.enabled`` on (:func:`require_can_enable`, used by the settings route). Every signed-in
admin may read the page. Mounted only in the on-prem profile, with the other admin routes.

An uploaded file is read up to ``icd_upload_max_bytes`` and handed to the importer in memory; it is
never written to disk under its own name, never executed and never logged.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from onvizit_protocols import icd_import
from onvizit_protocols.icd_import import FetchError, Part, SourceError, Statement
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from onvizit_api import audit, icd_admin, settings_store
from onvizit_api.deps import admin_principal, services, tx

router = APIRouter(prefix="/admin/v1/icd", tags=["admin"])

WRITERS = ("platform_operator",)
SUFFIXES = frozenset({".xlsx", ".csv", ".tsv", ".txt", ".zip", ".json"})
ENCODINGS = ("utf-8-sig", "cp1254", "iso-8859-9", "utf-16")
#: Our column names per upload; the request maps each to the column name of the uploaded file.
COLUMNS = {
    "icd10": ("code", "title_tr", "title_en"),
    "icd11": ("code", "title_tr", "title_en", "uri", "chapter"),
    "map": ("icd10", "icd11"),
}
FORM_SLACK = 1 << 20  # the form's other fields and its part headers


class BaseBody(BaseModel):
    base: str | None = Field(default=None, max_length=40)


def _field(form: Any, name: str, limit: int = 1000) -> str:
    value = form.get(name)
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise SafeError("icd_form_invalid", "Form alanları okunamadı.", status_code=422)
    return value.strip()


def _columns(kind: str, text: str) -> dict[str, str] | None:
    """The column mapping of the request: a JSON object, or ``ours=theirs,…``. None when not given."""
    if not text:
        return None
    try:
        given = json.loads(text) if text.lstrip().startswith("{") else icd_import.columns_of(text)
    except ValueError:
        given = None
    ok = isinstance(given, dict) and all(
        isinstance(k, str) and isinstance(v, str) and len(v) <= 200 for k, v in given.items()
    )
    if not ok or not set(given) <= set(COLUMNS[kind]):
        raise SafeError(
            "icd_form_invalid",
            "Sütun eşlemesi okunamadı. Beklenen alanlar: " + ", ".join(COLUMNS[kind]) + ".",
            status_code=422,
        )
    return {k: v.strip() for k, v in given.items() if v.strip()} or None


async def _upload(request: Request) -> tuple[Any, bytes, str]:
    """(form, file bytes, file suffix) of a multipart upload, bounded before and while it is read."""
    limit = services(request).settings.icd_upload_max_bytes
    declared = request.headers.get("content-length", "")
    if not declared.isascii() or not declared.isdigit():
        raise SafeError("length_required", "Dosya boyutu bildirilmedi.", status_code=411)
    too_large = SafeError("file_too_large", f"Dosya çok büyük (en çok {limit >> 20} MB).", status_code=413)
    if int(declared) > limit + FORM_SLACK:
        raise too_large
    form = await request.form(max_files=1, max_fields=16)
    upload = form.get("file")
    if not isinstance(upload, UploadFile):
        raise SafeError("icd_form_invalid", "Dosya seçilmedi.", status_code=422)
    suffix = Path((upload.filename or "").replace("\\", "/")).suffix.lower()
    if suffix not in SUFFIXES:
        raise SafeError(
            "icd_source_refused",
            "Bu dosya türü kabul edilmiyor. xlsx, csv, tsv ya da zip yükleyin.",
            status_code=422,
            ids={"reason": "save the list as xlsx, csv or tsv (a WHO release may stay zipped)"},
        )
    chunks, total = [], 0
    while chunk := await upload.read(1 << 20):
        total += len(chunk)
        if total > limit:
            raise too_large
        chunks.append(chunk)
    return form, b"".join(chunks), suffix


def _statement(form: Any) -> Statement:
    return Statement(
        publisher=_field(form, "publisher"),
        release=_field(form, "release"),
        licence=_field(form, "licence", 2000),
        supplied_by=_field(form, "supplied_by", 64),
    )


async def _import(request: Request, kind: str) -> dict[str, Any]:
    who = await admin_principal(request, *WRITERS)
    form, data, suffix = await _upload(request)
    columns = _columns(kind, _field(form, "columns", 2000))
    encoding = _field(form, "encoding", 16) or ENCODINGS[0]
    if encoding not in ENCODINGS:
        raise SafeError("icd_form_invalid", "Bu karakter kodlaması desteklenmiyor.", status_code=422)
    name = f"{kind}{suffix}"  # the upload's own name is never used

    def read() -> Part:
        statement = _statement(form)
        if kind == "icd10":
            return icd_import.icd10_part(
                data,
                name,
                columns=columns or {},
                edition=_field(form, "edition", 200),
                statement=statement,
                encoding=encoding,
            )
        if kind == "icd11":
            return icd_import.icd11_part(
                data,
                name,
                statement=statement,
                edition=_field(form, "edition", 200),
                columns=columns,
                encoding=encoding,
            )
        return icd_import.map_part(data, name, statement=statement, columns=columns, encoding=encoding)

    return await _build(request, who, kind, _field(form, "base", 40) or None, read)


async def _build(request: Request, who: Any, kind: str, base: str | None, read: Any) -> dict[str, Any]:
    settings = services(request).settings
    async with tx(request) as db:
        base, built_on = await icd_admin.base_of(db, settings, base)
    side = icd_admin.side_categories(icd_admin.codes_dir(settings))
    try:
        built = await asyncio.to_thread(lambda: icd_admin.rebuilt(built_on, read(), side))
    except FetchError:
        raise SafeError(
            "icd_fetch_failed",
            "WHO adresine ulaşılamadı. Dosyayı başka bir bilgisayarda indirip buradan yükleyin.",
            status_code=502,
            retryable=True,
        ) from None
    except SourceError as exc:
        raise icd_admin.refused(exc) from None
    async with tx(request) as db:
        return await icd_admin.store(db, settings, who, kind, base, built)


async def _inference(request: Request, active_manifest: str | None) -> dict[str, Any]:
    """The inference service's view of the tables: are they the active ones, did the self-check pass."""
    status = await services(request).inference.icd_status()
    if status is None:
        return {"reachable": False, "in_sync": False, "can_enable": False, "status": None}
    in_sync = active_manifest is not None and status.get("manifest_sha256") == active_manifest
    return {
        "reachable": True,
        "in_sync": in_sync,
        "can_enable": bool(in_sync and status.get("can_enable")),
        "status": status,
    }


async def require_can_enable(request: Request) -> None:
    """``icd.enabled`` may be switched on only with the active tables loaded and their self-check passed."""
    settings = services(request).settings
    async with tx(request) as db:
        listed = await icd_admin.view(db, settings)
    if not (await _inference(request, listed["active_manifest_sha256"]))["can_enable"]:
        raise SafeError(
            "icd_not_ready",
            "ICD önerileri açılamıyor: etkin tablolar yüklenmiş ve öz denetim geçmiş olmalı (ICD sayfası).",
            status_code=409,
        )


@router.get("")
async def icd_read(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    settings = services(request).settings
    async with tx(request) as db:
        listed = await icd_admin.view(db, settings)
        snap = await settings_store.snapshot(db)
    response.headers["Cache-Control"] = "no-store"
    return {
        **listed,
        "enabled": bool(snap.values[icd_admin.ENABLED_KEY]),
        "settings_version": snap.version,
        "inference": await _inference(request, listed["active_manifest_sha256"]),
        "limits": {
            "upload_bytes": settings.icd_upload_max_bytes,
            "rows": icd_import.MAX_ROWS,
            "versions": icd_admin.MAX_VERSIONS,
        },
        "supplier_roles": list(icd_import.SUPPLIER_ROLES),
        "encodings": list(ENCODINGS),
        "columns": {kind: list(names) for kind, names in COLUMNS.items()},
        "who": {
            "citation": icd_import.WHO_CITATION,
            "licence_url": icd_import.WHO_LICENCE_URL,
            "map_url": icd_import.WHO_FILES["map"]["url"],
            "map_sha256": icd_import.WHO_FILES["map"]["sha256"],
        },
    }


@router.post("/icd10", status_code=201)
async def icd10_upload(request: Request) -> dict[str, Any]:
    return await _import(request, "icd10")


@router.post("/icd11", status_code=201)
async def icd11_upload(request: Request) -> dict[str, Any]:
    return await _import(request, "icd11")


@router.post("/map", status_code=201)
async def map_upload(request: Request) -> dict[str, Any]:
    return await _import(request, "map")


@router.post("/map/fetch", status_code=201)
async def map_fetch(body: BaseBody, request: Request) -> dict[str, Any]:
    """Download WHO's map from its official address; refused when its sha256 is not the reviewed one."""
    who = await admin_principal(request, *WRITERS)

    telemetry = services(request).telemetry

    def read() -> Part:
        with telemetry.timed("who_map", "GET /mapping.zip"):
            data = icd_import.fetch("map")
        return icd_import.map_part(data, "mapping.zip", statement=icd_import.who_map_statement())

    return await _build(request, who, "map", body.base, read)


@router.post("/versions/{version}/activate")
async def version_activate(version: str, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *WRITERS)
    async with tx(request) as db:
        return await icd_admin.activate(db, services(request).settings, who, version)


@router.post("/rollback")
async def version_rollback(request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *WRITERS)
    async with tx(request) as db:
        return await icd_admin.rollback(db, services(request).settings, who)


@router.delete("/versions/{version}", status_code=204)
async def version_delete(version: str, request: Request) -> Response:
    who = await admin_principal(request, *WRITERS)
    async with tx(request) as db:
        await icd_admin.delete(db, services(request).settings, who, version)
    return Response(status_code=204)


@router.post("/self-check")
async def self_check(request: Request) -> dict[str, Any]:
    """One council on a made-up case against the active tables and the model; no patient data."""
    who = await admin_principal(request, *WRITERS)
    svc = services(request)
    result = await svc.inference.icd_self_check()
    if result is None:
        raise SafeError(
            "inference_unreachable",
            "Çıkarım servisine ulaşılamadı. Öz denetim çalıştırılamadı.",
            status_code=502,
            retryable=True,
        )
    async with tx(request) as db:
        listed = await icd_admin.view(db, svc.settings)
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="icd.self_check",
            target_type=icd_admin.TARGET,
            target_id=str(listed["active"] or "none"),
            details={
                "state": str(result.get("state")),
                "code": result.get("code"),
                "assertion": who.assertion(),
            },
        )
    return {
        "self_check": {"state": result.get("state"), "code": result.get("code")},
        "inference": await _inference(request, listed["active_manifest_sha256"]),
    }
