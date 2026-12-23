"""Issue 396: the admin panel's "Test ve kabul" page: the acceptance and drill runs (:mod:`acceptance_runs`,
written by ``onvizitctl`` through the admin tool, never over HTTP) and the enrolled kiosks, of which an
operator marks the test devices. Reading: the operator and the auditor; marking: the operator, audited.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from pydantic import BaseModel

from onvizit_api import acceptance_runs, audit
from onvizit_api.deps import admin_principal, tx

router = APIRouter(prefix="/admin/v1/testing", tags=["admin"])
READERS = ("platform_operator", "auditor")
EDITORS = ("platform_operator",)


class TestMark(BaseModel):
    test: bool


@router.get("")
async def testing_view(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request, *READERS)
    async with tx(request) as db:
        runs = await acceptance_runs.recent(db)
        devices = await acceptance_runs.devices(db)
    response.headers["Cache-Control"] = "no-store"
    return {"runs": runs, "devices": devices}


@router.put("/devices/{device_id}")
async def testing_mark(device_id: str, body: TestMark, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *EDITORS)
    async with tx(request) as db:
        device = await acceptance_runs.mark_test(db, device_id, body.test)
        if device is None:
            raise SafeError("not_found", "Cihaz bulunamadı.", status_code=404)
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="booth_device.test_marked" if body.test else "booth_device.test_cleared",
            target_type="booth_device",
            target_id=str(device.id),
            details={"roles": sorted(who.roles), "label": device.label},
        )
        return acceptance_runs.device_view(device)
