"""FastAPI application factory."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Any

import httpx
from fastapi import Depends, FastAPI
from onvizit_obs import (
    health_router,
    install_exception_handlers,
    install_http_metrics,
    onnet,
    setup_error_tracking,
    setup_telemetry,
)
from onvizit_obs.endpoints import EndpointTelemetry, TelemetryTransport
from onvizit_obs.jobruns import JobRuns

from onvizit_api import (
    __version__,
    endpoint_history,
    errors_i18n,
    kiosk_errors,
    research_story,
    search,
    step_timing,
    step_wiring,
    traces,
)
from onvizit_api.admin_runtime import outbound_names, record_database_calls
from onvizit_api.ai_readiness import AiReadiness
from onvizit_api.appointments import build_lookup
from onvizit_api.auth import TokenValidator
from onvizit_api.booth_lookup import LookupService
from onvizit_api.catalogue import Catalogue
from onvizit_api.checkpoints import CheckpointJob
from onvizit_api.clock_sync import ClockSync, corrected_now
from onvizit_api.codehash import CodeHasher, LocalCodeHasher, OpenBaoCodeHasher
from onvizit_api.config import Settings, get_settings
from onvizit_api.container import Services
from onvizit_api.crypto import KeyProvider, LocalKeyProvider, OpenBaoKeyProvider
from onvizit_api.db import make_engine, make_explorer_engine, make_sessionmaker, ping
from onvizit_api.decision import DdxWeights, DecisionTables
from onvizit_api.deps import BoothCookieSlide, booth_device_guard
from onvizit_api.disk import data_dir_encryption
from onvizit_api.engine_adapter import EngineFacade, RegistryFacade, departments_list
from onvizit_api.inference import InferenceClient
from onvizit_api.keycloak_admin import KeycloakCredentialResolver
from onvizit_api.local_auth import LocalAuth
from onvizit_api.media import InferenceMedia, MediaRunner
from onvizit_api.metric_rollup import Rollup
from onvizit_api.openbao_token import OpenBaoToken
from onvizit_api.pod_health import PodHealth
from onvizit_api.prefetch import LanePrefetch
from onvizit_api.previsit_flow import PrevisitFlow
from onvizit_api.routes_admin import device_router as admin_device_router
from onvizit_api.routes_admin import presentation_router as booth_presentation_router
from onvizit_api.routes_admin import router as admin_router
from onvizit_api.routes_admin_acceptance import router as admin_acceptance_router
from onvizit_api.routes_admin_evals import router as admin_evals_router
from onvizit_api.routes_admin_events import router as admin_events_router
from onvizit_api.routes_admin_monitoring import ServedCalls
from onvizit_api.routes_admin_monitoring import router as admin_monitoring_router
from onvizit_api.routes_admin_readalong import router as admin_readalong_router
from onvizit_api.routes_admin_reports import router as admin_reports_router
from onvizit_api.routes_admin_research import router as admin_research_router
from onvizit_api.routes_admin_runtime import endpoint_rows
from onvizit_api.routes_admin_runtime import internal_router as admin_internal_router
from onvizit_api.routes_admin_runtime import router as admin_runtime_router
from onvizit_api.routes_admin_search import router as admin_search_router
from onvizit_api.routes_admin_sql import router as admin_sql_router
from onvizit_api.routes_admin_steps import router as admin_steps_router
from onvizit_api.routes_admin_telemetry import router as admin_telemetry_router
from onvizit_api.routes_admin_testing import router as admin_testing_router
from onvizit_api.routes_admin_traces import router as admin_traces_router
from onvizit_api.routes_booth import router as booth_router
from onvizit_api.routes_catalogue import router as catalogue_router
from onvizit_api.routes_context import router as context_router
from onvizit_api.routes_documents import router as documents_router
from onvizit_api.routes_forms import router as admin_forms_router
from onvizit_api.routes_icd import router as admin_icd_router
from onvizit_api.routes_internal import router as internal_router
from onvizit_api.routes_kiosk_errors import booth_router as kiosk_error_report_router
from onvizit_api.routes_kiosk_errors import router as admin_kiosk_errors_router
from onvizit_api.routes_pod import router as pod_router
from onvizit_api.routes_query import router as query_router
from onvizit_api.routes_question_admin import router as question_admin_router
from onvizit_api.secrets_store import LiveSecrets
from onvizit_api.settings_store import LiveValues
from onvizit_api.signing import LocalEd25519Signer, OpenBaoTransitSigner, Signer
from onvizit_api.storage import EncryptedFilesystemStorage, FilesystemStorage, ObjectStorage, S3Storage
from onvizit_api.stt import connect_upstream
from onvizit_api.stt import router as stt_router
from onvizit_api.vault import PiiVault, ProviderKeyStore

SERVICE_NAME = "onvizit-api"


def _openbao_client(settings: Settings) -> Any:
    import hvac

    return hvac.Client(url=settings.openbao_addr, token=settings.openbao_token)


def build_openbao_token(settings: Settings) -> OpenBaoToken | None:
    """One OpenBao client + token lifecycle (renewal, re-read on 403, readiness) for the process."""
    if settings.vault_backend != "openbao":
        return None
    return OpenBaoToken(
        _openbao_client(settings),
        settings.openbao_token_file,
        renew_interval_s=settings.openbao_renew_interval_s,
        retry_interval_s=settings.openbao_retry_interval_s,
        check_cache_s=settings.openbao_check_cache_s,
    )


def build_key_provider(settings: Settings, token: OpenBaoToken | None = None) -> KeyProvider:
    if settings.vault_backend == "local":
        return LocalKeyProvider(settings.local_kek())
    token = token or build_openbao_token(settings)
    assert token is not None  # noqa: S101 - vault_backend is openbao here
    return OpenBaoKeyProvider(
        token.client, settings.openbao_pii_key, settings.openbao_transit_mount, token=token
    )


def build_signer(settings: Settings, token: OpenBaoToken | None = None) -> Signer:
    if settings.vault_backend == "local":
        return LocalEd25519Signer(settings.local_signing_seed())
    token = token or build_openbao_token(settings)
    assert token is not None  # noqa: S101 - vault_backend is openbao here
    return OpenBaoTransitSigner(
        token.client, settings.openbao_sign_key, settings.openbao_transit_mount, token=token
    )


def build_code_hasher(settings: Settings, token: OpenBaoToken | None = None) -> CodeHasher:
    if settings.vault_backend == "local":
        return LocalCodeHasher(settings.local_kek())
    token = token or build_openbao_token(settings)
    assert token is not None  # noqa: S101 - vault_backend is openbao here
    return OpenBaoCodeHasher(
        token.client, settings.openbao_code_hmac_key, settings.openbao_transit_mount, token=token
    )


def build_provider_keys(settings: Settings, token: OpenBaoToken | None) -> ProviderKeyStore | None:
    """Provider API keys go to OpenBao KV v2 (mount ``secret``); none without an OpenBao backend."""
    if settings.vault_backend != "openbao" or token is None:
        return None
    return ProviderKeyStore(token.client, mount=settings.openbao_kv_mount, token=token)


def readiness_checks(db_engine: Any, openbao: OpenBaoToken | None) -> dict[str, Callable[[], Any]]:
    """/readyz: the database and, with the OpenBao backend, a valid service token (lookup-self)."""
    checks: dict[str, Callable[[], Any]] = {"database": lambda: ping(db_engine)}
    if openbao is not None:
        checks["openbao"] = openbao.check
    return checks


def build_storage(settings: Settings, key_provider: KeyProvider | None = None) -> ObjectStorage:
    if settings.storage_backend == "filesystem":
        if settings.storage_encrypted:  # on-prem: sealed files in a plain folder
            return EncryptedFilesystemStorage(
                Path(settings.storage_root), key_provider or build_key_provider(settings)
            )
        return FilesystemStorage(Path(settings.storage_root))
    import boto3

    return S3Storage(boto3.client("s3", endpoint_url=settings.s3_endpoint_url), settings.storage_bucket)


def runtime_profile(settings: Settings) -> dict[str, str]:
    """What this process runs on, for ``/healthz/profile``: backend names only, no path, host or key."""
    if settings.vault_backend == "openbao":
        keys = "secrets_server"
    else:
        keys = "key_files" if settings.local_kek_file and settings.local_signing_key_file else "environment"
    if settings.storage_backend == "filesystem":
        storage = "encrypted_filesystem" if settings.storage_encrypted else "filesystem"
        disk = data_dir_encryption(settings.storage_root)
    else:
        storage, disk = "s3", "not_applicable"
    return {
        "deployment": settings.deployment,
        "keys": keys,
        "storage": storage,
        # Whether the data folder sits on an encrypted disk (dm-crypt/LUKS), as the kernel reports it.
        "data_dir_encryption": disk,
    }


def build_protocol_engine(settings: Settings) -> tuple[EngineFacade, RegistryFacade]:
    from onvizit_protocols import PackRegistry, SessionEngine

    from onvizit_api.languages import check_startup

    registry = PackRegistry.load(Path(settings.packs_dir))
    if not settings.open_prompts:
        registry.use_open_prompts(None)  # RB-22 switched off: the signed pack opening only
    check_startup(registry, settings)  # refuses unsafe language/wording configurations
    return SessionEngine(registry), registry


def _pack_names(registry: RegistryFacade) -> dict[str, str]:
    """Question pack code -> Turkish name, for department discovery's suggestions."""
    return {str(d["code"]): str(d["name_tr"]) for d in departments_list(registry)}


