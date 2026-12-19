"""Önvizit shared observability."""

from onvizit_obs.error_tracking import setup_error_tracking
from onvizit_obs.errors import SafeError, install_exception_handlers
from onvizit_obs.health import health_router
from onvizit_obs.http_metrics import install_http_metrics
from onvizit_obs.metrics_catalog import load_catalog, uncatalogued_metrics
from onvizit_obs.telemetry import setup_telemetry

__all__ = [
    "SafeError",
    "health_router",
    "install_exception_handlers",
    "install_http_metrics",
    "load_catalog",
    "setup_error_tracking",
    "setup_telemetry",
    "uncatalogued_metrics",
]
