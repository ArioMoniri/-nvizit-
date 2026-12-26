"""The admin panel's "Hata kaynağı" (where it broke): error groups by origin step and one trace's waterfall.

``platform_operator`` only. Spans hold closed tokens and numbers (:mod:`onvizit_api.step_spans`): no session
id, no patient text, so nothing here is audited as a data access. ``GET /admin/v1/steps/groups`` lists the
error groups of the last ``days`` days (origin step, failing check, error class, count, first and last seen,
a per-day timeline and an example trace); ``GET /admin/v1/steps/traces/{trace_id}`` explains one trace: its
origin, first failing check, the step chain and the waterfall of every kept span.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError, origin, steps, verifiers

from onvizit_api import step_spans
from onvizit_api.deps import admin_principal, tx

router = APIRouter(prefix="/admin/v1/steps", tags=["admin"])

READERS = ("platform_operator",)
DAYS_DEFAULT, DAYS_MAX = 7, 14
_TRACE_ID = re.compile(r"^[0-9a-f]{32}$")


@router.get("/groups")
async def step_groups(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request, *READERS)
    try:
        days = min(DAYS_MAX, max(1, int(request.query_params.get("days", str(DAYS_DEFAULT)))))
    except ValueError:
        raise SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422) from None
    since = datetime.now(UTC) - timedelta(days=days)
    async with tx(request) as db:
        groups = await step_spans.groups(db, since)
    response.headers["Cache-Control"] = "no-store"
    return {
        "days": days,
        "groups": groups,
        "steps": {k: steps.label_of(k) for k in steps.STEPS},
        "checks": dict(verifiers.CHECKS),
        "retention_days": step_spans.RETENTION.days,
    }


@router.get("/traces/{trace_id}")
async def step_trace(trace_id: str, request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request, *READERS)
    if not _TRACE_ID.match(trace_id):
        raise SafeError("not_found", "Bulunamadı.", status_code=404)
    async with tx(request) as db:
        spans = await step_spans.trace_spans(db, trace_id)
    if not spans:
        raise SafeError("not_found", "Bulunamadı.", status_code=404)
    response.headers["Cache-Control"] = "no-store"
    return origin.explain(trace_id, spans).as_dict()
