"""Generic proxy to the API on loopback.

There is no per-endpoint code and no authentication here: the method, path, query, body and cookies go
to the API as they came, and its status, headers and body come back as they are. The API decides who
may do what. Only the configured prefixes are forwarded, and a path that could climb out of a prefix
is refused before any request is made.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

import httpx
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

logger = logging.getLogger("onvizit_gateway")

# Connection-level headers are not passed on in either direction (RFC 9110, section 7.6.1).
HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
# Who the caller is and how they reached us is stated by the gateway alone; a browser cannot claim it.
CALLER_CLAIMS = {
    "forwarded",
    "x-forwarded-for",
    "x-forwarded-host",
    "x-forwarded-proto",
    "x-forwarded-port",
    "x-real-ip",
    "x-onvizit-listener",
}
#: Set by the gateway on what reached its plain-HTTP loopback listener (the kiosks' SSH tunnel), so the API
#: knows the page is http://localhost: its cookies carry no ``Secure`` flag and no ``__Host-`` name there.
LISTENER_HEADER = "x-onvizit-listener"
LOOPBACK_LISTENER = "loopback-http"
#: The scope key the gateway marks such a connection with.
LISTENER_SCOPE = "onvizit.listener"
_NOT_FORWARDED = HOP_BY_HOP | CALLER_CLAIMS | {"host"}
_NOT_RETURNED = HOP_BY_HOP | {"server", "x-powered-by"}

# The same body the Node server answers today when the API cannot be reached.
UNREACHABLE = {
    "error": {
        "code": "upstream_unreachable",
        "message_tr": "Bağlantı kurulamadı. Lütfen tekrar deneyin.",
        "retryable": True,
    }
}


def forwardable_path(path: str) -> bool:
    """False for a path with an empty, `.` or `..` part: an HTTP client would fold it into another path."""
    if "\\" in path or "\x00" in path:
        return False
    return all(part not in ("", ".", "..") for part in path.split("/")[1:])


def caller_headers(scope: dict, scheme: str) -> dict[str, str]:
    """`X-Forwarded-*` as the gateway saw the connection."""
    client = scope.get("client")
    host = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"host"), "")
    out = {"x-forwarded-proto": scheme}
    if client:
        out["x-forwarded-for"] = str(client[0])
    if host:
        out["x-forwarded-host"] = host
    if scope.get(LISTENER_SCOPE) == LOOPBACK_LISTENER:
        out[LISTENER_HEADER] = LOOPBACK_LISTENER
    return out


def unreachable() -> JSONResponse:
    return JSONResponse(UNREACHABLE, status_code=502, headers={"Cache-Control": "no-store"})


async def forward(request: Request, client: httpx.AsyncClient, scheme: str) -> Response:
    scope = request.scope
    raw_path = scope.get("raw_path") or scope["path"].encode("utf-8")
    target = raw_path.split(b"?", 1)[0].decode("latin-1")
    query = scope.get("query_string", b"").decode("latin-1")
    headers = [(k, v) for k, v in request.headers.items() if k.lower() not in _NOT_FORWARDED]
    headers.extend(caller_headers(scope, scheme).items())
    has_body = "content-length" in request.headers or "transfer-encoding" in request.headers
    upstream_request = client.build_request(
        request.method,
        httpx.URL(str(client.base_url).rstrip("/") + target + (f"?{query}" if query else "")),
        headers=headers,
        content=request.stream() if has_body else None,
    )
    try:
        upstream = await client.send(upstream_request, stream=True)
    except httpx.HTTPError as exc:
        # The exception text can carry the address and the path; only its kind is logged.
        logger.warning("upstream_unreachable kind=%s", type(exc).__name__)
        return unreachable()
    out = [(k, v) for k, v in upstream.headers.multi_items() if k.lower() not in _NOT_RETURNED]

    async def body() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        except httpx.HTTPError as exc:
            logger.warning("upstream_cut_off kind=%s", type(exc).__name__)
        finally:
            await upstream.aclose()

    response = StreamingResponse(
        body(), status_code=upstream.status_code, background=BackgroundTask(upstream.aclose)
    )
    response.raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in out]
    if "cache-control" not in upstream.headers:
        response.headers["Cache-Control"] = "no-store"
    return response
