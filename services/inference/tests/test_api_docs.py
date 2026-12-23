"""The speech service's API docs (issue #401)."""

from __future__ import annotations


def test_no_api_docs_and_on_the_pod_no_schema(make_client):
    """Issue #401: the speech service serves no docs pages; on the pod not even /openapi.json."""
    cloud = make_client()
    assert cloud.get("/docs").status_code == 404 and cloud.get("/redoc").status_code == 404
    assert cloud.get("/openapi.json").status_code == 200
    assert make_client(deployment="onprem").get("/openapi.json").status_code == 404