def create_app(
    settings: Settings | None = None,
    *,
    engine: EngineFacade | None = None,
    registry: RegistryFacade | None = None,
    key_provider: KeyProvider | None = None,
    signer: Signer | None = None,
    storage: ObjectStorage | None = None,
    http_client: httpx.AsyncClient | None = None,
    http_transport: httpx.AsyncBaseTransport | None = None,
    telemetry: bool = True,
    stt_connect: Callable[[str, dict[str, str]], Any] | None = None,
    provider_keys: ProviderKeyStore | None = None,
    code_hasher: CodeHasher | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    from onvizit_api import logs

    try:
        logs.configure(settings.log_levels)
    except ValueError:  # onvizitctl checks the setting; a hand-edited bad one keeps the default
        logs.configure(logs.DEFAULT)
        logging.getLogger("onvizit.api").warning("log_levels_refused: the default onvizit=INFO is used")
    if engine is None or registry is None:
        engine, registry = build_protocol_engine(settings)
    # The lexicons the readers load (medicines, allergens, body sites): any file this process cannot read is
    # logged at start (name and error class), not found later as a 500 in a visit (onvizitctl health too).
    from onvizit_protocols import content_check

    for problem in content_check.check():
        logging.getLogger("onvizit.api.content").error(
            "content_unreadable service=api file=%s error=%s", problem.file, problem.error
        )
    from onvizit_api import consent_texts

    consent_texts.check_startup(settings)  # unreadable: logged, health degraded, consents go to staff
    endpoint_telemetry = EndpointTelemetry()
    # Endpoint addresses by host name: only names on the pod network, checked again on every connection
    # (onvizit_obs.onnet); an outside endpoint whose certificate has expired is used only with the key the
    # admin pinned (``appointments.tls_pin_sha256``; onvizit_obs.tlspin); without a pin it fails closed.
    onnet.GUARD.configure(allowed_hosts=settings.network_allowed_hosts.split(","))
    pins: dict[str, str] = {}
    # ``http_transport`` (tests) stands in for the network under the same telemetry as in production.
    http = http_client or httpx.AsyncClient(
        transport=step_wiring.transport(
            TelemetryTransport(
                http_transport or onnet.pinned_transport(lambda: pins),
                endpoint_telemetry,
                outbound_names(settings),
            ),
            outbound_names(settings),
        )
    )
    db_engine = make_engine(settings.database_url, settings.db_pool)
    record_database_calls(db_engine, endpoint_telemetry)
    step_timing.watch_database(db_engine)
    # Built only when the process talks to OpenBao itself (tests inject local providers).
    openbao = (
        build_openbao_token(settings)
        if key_provider is None or signer is None or code_hasher is None
        else None
    )
    inference = InferenceClient(
        settings.inference_url,
        settings.inference_token,
        http,
        rank_deadline_ms=settings.rank_deadline_ms,
        rank_plan_deadline_ms=settings.rank_plan_deadline_ms,
        lane_timeout_ms=settings.lane_timeout_ms,
    )
    prefetch = LanePrefetch(max_inflight=settings.prefetch_max_inflight)
    # Booth latency: the pod only (the cloud product is unchanged).
    onprem = settings.deployment == "onprem"
    inference.prefetch = prefetch if settings.prefetch == "on" and onprem else None
    pii_keys = key_provider or build_key_provider(settings, openbao)
    sessionmaker = make_sessionmaker(db_engine)
    explorer_url = settings.sql_explorer_database_url
    services = Services(
        settings=settings,
        db_engine=db_engine,
        explorer_engine=make_explorer_engine(explorer_url) if explorer_url else None,
        sessionmaker=sessionmaker,
        lookup=LookupService(
            sessionmaker,
            settings,
            build_lookup(settings, http),
            packs=partial(_pack_names, registry),
            pins=pins,
        ),
        engine=engine,
        registry=registry,
        vault=PiiVault(pii_keys),
        signer=signer or build_signer(settings, openbao),
        storage=storage or build_storage(settings, pii_keys),
        inference=inference,
        validator=TokenValidator(
            settings.issuers,
            http,
            audience=settings.oidc_audience,
            credential_claim=settings.oidc_credential_claim,
            ttl_s=settings.jwks_ttl_s,
        ),
        http=http,
        stt_connect=stt_connect or connect_upstream,
        credentials=KeycloakCredentialResolver(
            settings.oidc_ops_issuer,
            settings.keycloak_admin_client_id,
            settings.keycloak_admin_client_secret,
            http,
            admin_base=settings.keycloak_admin_url,
        ),
        ai=AiReadiness(
            inference,
            cache_s=settings.ai_status_cache_s,
            warm_interval_s=settings.ai_warm_interval_s,
            typical_eta_s=settings.ai_typical_eta_s,
        ),
        decision=DecisionTables.build(settings, registry),
        ddx=DdxWeights.build(settings, registry),
        provider_keys=provider_keys or build_provider_keys(settings, openbao),
        code_hasher=code_hasher or build_code_hasher(settings, openbao),
        telemetry=endpoint_telemetry,
        prefetch=prefetch,
    )
    checkpoint_job = CheckpointJob(
        services.sessionmaker,
        http,
        settings.tsa,
        services.code_hasher,
        interval_s=settings.audit_checkpoint_interval_s,
    )
    services.checkpoints = checkpoint_job
    previsit = PrevisitFlow(services)
    services.previsit = previsit
    background: list[asyncio.Task[None]] = []
    if settings.local_accounts:  # on-prem: login lives here, there is no identity server
        services.local_auth = LocalAuth(settings, services.sessionmaker, pii_keys)
        services.clock_sync = ClockSync(
            services.local_auth,
            services.sessionmaker,
            settings.admin_ntp_host,
            interval_s=settings.admin_ntp_refresh_s,
        )
        services.pod_health = PodHealth(settings.pod_bootstrap_file, settings.pod_health_file)
        # "Today" of the T.C. lookup follows the corrected clock, as the one-time codes do.
        services.lookup.now = partial(corrected_now, services.local_auth)
        services.jobs = JobRuns(settings.job_state_dir)  # the retention rounds' last runs, for health
        services.secrets = LiveSecrets(
            services.sessionmaker, pii_keys, {"appointments.api_key": settings.appointments_api_key}
        )
        services.lookup.client, services.lookup.secrets = http, services.secrets
        services.live = LiveValues(services.sessionmaker)
        # The api waits for a model lane as long as its model timeout allows (model.timeout_ms.<lane>).
        services.inference.settings = services.live.get
        services.catalogue = Catalogue(registry, services.sessionmaker, settings.clips_manifest)
        services.media = MediaRunner(
            services.sessionmaker, services.catalogue, InferenceMedia(services.inference)
        )
        # The panel's monitoring: per-minute rollups and the recent calls of every endpoint (RB-38).
        services.rollup = Rollup(services)
        endpoint_telemetry.listeners.append(services.rollup.hear)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        handles = setup_telemetry(SERVICE_NAME, service_version=__version__) if telemetry else None
        if telemetry:  # GlitchTip, only with SENTRY_DSN; events are scrubbed of PHI before sending
            setup_error_tracking("api", release=settings.commit, environment=settings.env)
        if openbao is not None:
            openbao.start()  # renew-self now and every ~12 h: the token is periodic (72 h)
        checkpoint_job.start()  # daily chain-head checkpoint (+ qualified time-stamp), hourly check
        if previsit.enabled and settings.previsit_retry_interval_s > 0:
            background.append(asyncio.create_task(previsit.run()))  # failed pre-visit writes, again
        if previsit.enabled and settings.previsit_backfill_interval_s > 0:
            # Site N7: the model's note and story for the visits completed while it did not answer.
            background.append(asyncio.create_task(previsit.run_backfill()))
        if previsit.enabled:
            background.append(asyncio.create_task(research_story.run_retention(services)))  # RB-37
        else:  # no research records without the pre-visit flow: `onvizitctl health` skips the check
            services.jobs.not_scheduled(research_story.RETENTION_JOB, "previsit_off")
        if services.live is not None:
            background.append(asyncio.create_task(traces.run_retention(services)))  # RB-50
        else:
            services.jobs.not_scheduled(traces.RETENTION_JOB, "no_live_settings")
        if services.pod_health is not None and services.pod_health.configured:
            background.append(asyncio.create_task(services.pod_health.run()))  # the panel's pod alerts
        if services.live is not None:
            # Bağlantılar: hourly counts, last success and outage start written down every minute.
            background.append(asyncio.create_task(endpoint_history.run(lambda: endpoint_rows(services))))
        if services.clock_sync is not None and services.clock_sync.host:
            background.append(asyncio.create_task(services.clock_sync.run()))  # offset from the time server
        background.extend(step_wiring.start(app, services.sessionmaker))  # failed traces -> step_spans
        if services.catalogue is not None and services.media is not None:
            await services.media.recover()  # a job the last process left unfinished is marked failed
            await services.catalogue.refresh()  # approved wording overlays on top of the signed packs
            background.append(asyncio.create_task(services.catalogue.keep_fresh()))
        if settings.local_accounts:  # the admin search's index of questions and ICD codes
            background.append(asyncio.create_task(search.index_of(app.state, services).keep_fresh()))
        if services.rollup is not None and settings.metrics_rollup_interval_s > 0:
            background.append(asyncio.create_task(services.rollup.run()))
        try:
            yield
        finally:
            for task in background:
                task.cancel()
            await previsit.drain()
            if services.media is not None:
                await services.media.stop()
            await checkpoint_job.stop()
            if openbao is not None:
                await openbao.stop()
            await services.rank_plans.close()
            await services.reply_extractions.close()
            await services.streamed_turns.close()
            await services.prefetch.close()
            await db_engine.dispose()
            if services.explorer_engine is not None:
                await services.explorer_engine.dispose()
            if http_client is None:
                await http.aclose()
            if handles is not None:
                handles.shutdown()

    # The interactive API docs (/docs, /redoc, /openapi.json) are for development and the cloud's
    # contract checks; the on-prem pod serves none of them (issue #401): a 404, like any unknown path.
    no_docs: dict[str, Any] = (
        {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.deployment == "onprem" else {}
    )
    app = FastAPI(title="Önvizit API", version=__version__, lifespan=lifespan, **no_docs)
    app.state.services = services
    install_exception_handlers(app)
    errors_i18n.install(app)  # after the defaults: patient-language messages on session routes
    kiosk_errors.install(app)  # last: a booth error answer gets its reference code and an admin row

    install_http_metrics(app, version=__version__, git_sha=settings.commit)
    # The booth cookie's browser expiry slides with the server's idle window (see deps.booth_guard).
    app.add_middleware(BoothCookieSlide, max_age_s=settings.idle_minutes * 60)
    if settings.server_timing and settings.deployment == "onprem":
        app.add_middleware(step_timing.ServerTimingMiddleware)
    # Step tracer: traceparent, verifiers; failed traces kept in step_spans on the pod only.
    step_wiring.install(app, services.sessionmaker if settings.local_accounts else None)
    if settings.local_accounts:
        app.add_middleware(ServedCalls, telemetry=endpoint_telemetry)  # the api's own routes, for Bağlantılar

    app.include_router(
        health_router(
            SERVICE_NAME, __version__, checks=readiness_checks(db_engine, openbao), commit=settings.commit
        )
    )

    @app.get("/healthz/profile", tags=["health"])
    async def healthz_profile() -> dict[str, str]:
        # Plus the appointment service: which adapter answers (never its address) and how its last
        # call ended, so a wrong key or a wrong field map shows here as a configuration fault. On the
        # pod also the pre-visit write path: the signed form map in use and whether a write is waiting.
        return {**runtime_profile(settings), **services.lookup.status(), **await previsit.health()}

    if settings.local_accounts:
        # The guard passes everyone unless booth_require_device_token is on.
        # On the pod a session starts from a lookup ticket: its router answers POST /booth/sessions
        # first and hands a staff-started body on to the booth router's route.
        app.include_router(pod_router, dependencies=[Depends(booth_device_guard)])
        # The hospital's systems fetch the approved pre-visit record: a service token, not a kiosk.
        app.include_router(query_router)
        app.include_router(booth_router, dependencies=[Depends(booth_device_guard)])
        app.include_router(admin_router)
        app.include_router(admin_runtime_router)
        # before the research page's own router: "/readalong" is not a research id
        app.include_router(admin_readalong_router)
        app.include_router(admin_research_router)
        app.include_router(admin_traces_router)
        app.include_router(admin_steps_router)  # "Hata kaynağı": where a trace broke
        app.include_router(admin_telemetry_router)  # RB-65: participation and drop-off
        app.include_router(admin_reports_router)
        app.include_router(admin_events_router)  # the panel's "Olay akışı" card, from the audit chain
        app.include_router(admin_search_router)  # owner request 13: the panel's global search
        app.include_router(admin_kiosk_errors_router)  # "Kiosk hataları"
        app.include_router(kiosk_error_report_router, dependencies=[Depends(booth_device_guard)])
        app.include_router(admin_acceptance_router)
        app.include_router(admin_evals_router)
        app.include_router(admin_testing_router)  # issue 396: "Test ve kabul"
        app.include_router(admin_monitoring_router)
        app.include_router(admin_internal_router)
        app.include_router(admin_icd_router)
        app.include_router(admin_forms_router)
        app.include_router(catalogue_router)
        app.include_router(question_admin_router)
        app.include_router(admin_sql_router)  # the read-only SQL explorer over the masked views
        app.include_router(admin_device_router)
        app.include_router(booth_presentation_router, dependencies=[Depends(booth_device_guard)])
        # Previous-visit context questions exist on the pod only; the cloud app has no such route.
        app.include_router(context_router, dependencies=[Depends(booth_device_guard)])
    else:
        app.include_router(booth_router)
        app.include_router(kiosk_error_report_router)
    app.include_router(documents_router)
    app.include_router(internal_router)
    app.include_router(stt_router)
    return app
