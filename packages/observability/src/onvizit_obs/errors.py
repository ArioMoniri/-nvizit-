"""Exception boundary: responses and logs carry ids and codes only."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from onvizit_obs.redaction import safe_traceback

logger = logging.getLogger("onvizit.errors")

_HTTP_CODES: dict[int, tuple[str, str]] = {
    400: ("bad_request", "İstek geçersiz."),
    401: ("unauthorized", "Oturum açmanız gerekiyor."),
    403: ("forbidden", "Bu işlem için yetkiniz yok."),
    404: ("not_found", "Kayıt bulunamadı."),
    405: ("method_not_allowed", "Bu işlem desteklenmiyor."),
    409: ("conflict", "İşlem mevcut durumla çakışıyor."),
    410: ("gone", "Oturumun süresi doldu."),
    413: ("payload_too_large", "Gönderilen dosya çok büyük."),
    415: ("unsupported_media_type", "Dosya türü desteklenmiyor."),
    429: ("rate_limited", "Çok fazla istek. Lütfen biraz bekleyin."),
}


class SafeError(Exception):
    """An error whose code and Turkish message are safe to show and log.

    ``ids`` may only contain identifiers (session ids, item ids, run ids).
    """

    def __init__(
        self,
        code: str,
        message_tr: str,
        *,
        status_code: int = 400,
        retryable: bool = False,
        ids: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.message_tr = message_tr
        self.status_code = status_code
        self.retryable = retryable
        self.ids = ids or {}
        self.headers = headers

    def body(self) -> dict[str, Any]:
        err: dict[str, Any] = {"code": self.code, "message_tr": self.message_tr, "retryable": self.retryable}
        err.update(self.ids)
        return {"error": err}


def error_body(code: str, message_tr: str, retryable: bool, **ids: Any) -> dict[str, Any]:
    return {"error": {"code": code, "message_tr": message_tr, "retryable": retryable, **ids}}


async def _safe_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, SafeError)
    logger.info("safe_error code=%s status=%s", exc.code, exc.status_code)
    return JSONResponse(exc.body(), status_code=exc.status_code, headers=exc.headers)


async def _http_error_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code, message = _HTTP_CODES.get(exc.status_code, (f"http_{exc.status_code}", "İstek tamamlanamadı."))
    retryable = exc.status_code >= 500 or exc.status_code == 429
    return JSONResponse(
        error_body(code, message, retryable),
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )


async def _validation_handler(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    fields = sorted({".".join(str(p) for p in err.get("loc", ())) for err in exc.errors()})
    return JSONResponse(
        error_body("validation_error", "Gönderilen bilgiler geçersiz.", False, fields=fields), status_code=422
    )


def _report(exc: Exception, error_id: str) -> None:
    """Sends the exception to GlitchTip when error tracking is on (scrubbed by error_tracking)."""
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover - sentry-sdk is a dependency of onvizit-obs
        return
    if not sentry_sdk.get_client().is_active():
        return
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("error_id", error_id)
        sentry_sdk.capture_exception(exc)


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    error_id = uuid.uuid4().hex
    route = getattr(request.scope.get("route"), "path", "unknown")
    logger.error(
        "unhandled_error error_id=%s type=%s route=%s\n%s",
        error_id,
        type(exc).__name__,
        route,
        safe_traceback(type(exc), exc.__traceback__),
    )
    _report(exc, error_id)
    # Sim review r11 (M1): an unexpected failure is not transient as far as anyone knows, so it is never
    # offered as retryable; the booth offers the staff call instead.
    return JSONResponse(
        error_body("internal_error", "Beklenmeyen bir sorun oluştu.", False, error_id=error_id),
        status_code=500,
    )


def install_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(SafeError, _safe_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
