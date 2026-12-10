"""Patient-language error messages on booth session routes.

The error body keeps ``message_tr`` (Turkish, for staff and logs) and gains ``message`` in the
session language plus ``language`` when the session is not Turkish. Staff routes stay Turkish.
"""

from __future__ import annotations

import logging
import re
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from onvizit_obs import SafeError
from sqlalchemy import select

from onvizit_api.languages import patient_error
from onvizit_api.models import SessionProjection

logger = logging.getLogger("onvizit.errors")
_SESSION_ROUTE = re.compile(r"^/api/v1/sessions/([0-9a-fA-F-]{36})/(?!red/acknowledge)")


async def session_language(request: Request) -> str:
    match = _SESSION_ROUTE.match(request.url.path)
    if match is None:
        return "tr"
    try:
        sid = uuid.UUID(match.group(1))
        async with request.app.state.services.sessionmaker() as db:
            found = await db.execute(
                select(SessionProjection.language).where(SessionProjection.session_id == sid)
            )
            return found.scalar_one_or_none() or "tr"
    except Exception as exc:  # noqa: BLE001 - never turn an error response into a 500
        logger.info("error_language_lookup_failed type=%s", type(exc).__name__)
        return "tr"


def localize(body: dict, lang: str) -> dict:
    message = patient_error(str(body["error"].get("code")), lang)
    if message is not None:
        body["error"]["message"] = message
        body["error"]["language"] = lang
    return body


def install(app: FastAPI) -> None:
    async def safe_error(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, SafeError)
        logger.info("safe_error code=%s status=%s", exc.code, exc.status_code)
        body = localize(exc.body(), await session_language(request))
        return JSONResponse(body, status_code=exc.status_code, headers=exc.headers)

    async def validation(request: Request, exc: Exception) -> JSONResponse:
        assert isinstance(exc, RequestValidationError)
        fields = sorted({".".join(str(p) for p in err.get("loc", ())) for err in exc.errors()})
        body = {
            "error": {
                "code": "validation_error",
                "message_tr": "Gönderilen bilgiler geçersiz.",
                "retryable": False,
                "fields": fields,
            }
        }
        return JSONResponse(localize(body, await session_language(request)), status_code=422)

    app.add_exception_handler(SafeError, safe_error)
    app.add_exception_handler(RequestValidationError, validation)
