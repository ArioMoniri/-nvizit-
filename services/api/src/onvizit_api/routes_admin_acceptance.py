"""The admin panel's acceptance test patients (owner decision 99; :mod:`onvizit_api.acceptance_patients`).

``platform_operator`` only. Every change is audited with the label and the fields changed, never the T.C.
number; answers show its last four digits only. ``GET`` lists, ``POST`` creates, ``PUT /{id}`` changes,
``DELETE /{id}`` removes one (its pre-visit rows stay, marked as test), ``POST /{id}/reveal`` answers the
whole number of one test identity for the operator who pressed "Göster" (audited, never cached).
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response

from onvizit_api import acceptance_patients as ap
from onvizit_api import audit
from onvizit_api.deps import admin_principal, tx
from onvizit_api.models import AcceptancePatient

router = APIRouter(prefix="/admin/v1/acceptance-patients", tags=["admin"])

EDITORS = ("platform_operator",)


async def _audit(db: Any, who: Any, action: str, row: AcceptancePatient, fields: list[str]) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=action,
        target_type="acceptance_patient",
        target_id=str(row.id),
        details={"roles": sorted(who.roles), "label": row.label, "fields": sorted(fields)},
    )


@router.get("")
async def acceptance_list(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request, *EDITORS)
    async with tx(request) as db:
        items = [ap.view(r) for r in await ap.list_all(db)]
    response.headers["Cache-Control"] = "no-store"
    return {"items": items, "max": ap.MAX_PATIENTS}


@router.post("", status_code=201)
async def acceptance_create(request: Request, body: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    who = await admin_principal(request, *EDITORS)
    fields = ap.clean(body)
    async with tx(request) as db:
        row = await ap.create(db, fields, who.sub)
        await _audit(db, who, "acceptance_patient.created", row, list(fields))
        return ap.view(row)


@router.put("/{patient_id}")
async def acceptance_update(
    patient_id: str, request: Request, body: Annotated[dict[str, Any], Body()]
) -> dict[str, Any]:
    who = await admin_principal(request, *EDITORS)
    fields = ap.clean(body, partial=True)
    async with tx(request) as db:
        row = await ap.get(db, patient_id)
        await ap.update(db, row, fields, who.sub)
        await _audit(db, who, "acceptance_patient.updated", row, list(fields))
        return ap.view(row)


@router.post("/{patient_id}/reveal")
async def acceptance_reveal(patient_id: str, request: Request, response: Response) -> dict[str, Any]:
    """The whole T.C. number of one test identity, shown on click (on-site spec 7983156093 A). Every reveal is
    an audit row with the label, never the number."""
    who = await admin_principal(request, *EDITORS)
    async with tx(request) as db:
        row = await ap.get(db, patient_id)
        await _audit(db, who, "acceptance_patient.revealed", row, ["tc"])
        tc = row.tc
    response.headers["Cache-Control"] = "no-store"
    return {"id": patient_id, "tc": tc}


@router.delete("/{patient_id}", status_code=204)
async def acceptance_delete(patient_id: str, request: Request) -> Response:
    who = await admin_principal(request, *EDITORS)
    async with tx(request) as db:
        row = await ap.get(db, patient_id)
        await _audit(db, who, "acceptance_patient.deleted", row, [])
        await db.delete(row)
    return Response(status_code=204)
