"""Dependency container built once per app."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx
from onvizit_obs.endpoints import EndpointTelemetry
from onvizit_obs.jobruns import JobRuns
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from onvizit_api.ai_readiness import AiReadiness
from onvizit_api.auth import TokenValidator
from onvizit_api.booth_lookup import LookupService
from onvizit_api.catalogue import Catalogue
from onvizit_api.checkpoints import CheckpointJob
from onvizit_api.clock_sync import ClockSync
from onvizit_api.codehash import CodeHasher
from onvizit_api.config import Settings
from onvizit_api.decision import DdxWeights, DecisionTables
from onvizit_api.engine_adapter import EngineFacade, RegistryFacade
from onvizit_api.inference import InferenceClient
from onvizit_api.keycloak_admin import KeycloakCredentialResolver
from onvizit_api.local_auth import LocalAuth
from onvizit_api.media import MediaRunner
from onvizit_api.pod_health import PodHealth
from onvizit_api.prefetch import LanePrefetch
from onvizit_api.rank_planner import RankPlanner
from onvizit_api.reply_extractions import ReplyExtractions, StreamedTurns
from onvizit_api.secrets_store import LiveSecrets
from onvizit_api.settings_store import LiveValues
from onvizit_api.signing import Signer
from onvizit_api.storage import ObjectStorage
from onvizit_api.vault import PiiVault, ProviderKeyStore

if TYPE_CHECKING:
    from onvizit_api.previsit_flow import PrevisitFlow


@dataclass
class Services:
    settings: Settings
    db_engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    engine: EngineFacade
    registry: RegistryFacade
    vault: PiiVault
    signer: Signer
    storage: ObjectStorage
    inference: InferenceClient
    validator: TokenValidator
    http: httpx.AsyncClient
    stt_connect: Callable[[str, dict[str, str]], Any]
    credentials: KeycloakCredentialResolver
    ai: AiReadiness
    # Keyed hashes of research withdrawal codes (OpenBao transit HMAC; local key in test/dev).
    code_hasher: CodeHasher
    # Appointment lookup for the booth: adapter, ticket store and the per-kiosk limits.
    lookup: LookupService
    decision: DecisionTables = field(default_factory=lambda: DecisionTables({}))
    ddx: DdxWeights = field(default_factory=lambda: DdxWeights(None))
    rank_plans: RankPlanner = field(default_factory=RankPlanner)
    # Sim review r31 F1: the model's reading of a reply's words, run after the answer is stored.
    reply_extractions: ReplyExtractions = field(default_factory=ReplyExtractions)
    # Booth latency: lane calls made ahead of the patient's answer (prefetch.py), and story turns the model
    # reads while the booth goes on (``model.story_reading`` = ``background``, or after a wait cut).
    prefetch: LanePrefetch = field(default_factory=LanePrefetch)
    streamed_turns: StreamedTurns = field(default_factory=StreamedTurns)
    # Write-only provider API keys in OpenBao KV; None without an OpenBao backend (panel shows 503).
    provider_keys: ProviderKeyStore | None = None
    # Daily audit checkpoints and their time-stamps; set by create_app, started in its lifespan.
    checkpoints: CheckpointJob | None = None
    # Local admin accounts and sessions; only in the on-prem profile (no identity server).
    local_auth: LocalAuth | None = None
    #: The clock offset for one-time codes from the hospital's time server (on-prem only).
    clock_sync: ClockSync | None = None
    #: The pod's ``onvizitctl health`` as admin panel alerts (on-prem only).
    pod_health: PodHealth | None = None
    #: The last run of each retention round, for `onvizitctl health` (on-prem only; else records nothing).
    jobs: JobRuns = field(default_factory=lambda: JobRuns(None))
    # Flow 2 (sessions from a lookup ticket, the pre-visit row); set by create_app in every profile,
    # and it refuses to start a session outside the on-prem profile.
    previsit: PrevisitFlow | None = None
    # Question catalogue (wording overlays) and its media regeneration; only in the on-prem profile.
    catalogue: Catalogue | None = None
    media: MediaRunner | None = None
    # Outbound calls of this process (admin panel, "Bağlantılar") and the secrets set in the panel.
    telemetry: EndpointTelemetry = field(default_factory=EndpointTelemetry)
    secrets: LiveSecrets | None = None
    # On the pod: the panel's settings this process applies itself (research capture).
    live: LiveValues | None = None
    # The SQL explorer's own pool, on its own login (onvizit_api.sql_explorer); None without its password.
    explorer_engine: AsyncEngine | None = None
    #: The admin panel's monitoring writer (on-prem profile; onvizit_api.metric_rollup).
    rollup: Any = None
