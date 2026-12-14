"""GlitchTip (Sentry-compatible) error reports: on only with a DSN, PHI scrubbed before sending."""

from __future__ import annotations

import copy

import pytest

from onvizit_obs import error_tracking
from onvizit_obs.error_tracking import scrub_event, setup_error_tracking

PATIENT = "Ayşe Yılmaz göğüs ağrısı"


def _event() -> dict:
    return {
        "level": "error",
        "message": f"failed for {PATIENT}",
        "logentry": {"message": "answer %s", "params": [PATIENT], "formatted": f"answer {PATIENT}"},
        "logger": "onvizit.booth",
        "release": "6934160",
        "environment": "production",
        "server_name": "api-1",
        "transaction": "/api/v1/sessions/0193b0d2-aaaa-7bbb-8ccc-1234567890ab/answers",
        "request": {
            "url": "https://onvizit.example/api/v1/sessions/0193b0d2-aaaa-7bbb-8ccc-1234567890ab/answers?name=Ay",
            "method": "POST",
            "query_string": "name=Ay%C5%9Fe",
            "data": {"text": PATIENT},
            "cookies": {"__Host-onvizit_booth": "secret"},
            "headers": {"Authorization": "Bearer abc", "User-Agent": "x"},
            "env": {"REMOTE_ADDR": "10.0.0.1"},
        },
        "user": {"id": "u1", "email": "drop-me", "ip_address": "10.0.0.1"},
        "extra": {"answer": PATIENT},
        "contexts": {"runtime": {"name": "CPython", "version": "3.12"}, "patient": {"name": PATIENT}},
        "tags": {"service": "api", "note": PATIENT},
        "breadcrumbs": {"values": [{"message": PATIENT}]},
        "exception": {
            "values": [
                {
                    "type": "ValueError",
                    "value": f"could not parse {PATIENT}",
                    "module": "builtins",
                    "stacktrace": {
                        "frames": [
                            {
                                "filename": "onvizit_api/booth_service.py",
                                "function": "answer",
                                "module": "onvizit_api.booth_service",
                                "lineno": 120,
                                "in_app": True,
                                "context_line": f"    text = '{PATIENT}'",
                                "pre_context": ["a"],
                                "post_context": ["b"],
                                "vars": {"text": PATIENT},
                                "abs_path": "/app/onvizit_api/booth_service.py",
                            }
                        ]
                    },
                }
            ]
        },
    }


def test_scrub_drops_bodies_queries_users_and_free_text():
    out = scrub_event(_event(), {})
    assert out is not None
    text = repr(out)
    assert "Ayşe" not in text and "göğüs" not in text and "Ay%C5" not in text
    assert "secret" not in text and "Bearer" not in text and "10.0.0.1" not in text and "@" not in text
    assert "user" not in out and "extra" not in out and "breadcrumbs" not in out
    assert out["request"] == {
        "method": "POST",
        "url": "https://onvizit.example/api/v1/sessions/…/answers",
    }
    exc = out["exception"]["values"][0]
    assert exc["type"] == "ValueError" and "value" not in exc
    frame = exc["stacktrace"]["frames"][0]
    assert frame == {
        "filename": "onvizit_api/booth_service.py",
        "function": "answer",
        "module": "onvizit_api.booth_service",
        "lineno": 120,
        "in_app": True,
    }
    assert out["contexts"] == {"runtime": {"name": "CPython", "version": "3.12"}}
    assert out["tags"] == {"service": "api"}
    assert out["release"] == "6934160" and out["environment"] == "production"
    assert out["transaction"] == "/api/v1/sessions/…/answers"
    assert "message" not in out and "logentry" not in out


def test_scrub_keeps_a_log_message_template_without_params():
    ev = {"logentry": {"message": "upstream_error code=%s", "params": ["x"]}, "level": "error"}
    out = scrub_event(ev, {})
    assert out is not None and out["logentry"] == {"message": "upstream_error code=%s"}


def test_scrub_does_not_mutate_its_input():
    ev = _event()
    before = copy.deepcopy(ev)
    scrub_event(ev, {})
    assert ev == before


def test_setup_is_a_no_op_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    called = []
    monkeypatch.setattr(error_tracking, "_init", lambda **kw: called.append(kw))
    assert setup_error_tracking("api", release="abc", environment="test") is False
    assert called == []


def test_setup_passes_safe_options(monkeypatch):
    monkeypatch.setenv("SENTRY_DSN", "http://public@glitchtip-web:8000/1")
    seen: dict = {}
    monkeypatch.setattr(error_tracking, "_init", lambda **kw: seen.update(kw))
    assert setup_error_tracking("api", release="6934160", environment="production") is True
    assert seen["dsn"] == "http://public@glitchtip-web:8000/1"
    assert seen["release"] == "6934160" and seen["environment"] == "production"
    assert seen["send_default_pii"] is False
    assert seen["include_local_variables"] is False and seen["include_source_context"] is False
    assert seen["max_breadcrumbs"] == 0 and seen["traces_sample_rate"] == 0
    assert seen["before_send"] is scrub_event
    assert seen["before_breadcrumb"]({"message": PATIENT}, {}) is None
    assert seen["server_name"] == "api"


@pytest.mark.parametrize("value", ["", "  "])
def test_blank_dsn_is_off(monkeypatch, value):
    monkeypatch.setenv("SENTRY_DSN", value)
    monkeypatch.setattr(error_tracking, "_init", lambda **kw: pytest.fail("init called"))
    assert setup_error_tracking("metrics") is False


def test_real_sdk_accepts_the_options(monkeypatch):
    import sentry_sdk

    monkeypatch.setenv("SENTRY_DSN", "http://public@127.0.0.1:9/1")
    try:
        assert setup_error_tracking("api", release="abc", environment="test") is True
        client = sentry_sdk.get_client()
        assert client.is_active() and client.options["before_send"] is scrub_event
        assert client.options["send_default_pii"] is False
    finally:
        sentry_sdk.get_client().close(timeout=0)
        monkeypatch.delenv("SENTRY_DSN")
        sentry_sdk.init(default_integrations=False)  # inactive client again for the other tests


async def test_unhandled_errors_are_reported_with_their_error_id(monkeypatch):
    import sentry_sdk
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient

    from onvizit_obs import install_exception_handlers

    sent: list[tuple[BaseException, dict]] = []

    class Client:
        def is_active(self) -> bool:
            return True

    monkeypatch.setattr(sentry_sdk, "get_client", lambda: Client())
    monkeypatch.setattr(
        sentry_sdk,
        "capture_exception",
        lambda exc: sent.append((exc, dict(sentry_sdk.get_current_scope()._tags))),
    )
    app = FastAPI()
    install_exception_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError(PATIENT)

    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://t"
    ) as c:
        r = await c.get("/boom")
    assert r.status_code == 500
    assert len(sent) == 1 and isinstance(sent[0][0], RuntimeError)
    assert sent[0][1]["error_id"] == r.json()["error"]["error_id"]
