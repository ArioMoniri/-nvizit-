"""Network doubles for tests: a Keycloak-like issuer (JWKS) and the inference service."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER_BASE = "https://kc.test/realms"
KC_FIXTURES = Path(__file__).parent / "fixtures" / "keycloak"


def _recorded(name: str) -> Any:
    return json.loads((KC_FIXTURES / name).read_text(encoding="utf-8"))


class IssuerDouble:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "kid-1"
        self.jwks_hits = 0
        self.available = True
        # Keycloak admin API state, served from recorded responses (tests/fixtures/keycloak).
        self.webauthn: dict[str, list[str]] = {}
        self.logins: list[tuple[str, str, str]] = []  # (sub, sid, credential id), oldest first
        self.admin_available = True
        self.admin_calls: list[str] = []
        self.admin_token_requests = 0
        self.users: list[dict[str, Any]] = []
        self.realm_roles: dict[str, list[str]] = {}

    def login(self, sub: str, credential_id: str | None) -> str:
        """Register a WebAuthn login; returns the Keycloak session id to put in the token's sid."""
        sid = str(uuid.uuid4())
        if credential_id:
            self.logins.append((sub, sid, credential_id))
            self.webauthn.setdefault(sub, [])
            if credential_id not in self.webauthn[sub]:
                self.webauthn[sub].append(credential_id)
        return sid

    def admin(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/protocol/openid-connect/token"):
            form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
            if form.get("grant_type") != "client_credentials" or form.get("client_secret") != "kc-secret":
                return httpx.Response(401, json={"error": "unauthorized_client"})
            self.admin_token_requests += 1
            return httpx.Response(200, json=_recorded("token.json"))
        if not self.admin_available:
            return httpx.Response(503)
        if request.headers.get("authorization") != "Bearer " + _recorded("token.json")["access_token"]:
            return httpx.Response(401)
        self.admin_calls.append(path.rsplit("/", 1)[-1])
        if path.endswith("/events"):
            sub = request.url.params.get("user")
            template = _recorded("events.json")[0]
            events = []
            limit = int(request.url.params.get("max", "100"))
            for user, sid, cred in reversed(self.logins):
                if user == sub:
                    event = json.loads(json.dumps(template))
                    event.update({"userId": user, "sessionId": sid})
                    event["details"].update({"code_id": sid, "public_key_credential_id": cred})
                    events.append(event)
            return httpx.Response(200, json=events[:limit])
        if path.endswith("/role-mappings/realm"):
            sub = path.split("/users/")[1].split("/")[0]
            return httpx.Response(200, json=[{"id": n, "name": n} for n in self.realm_roles.get(sub, [])])
        if path.endswith("/users"):
            return httpx.Response(200, json=self.users)
        if path.endswith("/credentials"):
            sub = path.split("/users/")[1].split("/")[0]
            password, key = _recorded("credentials.json")
            out = [password]
            for cred in self.webauthn.get(sub, []):
                item = json.loads(json.dumps(key))
                item["credentialData"] = key["credentialData"].replace("RECORDED_CREDENTIAL_ID", cred)
                out.append(item)
            return httpx.Response(200, json=out)
        return httpx.Response(404)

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
        acr: str | None = None,
        sid: str | None = None,
        aud: str | list[str] | None = None,
        exp_in: int = 300,
        issuer: str | None = None,
        kid: str | None = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": issuer or f"{ISSUER_BASE}/{realm}",
            "aud": aud if aud is not None else ["onvizit-api", "account"],
            "sub": sub,
            "iat": now,
            "exp": now + exp_in,
            "realm_access": {"roles": roles},
            "amr": amr or ["pwd", "otp"],
            "acr": acr or "2",
            "jti": str(uuid.uuid4()),
        }
        if cred_id:
            claims["cred_id"] = cred_id
        if sid:
            claims["sid"] = sid
        return jwt.encode(claims, self.key, algorithm="RS256", headers={"kid": kid or self.kid})


