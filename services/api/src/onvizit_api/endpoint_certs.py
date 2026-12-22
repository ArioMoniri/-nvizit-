"""The certificates of the hospital's HTTPS endpoints, for the admin panel (*Bağlantılar*).

Each configured ``https`` endpoint (model, speech to text, text to speech and its second address, the
appointment service) is asked for its certificate (a TLS handshake; nothing is sent) and graded by
:func:`onvizit_obs.tlspin.expiry`: a warning 21, 7 and 1 days before it expires, and once it has expired
either a fail (closed: the endpoint is not used) or, when the admin pinned that key
(``<endpoint>.tls_pin_sha256``), a warning that it is used past expiry. The key's SHA-256 is shown so
the admin can copy it into the pin. No address is part of the answer.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from onvizit_obs import tlspin

#: (endpoint, address key, pin key)
ENDPOINTS = (
    ("model", "model.base_url", "model.tls_pin_sha256"),
    ("stt", "stt.url", "stt.tls_pin_sha256"),
    ("tts", "tts.url", "tts.tls_pin_sha256"),
    ("tts_secondary", "tts.secondary_url", "tts.tls_pin_sha256"),
    ("appointments", "appointments.url", "appointments.tls_pin_sha256"),
)


async def _one(name: str, url: str, pin: str, timeout: float) -> dict[str, Any]:
    entry: dict[str, Any] = {"endpoint": name, "pinned": bool(pin)}
    info = await asyncio.to_thread(tlspin.inspect, url, timeout)
    if info is None:
        return entry | {"status": "unknown", "code": "unreachable"}
    status, code, days = tlspin.expiry(info, pin)
    return entry | {
        "status": status,
        "code": code,
        "days_left": days,
        "not_after": info.not_after.isoformat().replace("+00:00", "Z"),
        "spki_sha256": info.spki_sha256,
    }


async def report(values: Mapping[str, Any], timeout: float = 3.0) -> dict[str, Any]:
    """``{"warn_days": [21, 7, 1], "endpoints": [...]}`` for every endpoint set to an ``https`` address."""
    jobs = [
        _one(name, str(values.get(url_key) or ""), str(values.get(pin_key) or ""), timeout)
        for name, url_key, pin_key in ENDPOINTS
        if str(values.get(url_key) or "").startswith("https://")
    ]
    return {"warn_days": list(tlspin.WARN_DAYS), "endpoints": list(await asyncio.gather(*jobs))}
