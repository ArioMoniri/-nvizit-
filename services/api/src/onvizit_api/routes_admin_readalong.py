"""The admin panel's Araştırma page: the research reading data (research_readalong.py, migration 0033).

Aggregates per spoken line (average reading time, replays, "from here" taps, drop-off, scrolling ahead, the
timing sources) and a CSV export of every reading, for ``platform_operator`` only, like the rest of the
research page. Rows carry the random research id and the day only; each read and export is audited.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from onvizit_api import audit, research_readalong
from onvizit_api.deps import admin_principal, tx
from onvizit_api.routes_admin_research import READERS, _retention

router = APIRouter(prefix="/admin/v1/research", tags=["admin"])


async def _audit(db: Any, who: Any, action: str, **details: Any) -> None:
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=action,
        target_type="research_readalong",
        target_id="all",
        details={"roles": sorted(who.roles), **details},
    )


@router.get("/readalong")
async def readalong_summary(request: Request, response: Response) -> dict[str, Any]:
    """Per line and in total; audited."""
    who = await admin_principal(request, *READERS)
    days = await _retention(request)
    async with tx(request) as db:
        body = await research_readalong.summary(db)
        await _audit(db, who, "research.readalong_viewed", lines=len(body["lines"]))
    response.headers["Cache-Control"] = "no-store"
    return {**body, "retention_days": days}


@router.get("/readalong.csv")
async def readalong_csv(request: Request) -> Response:
    """Every reading, one row each (``readalong.csv``); audited with the research ids it carried."""
    who = await admin_principal(request, *READERS)
    async with tx(request) as db:
        found = await research_readalong.rows(db)
        await _audit(
            db,
            who,
            "research.readalong_exported",
            rows=len(found),
            research_ids=research_readalong.research_ids(found),
        )
    return Response(
        research_readalong.to_csv(found).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="readalong.csv"', "Cache-Control": "no-store"},
    )
