"""Standard /healthz, /readyz, /metrics and /version endpoints."""

from __future__ import annotations

import inspect
import logging
from collections.abc import Awaitable, Callable, Mapping

from fastapi import APIRouter, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, REGISTRY, CollectorRegistry, generate_latest

ReadinessCheck = Callable[[], Awaitable[bool] | bool]
logger = logging.getLogger("onvizit.health")


def health_router(
    service_name: str,
    version: str,
    *,
    checks: Mapping[str, ReadinessCheck] | None = None,
    registry: CollectorRegistry | None = None,
    commit: str | None = None,
) -> APIRouter:
    router = APIRouter(tags=["health"])
    reg = registry or REGISTRY
    readiness = dict(checks or {})

    @router.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @router.get("/readyz")
    async def readyz() -> JSONResponse:
        results: dict[str, bool] = {}
        for name, check in readiness.items():
            try:
                outcome = check()
                if inspect.isawaitable(outcome):
                    outcome = await outcome
                results[name] = bool(outcome)
            except Exception as exc:  # noqa: BLE001 - readiness reports, never raises
                logger.warning("readiness_check_failed check=%s type=%s", name, type(exc).__name__)
                results[name] = False
        ok = all(results.values())
        return JSONResponse({"status": "ok" if ok else "unavailable", "checks": results},
                            status_code=200 if ok else 503)

    @router.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(reg), media_type=CONTENT_TYPE_LATEST)

    @router.get("/version")
    async def version_info() -> dict[str, str | None]:
        return {"service": service_name, "version": version, "commit": commit}

    return router
