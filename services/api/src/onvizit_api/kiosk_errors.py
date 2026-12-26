"""Booth errors with a short reference code, for the admin panel's "Kiosk hataları" page.

Owner request: the patient never sees error details; the details go to the admin panel. Every error a
booth meets gets a reference code (``B-`` and four Crockford base32 characters, unique per kiosk and day)
made here on the server and returned in the error body (``error.reference``). The booth does not show it
yet: the patient-facing wording waits for the owner (it would change texts signed under decision 162).

Two ways in:

* the server answered a booth route with an error: the exception handlers are wrapped (:func:`install`),
  the error is classified, a row is written and ``reference`` is added to the body;
* the booth saw an error no server answer carries (``network``: nothing came back; ``client``: the answer
  could not be read) and reports it afterwards (``POST /api/v1/booth/errors``, routes_kiosk_errors).

A row holds the reference, the kiosk (rate-limit key and label), the time, the class, the endpoint as its
route template, the method, the error code, the HTTP status and the correlation id. Never a T.C. number,
an answer or any patient text: nothing from the request body is read. Rows are kept as audit rows are.

Some answers are normal outcomes, not errors, and get no row: no appointment found (``lookup_no_result``
unless the appointment service failed), an invalid T.C. number, a number outside the item's bounds, an
unknown research withdrawal code, and "staff were already called" on the staff call.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import secrets
import uuid
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from onvizit_obs import SafeError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse, Response

from onvizit_api.canonical import utcnow
from onvizit_api.models import BoothDevice, KioskError

logger = logging.getLogger("onvizit.kiosk_errors")

__all__ = [
    "CLASSES",
    "VOICE_STALLS",
    "classify",
    "install",
    "mark",
    "new_reference",
    "normalise_reference",
    "record",
    "template",
]

#: Crockford base32: no I, L, O or U, so a code read aloud or typed back cannot be mistaken.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
REFERENCE = re.compile(r"^B-[0-9A-HJKMNP-TV-Z]{4}$")
CLASSES = ("rate_limited", "lookup_failed", "start_failed", "network", "server", "client")
#: What the booth may report itself; every other class is the server's to decide.
BOOTH_CLASSES = ("network", "client")
#: 12-24 review D: a voice visit that stalled on the booth, reported as class ``client`` with one of these
#: codes and the speech socket's path as the endpoint. The booth reports each once per visit:
#: ``voice_mic_unavailable``: the microphone could not be opened (denied, missing, taken);
#: ``voice_socket_failed``: the speech socket did not open, or closed before the patient finished;
#: ``voice_no_narrative``: the narrative screen in voice mode got no transcript within the booth's wait.
#: Counted in ``onvizit_api_booth_voice_stalls_total`` as well as listed in Kiosk hataları.
VOICE_STALLS = ("voice_mic_unavailable", "voice_socket_failed", "voice_no_narrative")
VOICE_ENDPOINT = "/api/v1/sessions/{id}/stt"
#: Türkiye keeps one offset all year; the "day" a reference is unique in is the Istanbul day.
ISTANBUL = dt.timezone(dt.timedelta(hours=3))
#: Normal outcomes: the booth's own flow answers them, they are not errors.
NORMAL_CODES = frozenset({"lookup_no_result", "tc_invalid", "value_out_of_range", "withdrawal_code_unknown"})
#: Recorded, but the answer is left as it is: "no result" must read the same whether the appointment
#: service failed or there is no appointment (onprem-v1 section 5.3), so a failure carries no code there.
UNMARKED_CODES = frozenset({"lookup_no_result"})
START_ENDPOINTS = frozenset({"/api/v1/booth/sessions", "/api/v1/booth/sessions/{session_id}/resume"})
REPORT_ENDPOINT = "/api/v1/booth/errors"
BOOTH_TAGS = frozenset({"booth", "voice"})
_TRIES = 8
_CODE = re.compile(r"^[a-z0-9_]{1,64}$")
_CORRELATION = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_UUID = re.compile(r"^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$")
_SEGMENT = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
_ATTR = "kiosk_error_class"


def new_reference(choose: Callable[[str], str] = secrets.choice) -> str:
    return "B-" + "".join(choose(ALPHABET) for _ in range(4))


def normalise_reference(text: str) -> str:
    """What a search for ``text`` looks for: upper case, without the ``B-`` prefix, spaces or hyphens,
    with the Crockford look-alikes read as digits (O as 0, I and L as 1). Empty when nothing is left."""
    s = text.strip().upper()
    s = re.sub(r"[\s-]", "", s[2:] if s.startswith("B-") else s)
    if len(s) == 5 and s.startswith("B"):
        s = s[1:]
    s = s.translate(str.maketrans({"O": "0", "I": "1", "L": "1"}))
    return "".join(ch for ch in s if ch in ALPHABET)[:4]


def mark(exc: SafeError, error_class: str) -> SafeError:
    """Tell :func:`classify` which class an error is when its code alone does not say (the lookup
    answers "no result" both for "no appointment" and for "the service failed")."""
    if error_class not in CLASSES:
        raise ValueError(error_class)
    setattr(exc, _ATTR, error_class)
    return exc


def template(path: str) -> str:
    """A path the booth reported, as a template: no query, ids and long numbers replaced, at most 160
    characters. A T.C. number can never be stored this way (any run of five or more digits goes)."""
    path = path.split("?", 1)[0].split("#", 1)[0]
    parts = []
    for seg in path.split("/")[1:]:
        if _UUID.match(seg):
            parts.append("{id}")
        elif re.search(r"\d{5,}", seg) or not _SEGMENT.match(seg):
            parts.append("{x}")
        else:
            parts.append(seg)
    out = "/" + "/".join(parts)
    return out[:160] if out.startswith(("/api/", "/bff/")) else "{x}"


def _endpoint(request: Request) -> str:
    route = request.scope.get("route")
    return str(getattr(route, "path", "")) or "{unmatched}"


def is_booth_request(request: Request) -> bool:
    if not request.url.path.startswith("/api/v1/"):
        return False
    route = request.scope.get("route")
    if route is None:
        return True  # an address no route answers, asked by the booth
    return bool(BOOTH_TAGS & set(getattr(route, "tags", ()) or ())) and _endpoint(request) != REPORT_ENDPOINT


def classify(endpoint: str, status: int, code: str, exc: BaseException | None = None) -> str | None:
    """The class of a booth error, or None for a normal outcome."""
    if status >= 500:
        return "server"
    marked = getattr(exc, _ATTR, None)
    if marked in CLASSES:
        return str(marked)
    if code in NORMAL_CODES:
        return None
    if status == 429:
        # "Staff were already called in the last minute" is the staff call's normal answer.
        return None if endpoint.endswith("/staff-call") else "rate_limited"
    if endpoint in START_ENDPOINTS:
        return "start_failed"
    return "client"


def correlation_id(request: Request, body: dict[str, Any] | None = None) -> str:
    """The request's id: the gateway's ``X-Request-Id``, else the trace id, else the 500's error id,
    else a new one."""
    given = request.headers.get("x-request-id", "").strip()
    if _CORRELATION.match(given):
        return given
    from opentelemetry import trace

    ctx = trace.get_current_span().get_span_context()
    if ctx.is_valid:
        return format(ctx.trace_id, "032x")
    error_id = str((body or {}).get("error", {}).get("error_id", ""))
    return error_id if _CORRELATION.match(error_id) else uuid.uuid4().hex


async def kiosk_label(db: AsyncSession, kiosk: str) -> str:
    """The enrolled device's label, else the kiosk key without its prefix (the source address)."""
    kind, _, value = kiosk.partition(":")
    if kind == "device":
        try:
            label = (
                await db.execute(select(BoothDevice.label).where(BoothDevice.id == uuid.UUID(value)))
            ).scalar_one_or_none()
        except ValueError:
            label = None
        if label:
            return label[:64]
    return (value or kiosk)[:64]


