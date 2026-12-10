"""FastAPI application factory."""

from __future__ import annotations

import base64
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from onvizit_obs import health_router, install_exception_handlers, setup_telemetry

from onvizit_api import __version__
from onvizit_api.auth import TokenValidator
from onvizit_api.config import Settings, get_settings
from onvizit_api.container import Services
from onvizit_api.crypto import KeyProvider, LocalKeyProvider, OpenBaoKeyProvider
from onvizit_api.db import make_engine, make_sessionmaker, ping
from onvizit_api.engine_adapter import EngineFacade, RegistryFacade
from onvizit_api.inference import InferenceClient
from onvizit_api.metrics import HTTP_DURATION, HTTP_REQUESTS
from onvizit_api.routes_booth import router as booth_router
from onvizit_api.routes_export import router as export_router
from onvizit_api.routes_internal import router as internal_router
from onvizit_api.signing import LocalEd25519Signer, OpenBaoTransitSigner, Signer
from onvizit_api.storage import FilesystemStorage, ObjectStorage, S3Storage
from onvizit_api.stt import connect_upstream
from onvizit_api.stt import router as stt_router
from onvizit_api.vault import PiiVault

SERVICE_NAME = "onvizit-api"


def _openbao_client(settings: Settings) -> Any:
    import hvac

    return hvac.Client(url=settings.openbao_addr, token=settings.openbao_token)


def build_key_provider(settings: Settings) -> KeyProvider:
    if settings.vault_backend == "local":
        return LocalKeyProvider(base64.b64decode(settings.local_kek_b64))
    return OpenBaoKeyProvider(
        _openbao_client(settings), settings.openbao_pii_key, settings.openbao_transit_mount
    )


def build_signer(settings: Settings) -> Signer:
    if settings.vault_backend == "local":
        return LocalEd25519Signer(base64.b64decode(settings.local_signing_key_b64))
    return OpenBaoTransitSigner(
        _openbao_client(settings), settings.openbao_sign_key, settings.openbao_transit_mount
    )


def build_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend == "filesystem":
        return FilesystemStorage(Path(settings.storage_root))
    import boto3

    return S3Storage(boto3.client("s3", endpoint_url=settings.s3_endpoint_url), settings.storage_bucket)


def build_protocol_engine(settings: Settings) -> tuple[EngineFacade, RegistryFacade]:
    from onvizit_protocols import PackRegistry, SessionEngine

    registry = PackRegistry.load(Path(settings.packs_dir))
    return SessionEngine(registry), registry


def create_app(
    settings: Settings | None = None,
    *,
    engine: EngineFacade | None = None,
    registry: RegistryFacade | None = None,
    key_provider: KeyProvider | None = None,
    signer: Signer | None = None,
    storage: ObjectStorage | None = None,
    http_client: httpx.AsyncClient | None = None,
    telemetry: bool = True,
    stt_connect: Callable[[str, dict[str, str]], Any] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    if engine is None or registry is None:
        engine, registry = build_protocol_engine(settings)
    http = http_client or httpx.AsyncClient()
    db_engine = make_engine(settings.database_url, settings.db_pool)
    services = Services(
        settings=settings,
        db_engine=db_engine,
        sessionmaker=make_sessionmaker(db_engine),
        engine=engine,
        registry=registry,
        vault=PiiVault(key_provider or build_key_provider(settings)),
        signer=signer or build_signer(settings),
        storage=storage or build_storage(settings),
        inference=InferenceClient(
            settings.inference_url,
            settings.inference_token,
            http,
            rank_deadline_ms=settings.rank_deadline_ms,
            lane_timeout_ms=settings.lane_timeout_ms,
        ),
        validator=TokenValidator(
            settings.issuers,
            http,
            audience=settings.oidc_audience,
            credential_claim=settings.oidc_credential_claim,
            ttl_s=settings.jwks_ttl_s,
        ),
        http=http,
        stt_connect=stt_connect or connect_upstream,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        handles = setup_telemetry(SERVICE_NAME, service_version=__version__) if telemetry else None
        try:
            yield
        finally:
            await db_engine.dispose()
            if http_client is None:
                await http.aclose()
            if handles is not None:
                handles.shutdown()

    app = FastAPI(title="Önvizit API", version=__version__, lifespan=lifespan)
    app.state.services = services
    install_exception_handlers(app)

    @app.middleware("http")
    async def metrics_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            HTTP_REQUESTS.labels(route=route, method=request.method, status=str(status)).inc()
            HTTP_DURATION.labels(route=route, method=request.method).observe(time.perf_counter() - started)

    app.include_router(
        health_router(
            SERVICE_NAME, __version__, checks={"database": lambda: ping(db_engine)}, commit=settings.commit
        )
    )
    app.include_router(booth_router)
    app.include_router(export_router)
    app.include_router(internal_router)
    app.include_router(stt_router)
    return app
