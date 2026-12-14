"""Önvizit shared observability."""

from onvizit_obs.error_tracking import scrub_event, setup_error_tracking
from onvizit_obs.errors import SafeError, install_exception_handlers
from onvizit_obs.health import health_router
from onvizit_obs.http_metrics import HttpMetrics, http_metrics, install_http_metrics
from onvizit_obs.metrics_catalog import (
    CatalogError,
    assert_catalogued,
    find_catalog,
    load_catalog,
    uncatalogued_metrics,
)
from onvizit_obs.redaction import PiiLogFilter, RedactingSpanProcessor, redact_text, sanitize_attributes
from onvizit_obs.telemetry import TelemetryHandles, setup_telemetry

__all__ = [
    "CatalogError",
    "HttpMetrics",
    "PiiLogFilter",
    "RedactingSpanProcessor",
    "SafeError",
    "TelemetryHandles",
    "assert_catalogued",
    "find_catalog",
    "health_router",
    "http_metrics",
    "install_http_metrics",
    "install_exception_handlers",
    "load_catalog",
    "redact_text",
    "sanitize_attributes",
    "scrub_event",
    "setup_error_tracking",
    "setup_telemetry",
    "uncatalogued_metrics",
]