async def record(
    sessionmaker: async_sessionmaker[AsyncSession],
    *,
    kiosk: str,
    error_class: str,
    endpoint: str,
    method: str,
    code: str,
    status: int,
    correlation: str,
    source: str,
    now: dt.datetime | None = None,
    choose: Callable[[str], str] = secrets.choice,
) -> str:
    """Write one row and return its reference code (a new one until it is free for this kiosk today)."""
    if error_class not in CLASSES:
        raise ValueError(error_class)
    at = now or utcnow()
    day = at.astimezone(ISTANBUL).date()
    async with sessionmaker() as db, db.begin():
        label = await kiosk_label(db, kiosk)
        for _ in range(_TRIES):
            reference = new_reference(choose)
            done = await db.execute(
                insert(KioskError)
                .values(
                    reference=reference,
                    day=day,
                    at=at,
                    kiosk=kiosk[:128],
                    kiosk_label=label,
                    error_class=error_class,
                    endpoint=endpoint[:160],
                    method=method[:8].upper(),
                    code=code[:64] if _CODE.match(code[:64]) else "other",
                    status=status,
                    correlation_id=correlation[:64],
                    source=source,
                )
                .on_conflict_do_nothing(constraint="kiosk_error_reference_per_day")
                .returning(KioskError.id)
            )
            if done.scalar_one_or_none() is not None:
                return reference
    raise RuntimeError("no free reference code")


Handler = Callable[[Request, Exception], Awaitable[Response]]


def _with_reference(inner: Handler) -> Handler:
    async def handler(request: Request, exc: Exception) -> Response:
        response = await inner(request, exc)
        if response.status_code < 400 or not isinstance(response, JSONResponse):
            return response
        if not is_booth_request(request):
            return response
        try:
            body = json.loads(bytes(response.body))
            error = body.get("error") if isinstance(body, dict) else None
            if not isinstance(error, dict):
                return response
            endpoint = _endpoint(request)
            code = str(error.get("code", ""))
            error_class = classify(endpoint, response.status_code, code, exc)
            if error_class is None:
                return response
            from onvizit_api.deps import kiosk_id, services

            reference = await record(
                services(request).sessionmaker,
                kiosk=kiosk_id(request),
                error_class=error_class,
                endpoint=endpoint,
                method=request.method,
                code=code,
                status=response.status_code,
                correlation=correlation_id(request, body),
                source="server",
            )
            if code in UNMARKED_CODES:
                return response
            error["reference"] = reference
        except Exception as e:  # noqa: BLE001 - recording never changes the answer the booth gets
            logger.warning("kiosk_error_record_failed type=%s", type(e).__name__)
            return response
        response.body = response.render(body)
        response.headers["content-length"] = str(len(response.body))
        return response

    return handler


def install(app: FastAPI, kinds: Iterable[type[Exception]] | None = None) -> None:
    """Wrap the error handlers already installed, so a booth error answer carries its reference code.
    Call after every other handler is installed."""
    for kind in kinds or (SafeError, StarletteHTTPException, RequestValidationError, Exception):
        inner = app.exception_handlers.get(kind)
        if inner is not None:
            app.add_exception_handler(kind, _with_reference(inner))  # type: ignore[arg-type]
