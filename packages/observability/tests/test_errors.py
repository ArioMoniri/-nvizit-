import logging

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from onvizit_obs.errors import SafeError, install_exception_handlers


class Body(BaseModel):
    n: int


def make_app() -> FastAPI:
    app = FastAPI()
    install_exception_handlers(app)

    @app.get("/safe")
    def safe():
        raise SafeError("consent_missing", "Onay gerekli.", status_code=403, retryable=False)

    @app.get("/boom")
    def boom():
        raise RuntimeError("leaked Ayşe Yılmaz 10000000146")

    @app.post("/validate")
    def validate(body: Body):
        return body

    return app


def test_safe_error_envelope():
    r = TestClient(make_app()).get("/safe")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "consent_missing"
    assert r.json()["error"]["message_tr"] == "Onay gerekli."
    assert r.json()["error"]["retryable"] is False


def test_unexpected_error_returns_ids_only(caplog):
    client = TestClient(make_app(), raise_server_exceptions=False)
    with caplog.at_level(logging.ERROR):
        r = client.get("/boom")
    assert r.status_code == 500
    body = r.json()["error"]
    assert body["code"] == "internal_error"
    # Sim review r11 (M1): an unexpected failure is not offered again as if it were transient.
    assert body["retryable"] is False
    assert "error_id" in body
    assert "Ayşe" not in r.text and "10000000146" not in r.text
    for rec in caplog.records:
        assert "Ayşe" not in rec.getMessage()
        assert "Ayşe" not in (rec.exc_text or "")


def test_validation_error_envelope_has_no_input_echo():
    r = TestClient(make_app()).post("/validate", json={"n": "Ayşe"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert "Ayşe" not in r.text
    assert r.json()["error"]["fields"] == ["body.n"]


def test_http_exception_envelope():
    r = TestClient(make_app()).get("/missing")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"
