"""Catalogued HTTP server metrics shared by every Python service.

Names, labels and buckets follow /metrics_catalog.yaml: onvizit_http_requests_total,
onvizit_http_request_duration_seconds and onvizit_http_requests_in_flight. The service is told apart
by the scrape job, so there is no service label. Routes are templates ("/sessions/{session_id}"),
never concrete paths, so ids never reach a label.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from prometheus_client import REGISTRY, CollectorRegistry, Counter, Gauge, Histogram

HTTP_BUCKETS = (0.025, 0.05, 0.1, 0.25, 0.5, 0.8, 1, 2, 5, 10)
UNMATCHED = "unmatched"


@dataclass(frozen=True)
class HttpMetrics:
    requests: Counter
    duration: Histogram
    in_flight: Gauge


_BY_REGISTRY: dict[int, tuple[CollectorRegistry, HttpMetrics]] = {}


def status_class(status: int) -> str:
    return f"{status // 100}xx"


def http_metrics(registry: CollectorRegistry = REGISTRY) -> HttpMetrics:
    """Return the metric family for a registry, creating it once per registry."""
    found = _BY_REGISTRY.get(id(registry))
    if found is not None and found[0] is registry:
        return found[1]
    metrics = HttpMetrics(
        requests=Counter(
            "onvizit_http_requests",
            "HTTP requests served, by route template.",
            ["route", "method", "status", "status_class"],
            registry=registry,
        ),
        duration=Histogram(
            "onvizit_http_request_duration_seconds",
            "Server-side HTTP request latency, by route template.",
            ["route", "method", "status_class"],
            buckets=HTTP_BUCKETS,
            registry=registry,
        ),
        in_flight=Gauge(
            "onvizit_http_requests_in_flight", "Requests currently being served.", registry=registry
        ),
    )
    _BY_REGISTRY[id(registry)] = (registry, metrics)
    return metrics


class HttpMetricsMiddleware:
    """Pure ASGI middleware: counts HTTP requests only (websockets and lifespan pass through)."""

    def __init__(self, app: Any, metrics: HttpMetrics) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = 500
        started = time.perf_counter()

        async def send_wrapper(message: dict[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
            await send(message)

        self.metrics.in_flight.inc()
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            self.metrics.in_flight.dec()
            route = getattr(scope.get("route"), "path", None) or UNMATCHED
            method = str(scope.get("method", "GET"))
            klass = status_class(status)
            self.metrics.requests.labels(
                route=route, method=method, status=str(status), status_class=klass
            ).inc()
            self.metrics.duration.labels(route=route, method=method, status_class=klass).observe(
                time.perf_counter() - started
            )


_BUILD_INFO: dict[int, tuple[CollectorRegistry, Gauge]] = {}


def set_build_info(version: str, git_sha: str | None, registry: CollectorRegistry = REGISTRY) -> None:
    """onvizit_build_info{version,git_sha} = 1 (catalogued for every service)."""
    found = _BUILD_INFO.get(id(registry))
    if found is None or found[0] is not registry:
        gauge = Gauge(
            "onvizit_build_info",
            "Constant 1 with the running build's version and git sha.",
            ["version", "git_sha"],
            registry=registry,
        )
        found = (registry, gauge)
        _BUILD_INFO[id(registry)] = found
    found[1].labels(version=version, git_sha=git_sha or "unknown").set(1)


def install_http_metrics(
    app: Any,
    registry: CollectorRegistry = REGISTRY,
    *,
    version: str | None = None,
    git_sha: str | None = None,
) -> HttpMetrics:
    metrics = http_metrics(registry)
    app.add_middleware(HttpMetricsMiddleware, metrics=metrics)
    if version is not None:
        set_build_info(version, git_sha, registry)
    return metrics
