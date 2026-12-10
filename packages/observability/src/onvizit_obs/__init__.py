"""Önvizit shared observability."""

from onvizit_obs.errors import SafeError, install_exception_handlers
from onvizit_obs.health import health_router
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
    "PiiLogFilter",
    "RedactingSpanProcessor",
    "SafeError",
    "TelemetryHandles",
    "assert_catalogued",
    "find_catalog",
    "health_router",
    "install_exception_handlers",
    "load_catalog",
    "redact_text",
    "sanitize_attributes",
    "setup_telemetry",
    "uncatalogued_metrics",
]
