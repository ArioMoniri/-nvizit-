"""Runtime settings, read once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _csv(name: str, default: str) -> frozenset[str]:
    return frozenset(v.strip() for v in _env(name, default).split(",") if v.strip())


@dataclass(frozen=True)
class Settings:
    prometheus_url: str
    loki_url: str
    tempo_url: str
    api_url: str
    inference_url: str
    internal_token: str
    build_info_url: str
    oidc_issuer: str
    oidc_audience: str
    jwks_url: str
    webauthn_amr: frozenset[str]
    webauthn_acr: frozenset[str]
    timezone: ZoneInfo
    focal_slo: str = ""
    band_weeks: int = 8
    band_k: float = 3.0
    request_timeout_s: float = 8.0
    # GlitchTip (Sentry-compatible) issue list for the "Hatalar" screen, read server-side. The API token
    # comes from the environment (filled from OpenBao), is sent only to GlitchTip and never returned.
    glitchtip_url: str = ""
    glitchtip_org: str = ""
    glitchtip_token: str = ""
    # Browser-facing GlitchTip base for "open in GlitchTip" links; empty means no link.
    glitchtip_public_url: str = ""

    @classmethod
    def from_env(cls) -> Settings:
        issuer = _env("OPS_OIDC_ISSUER", "http://keycloak:8080/realms/ops").rstrip("/")
        return cls(
            prometheus_url=_env("PROMETHEUS_URL", "http://prometheus:9090").rstrip("/"),
            loki_url=_env("LOKI_URL", "http://loki:3100").rstrip("/"),
            tempo_url=_env("TEMPO_URL", "http://tempo:3200").rstrip("/"),
            api_url=_env("ONVIZIT_API_URL", "http://api:8000").rstrip("/"),
            inference_url=_env("ONVIZIT_INFERENCE_URL", "http://inference:8000").rstrip("/"),
            internal_token=_env("ONVIZIT_INTERNAL_TOKEN"),
            build_info_url=_env("OPS_BUILD_INFO_URL"),
            oidc_issuer=issuer,
            oidc_audience=_env("OPS_OIDC_AUDIENCE", "ops-console"),
            jwks_url=_env("OPS_JWKS_URL", f"{issuer}/protocol/openid-connect/certs"),
            webauthn_amr=_csv("OPS_WEBAUTHN_AMR", "webauthn,hwk,passkey"),
            webauthn_acr=_csv("OPS_WEBAUTHN_ACR", "webauthn,urn:onvizit:acr:webauthn"),
            timezone=ZoneInfo(_env("OPS_TIMEZONE", "Europe/Istanbul")),
            focal_slo=_env("OPS_FOCAL_SLO"),
            band_weeks=int(_env("OPS_BAND_WEEKS", "8")),
            band_k=float(_env("OPS_BAND_K", "3")),
            request_timeout_s=float(_env("OPS_UPSTREAM_TIMEOUT_S", "8")),
            glitchtip_url=_env("GLITCHTIP_URL", "http://glitchtip-web:8000").rstrip("/"),
            glitchtip_org=_env("GLITCHTIP_ORG"),
            glitchtip_token=_env("GLITCHTIP_API_TOKEN"),
            glitchtip_public_url=_env("GLITCHTIP_PUBLIC_URL").rstrip("/"),
        )
