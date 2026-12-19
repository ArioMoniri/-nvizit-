"""One OpenTelemetry setup for every Önvizit Python service.

Configuration is the standard OTel environment (``OTEL_EXPORTER_OTLP_ENDPOINT``,
``OTEL_EXPORTER_OTLP_HEADERS``, ``OTEL_SDK_DISABLED`` ...). Without an endpoint nothing is exported.
All spans pass through :class:`RedactingSpanProcessor`; all log handlers carry :class:`PiiLogFilter`.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.logs import SeverityNumber, set_logger_provider
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

from onvizit_obs.redaction import PiiLogFilter, RedactingSpanProcessor

_SEVERITY = {
    logging.DEBUG: SeverityNumber.DEBUG,
    logging.INFO: SeverityNumber.INFO,
    logging.WARNING: SeverityNumber.WARN,
    logging.ERROR: SeverityNumber.ERROR,
    logging.CRITICAL: SeverityNumber.FATAL,
}


class OtelLogHandler(logging.Handler):
    """Forwards already-redacted stdlib log records to the OTel logs pipeline."""

    def __init__(self, provider: LoggerProvider) -> None:
        super().__init__()
        self._provider = provider

    def emit(self, record: logging.LogRecord) -> None:
        otel_logger = self._provider.get_logger(record.name)
        otel_logger.emit(
            timestamp=int(record.created * 1e9),
            severity_number=_SEVERITY.get(record.levelno, SeverityNumber.INFO),
            severity_text=record.levelname,
            body=record.getMessage(),
            attributes={"code.function": record.funcName, "code.lineno": record.lineno},
        )


@dataclass
class TelemetryHandles:
    tracer_provider: TracerProvider
    meter_provider: MeterProvider
    logger_provider: LoggerProvider
    otlp_enabled: bool
    _handlers: list[logging.Handler] = field(default_factory=list)

    def shutdown(self) -> None:
        root = logging.getLogger()
        for h in self._handlers:
            root.removeHandler(h)
        self.tracer_provider.shutdown()
        self.meter_provider.shutdown()
        self.logger_provider.shutdown()


def _truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes"}


def _ensure_root_filter(handles: list[logging.Handler]) -> None:
    root = logging.getLogger()
    if not root.handlers:
        stream = logging.StreamHandler()
        stream.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        root.addHandler(stream)
        handles.append(stream)
    for handler in root.handlers:
        if not any(isinstance(f, PiiLogFilter) for f in handler.filters):
            handler.addFilter(PiiLogFilter())
    filter_server_logs()


# Loggers of the web server that keep handlers of their own and so never reach the root handlers.
# Not "uvicorn.access": its formatter reads the raw arguments, and the access log is off in every launch
# command (scripts/tests/test_access_logs.py).
SERVER_LOGGERS = ("uvicorn", "uvicorn.error")


def filter_server_logs() -> None:
    """Put the redacting filter on the web server's own handlers.

    After the application has answered 500, the framework raises the error again and the server logs
    it with its message and traceback. Without the filter that text is printed as it is.
    """
    for name in SERVER_LOGGERS:
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(f, PiiLogFilter) for f in handler.filters):
                handler.addFilter(PiiLogFilter())


def setup_telemetry(
    service_name: str,
    *,
    service_version: str | None = None,
    span_exporter: SpanExporter | None = None,
    set_global: bool = True,
) -> TelemetryHandles:
    disabled = _truthy(os.environ.get("OTEL_SDK_DISABLED"))
    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
    otlp = bool(endpoint) and not disabled
    resource = Resource.create(
        {
            "service.name": service_name,
            "service.version": service_version or os.environ.get("ONVIZIT_VERSION", "0.0.0"),
            "deployment.environment": os.environ.get("ONVIZIT_ENV", "dev"),
        }
    )

    tracer_provider = TracerProvider(resource=resource)
    if span_exporter is not None:
        tracer_provider.add_span_processor(RedactingSpanProcessor(SimpleSpanProcessor(span_exporter)))
    if otlp:
        tracer_provider.add_span_processor(RedactingSpanProcessor(BatchSpanProcessor(OTLPSpanExporter())))

    readers = [PeriodicExportingMetricReader(OTLPMetricExporter())] if otlp else []
    meter_provider = MeterProvider(resource=resource, metric_readers=readers)

    logger_provider = LoggerProvider(resource=resource)
    extra_handlers: list[logging.Handler] = []
    _ensure_root_filter(extra_handlers)
    if otlp:
        logger_provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
        otel_handler = OtelLogHandler(logger_provider)
        otel_handler.addFilter(PiiLogFilter())
        logging.getLogger().addHandler(otel_handler)
        extra_handlers.append(otel_handler)

    if set_global:
        trace.set_tracer_provider(tracer_provider)
        metrics.set_meter_provider(meter_provider)
        set_logger_provider(logger_provider)

    return TelemetryHandles(tracer_provider, meter_provider, logger_provider, otlp, extra_handlers)
