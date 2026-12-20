"""RB-40: the admin panel's read-only "Model değerlendirmesi" table (:mod:`onvizit_api.eval_runs`).

Every signed-in admin may read it, like the endpoint telemetry; it is written only by ``onvizitctl eval``
through the admin tool, never over HTTP.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from onvizit_api import eval_runs
from onvizit_api.deps import admin_principal, tx

router = APIRouter(prefix="/admin/v1/eval-runs", tags=["admin"])


@router.get("")
async def eval_runs_latest(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request)
    async with tx(request) as db:
        runs = await eval_runs.latest(db)
    response.headers["Cache-Control"] = "no-store"
    return {"lanes": list(eval_runs.LANES), "runs": runs}
