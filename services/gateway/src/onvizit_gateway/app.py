"""The gateway: one process per panel (patient booth, admin panel) on the port the installer chose.

    ONVIZIT_CONFIG_FILE=/opt/onvizit/etc/onvizit.toml onvizit-gateway --panel booth

It serves the static export, sets the security headers, hands `/api/v1/**` (booth) or `/admin/v1/**`
(admin) to the API on loopback and relays the speech WebSocket. It holds no login and no per-endpoint
code. Its log lines carry the method, the status and the time taken; never a path, a query string, a
header or an address.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import ipaddress
import logging
import os
import re
import socket
import sys
import time
from collections.abc import Awaitable, Callable, Mapping, MutableMapping
from contextlib import asynccontextmanager
from typing import Any

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route, WebSocketRoute
from starlette.websockets import WebSocket

from . import __version__, proxy, static, ws
from .config import ConfigError, GatewaySettings, load_settings
from .headers import content_security_policy, load_csp_sources, security_headers
from .tls import TlsError, access_note, ensure_certificate

logger = logging.getLogger("onvizit_gateway")
access_logger = logging.getLogger("onvizit_gateway.access")

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]
KIND = "onvizit.kind"
# These libraries log full addresses (path and query) at INFO and headers at DEBUG.
QUIET_LOGGERS = ("httpx", "httpcore", "websockets", "websockets.client")
METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
LOGGED_METHODS = {*METHODS, "WS"}


_INTERNAL_ERROR = JSONResponse(
    {"error": {"code": "internal_error"}}, status_code=500, headers={"Cache-Control": "no-store"}
)


async def _internal_error(request: Request, exc: Exception) -> Response:
    return _INTERNAL_ERROR


class PortInUse(RuntimeError):
    """The configured port is taken by another process."""


class Envelope:
    """Outermost layer: address list, security headers, one log line per request, no traceback sent."""

    def __init__(
        self, app: Callable[[Scope, Receive, Send], Awaitable[None]], settings: GatewaySettings
    ) -> None:
        self.app = app
        self.settings = settings
        self.networks = [ipaddress.ip_network(cidr) for cidr in settings.allowed_cidrs]
        self.html_csp = content_security_policy(load_csp_sources(settings.web_root))

    def allowed(self, scope: Scope) -> bool:
        if not self.networks:
            return True
        try:
            address = ipaddress.ip_address((scope.get("client") or ("",))[0])
        except ValueError:
            return False
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        # The peer address of the connection only; a forwarding header is never believed.
        return address.is_loopback or any(address in network for network in self.networks)

    def secure(self, headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
        cfg = self.settings
        return security_headers(
            headers, panel=cfg.panel, scheme=cfg.scheme, html_csp=self.html_csp, hsts_max_age=cfg.hsts_max_age
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            if not self.allowed(scope):
                self.log("refused", "WS", 403, time.perf_counter())
                await send({"type": "websocket.close", "code": ws.REFUSED})
                return
            await self.relay(scope, receive, send)
            return
        started = time.perf_counter()
        status = 0

        async def send_secured(message: MutableMapping[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                message = {**message, "headers": self.secure(list(message.get("headers", [])))}
            await send(message)

        if not self.allowed(scope):
            scope[KIND] = "refused"
            refusal = JSONResponse({"error": {"code": "address_not_allowed"}}, status_code=403)
            await refusal(scope, receive, send_secured)
        else:
            try:
                await self.app(scope, receive, send_secured)
            except Exception as exc:  # noqa: BLE001 - the last line of defence; nothing of the request is logged
                logger.error("request_failed kind=%s", type(exc).__name__)
                if status == 0:
                    await _INTERNAL_ERROR(scope, receive, send_secured)
        self.log(scope.get(KIND, "other"), scope.get("method", ""), status, started)

    async def relay(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = time.perf_counter()
        status = 403

        async def send_noting(message: MutableMapping[str, Any]) -> None:
            nonlocal status
            if message["type"] == "websocket.accept":
                status = 101
            await send(message)

        try:
            await self.app(scope, receive, send_noting)
        except Exception as exc:  # noqa: BLE001 - as above: the kind of failure only
            logger.error("socket_failed kind=%s", type(exc).__name__)
        self.log("ws", "WS", status, started)

    def log(self, kind: str, method: str, status: int, started: float) -> None:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        # The method is the caller's own text: only the known ones are written out.
        method = method if method in LOGGED_METHODS else "OTHER"
        access_logger.info(
            "request panel=%s kind=%s method=%s status=%d ms=%d",
            self.settings.panel,
            kind,
            method,
            status,
            elapsed_ms,
        )


_TRACEPARENT = re.compile(r"^00-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")


def _noted(request: Request, response: Response) -> Response:
    """A page the export does not have is the step tracer's ``gateway.static`` failing its
    ``gateway.route_known`` check (onvizit_obs.verifiers): one line with the booth's trace id, so
    ``onvizitctl trace explain`` and the log agree on where a booth address broke."""
    if response.status_code == 404:
        found = _TRACEPARENT.match(request.headers.get("traceparent", "").strip().lower())
        logger.warning(
            "step_check_failed step=gateway.static check=gateway.route_known trace_id=%s",
            found.group(1) if found else "none",
        )
    return response


def create_app(
    settings: GatewaySettings, *, upstream_transport: httpx.AsyncBaseTransport | None = None
) -> Callable[[Scope, Receive, Send], Awaitable[None]]:
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    @asynccontextmanager
    async def lifespan(app: Starlette):  # type: ignore[no-untyped-def]
        timeout = httpx.Timeout(settings.upstream_timeout_s, connect=5.0)
        limits = httpx.Limits(max_connections=512, max_keepalive_connections=64)
        # trust_env off: a proxy variable in the environment must never route patient traffic elsewhere.
        async with httpx.AsyncClient(
            base_url=settings.api_url,
            transport=upstream_transport,
            timeout=timeout,
            limits=limits,
            trust_env=False,
            follow_redirects=False,
        ) as client:
            app.state.client = client
            yield

    mounts = sorted(settings.mounts.items(), key=lambda item: -len(item[0]))

    async def healthz(request: Request) -> Response:
        request.scope[KIND] = "health"
        return JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})

    async def readyz(request: Request) -> Response:
        request.scope[KIND] = "health"
        try:
            ok = (await request.app.state.client.get("/readyz", timeout=5.0)).status_code == 200
            api = "ok" if ok else "not_ready"
        except httpx.HTTPError:
            ok, api = False, "unreachable"
        body = {"status": "ok" if ok else "unavailable", "api": api}
        return JSONResponse(body, status_code=200 if ok else 503, headers={"Cache-Control": "no-store"})

    async def version(request: Request) -> Response:
        request.scope[KIND] = "health"
        body = {"service": f"gateway-{settings.panel}", "version": __version__}
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    async def anything(request: Request) -> Response:
        path = request.scope["path"]
        if any(path.startswith(prefix) for prefix in settings.prefixes):
            request.scope[KIND] = "proxy"
            if not proxy.forwardable_path(path):
                return JSONResponse(
                    {"error": {"code": "not_found"}}, status_code=404, headers={"Cache-Control": "no-store"}
                )
            return await proxy.forward(request, request.app.state.client, settings.scheme)
        request.scope[KIND] = "static"
        for url, folder in mounts:
            if path.startswith(url + "/"):
                return _noted(request, static.serve(request, folder, path[len(url) :], not_found_page=False))
        return _noted(request, static.serve(request, settings.web_root, path))

    async def socket_relay(websocket: WebSocket) -> None:
        path = websocket.scope["path"]
        inside = any(path.startswith(prefix) for prefix in settings.prefixes)
        if not inside or not proxy.forwardable_path(path):
            await websocket.close(code=ws.REFUSED)
            return
        await ws.relay(websocket, settings.api_url, settings.scheme)

    routes = [
        Route("/healthz", healthz, methods=["GET"]),
        Route("/readyz", readyz, methods=["GET"]),
        Route("/version", version, methods=["GET"]),
        Route("/{path:path}", anything, methods=METHODS),
        WebSocketRoute("/{path:path}", socket_relay),
    ]
    app = Starlette(routes=routes, lifespan=lifespan, exception_handlers={Exception: _internal_error})
    return Envelope(app, settings)


def bind_socket(host: str, port: int) -> socket.socket:
    """Binds the listener before anything else starts: a taken port is one clear line, not a stack trace."""
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((host, port))
    except OSError as exc:
        sock.close()
        if exc.errno == errno.EADDRINUSE:
            raise PortInUse(f"port {port} on {host} is already in use") from None
        raise
    sock.set_inheritable(True)
    return sock


def build_server(settings: GatewaySettings) -> uvicorn.Server:
    tls: dict[str, Any] = {}
    if settings.scheme == "https":
        tls = {"ssl_certfile": str(settings.tls_cert), "ssl_keyfile": str(settings.tls_key)}
    config = uvicorn.Config(
        create_app(settings),
        # uvicorn's own access log prints the path and the query string; ours (Envelope.log) does not.
        access_log=False,
        server_header=False,
        # The gateway is the edge: forwarding headers from a browser are never believed.
        proxy_headers=False,
        # At INFO uvicorn also prints the path and query of every WebSocket handshake.
        log_level="warning",
        ws_max_size=ws.MAX_MESSAGE_BYTES,
        timeout_graceful_shutdown=10,
        **tls,
    )
    return uvicorn.Server(config)


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="onvizit-gateway", description="Önvizit pod gateway (one process per panel)."
    )
    parser.add_argument("--panel", choices=["booth", "admin"], help="which panel this process serves")
    args = parser.parse_args(argv)
    env = os.environ if env is None else env
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        settings = load_settings(args.panel, env)
        if settings.scheme == "https":
            hosts = [settings.public_host, settings.bind if settings.bind not in ("0.0.0.0", "::") else ""]  # noqa: S104
            made = ensure_certificate(
                settings.tls_cert, settings.tls_key, hosts=hosts, valid_days=settings.tls_valid_days
            )
            logger.info("tls_certificate %s", made)
    except (ConfigError, TlsError) as exc:
        print(f"onvizit-gateway: {exc}", file=sys.stderr)
        return 2
    try:
        sock = bind_socket(settings.bind, settings.port)
    except PortInUse as exc:
        hint = f"free it, or choose another with `onvizitctl ports assign` (access.{settings.panel}_port)"
        print(f"onvizit-gateway ({settings.panel}): {exc}; {hint}", file=sys.stderr)
        return 3
    print(
        access_note(
            panel=settings.panel, scheme=settings.scheme, host=settings.public_host, port=settings.port
        ),
        flush=True,
    )
    logger.info("listening panel=%s scheme=%s port=%d", settings.panel, settings.scheme, settings.port)
    try:
        with contextlib.suppress(KeyboardInterrupt):
            build_server(settings).run(sockets=[sock])
    finally:
        sock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
