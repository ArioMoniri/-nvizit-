"""Error reports to GlitchTip (Sentry-compatible) for every Önvizit Python service.

On only when ``SENTRY_DSN`` is set (compose: ``GLITCHTIP_DSN``; never committed). Nothing that could carry
patient data leaves the process: :func:`scrub_event` runs as ``before_send`` and keeps only the exception
type, code locations (file, function, module, line), release, environment, service and runtime context.
Request bodies, query strings, cookies, headers, user data, exception messages, log parameters, local
variables, source lines, breadcrumbs and extra data are dropped. Ids in URLs and transaction names are
masked. No tracing: spans go to the OTel pipeline, which has its own redaction.
"""

from __future__ import annotations

import os
import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

_FRAME_KEYS = ("filename", "function", "module", "lineno", "colno", "in_app")
_KEEP_CONTEXTS = ("runtime", "os", "device", "trace")
_KEEP_TAGS = ("service", "environment", "release", "lane", "route", "status_class", "error_id")
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_LONG_NUM = re.compile(r"\d{5,}")
_TAG_VALUE = re.compile(r"^[A-Za-z0-9_.:/\-]{1,64}$")
# Structured log templates as the services write them: "event_name key=%s key=%s". Anything else
# (f-strings, prose) may carry free text and is dropped.
_LOG_TEMPLATE = re.compile(r"^[a-z0-9_.]{1,64}(?: [a-z0-9_.]{1,32}=%[sdrf])*$")


def _mask(text: str) -> str:
    return _LONG_NUM.sub("…", _UUID.sub("…", text))


def _url(raw: Any) -> str | None:
    if not isinstance(raw, str) or not raw:
        return None
    parts = urlsplit(raw)
    return urlunsplit((parts.scheme, parts.netloc.rpartition("@")[2], _mask(parts.path), "", ""))


def _frames(stacktrace: Any) -> dict[str, Any] | None:
    if not isinstance(stacktrace, dict):
        return None
    frames = [
        {k: f[k] for k in _FRAME_KEYS if k in f and isinstance(f[k], (str, int, bool))}
        for f in stacktrace.get("frames") or []
        if isinstance(f, dict)
    ]
    return {"frames": frames}


def _exception(exc: Any) -> dict[str, Any] | None:
    if not isinstance(exc, dict):
        return None
    out: dict[str, Any] = {}
    for key in ("type", "module"):
        if isinstance(exc.get(key), str):
            out[key] = exc[key][:200]
    st = _frames(exc.get("stacktrace"))
    if st is not None:
        out["stacktrace"] = st
    mech = exc.get("mechanism")
    if isinstance(mech, dict):
        out["mechanism"] = {k: mech[k] for k in ("type", "handled") if k in mech}
    return out


def scrub_event(event: dict[str, Any], hint: dict[str, Any] | None) -> dict[str, Any] | None:
    """``before_send``: a new event with allow-listed, PHI-free fields only."""
    out: dict[str, Any] = {}
    for key in ("event_id", "timestamp", "platform", "level", "logger", "release", "environment", "dist"):
        if isinstance(event.get(key), str):
            out[key] = event[key]
    for key in ("sdk", "modules"):
        if key in event:
            out[key] = event[key]
    if isinstance(event.get("transaction"), str):
        out["transaction"] = _mask(event["transaction"])[:200]
    # The log call's template only ("upstream_error code=%s"), never its arguments or formatted text.
    entry = event.get("logentry")
    if isinstance(entry, dict) and isinstance(entry.get("message"), str):
        if _LOG_TEMPLATE.match(entry["message"]):
            out["logentry"] = {"message": entry["message"]}
    req = event.get("request")
    if isinstance(req, dict):
        clean = {k: v for k, v in (("method", req.get("method")), ("url", _url(req.get("url")))) if v}
        if clean:
            out["request"] = clean
    values = (
        (event.get("exception") or {}).get("values") if isinstance(event.get("exception"), dict) else None
    )
    if isinstance(values, list):
        out["exception"] = {"values": [e for e in (_exception(v) for v in values) if e is not None]}
    contexts = event.get("contexts")
    if isinstance(contexts, dict):
        kept = {k: contexts[k] for k in _KEEP_CONTEXTS if isinstance(contexts.get(k), dict)}
        if kept:
            out["contexts"] = kept
    tags = event.get("tags")
    if isinstance(tags, dict):
        kept_tags = {
            k: v for k, v in tags.items() if k in _KEEP_TAGS and isinstance(v, str) and _TAG_VALUE.match(v)
        }
        if kept_tags:
            out["tags"] = kept_tags
    return out


def _drop_breadcrumb(crumb: dict[str, Any], hint: dict[str, Any]) -> None:
    return None


def _init(**options: Any) -> None:
    import sentry_sdk
    from sentry_sdk.integrations.atexit import AtexitIntegration
    from sentry_sdk.integrations.dedupe import DedupeIntegration
    from sentry_sdk.integrations.excepthook import ExcepthookIntegration
    from sentry_sdk.integrations.threading import ThreadingIntegration

    # No auto-enabled integrations: nothing patches HTTP clients, databases or logging (log records never
    # become events or breadcrumbs). Unhandled request errors are captured by onvizit_obs.errors.
    sentry_sdk.init(
        default_integrations=False,
        integrations=[
            AtexitIntegration(),
            DedupeIntegration(),
            ExcepthookIntegration(),
            ThreadingIntegration(),
        ],
        **options,
    )


def setup_error_tracking(service: str, *, release: str | None = None, environment: str | None = None) -> bool:
    """Starts GlitchTip reporting when ``SENTRY_DSN`` is set; returns whether it is on."""
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    _init(
        dsn=dsn,
        release=release or None,
        environment=environment or None,
        server_name=service,
        send_default_pii=False,
        include_local_variables=False,
        include_source_context=False,
        max_breadcrumbs=0,
        before_breadcrumb=_drop_breadcrumb,
        before_send=scrub_event,
        traces_sample_rate=0,
        attach_stacktrace=False,
    )
    return True
