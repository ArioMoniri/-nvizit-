from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from prometheus_client import CollectorRegistry, Counter, Histogram

from onvizit_obs.health import health_router
from onvizit_obs.metrics_catalog import (
    CatalogError,
    find_catalog,
    load_catalog,
    registered_metric_names,
    uncatalogued_metrics,
)

FIX = Path(__file__).parent / "fixtures" / "metrics_catalog.yaml"


def test_load_catalog_list_form():
    names = load_catalog(FIX)
    assert "onvizit_test_requests_total" in names


def test_load_catalog_mapping_form(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("metrics:\n  onvizit_a_total: {type: counter}\n  onvizit_b: {type: gauge}\n")
    assert load_catalog(p) == {"onvizit_a_total", "onvizit_b"}


def test_load_catalog_rejects_garbage(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("- 1\n- 2\n")
    try:
        load_catalog(p)
    except CatalogError:
        return
    raise AssertionError("expected CatalogError")


def test_uncatalogued_metrics_detects_missing():
    reg = CollectorRegistry()
    Counter("onvizit_test_requests", "r", ["route"], registry=reg)
    Histogram("onvizit_test_latency_seconds", "l", registry=reg)
    Counter("onvizit_rogue_events", "x", registry=reg)
    assert "onvizit_test_requests_total" in registered_metric_names(reg)
    missing = uncatalogued_metrics(reg, load_catalog(FIX))
    assert missing == ["onvizit_rogue_events_total"]


def test_find_catalog_env_and_parents(tmp_path, monkeypatch):
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)
    (tmp_path / "metrics_catalog.yaml").write_text("metrics: []\n")
    monkeypatch.delenv("ONVIZIT_METRICS_CATALOG", raising=False)
    assert find_catalog(nested) == tmp_path / "metrics_catalog.yaml"
    monkeypatch.setenv("ONVIZIT_METRICS_CATALOG", str(FIX))
    assert find_catalog(nested) == FIX
    monkeypatch.setenv("ONVIZIT_METRICS_CATALOG", str(tmp_path / "nope.yaml"))
    assert find_catalog(Path("/")) is None


def make_app(ready: bool):
    reg = CollectorRegistry()
    Counter("onvizit_test_requests", "r", registry=reg).inc()

    async def check():
        return ready

    def sync_check():
        return True

    app = FastAPI()
    app.include_router(
        health_router("svc", "1.2.3", checks={"db": check, "local": sync_check}, registry=reg, commit="abc")
    )
    return app


def test_health_endpoints():
    c = TestClient(make_app(True))
    assert c.get("/healthz").json() == {"status": "ok"}
    r = c.get("/readyz")
    assert r.status_code == 200 and r.json()["checks"] == {"db": True, "local": True}
    m = c.get("/metrics")
    assert "onvizit_test_requests_total 1.0" in m.text
    assert c.get("/version").json() == {"service": "svc", "version": "1.2.3", "commit": "abc"}


def test_readyz_fails_when_check_fails():
    r = TestClient(make_app(False)).get("/readyz")
    assert r.status_code == 503
    assert r.json()["checks"]["db"] is False


def test_readyz_check_exception_counts_as_not_ready():
    async def broken():
        raise RuntimeError("db down")

    app = FastAPI()
    app.include_router(health_router("svc", "1", checks={"db": broken}))
    r = TestClient(app).get("/readyz")
    assert r.status_code == 503


def test_assert_catalogued(tmp_path, monkeypatch):
    from onvizit_obs.metrics_catalog import assert_catalogued

    reg = CollectorRegistry()
    Counter("onvizit_test_requests", "r", registry=reg)
    assert_catalogued(reg, FIX)
    Counter("onvizit_rogue", "r", registry=reg)
    try:
        assert_catalogued(reg, FIX)
    except CatalogError as exc:
        assert "onvizit_rogue_total" in str(exc)
    else:
        raise AssertionError("expected CatalogError")
    monkeypatch.setenv("ONVIZIT_METRICS_CATALOG", str(tmp_path / "missing.yaml"))
    try:
        assert_catalogued(reg)
    except CatalogError:
        return
    raise AssertionError("expected CatalogError")


def test_load_catalog_edge_forms(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("metrics:\n")
    assert load_catalog(p) == set()
    p.write_text("- onvizit_a\n- {name: onvizit_b}\n")
    assert load_catalog(p) == {"onvizit_a", "onvizit_b"}
    p.write_text("metrics: 3\n")
    try:
        load_catalog(p)
    except CatalogError:
        return
    raise AssertionError("expected CatalogError")
