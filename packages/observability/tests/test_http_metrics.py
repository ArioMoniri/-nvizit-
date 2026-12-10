from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from prometheus_client import CollectorRegistry, generate_latest

from onvizit_obs import install_http_metrics, load_catalog, uncatalogued_metrics
from onvizit_obs.http_metrics import HTTP_BUCKETS, status_class


def _app(registry: CollectorRegistry) -> FastAPI:
    app = FastAPI()
    install_http_metrics(app, registry=registry, version="1.2.3", git_sha="abc")

    @app.get("/items/{item_id}")
    def item(item_id: int) -> dict[str, int]:
        if item_id == 0:
            raise HTTPException(404)
        return {"id": item_id}

    return app


def test_status_class() -> None:
    assert status_class(204) == "2xx"
    assert status_class(503) == "5xx"


def test_metrics_use_catalogue_names_labels_and_buckets() -> None:
    registry = CollectorRegistry()
    client = TestClient(_app(registry))
    assert client.get("/items/7").status_code == 200
    assert client.get("/items/0").status_code == 404
    assert client.get("/nowhere").status_code == 404
    text = generate_latest(registry).decode()
    labels = 'method="GET",route="/items/{item_id}",status="200",status_class="2xx"'
    assert "onvizit_http_requests_total{" + labels + "} 1.0" in text
    assert 'route="unmatched"' in text
    assert 'onvizit_http_request_duration_seconds_bucket{le="0.8",method="GET"' in text
    assert "onvizit_http_requests_in_flight 0.0" in text
    assert "/items/7" not in text
    assert 'onvizit_build_info{git_sha="abc",version="1.2.3"} 1.0' in text


def test_matches_fixture_catalogue() -> None:
    registry = CollectorRegistry()
    install_http_metrics(FastAPI(), registry=registry, version="1")
    assert uncatalogued_metrics(registry, load_catalog(Path("tests/fixtures/metrics_catalog.yaml"))) == []
    assert list(HTTP_BUCKETS) == [0.025, 0.05, 0.1, 0.25, 0.5, 0.8, 1, 2, 5, 10]
