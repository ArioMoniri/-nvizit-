"""``/admin/v1/sql``: the admin panel's read-only SQL explorer (:mod:`onvizit_api.sql_explorer`).

Mounted only in the on-prem profile, with the admin session, origin and CSRF checks of every admin route.
``platform_operator`` and ``auditor`` only. ``POST /query`` runs one read statement over the masked views and
answers with its rows (at most the row limit); a refused, failed or timed-out query answers 422 with the
reason. Every query is audited before its rows leave the api.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from onvizit_api import sql_explorer as sx
from onvizit_api import sql_gate
from onvizit_api.deps import admin_principal, services, tx

router = APIRouter(prefix="/admin/v1/sql", tags=["admin"])


class QueryBody(BaseModel):
    sql: str = Field(max_length=sql_gate.MAX_SQL_CHARS + 1000)
    #: Fewer rows than the pod's limit; never more.
    limit: int | None = Field(default=None, ge=1)


class SavedBody(BaseModel):
    name: str = Field(max_length=400)
    sql: str = Field(max_length=sql_gate.MAX_SQL_CHARS + 1000)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


@router.get("/schema")
async def schema(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request, *sx.READERS)
    svc = services(request)
    found = await sx.schema(svc.explorer_engine, svc.settings.sql_explorer_timeout_s)
    _no_store(response)
    return {
        **found,
        "row_limit": svc.settings.sql_explorer_row_limit,
        "timeout_s": svc.settings.sql_explorer_timeout_s,
        "functions": sorted(sql_gate.ALLOWED_FUNCTIONS),
    }


@router.post("/query")
async def query(body: QueryBody, request: Request) -> JSONResponse:
    who = await admin_principal(request, *sx.READERS)
    svc = services(request)
    cap = svc.settings.sql_explorer_row_limit
    limit = min(body.limit or cap, cap)
    outcome = await sx.execute(
        svc.explorer_engine, body.sql, limit=limit, timeout_s=svc.settings.sql_explorer_timeout_s
    )
    # The audit row first: without it, no row leaves the api.
    async with tx(request) as db:
        row = await sx.record(db, who, body.sql, outcome, limit)
    payload = {**outcome.body(limit), "audit_id": row.id}
    status = 200 if outcome.status == "ok" else 422
    return JSONResponse(payload, status_code=status, headers={"Cache-Control": "no-store"})


@router.get("/history")
async def history(request: Request, response: Response, limit: int = 50) -> dict[str, Any]:
    who = await admin_principal(request, *sx.READERS)
    async with tx(request) as db:
        items = await sx.history(db, who, limit)
    _no_store(response)
    return {"items": items}


@router.get("/saved")
async def saved_list(request: Request, response: Response) -> dict[str, Any]:
    who = await admin_principal(request, *sx.READERS)
    async with tx(request) as db:
        items = await sx.saved_list(db, who)
    _no_store(response)
    return {"items": items}


@router.post("/saved", status_code=201)
async def saved_create(body: SavedBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *sx.READERS)
    async with tx(request) as db:
        return await sx.saved_create(db, who, body.name, body.sql)


@router.put("/saved/{saved_id}")
async def saved_update(saved_id: str, body: SavedBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *sx.READERS)
    async with tx(request) as db:
        return await sx.saved_update(db, who, saved_id, body.name, body.sql)


@router.delete("/saved/{saved_id}", status_code=204)
async def saved_delete(saved_id: str, request: Request) -> Response:
    who = await admin_principal(request, *sx.READERS)
    async with tx(request) as db:
        await sx.saved_delete(db, who, saved_id)
    return Response(status_code=204)
