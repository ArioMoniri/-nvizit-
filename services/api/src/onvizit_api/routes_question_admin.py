"""``/admin/v1/catalogue``: question management (the tree, structure revisions, alerts).

Mounted only in the on-prem profile, beside the question catalogue, with the same session, origin and CSRF
checks. Reading is open to every signed-in admin; writing a draft needs ``content_author`` or
``platform_operator``, signing and rolling back ``clinical_approver`` (:mod:`onvizit_api.question_admin`).
Answers carry signed and approved wording, ids, hashes and counts: never anything from a patient.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from onvizit_api import catalogue as cat
from onvizit_api import clip_kit, media
from onvizit_api import question_admin as qa
from onvizit_api.catalogue import Catalogue
from onvizit_api.deps import admin_principal, services, tx

router = APIRouter(prefix="/admin/v1/catalogue", tags=["admin"])

Sha = Field(pattern=r"^[0-9a-f]{64}$")


class StructureBody(BaseModel):
    changes: dict[str, Any]


class ClipRequestBody(BaseModel):
    # ``department/language/key`` of the lines to ask for; none: every outdated line.
    lines: list[str] | None = Field(default=None, max_length=clip_kit.MAX_LINES)


class SignBody(BaseModel):
    # Hash of the change set the clinician was shown (``revision_sha256`` of the draft).
    revision_sha256: str = Sha


def _catalogue(request: Request) -> Catalogue:
    found = services(request).catalogue
    if found is None:
        raise cat.unavailable()
    found.require()
    return found


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/departments/{department}/tree")
async def tree(
    department: str,
    request: Request,
    response: Response,
    language: str = "tr",
    q: str = Query(default="", max_length=120),
) -> dict[str, Any]:
    await admin_principal(request)
    catalogue = _catalogue(request)
    packs_dir = services(request).settings.packs_dir
    async with tx(request) as db:
        view = await qa.tree_view(db, catalogue, packs_dir, department, language, search=q)
    _no_store(response)
    return view


@router.get("/departments/{department}/structure")
async def structure(department: str, request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        view = await qa.structure_view(db, catalogue, department)
    _no_store(response)
    return view


@router.put("/departments/{department}/structure/draft")
async def structure_draft(department: str, body: StructureBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *cat.EDIT_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        draft = await qa.save_structure_draft(db, catalogue, who, department=department, changes=body.changes)
        view = await qa.structure_view(db, catalogue, department)
    return {"id": str(draft.id), "revision_sha256": draft.revision_sha256, "structure": view}


@router.delete("/departments/{department}/structure/draft", status_code=204)
async def structure_draft_discard(department: str, request: Request) -> Response:
    who = await admin_principal(request, *cat.EDIT_ROLES, *cat.APPROVE_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        await qa.discard_structure_draft(db, catalogue, who, department)
    return Response(status_code=204)


@router.post("/departments/{department}/structure/sign")
async def structure_sign(department: str, body: SignBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *cat.APPROVE_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        row = await qa.sign_structure(
            db,
            catalogue,
            who,
            department,
            revision_sha256_seen=body.revision_sha256,
            two_person=services(request).settings.two_person_required,
        )
        return {"signoff_id": row.id, "approved_sha256": row.approved_sha256, "pack_hash": row.pack_hash}


@router.post("/departments/{department}/structure/rollback")
async def structure_rollback(department: str, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *cat.APPROVE_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        row = await qa.rollback_structure(db, catalogue, who, department)
        return {"signoff_id": row.id, "approved_sha256": row.approved_sha256, "pack_hash": row.pack_hash}


@router.get("/alerts")
async def alerts(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        view = await qa.alerts_view(db, catalogue)
    _no_store(response)
    return view


# --- clip kits (P3) -------------------------------------------------------------------------------------


@router.get("/clips")
async def clips(request: Request, response: Response) -> dict[str, Any]:
    """The lines whose clip in Viva's voice is not current, and the kits exported and imported."""
    await admin_principal(request)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        lines = await qa.outdated_lines(db, catalogue)
        kits = await clip_kit.kits_view(db)
    _no_store(response)
    return {
        "outdated": lines,
        "count": len(lines),
        "kits": kits,
        "voice": clip_kit.voice_settings(catalogue.manifest),
    }


@router.post("/clips/request")
async def clip_request(body: ClipRequestBody, request: Request) -> Response:
    """The clip request as a file to carry to a connected machine (no patient data)."""
    who = await admin_principal(request, *media.MEDIA_ROLES)
    catalogue = _catalogue(request)
    async with tx(request) as db:
        found = await clip_kit.build_request(db, catalogue, who, only=body.lines)
    name = f"klip-talebi-{found['request_id'][:8]}.json"
    return Response(
        clip_kit.canonical_bytes(found),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )


@router.post("/clips/delta")
async def clip_delta(body: dict[str, Any], request: Request) -> dict[str, Any]:
    """Import a media delta rendered from a clip request: hashes checked, clips stored, lines current."""
    who = await admin_principal(request, *media.MEDIA_ROLES)
    catalogue = _catalogue(request)
    runner = services(request).media
    if runner is None:
        raise cat.unavailable()
    async with tx(request) as db:
        return await clip_kit.import_delta(db, catalogue, runner.backend, who, body)
