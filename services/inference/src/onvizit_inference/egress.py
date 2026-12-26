"""Outbound network allow-list.

The inference service may only talk to: the configured LLM endpoint(s), ElevenLabs (REST and
realtime WebSocket host), the speech endpoints of the ``http`` adapters when set, the object store,
services/api, the Lambda Cloud API and the cloud video provider (plus the upload and result hosts its
answers name). An address changed in the admin panel is admitted when it is applied. The managed GPU
instance's host is added at runtime by the GPU controller and removed again on terminate.

Every outbound HTTP request goes through :class:`EgressGuardTransport`; WebSocket URLs are checked
with :meth:`EgressPolicy.check_url` before connecting.

An address admitted from the panel (:meth:`EgressPolicy.allow_on_net`) may name a host: every connection to
it resolves the name, checks that each address is on the pod network and connects to a checked address,
with TLS and the ``Host`` header still on the name (``onvizit_obs.onnet``). Such a host never goes through an
egress proxy.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Callable, Iterable, Mapping
from urllib.parse import urlsplit

import httpx
from onvizit_obs import onnet
from onvizit_obs.endpoints import EndpointTelemetry, TelemetryTransport

from onvizit_inference import step_wiring
from onvizit_inference.config import Settings


class EgressDeniedError(httpx.TransportError):
    """Raised when code tries to reach a host outside the allow-list."""


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


class EgressPolicy:
    def __init__(
        self,
        static_hosts: Iterable[str],
        on_deny: Callable[[], None] | None = None,
        guard: onnet.OnNetGuard | None = None,
    ) -> None:
        self.on_deny = on_deny
        self.guard = guard or onnet.GUARD
        self._static = {h.lower() for h in static_hosts if h}
        self._dynamic: set[str] = set()
        self._lock = threading.Lock()
        # host:port -> SHA-256 of the key an endpoint may keep using once its certificate has expired
        # (``<endpoint>.tls_pin_sha256``, set by an admin in the panel; onvizit_obs.tlspin).
        self._pins: dict[str, str] = {}

    @classmethod
    def from_settings(cls, settings: Settings) -> EgressPolicy:
        hosts = {
            host_of(settings.api_base_url),
            host_of(settings.elevenlabs_base_url),
            host_of(settings.elevenlabs_ws_url),
            *(h.lower() for h in settings.llm_extra_allowed_hosts),
        }
        if settings.llm_base_url:
            hosts.add(host_of(settings.llm_base_url))
        # Speech endpoints of the ``http`` adapters (the on-prem pod); nothing is added when unset.
        if settings.stt_adapter == "http" and settings.stt_url:
            hosts.add(host_of(settings.stt_url))
        if settings.tts_adapter == "http" and settings.tts_url:
            hosts.add(host_of(settings.tts_url))
        # Video endpoints of the question catalogue: the on-prem generator when set, and the cloud video
        # provider's API (its upload and result hosts are admitted per job, mascot/higgsfield.py).
        if settings.mascot_generator_url:
            hosts.add(host_of(settings.mascot_generator_url))
        hosts.add(host_of(settings.higgsfield_base_url))
        if settings.gpu_enabled:
            hosts.add(host_of(settings.lambda_base_url))
        if settings.openbao_addr:
            hosts.add(host_of(settings.openbao_addr))
        if settings.clip_store == "s3":
            if settings.s3_endpoint_url:
                hosts.add(host_of(settings.s3_endpoint_url))
            elif settings.clip_bucket:
                hosts.add(f"{settings.clip_bucket}.s3.{settings.s3_region}.amazonaws.com")
                hosts.add(f"s3.{settings.s3_region}.amazonaws.com")
        policy = cls(hosts)
        if settings.deployment == "onprem":
            # On the pod every endpoint of the bootstrap file is the hospital's own: a host name there is
            # checked on every connection as a panel address is.
            for url in (
                settings.llm_base_url,
                settings.stt_url,
                settings.tts_url,
                settings.mascot_generator_url,
            ):
                if url:
                    policy.guard.require(host_of(url))
        return policy

    def allow_dynamic(self, host: str) -> None:
        with self._lock:
            self._dynamic.add(host.lower())

    def allow_on_net(self, url: str) -> None:
        """An endpoint address set in the panel: its host is allowed, and every connection to it is checked
        to stay on the pod network (a host name resolving to a public address is refused when connecting)."""
        host = host_of(url)
        if host:
            self.allow_dynamic(host)
            self.guard.require(host)

    def revoke_dynamic(self, host: str) -> None:
        with self._lock:
            self._dynamic.discard(host.lower())

    def set_pins(self, pins: Mapping[str, str]) -> None:
        with self._lock:
            self._pins = {k.lower(): v for k, v in pins.items() if k and v}

    def pins(self) -> dict[str, str]:
        with self._lock:
            return dict(self._pins)

    def is_allowed(self, host: str) -> bool:
        host = host.lower()
        with self._lock:
            return bool(host) and (host in self._static or host in self._dynamic)

    def denied(self) -> None:
        if self.on_deny is not None:
            self.on_deny()

    def check_url(self, url: str) -> None:
        """Before a WebSocket connects: the host is allowed and, when it is a panel address, still resolves
        to the pod network only."""
        host = host_of(url)
        if not self.is_allowed(host):
            self.denied()
            raise EgressDeniedError(f"egress to host not in allow-list: {host or '<none>'}")
        if self.guard.required(host):
            try:
                self.guard.addresses(host)
            except onnet.OffNetError as exc:
                self.denied()
                raise EgressDeniedError(f"egress to host off the pod network: {host}") from exc

    @property
    def hosts(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._static | self._dynamic)


class EgressGuardTransport(httpx.AsyncBaseTransport):
    def __init__(self, policy: EgressPolicy, inner: httpx.AsyncBaseTransport | None = None) -> None:
        self._policy = policy
        self._inner = inner or onnet.pinned_transport(policy.pins, policy.guard)
        # A custom transport bypasses httpx's own proxy-from-env handling, so honour HTTPS_PROXY /
        # NO_PROXY here: deployments that route egress through a forward proxy keep working.
        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
        self._proxied = httpx.AsyncHTTPTransport(proxy=proxy) if proxy and inner is None else None
        no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
        self._no_proxy = tuple(h.strip().lstrip(".").lower() for h in no_proxy.split(",") if h.strip())

    def _bypass_proxy(self, host: str) -> bool:
        host = host.lower()
        return any(n == "*" or host == n or host.endswith("." + n) for n in self._no_proxy)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not self._policy.is_allowed(request.url.host):
            self._policy.denied()
            raise EgressDeniedError(f"egress to host not in allow-list: {request.url.host}", request=request)
        on_net = self._policy.guard.required(request.url.host)
        if self._proxied is not None and not on_net and not self._bypass_proxy(request.url.host):
            return await self._proxied.handle_async_request(request)
        try:
            return await self._inner.handle_async_request(request)
        except onnet.OffNetError as exc:  # the name resolved off the pod network when connecting
            self._policy.denied()
            raise EgressDeniedError(
                f"egress to host off the pod network: {request.url.host}", request=request
            ) from exc

    async def aclose(self) -> None:
        await self._inner.aclose()
        if self._proxied is not None:
            await self._proxied.aclose()


def guarded_client(
    policy: EgressPolicy,
    *,
    timeout: float = 10.0,
    telemetry: EndpointTelemetry | None = None,
    names: Mapping[str, str] | None = None,
    **kwargs: object,
) -> httpx.AsyncClient:
    """The only way src/ code creates an outbound HTTP client. With ``telemetry`` every request is recorded
    under the endpoint ``names`` gives its ``host:port`` or host (``other`` when none)."""
    transport: httpx.AsyncBaseTransport = EgressGuardTransport(policy)
    if telemetry is not None:
        table = names or {}
        transport = TelemetryTransport(transport, telemetry, table, default="other")
    transport = step_wiring.transport(transport, names or {})  # a span per call made inside a trace
    return httpx.AsyncClient(
        transport=transport,
        timeout=timeout,
        follow_redirects=False,
        headers={"User-Agent": "onvizit-inference/1.0"},
        **kwargs,  # type: ignore[arg-type]
    )
