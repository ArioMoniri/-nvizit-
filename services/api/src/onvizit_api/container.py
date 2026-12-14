"""Dependency container built once per app."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from onvizit_api.ai_readiness import AiReadiness
from onvizit_api.auth import TokenValidator
from onvizit_api.config import Settings
from onvizit_api.decision import DdxWeights, DecisionTables
from onvizit_api.engine_adapter import EngineFacade, RegistryFacade
from onvizit_api.inference import InferenceClient
from onvizit_api.keycloak_admin import KeycloakCredentialResolver
from onvizit_api.rank_planner import RankPlanner
from onvizit_api.signing import Signer
from onvizit_api.storage import ObjectStorage
from onvizit_api.vault import PiiVault, ProviderKeyStore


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
    decision: DecisionTables = field(default_factory=lambda: DecisionTables({}))
    ddx: DdxWeights = field(default_factory=lambda: DdxWeights(None))
    rank_plans: RankPlanner = field(default_factory=RankPlanner)
    # Write-only provider API keys in OpenBao KV; None without an OpenBao backend (panel shows 503).
    provider_keys: ProviderKeyStore | None = None
