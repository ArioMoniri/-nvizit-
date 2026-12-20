"""The optional de-identification service of research transcripts (owner decision 102; contract 7.5).

Off by default (``research.deid_mode = off``). When the hospital runs a de-identification service of its own,
the administrator sets its address (``research.deid_url``, on the pod network only) and a mode:

- ``json``: ``POST {url}`` with ``{"text": …}``; the answer's text is read from the first of
  :data:`TEXT_PATHS` present (``text``, ``deidentified_text``, ``anonymized_text``, ``result.text``, …);
- ``text``: ``POST {url}`` with the text as ``text/plain``; the answer's body is the text.

It runs after the built-in anonymiser, on text that has already been through it, so it can only remove more.
A failure never stores the text unchanged: the caller leaves that text out. The text is never logged and an
error carries a closed code only.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

import httpx

from onvizit_api.canonical import iso, utcnow

MODES = ("off", "json", "text")
TEXT_PATHS = (
    "text",
    "deidentified_text",
    "deidentified",
    "anonymized_text",
    "anonymized",
    "redacted_text",
    "redacted",
    "result.text",
    "output.text",
    "output",
)
TIMEOUT_S = 10.0
#: Fixed probe text: no patient-like content (contract section 6.3).
PROBE_TEXT = "Merhaba"
_ENDPOINT = {"onvizit_endpoint": "deid"}


class DeidError(Exception):
    """``code``: ``unreachable``, ``timeout``, ``http_4xx``, ``http_5xx`` or ``bad_response``."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def enabled(values: Mapping[str, Any]) -> bool:
    return values.get("research.deid_mode", "off") != "off" and bool(values.get("research.deid_url"))


def _lookup(body: Any, path: str) -> Any:
    for part in path.split("."):
        if not isinstance(body, dict) or part not in body:
            return None
        body = body[part]
    return body


def read_text(body: Any) -> tuple[str, str]:
    """(text, the key it was read from)."""
    for path in TEXT_PATHS:
        value = _lookup(body, path)
        if isinstance(value, str):
            return value, path
    raise DeidError("bad_response")


async def _call(client: httpx.AsyncClient, values: Mapping[str, Any], text: str) -> httpx.Response:
    url, mode = values["research.deid_url"], values["research.deid_mode"]
    try:
        if mode == "json":
            resp = await client.post(url, json={"text": text}, timeout=TIMEOUT_S, extensions=_ENDPOINT)
        else:
            resp = await client.post(
                url,
                content=text.encode(),
                headers={"Content-Type": "text/plain; charset=utf-8"},
                timeout=TIMEOUT_S,
                extensions=_ENDPOINT,
            )
    except httpx.TimeoutException:
        raise DeidError("timeout") from None
    except (httpx.HTTPError, httpx.InvalidURL):
        raise DeidError("unreachable") from None
    if resp.status_code >= 500:
        raise DeidError("http_5xx")
    if resp.status_code >= 400:
        raise DeidError("http_4xx")
    return resp


def _parse(resp: httpx.Response, mode: str) -> tuple[str, str]:
    if mode == "text":
        return resp.text, ""
    try:
        return read_text(resp.json())
    except ValueError:
        raise DeidError("bad_response") from None


async def deidentify(client: httpx.AsyncClient, values: Mapping[str, Any], text: str) -> str:
    """``text`` as the service returns it; unchanged while it is off. :class:`DeidError` on failure."""
    if not enabled(values) or not text.strip():
        return text
    resp = await _call(client, values, text)
    return _parse(resp, values["research.deid_mode"])[0]


async def probe(client: httpx.AsyncClient, values: Mapping[str, Any]) -> dict[str, Any]:
    """The admin probe: the fixed word through the service; the mode and where the text was found."""
    started = time.monotonic()

    def result(ok: bool, code: str | None, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        out = {
            "target": "deid",
            "ok": ok,
            "latency_ms": max(0, round((time.monotonic() - started) * 1000)),
            "code": None if ok else code,
            "checked_at": iso(utcnow()),
        }
        return out | ({"detail": detail} if detail else {})

    if not enabled(values):
        return result(False, "not_configured")
    mode = values["research.deid_mode"]
    detail: dict[str, Any] = {"request": {"mode": mode}}
    try:
        resp = await _call(client, values, PROBE_TEXT)
        detail["response"] = {
            "status": resp.status_code,
            "content_type": resp.headers.get("content-type", "").split(";")[0].strip(),
        }
        _, path = _parse(resp, mode)
    except DeidError as exc:
        return result(False, exc.code, detail)
    detail["response"]["text_path"] = path
    return result(True, None, detail)
