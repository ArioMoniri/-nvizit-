"""Network doubles for tests: a Keycloak-like issuer (JWKS) and the inference service."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER_BASE = "https://kc.test/realms"


class IssuerDouble:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "kid-1"
        self.jwks_hits = 0
        self.available = True

    def jwks(self) -> dict[str, Any]:
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        jwk.update({"kid": self.kid, "use": "sig", "alg": "RS256"})
        return {"keys": [jwk]}

    def token(
        self,
        realm: str,
        sub: str,
        roles: list[str],
        *,
        cred_id: str | None = None,
        amr: list[str] | None = None,
        exp_in: int = 300,
        issuer: str | None = None,
        kid: str | None = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": issuer or f"{ISSUER_BASE}/{realm}",
            "sub": sub,
            "iat": now,
            "exp": now + exp_in,
            "realm_access": {"roles": roles},
            "amr": amr or ["pwd", "otp"],
            "acr": "2",
            "jti": str(uuid.uuid4()),
        }
        if cred_id:
            claims["cred_id"] = cred_id
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": kid or self.kid})


@dataclass
class InferenceDouble:
    rank_item: str | None = None
    rank_delay_s: float = 0.0
    rank_status: int = 200
    extract_facts: list[dict[str, Any]] = field(default_factory=list)
    extract_status: int = 200
    plan_items: list[str] = field(default_factory=list)
    plan_status: int = 200
    summary_text: str | None = "Göğüs ağrınız olduğunu söylediniz."
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        path = request.url.path
        self.calls.append((path, body))
        run_id = body.get("run_id")
        meta = {"run_id": run_id, "model_id": "test-model", "model_version": "1"}
        if path == "/internal/rank":
            if self.rank_delay_s:
                await asyncio.sleep(self.rank_delay_s)
            if self.rank_status != 200:
                return httpx.Response(self.rank_status)
            item = self.rank_item if self.rank_item is not None else (body["eligible"] or [None])[-1]
            return httpx.Response(200, json={"item_id": item, **meta})
        if path == "/internal/extract":
            if self.extract_status != 200:
                return httpx.Response(self.extract_status)
            return httpx.Response(
                200, json={"facts": self.extract_facts, "yellow_review_candidates": [], **meta}
            )
        if path == "/internal/plan":
            if self.plan_status != 200:
                return httpx.Response(self.plan_status)
            return httpx.Response(200, json={"add_items": self.plan_items, **meta})
        if path == "/internal/summarise":
            return httpx.Response(200, json={"readback_text_tr": self.summary_text, **meta})
        return httpx.Response(404)

    def paths(self) -> list[str]:
        return [p for p, _ in self.calls]


def network(issuer: IssuerDouble, inference: InferenceDouble) -> httpx.AsyncClient:
    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(ISSUER_BASE):
            if not issuer.available:
                return httpx.Response(503)
            realm = request.url.path.split("/")[2]
            if url.endswith("/.well-known/openid-configuration"):
                return httpx.Response(
                    200, json={"jwks_uri": f"{ISSUER_BASE}/{realm}/protocol/openid-connect/certs"}
                )
            if url.endswith("/certs"):
                issuer.jwks_hits += 1
                return httpx.Response(200, json=issuer.jwks())
        if request.url.host == "inference.test":
            return await inference.handle(request)
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))
