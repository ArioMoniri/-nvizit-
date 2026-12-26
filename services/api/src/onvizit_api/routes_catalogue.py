"""``/admin/v1/catalogue``: the question catalogue of the admin panel (owner decision 72, RB-45).

Mounted only in the on-prem profile, beside the other admin routes, with the same session, origin and
CSRF checks. Reading is open to every signed-in admin. Writing a draft, approving, rolling back, asking a
quote and confirming a regeneration each need their role (:mod:`onvizit_api.catalogue`,
:mod:`onvizit_api.media`). Answers carry signed and approved wording, ids, hashes and counts: never a key
and nothing from a patient.
"""

from __future__ import annotations

import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from onvizit_api import catalogue as cat
from onvizit_api import media, settings_store
from onvizit_api.catalogue import Catalogue
from onvizit_api.deps import admin_principal, services, tx
from onvizit_api.models import MediaJob

router = APIRouter(prefix="/admin/v1/catalogue", tags=["admin"])

Sha = Field(pattern=r"^[0-9a-f]{64}$")
Ident = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
Language = Field(pattern=r"^[a-z]{2,3}$")
TextKey = Field(min_length=1, max_length=160)
_SHA = re.compile(r"^[0-9a-f]{64}$")


class DraftBody(BaseModel):
    department: str = Ident
    language: str = Language
    key: str = TextKey
    text: str = Field(min_length=1, max_length=600)
    # Hash of the signed text the editor was shown.
    base_sha256: str = Sha


class ApproveBody(BaseModel):
    # Hash of the draft text the approver read.
    text_sha256: str = Sha
    # The red-flag warning of the sign step was read (needed for a red-flag question's wording).
    red_flag_acknowledged: bool = False


class RollbackBody(BaseModel):
    department: str = Ident
    language: str = Language
    key: str = TextKey


class FollowupBody(BaseModel):
    department: str = Ident
    item_id: str = Ident
    allowed: bool


class QuoteBody(BaseModel):
    kind: Literal["voice", "video"]
    # None: every department (only with ``upgrade``, owner decision 110).
    department: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    language: str = Language
    keys: list[str] | None = Field(default=None, min_length=1, max_length=media.MAX_ITEMS)
    stale_only: bool = False
    upgrade: bool = False


class ConfirmBody(BaseModel):
    confirm_token: str = Field(min_length=16, max_length=128)


def _catalogue(request: Request) -> Catalogue:
    found = services(request).catalogue
    if found is None:
        raise cat.unavailable()
    found.require()
    return found


def _runner(request: Request) -> media.MediaRunner:
    runner = services(request).media
    if runner is None:
        raise cat.unavailable()
    return runner


def _paid_allowed(request: Request) -> bool:
    """Paid cloud generation exists in the cloud profile only; the pod refuses it (on-site P0)."""
    return services(request).settings.paid_media_allowed


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# --- reading ----------------------------------------------------------------------------------------------