@dataclass
class InferenceDouble:
    """Speaks the services/inference lane contract: run ids are minted here, responses carry no model
    ids, and one MEDLOG record per call is queued for POST /internal/medlog (as the real writer does)."""

    rank_item: str | None = None
    #: GET /internal/models says the ranker lane is on (False: as on the pod).
    ranker_enabled: bool = True
    models_calls: int = 0
    rank_delay_s: float = 0.0
    rank_status: int = 200
    rank_reasoning: Any = None
    extract_facts: list[dict[str, Any]] = field(default_factory=list)
    extract_status: int = 200
    plan_items: list[str] = field(default_factory=list)
    # POST /internal/rank/plan: every allowed item scored, later items higher (so a plan pick is the
    # last item of the slice); ``rank_plan_best`` scores that one item highest instead.
    rank_plan_status: int = 200
    rank_plan_delay_s: float = 0.0
    rank_plan_best: str | None = None
    rank_plan_hypotheses: list[str] = field(default_factory=lambda: ["gizli hipotez", "ikinci olasılık"])
    plan_status: int = 200
    # A model that thinks before it answers (site round 16): seconds the planner / reading of one answer take.
    plan_delay_s: float = 0.0
    interpret_delay_s: float = 0.0
    extract_delay_s: float = 0.0
    summary_text: str | None = "Göğüs ağrınız olduğunu söylediniz."
    interpret_status: int = 200
    interpret_out: dict[str, Any] = field(default_factory=lambda: {"candidates": []})
    # POST /internal/list-name: the model's pick among the names sent (None: not a lexicon name).
    list_name_out: dict[str, Any] = field(
        default_factory=lambda: {"name": None, "looks_like_name": False, "degraded": False}
    )
    voice_status: int = 200
    voice_code: str = "voice_anonymiser_unavailable"
    voice_audio: list[tuple[str, bytes]] = field(default_factory=list)
    # POST /tts: every text the API sent for speech (the booth's "Dinle" read-back).
    tts_requests: list[dict[str, Any]] = field(default_factory=list)
    # Owner decision 103: the speakers whose voice cannot be reached right now (``viva``: the cloud voice).
    tts_down: set[str] = field(default_factory=set)
    #: Who the speech service answers speaks a line asked with no speaker (the pod's choice: Viva's own
    #: on-prem voice or Vela, owner decision 183); None: it names none, as the cloud service.
    unnamed_speaker: str | None = None
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    headers: list[dict[str, str]] = field(default_factory=list)
    activity: list[int] = field(default_factory=list)
    # GET /internal/telemetry?since=: the calls this service made (the admin panel's endpoint drill-down).
    telemetry_calls: list[dict[str, Any]] = field(default_factory=list)
    #: The endpoint rows its GET /internal/telemetry reports (the real service lists each of its endpoints).
    telemetry_endpoints: list[dict[str, Any]] = field(default_factory=list)
    # GET /internal/gpu/status and POST /internal/gpu/warm (the on-demand GPU controller).
    gpu_state: str = "ready"
    gpu_enabled: bool = True
    gpu_eta_s: int | None = None
    gpu_cap_reached: bool = False
    gpu_last_error: str | None = None
    gpu_status_reachable: bool = True
    gpu_status_calls: int = 0
    gpu_warms: int = 0
    pending_medlog: list[dict[str, Any]] = field(default_factory=list)

    def gpu_status(self) -> dict[str, Any]:
        return {
            "state": self.gpu_state,
            "enabled": self.gpu_enabled,
            "eta_s": self.gpu_eta_s if self.gpu_state in ("launching", "loading") else None,
            "cap_reached": self.gpu_cap_reached,
            "last_error": self.gpu_last_error,
        }

    def _record(self, lane: str, body: dict[str, Any], outcome: str, out: Any) -> str:
        run_id = str(uuid.uuid4())
        self.pending_medlog.append(
            {
                "run_id": run_id,
                "lane": lane,
                "model_id": "test-model",
                "model_version": "1+prompt:test",
                "input_ref": "sha256:"
                + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
                "output_ref": "sha256:"
                + hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest(),
                "schema_valid": outcome != "invalid",
                "latency_ms": 5,
                "outcome": outcome,
                "session_id": body.get("session_id"),
            }
        )
        return run_id

    def _reply(
        self, lane: str, body: dict[str, Any], status: int, out: dict[str, Any], valid: bool = True
    ) -> httpx.Response:
        if status != 200:
            run_id = self._record(lane, body, "error", None)
            return httpx.Response(
                status, json={"error": {"code": "upstream", "retryable": True}, "run_id": run_id}
            )
        if not body.get("ai_processing_cross_border"):
            run_id = self._record(lane, body, "no_consent", None)
            return httpx.Response(503, json={"error": {"code": "no_consent"}, "run_id": run_id})
        run_id = self._record(lane, body, "ok" if valid else "invalid", out)
        return httpx.Response(200, json={**out, "run_id": run_id})

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/internal/voice/anonymise":
            self.headers.append(dict(request.headers))
            self.voice_audio.append((request.headers["content-type"], request.content))
            if self.voice_status != 200:
                return httpx.Response(self.voice_status, json={"code": self.voice_code})
            if request.headers["content-type"] == "audio/wav":  # the pod's local lane: WAV back
                out = b"RIFF" + hashlib.sha256(request.content).digest()
                return httpx.Response(200, content=out, headers={"Content-Type": "audio/wav"})
            out = b"ID3" + hashlib.sha256(request.content).digest()
            return httpx.Response(200, content=out, headers={"Content-Type": "audio/mpeg"})
        body = json.loads(request.content or b"{}")
        if path == "/tts":
            self.headers.append(dict(request.headers))
            self.tts_requests.append(body)
            if body.get("speaker", "viva") in self.tts_down:
                return httpx.Response(503, json={"error": {"code": "voice_unavailable"}})
            sha = hashlib.sha256(body["text_tr"].encode()).hexdigest()
            said = body.get("speaker") or self.unnamed_speaker
            return httpx.Response(
                200, json={"clip_url": f"/api/v1/clips/{sha}.mp3?v=fp"} | ({"speaker": said} if said else {})
            )
        if path == "/internal/models":  # which lanes are on (the ranker is off on the pod by design)
            self.models_calls += 1
            lanes = [
                {"lane": n, "enabled": n != "ranker" or self.ranker_enabled} for n in ("ranker", "planner")
            ]
            return httpx.Response(200, json={"lanes": lanes, "gpu": self.gpu_state})
        if path == "/internal/telemetry":
            since = float(request.url.params.get("since") or 0)
            return httpx.Response(
                200,
                json={
                    "endpoints": list(self.telemetry_endpoints),
                    "calls": [c for c in self.telemetry_calls if c["ts"] > since],
                },
            )
        if path == "/internal/gpu/activity":
            self.activity.append(int(body["active_sessions"]))
            return httpx.Response(200, json={"ok": True})
        if path == "/internal/gpu/status":
            self.gpu_status_calls += 1
            if not self.gpu_status_reachable:
                return httpx.Response(503, json={"error": {"code": "unavailable"}})
            return httpx.Response(200, json=self.gpu_status())
        if path == "/internal/gpu/warm":
            self.gpu_warms += 1
            if not self.gpu_enabled:
                return httpx.Response(409, json={"error": {"code": "gpu_controller_disabled"}})
            if self.gpu_cap_reached:
                return httpx.Response(409, json={"error": {"code": "daily_runtime_cap_reached"}})
            if self.gpu_state == "cold":
                self.gpu_state = "launching"
            return httpx.Response(202, json=self.gpu_status())
        self.calls.append((path, body))
        self.headers.append(dict(request.headers))
        if path == "/internal/rank":
            if self.rank_delay_s:
                await asyncio.sleep(self.rank_delay_s)
            pool = body["eligible"]
            groups = [c.get("precedence", 0) for c in body.get("candidates") or []]
            if groups:  # ranker.v2: orders within the first precedence group only
                pool = [c["item_id"] for c in body["candidates"] if c.get("precedence", 0) == min(groups)]
            item = self.rank_item if self.rank_item is not None else (pool or [None])[-1]
            out = {"item_id": item}
            if self.rank_reasoning is not None:
                out["reasoning"] = self.rank_reasoning
            return self._reply("ranker", body, self.rank_status, out)
        if path == "/internal/rank/plan":
            if self.rank_plan_delay_s:
                await asyncio.sleep(self.rank_plan_delay_s)
            ctx = body.get("context") or {}
            done = {a["item_id"] for a in ctx.get("answers") or []} | set(ctx.get("answered") or [])
            done |= set(ctx.get("asked") or [])
            allowed = [i for i in body["eligible"] if i not in done]
            n = len(allowed)
            scores = [
                {
                    "item_id": i,
                    "value": 1.0 if i == self.rank_plan_best else round((k + 1) / (n + 1), 3),
                    "discriminates": [0],
                }
                for k, i in enumerate(allowed)
            ]
            out = {
                "hypotheses": list(self.rank_plan_hypotheses),
                "scores": scores,
                "completion_tokens": 9 * n,
            }
            return self._reply("ranker", body, self.rank_plan_status, out)
        if path == "/internal/extract":
            # A model that thinks: ``extract_delay_s`` seconds, or until a test sets it back to 0.
            started = asyncio.get_running_loop().time()
            while self.extract_delay_s and asyncio.get_running_loop().time() - started < self.extract_delay_s:
                await asyncio.sleep(0.05)
            known = {c["item_id"] for c in body.get("catalogue", [])}
            kept = [f for f in self.extract_facts if f.get("item_id") in known]
            out = {"facts": kept, "yellow_review_candidates": []}
            valid = len(kept) == len(self.extract_facts)
            return self._reply("extraction", body, self.extract_status, out, valid)
        if path == "/internal/plan":
            if self.plan_delay_s:
                await asyncio.sleep(self.plan_delay_s)
            return self._reply("planner", body, self.plan_status, {"add_items": self.plan_items})
        if path == "/internal/interpret":
            if self.interpret_delay_s:
                await asyncio.sleep(self.interpret_delay_s)
            return self._reply("extraction", body, self.interpret_status, dict(self.interpret_out))
        if path == "/internal/list-name":
            return self._reply("extraction", body, 200, dict(self.list_name_out))
        if path == "/internal/summarise":
            out = {"readback_text_tr": self.summary_text, "source": "llm"}
            return self._reply("summary", body, 200, out)
        return httpx.Response(404)

    async def drain(self, post: Callable[[dict[str, Any]], Awaitable[Any]]) -> None:
        """Deliver queued MEDLOG records, as the inference MedlogWriter does after each call."""
        while self.pending_medlog:
            await post(self.pending_medlog.pop(0))

    def paths(self) -> list[str]:
        return [p for p, _ in self.calls]


def network(issuer: IssuerDouble, inference: InferenceDouble) -> httpx.AsyncClient:
    async def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.url.host == "kc.test" and request.url.path.startswith("/admin/realms/"):
            return issuer.admin(request)
        if url.startswith(ISSUER_BASE):
            if not issuer.available:
                return httpx.Response(503)
            if url.endswith("/protocol/openid-connect/token"):
                return issuer.admin(request)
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
