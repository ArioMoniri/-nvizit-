"""Booth errors: the booth's own report, and the admin panel's "Kiosk hataları" page (kiosk_errors).

* ``POST /api/v1/booth/errors``: the booth reports an error no server answer carried (``network``,
  ``client``) and gets its reference code. Ids and codes only; a path is stored as a template. A voice
  stall (``client`` with a code in ``kiosk_errors.VOICE_STALLS``) is counted and logged as well.
* ``GET /admin/v1/kiosk-errors``: the list, newest first; search by reference code, filters by class and
  kiosk, a time window. With the counts per class and the rate-limit hits per kiosk. Every signed-in admin.
* ``GET /admin/v1/kiosk-errors/summary``: today's count (the menu badge) and the figures for Genel bakış.
* ``POST /admin/v1/kiosk-errors/reset-limit``: "Bu kiosk için sınırı sıfırla": ``platform_operator``
  only, audited with who and when; clears that kiosk's lookup counter. The limits stay as they are.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Request, Response, status
from onvizit_obs import SafeError
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from onvizit_api import audit, kiosk_errors
from onvizit_api.booth_lookup import LookupLimits, RateLimiter, lookup_limits
from onvizit_api.canonical import iso, utcnow
from onvizit_api.deps import admin_principal, kiosk_id, services, tx
from onvizit_api.metrics import BOOTH_VOICE_STALLS
from onvizit_api.models import KioskError

logger = logging.getLogger("onvizit.kiosk_errors")
booth_router = APIRouter(prefix="/api/v1/booth", tags=["booth"])
router = APIRouter(prefix="/admin/v1/kiosk-errors", tags=["admin"])

RESETTERS = ("platform_operator",)
ACTION_RESET = "kiosk.lookup_limit_reset"
PAGE_DEFAULT, PAGE_MAX = 50, 200
WINDOWS = {
    "1h": dt.timedelta(hours=1),
    "24h": dt.timedelta(days=1),
    "7d": dt.timedelta(days=7),
    "30d": dt.timedelta(days=30),
}
_KIOSK = re.compile(r"^(device|addr):[A-Za-z0-9.:%_-]{1,120}$")
#: The booth's own reports are limited per kiosk, so a broken booth cannot fill the table.
REPORT_LIMITS = LookupLimits(ticket_ttl_s=0, per_kiosk_per_min=20, per_kiosk_per_hour=200, global_per_min=600)
_reports = RateLimiter()


class BoothErrorReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    error_class: Literal["network", "client"]
    endpoint: str = Field(min_length=1, max_length=512)
    method: Literal["GET", "POST", "PUT", "DELETE", "PATCH"] = "GET"
    code: str = Field(default="other", pattern=r"^[a-z0-9_]{1,64}$")
    status: int = Field(default=0, ge=0, le=599)


@booth_router.post("/errors", status_code=status.HTTP_201_CREATED)
async def report_booth_error(body: BoothErrorReport, request: Request) -> dict[str, str]:
    kiosk = kiosk_id(request)
    if _reports.acquire(kiosk, utcnow().timestamp(), REPORT_LIMITS) is not None:
        raise SafeError("rate_limited", "Çok fazla istek. Lütfen biraz bekleyin.", status_code=429)
    reference = await kiosk_errors.record(
        services(request).sessionmaker,
        kiosk=kiosk,
        error_class=body.error_class,
        endpoint=kiosk_errors.template(body.endpoint),
        method=body.method,
        code=body.code,
        status=body.status,
        correlation=kiosk_errors.correlation_id(request),
        source="booth",
    )
    if body.error_class == "client" and body.code in kiosk_errors.VOICE_STALLS:
        BOOTH_VOICE_STALLS.labels(reason=body.code).inc()
        logger.warning("booth_voice_stall code=%s reference=%s", body.code, reference)
    return {"reference": reference}


def _bad() -> SafeError:
    return SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422)


def _since(q: Any, now: dt.datetime) -> dt.datetime:
    window = q.get("window", "24h")
    if window not in WINDOWS:
        raise _bad()
    return now - WINDOWS[window]


def _filters(q: Any, now: dt.datetime) -> list[Any]:
    where: list[Any] = [KioskError.at >= _since(q, now)]
    if q.get("class"):
        if q["class"] not in kiosk_errors.CLASSES:
            raise _bad()
        where.append(KioskError.error_class == q["class"])
    if q.get("kiosk"):
        where.append(KioskError.kiosk == str(q["kiosk"])[:128])
    if q.get("q"):
        wanted = kiosk_errors.normalise_reference(str(q["q"])[:16])
        if not wanted:
            raise _bad()
        if len(wanted) == 4:
            where.append(KioskError.reference == f"B-{wanted}")
        else:
            where.append(func.substr(KioskError.reference, 3).contains(wanted, autoescape=True))
    return where


def _view(r: KioskError) -> dict[str, Any]:
    return {
        "id": r.id,
        "reference": r.reference,
        "at": iso(r.at),
        "kiosk": r.kiosk,
        "kiosk_label": r.kiosk_label,
        "error_class": r.error_class,
        "endpoint": r.endpoint,
        "method": r.method,
        "code": r.code,
        "status": r.status,
        "correlation_id": r.correlation_id,
        "source": r.source,
    }


@router.get("")
async def kiosk_error_list(request: Request, response: Response) -> dict[str, Any]:
    """Errors newest first, the counts per class over the same filters, the kiosks seen in the window
    (for the kiosk filter) and the rate-limit hits per kiosk, with whether the kiosk is held right now."""
    await admin_principal(request)
    q = request.query_params
    try:
        offset = max(0, int(q.get("offset", "0")))
        limit = min(PAGE_MAX, max(1, int(q.get("limit", str(PAGE_DEFAULT)))))
    except ValueError:
        raise _bad() from None
    now = utcnow()
    where = _filters(q, now)
    since = _since(q, now)
    async with tx(request) as db:
        total = (await db.execute(select(func.count()).select_from(KioskError).where(*where))).scalar_one()
        rows = (
            await db.execute(
                select(KioskError)
                .where(*where)
                .order_by(KioskError.at.desc(), KioskError.id.desc())
                .offset(offset)
                .limit(limit)
            )
        ).scalars()
        items = [_view(r) for r in rows]
        per = await db.execute(
            select(KioskError.error_class, func.count()).where(*where).group_by(KioskError.error_class)
        )
        counts = {c: 0 for c in kiosk_errors.CLASSES} | {c: n for c, n in per.all()}
        seen = await db.execute(
            select(KioskError.kiosk, func.max(KioskError.kiosk_label), func.count())
            .where(KioskError.at >= since)
            .group_by(KioskError.kiosk)
            .order_by(func.count().desc())
        )
        kiosks = [{"kiosk": k, "kiosk_label": label, "count": n} for k, label, n in seen.all()]
        hits = await db.execute(
            select(KioskError.kiosk, func.max(KioskError.kiosk_label), func.count(), func.max(KioskError.at))
            .where(KioskError.at >= since, KioskError.error_class == "rate_limited")
            .group_by(KioskError.kiosk)
            .order_by(func.max(KioskError.at).desc())
        )
        # The limiter counts on the lookup service's clock.
        limiter, held_at = services(request).lookup.limiter, services(request).lookup.now().timestamp()
        limits = lookup_limits(services(request).settings)
        rate_limits = [
            {
                "kiosk": k,
                "kiosk_label": label,
                "hits": n,
                "last_at": iso(last),
                "wait_s": round(limiter.waiting(k, held_at, limits)),
            }
            for k, label, n, last in hits.all()
        ]
    response.headers["Cache-Control"] = "no-store"
    return {
        "items": items,
        "total": total,
        "offset": offset,
        "limit": limit,
        "counts": counts,
        "kiosks": kiosks,
        "rate_limits": rate_limits,
    }


@router.get("/summary")
async def kiosk_error_summary(request: Request, response: Response) -> dict[str, Any]:
    """Today's errors (Istanbul day; the menu badge) by class, the last 24 hours, the latest error's
    time, and how many kiosks are held by the lookup limit right now."""
    await admin_principal(request)
    now = utcnow()
    today = now.astimezone(kiosk_errors.ISTANBUL).date()
    async with tx(request) as db:
        per = await db.execute(
            select(KioskError.error_class, func.count())
            .where(KioskError.day == today)
            .group_by(KioskError.error_class)
        )
        by_class = {c: 0 for c in kiosk_errors.CLASSES} | {c: n for c, n in per.all()}
        day_ago = now - dt.timedelta(days=1)
        last_24h = (
            await db.execute(select(func.count()).select_from(KioskError).where(KioskError.at >= day_ago))
        ).scalar_one()
        latest = (await db.execute(select(func.max(KioskError.at)))).scalar_one_or_none()
        limited = select(KioskError.kiosk).where(
            KioskError.day == today, KioskError.error_class == "rate_limited"
        )
        kiosks = (await db.execute(limited.distinct())).scalars()
        # The limiter counts on the lookup service's clock.
        limiter, held_at = services(request).lookup.limiter, services(request).lookup.now().timestamp()
        limits = lookup_limits(services(request).settings)
        held = sum(1 for k in kiosks if limiter.waiting(k, held_at, limits) > 0)
    response.headers["Cache-Control"] = "no-store"
    return {
        "day": today.isoformat(),
        "today": sum(by_class.values()),
        "by_class": by_class,
        "last_24h": last_24h,
        "latest_at": iso(latest) if latest else None,
        "kiosks_limited_now": held,
    }


@router.post("/reset-limit")
async def reset_kiosk_limit(request: Request, body: Annotated[dict[str, Any], Body()]) -> dict[str, Any]:
    """Clear one kiosk's lookup counter (``{"kiosk": "device:…"}``, the key the list shows). Audited."""
    who = await admin_principal(request, *RESETTERS)
    kiosk = body.get("kiosk") if isinstance(body, dict) else None
    if not isinstance(kiosk, str) or not _KIOSK.match(kiosk):
        raise SafeError("invalid_field", "Geçersiz kiosk.", status_code=422)
    cleared = services(request).lookup.limiter.reset(kiosk)
    async with tx(request) as db:
        row = await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action=ACTION_RESET,
            target_type="kiosk",
            target_id=kiosk,
            details={"roles": sorted(who.roles), "cleared": cleared},
        )
        at = iso(row.at)
    return {"kiosk": kiosk, "cleared": cleared, "reset_by": who.sub, "reset_at": at}
