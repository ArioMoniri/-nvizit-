"""The admin panel's global search (``/admin/v1/search``, owner request 13; :mod:`onvizit_api.search`).

Every signed-in admin may search; each source answers only to the roles that may open it
(:mod:`onvizit_api.search_sources`). ``POST /admin/v1/search`` with ``{q, type, department, from, to,
severity, completion}`` answers grouped results with counts; ``GET /admin/v1/search/facets`` the result types
this account may see and the departments to filter by. A search that reads pre-visit rows or traces is audited
(``data_access.v1``). The query travels in the body of a ``POST`` (with the panel's origin and CSRF value), so
it is never part of an address a proxy, a log or the browser's history could keep. Nothing is cached.
"""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from onvizit_api import search
from onvizit_api import search_sources as reg
from onvizit_api.deps import admin_principal, services, tx

router = APIRouter(prefix="/admin/v1/search", tags=["admin"])


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


class SearchBody(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    q: str = Field(default="", max_length=search.MAX_QUERY)
    type: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=64)
    date_from: str | None = Field(default=None, alias="from", max_length=10)
    date_to: str | None = Field(default=None, alias="to", max_length=10)
    severity: str | None = Field(default=None, max_length=16)
    completion: str | None = Field(default=None, max_length=16)


@router.post("")
async def search_all(body: SearchBody, request: Request, response: Response) -> dict[str, Any]:
    started = time.perf_counter()
    who = await admin_principal(request)
    try:
        chosen = search.filters(
            types=body.type,
            department=body.department,
            date_from=body.date_from,
            date_to=body.date_to,
            severity=body.severity,
            completion=body.completion,
        )
    except search.BadFilter as exc:
        raise SafeError(
            "invalid_filter", "Geçersiz süzgeç.", status_code=422, ids={"filter": exc.name}
        ) from None
    async with tx(request) as db:
        found = await search.run(db, who, body.q, chosen)
    _no_store(response)
    response.headers["Server-Timing"] = f"search;dur={(time.perf_counter() - started) * 1000:.1f}"
    return found


@router.get("/facets")
async def facets(request: Request, response: Response) -> dict[str, Any]:
    who = await admin_principal(request)
    roles = frozenset(who.roles)
    svc = services(request)
    departments: list[dict[str, str]] = []
    catalogue = svc.catalogue
    if catalogue is not None and catalogue.enabled:
        departments = [{"code": d.code, "name": d.name_tr} for d in catalogue.registry.departments()]
    else:
        async with tx(request) as db:
            rows = await db.execute(text("SELECT DISTINCT department FROM department_form_routes ORDER BY 1"))
            departments = [{"code": code, "name": code} for code in rows.scalars()]
    _no_store(response)
    return {
        "sources": [s.id for s in reg.SOURCES if reg.visible(s, roles)],
        "patient_sources": [s.id for s in reg.allowed(roles) if s.patient_data],
        "departments": departments,
        "severities": list(search.SEVERITIES),
        "completions": list(search.COMPLETIONS),
    }
