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
