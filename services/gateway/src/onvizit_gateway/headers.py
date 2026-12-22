"""The security headers of every response.

The set is the one the edge proxy and the Node servers send today (infra/caddy/Caddyfile,
apps/*/next.config.ts). Two things differ on the pod:

- The Content-Security-Policy of a page allows the framework's inline scripts by hash, from the
  `csp.json` that travels with the static export (docs/static-export.md). There is no nonce, because
  there is no per-request rendering.
- Strict-Transport-Security is off unless `gateway.hsts_max_age` is set, and is never sent over plain
  HTTP. The panels are reached by address and port: browsers ignore the header for an address, and for
  a host name it would also force HTTPS on every other port of that host and lock the kiosk out if the
  scheme is later switched to HTTP in the admin panel.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping
from pathlib import Path

logger = logging.getLogger("onvizit_gateway")

_HASH_SOURCE = re.compile(r"^'sha(256|384|512)-[A-Za-z0-9+/]+={0,2}'$")
_PERMISSIONS = "microphone=({mic}), camera=(), geolocation=(), payment=(), usb=(), interest-cohort=()"
_PANEL: dict[str, dict[str, str]] = {
    "booth": {
        "Permissions-Policy": _PERMISSIONS.format(mic="self"),
        "X-Robots-Tag": "noindex, nofollow",
    },
    "admin": {
        "Permissions-Policy": _PERMISSIONS.format(mic=""),
        "X-Robots-Tag": "noindex, nofollow, noarchive",
    },
}
_COMMON = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}
# For everything that is not a page (assets, API answers): the structural policy of the edge today.
STRUCTURAL_CSP = "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'"
_DROPPED = {b"server", b"x-powered-by"}

Header = tuple[bytes, bytes]


def load_csp_sources(web_root: Path) -> dict[str, list[str]]:
    """Reads `csp.json`. Anything that is not a quoted hash is refused whole: the policy never loosens."""
    empty: dict[str, list[str]] = {"script-src": [], "style-src": []}
    try:
        raw = json.loads((web_root / "csp.json").read_text(encoding="utf-8"))
        found = {key: list(raw.get(key, [])) for key in empty}
    except FileNotFoundError:
        logger.warning("csp_file_missing inline scripts of the pages will be blocked")
        return empty
    except (OSError, ValueError, TypeError, AttributeError):
        logger.warning("csp_file_unreadable inline scripts of the pages will be blocked")
        return empty
    if not all(isinstance(s, str) and _HASH_SOURCE.match(s) for values in found.values() for s in values):
        logger.warning("csp_file_refused it holds a source that is not a hash")
        return empty
    return found


def content_security_policy(sources: Mapping[str, Iterable[str]]) -> str:
    """The page policy of docs/static-export.md: own origin and hashed inline scripts, nothing else."""
    script = " ".join(["'self'", *sources.get("script-src", [])])
    style = " ".join(["'self'", *sources.get("style-src", [])])
    return "; ".join(
        [
            "default-src 'self'",
            f"script-src {script}",
            f"style-src {style}",
            "style-src-attr 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "media-src 'self' blob:",
            "font-src 'self'",
            "connect-src 'self'",
            "worker-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


def security_headers(
    headers: Iterable[Header], *, panel: str, scheme: str, html_csp: str, hsts_max_age: int
) -> list[Header]:
    """The response headers with the security set applied; our values replace any from upstream."""
    ours = {**_COMMON, **_PANEL[panel]}
    kept = list(headers)
    is_page = any(k.lower() == b"content-type" and v.lower().startswith(b"text/html") for k, v in kept)
    ours["Content-Security-Policy"] = html_csp if is_page else STRUCTURAL_CSP
    if is_page:
        # RB-66: no HTML document is kept by the browser, whoever served it.
        ours["Cache-Control"] = "no-store"
    if scheme == "https" and hsts_max_age > 0:
        ours["Strict-Transport-Security"] = f"max-age={hsts_max_age}"
    replaced = {name.lower().encode("ascii") for name in ours} | _DROPPED | {b"strict-transport-security"}
    out = [(k, v) for k, v in kept if k.lower() not in replaced]
    out.extend((name.lower().encode("ascii"), value.encode("ascii")) for name, value in ours.items())
    return out
