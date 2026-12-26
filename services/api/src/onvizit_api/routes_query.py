"""``GET /api/v1/previsit``: the hospital's systems fetch the approved pre-visit record (contract section 17).

The caller is a system on the hospital network, not a kiosk and not a person: it presents the service
token ``previsit_query.token`` (set on *Ayarlar → Anahtarlar* or with ``onvizitctl secrets set``) as
``Authorization: Bearer <token>``, and the request must come from a loopback or private address.
"""

from __future__ import annotations

import hmac
import ipaddress
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError

from onvizit_api.deps import services, source_address
from onvizit_api.metrics import PREVISIT_QUERIES
from onvizit_api.previsit_query import QUERY_KEY, QueryService, parse_code, parse_day

router = APIRouter(prefix="/api/v1", tags=["previsit-query"])


def _on_network(address: str) -> bool:
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return False
    return found.is_loopback or found.is_private


async def _authorise(request: Request) -> str:
    """The caller as the audit names it (its address). Raises 403/401/503 before anything is read."""
    svc = services(request)
    address = source_address(request)
    if not _on_network(address):
        PREVISIT_QUERIES.labels(outcome="forbidden_network").inc()
        raise SafeError("forbidden_network", "Bu sorgu yalnız hastane ağından yapılabilir.", status_code=403)
    expected = ""
    if svc.secrets is not None:
        await svc.secrets.refresh()
        expected = svc.secrets.get(QUERY_KEY)
    if not expected:
        PREVISIT_QUERIES.labels(outcome="not_configured").inc()
        raise SafeError(
            "query_not_configured", "Sorgu anahtarı tanımlanmamış.", status_code=503, retryable=False
        )
    scheme, _, given = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.strip().encode(), expected.encode()):
        PREVISIT_QUERIES.labels(outcome="unauthorized").inc()
        raise SafeError(
            "unauthorized",
            "Sorgu anahtarı geçersiz.",
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )
    return f"addr:{address}"


@router.get("/previsit")
async def previsit(request: Request, response: Response) -> dict[str, Any]:
    actor = await _authorise(request)
    query = request.query_params
    try:
        patient_number = parse_code(query.get("patient_number"), "patient_number")
        doctor_code = parse_code(query.get("doctor_code"), "doctor_code")
        day = parse_day(query.get("date"))
        schema = {"": 2, "2": 2, "1": 1}.get(query.get("schema", ""), 0)
        if not schema:
            raise SafeError(
                "invalid_field", "Sorgu alanı geçersiz.", status_code=422, ids={"field": "schema"}
            )
    except SafeError:
        PREVISIT_QUERIES.labels(outcome="invalid").inc()
        raise
    svc = services(request)
    flow = svc.previsit
    field_map = flow.forms.by_version if flow is not None else (lambda _version: None)
    answer = await QueryService(svc.sessionmaker, svc.lookup, field_map).answer(
        patient_number, doctor_code, day, actor=actor, schema=schema
    )
    response.headers["Cache-Control"] = "no-store"
    return answer