@router.get("/departments")
async def departments(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        rows = await cat.departments_view(db, catalogue)
    _no_store(response)
    return {"departments": rows, "languages": catalogue.languages(), "filters": list(cat.FILTERS)}


@router.get("/departments/{department}/questions")
async def questions(
    department: str,
    request: Request,
    response: Response,
    language: str = "tr",
    q: str = Query(default="", max_length=120),
    only: Literal["stale_media", "drafts_pending", "no_video", "no_voice", "red_flag"] | None = None,
) -> dict[str, Any]:
    await admin_principal(request)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        values = (await settings_store.snapshot(db)).values
        view = await cat.department_view(db, catalogue, values, department, language, search=q, only=only)
    _no_store(response)
    return view


@router.get("/departments/{department}/questions/{item_id}")
async def question(
    department: str, item_id: str, request: Request, response: Response, language: str = "tr"
) -> dict[str, Any]:
    await admin_principal(request)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        values = (await settings_store.snapshot(db)).values
        view = await cat.item_view(db, catalogue, values, department, item_id, language)
    _no_store(response)
    return view


# --- drafts, approval, rollback ---------------------------------------------------------------------------


@router.put("/drafts")
async def draft_save(body: DraftBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *cat.EDIT_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        draft = await cat.save_draft(
            db,
            catalogue,
            who,
            department=body.department,
            language=body.language,
            key=body.key,
            text=body.text,
            base_sha256=body.base_sha256,
        )
        return {"id": str(draft.id), "text_sha256": draft.text_sha256, "status": "draft"}


@router.delete("/drafts/{draft_id}", status_code=204)
async def draft_discard(draft_id: uuid.UUID, request: Request) -> Response:
    who = await admin_principal(request, *cat.EDIT_ROLES, *cat.APPROVE_ROLES)
    _catalogue(request)
    async with tx(request) as db:
        await cat.discard_draft(db, who, draft_id)
    return Response(status_code=204)


@router.post("/drafts/{draft_id}/approve")
async def draft_approve(draft_id: uuid.UUID, body: ApproveBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *cat.APPROVE_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        row = await cat.approve(
            db,
            catalogue,
            who,
            draft_id,
            text_sha256_seen=body.text_sha256,
            two_person=services(request).settings.two_person_required,
            red_flag_acknowledged=body.red_flag_acknowledged,
        )
        return {"signoff_id": row.id, "text_sha256": row.text_sha256, "clip_sha256": row.clip_sha256}


@router.post("/rollback")
async def text_rollback(body: RollbackBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *cat.APPROVE_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        row = await cat.rollback(
            db, catalogue, who, department=body.department, language=body.language, key=body.key
        )
        return {"signoff_id": row.id, "signed_text_sha256": row.signed_text_sha256}


@router.put("/followups")
async def followup_switch(body: FollowupBody, request: Request) -> dict[str, Any]:
    """The per-question "allow live follow-ups" switch, stored in the setting ``followup.blocked_items``
    (one audit row and one history row, as every setting change)."""
    who = await admin_principal(request, *cat.SWITCH_ROLES)
    catalogue = _catalogue(request)
    pack = catalogue.pack(body.department)
    if body.item_id not in pack.items or pack.is_derived(body.item_id):
        raise cat.not_found("unknown_item", "Bu bölümde böyle bir soru yok.")
    async with tx(request) as db:
        snap = await settings_store.snapshot(db)
        value = cat.blocked_items(snap.values, body.department, body.item_id, body.allowed)
        await settings_store.put(db, cat.FOLLOWUP_BLOCK_KEY, value, expected_version=snap.version, actor=who)
    return {"department": body.department, "item_id": body.item_id, "allowed": body.allowed}


# --- media ------------------------------------------------------------------------------------------------


@router.get("/media/providers")
async def media_providers(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    runner = _runner(request)
    async with tx(request) as db:
        values = (await settings_store.snapshot(db)).values
        view = await media.providers_view(db, runner.backend, values)
    _no_store(response)
    return view


@router.get("/media/missing")
async def media_missing(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    catalogue = _catalogue(request)
    runner = services(request).media
    async with tx(request) as db:
        values = (await settings_store.snapshot(db)).values
        out = await media.missing_videos(
            db, catalogue, runner.backend if runner is not None else None, values
        )
    _no_store(response)
    return out


@router.get("/media/failed")
async def media_failed(request: Request, response: Response) -> dict[str, Any]:
    """Lines whose last render failed and that are still without media, to render again from the panel."""
    await admin_principal(request)
    _catalogue(request)
    async with tx(request) as db:
        out = await media.failed_lines(db)
    _no_store(response)
    return out


@router.post("/media/quote")
async def media_quote(body: QuoteBody, request: Request, response: Response) -> dict[str, Any]:
    who = await admin_principal(request, *media.MEDIA_ROLES)
    catalogue, runner = _catalogue(request), _runner(request)
    async with tx(request) as db:
        values = (await settings_store.snapshot(db)).values
        out = await media.quote(
            db,
            catalogue,
            runner.backend,
            values,
            who,
            kind=body.kind,
            department=body.department,
            language=body.language,
            keys=body.keys,
            stale_only=body.stale_only,
            upgrade=body.upgrade,
            paid_allowed=_paid_allowed(request),
        )
    _no_store(response)
    return out


@router.post("/media/regenerate", status_code=202)
async def media_regenerate(body: ConfirmBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *media.MEDIA_ROLES)
    runner = _runner(request)
    _catalogue(request)
    async with tx(request) as db:
        values = (await settings_store.snapshot(db)).values
        job = await media.confirm(
            db, runner.backend, values, who, body.confirm_token, paid_allowed=_paid_allowed(request)
        )
        view = media.job_view(job)
    runner.start(job.id)  # after the commit: the job row is there when the task reads it
    return view


@router.get("/media/jobs")
async def media_jobs(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    async with tx(request) as db:
        jobs = await media.recent_jobs(db)
    _no_store(response)
    return {"jobs": jobs}


@router.get("/media/jobs/{job_id}")
async def media_job(job_id: uuid.UUID, request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    async with tx(request) as db:
        job = await db.get(MediaJob, job_id)
        if job is None:
            raise cat.not_found("unknown_job", "İş bulunamadı.")
        view = media.job_view(job)
    _no_store(response)
    return view


@router.get("/media/file/{kind}/{clip_sha256}")
async def media_file(kind: Literal["voice", "video"], clip_sha256: str, request: Request) -> Response:
    """The clip or video of a wording, for the panel's player. Signed or approved wording only."""
    await admin_principal(request)
    runner = _runner(request)
    found = await runner.backend.fetch(kind, clip_sha256) if _SHA.match(clip_sha256) else None
    if found is None:
        raise cat.not_found("no_media", "Bu metin için kayıt yok.")
    data, mime = found
    return Response(data, media_type=mime, headers={"Cache-Control": "private, no-store"})
