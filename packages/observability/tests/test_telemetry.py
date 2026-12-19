import logging

from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from onvizit_obs.redaction import PiiLogFilter
from onvizit_obs.telemetry import setup_telemetry


def test_setup_without_endpoint_installs_redaction(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    exporter = InMemorySpanExporter()
    handles = setup_telemetry("onvizit-test", span_exporter=exporter, set_global=False)
    try:
        tracer = handles.tracer_provider.get_tracer("t")
        with tracer.start_as_current_span("x") as span:
            span.set_attribute("first_name", "Ayşe")
            span.set_attribute("session_id", "s1")
        handles.tracer_provider.force_flush()
        (s,) = exporter.get_finished_spans()
        assert dict(s.attributes) == {"session_id": "s1"}
        assert s.resource.attributes["service.name"] == "onvizit-test"
        assert any(isinstance(f, PiiLogFilter) for h in logging.getLogger().handlers for f in h.filters)
        assert handles.otlp_enabled is False
    finally:
        handles.shutdown()


def test_setup_with_endpoint_builds_otlp(monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://127.0.0.1:9")
    handles = setup_telemetry("onvizit-test", set_global=False)
    try:
        assert handles.otlp_enabled is True
        assert handles.meter_provider is not None
        assert handles.logger_provider is not None
    finally:
        handles.shutdown()


def test_setup_disabled(monkeypatch):
    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    handles = setup_telemetry("onvizit-test", set_global=False)
    assert handles.otlp_enabled is False
    handles.shutdown()


def test_setup_filters_the_web_servers_own_handlers(monkeypatch):
    """uvicorn's error logger does not reach the root logger: its handlers get the filter too, so the
    message of an error the application raised again is not printed. The access logger is left alone
    (its formatter needs the raw arguments; every launch command turns the access log off)."""
    from onvizit_obs.telemetry import SERVER_LOGGERS, filter_server_logs

    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    assert "uvicorn.access" not in SERVER_LOGGERS
    printed: list[str] = []

    class Collect(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            printed.append(self.format(record))

    server, access = logging.getLogger("uvicorn"), logging.getLogger("uvicorn.access")
    handler, access_handler = Collect(), Collect()
    saved = (server.propagate, access.propagate)
    server.propagate = access.propagate = False
    server.addHandler(handler)
    access.addHandler(access_handler)
    handles = setup_telemetry("onvizit-test", set_global=False)
    try:
        assert any(isinstance(f, PiiLogFilter) for f in handler.filters)
        assert not access_handler.filters
        filter_server_logs()
        assert sum(isinstance(f, PiiLogFilter) for f in handler.filters) == 1, "added once"
        try:
            raise RuntimeError("duplicate key (hasta@example.com)")
        except RuntimeError:
            logging.getLogger("uvicorn.error").exception(
                "Exception in ASGI application", extra={"color_message": "Exception in ASGI application"}
            )
        (line,) = printed
        assert "RuntimeError" in line and "Exception in ASGI application" in line
        assert "hasta@example.com" not in line
    finally:
        handles.shutdown()
        server.removeHandler(handler)
        access.removeHandler(access_handler)
        server.propagate, access.propagate = saved


def test_log_filter_drops_the_servers_coloured_copy_of_the_message():
    """uvicorn passes a second, coloured copy of the message as an extra and prefers it on a terminal;
    left in place it would be printed instead of the redacted message."""
    rec = logging.LogRecord("uvicorn.error", logging.INFO, __file__, 1, "Started %s", ("server",), None)
    rec.color_message = "Started \x1b[36m%s\x1b[0m"
    assert PiiLogFilter().filter(rec)
    assert not hasattr(rec, "color_message")
    assert rec.getMessage() == "Started server"
