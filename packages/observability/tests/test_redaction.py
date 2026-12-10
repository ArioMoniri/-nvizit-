import logging

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from onvizit_obs.redaction import (
    REDACTED,
    PiiLogFilter,
    RedactingSpanProcessor,
    redact_text,
    sanitize_attributes,
)


def test_redact_text_removes_identifiers():
    text = "TC 10000000146 tel +90 532 123 45 67 ve 05321234567 mail ayse.yilmaz@example.com"
    out = redact_text(text)
    assert "10000000146" not in out
    assert "532 123 45 67" not in out
    assert "05321234567" not in out
    assert "ayse.yilmaz@example.com" not in out
    assert out.count(REDACTED) >= 4


def test_redact_text_keeps_uuids_and_codes():
    sid = "0190a4b2-7c3e-7d1a-9f00-0123456789ab"
    assert redact_text(f"session {sid} item cp_onset") == f"session {sid} item cp_onset"


def test_redact_text_names_like_free_text():
    out = redact_text("Hasta Ayşe Yılmaz göğüs ağrısı tarifliyor")
    assert "Ayşe" not in out and "Yılmaz" not in out


def test_sanitize_attributes_allow_list():
    attrs = {
        "session_id": "0190a4b2-7c3e-7d1a-9f00-0123456789ab",
        "http.route": "/api/v1/sessions/{id}/state",
        "http.status_code": 200,
        "patient.first_name": "Ayşe",
        "narrative": "göğsümde ağrı var",
        "item_id": "free text with spaces and Ayşe",
        "lane": "ranker",
    }
    out = sanitize_attributes(attrs)
    assert out["session_id"] == attrs["session_id"]
    assert out["http.route"] == attrs["http.route"]
    assert out["http.status_code"] == 200
    assert out["lane"] == "ranker"
    assert "patient.first_name" not in out
    assert "narrative" not in out
    assert out["item_id"] == REDACTED


def test_span_processor_redacts_before_export():
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(RedactingSpanProcessor(SimpleSpanProcessor(exporter)))
    tracer = provider.get_tracer("t")
    with tracer.start_as_current_span("lookup ayse@example.com") as span:
        span.set_attribute("session_id", "abc-123")
        span.set_attribute("patient.last_name", "Yılmaz")
        span.add_event("answer", {"item_id": "cp_onset", "text": "Ayşe"})
        span.set_status(trace.Status(trace.StatusCode.ERROR, "failed for 10000000146"))
    (exported,) = exporter.get_finished_spans()
    assert "ayse@example.com" not in exported.name
    assert dict(exported.attributes) == {"session_id": "abc-123"}
    assert dict(exported.events[0].attributes) == {"item_id": "cp_onset"}
    assert "10000000146" not in (exported.status.description or "")
    provider.shutdown()


def test_log_filter_redacts_message_args_and_extras(caplog):
    logger = logging.getLogger("onvizit.test.redact")
    flt = PiiLogFilter()
    logger.addFilter(flt)
    try:
        with caplog.at_level(logging.INFO, logger="onvizit.test.redact"):
            logger.info(
                "patient %s phone %s",
                "10000000146",
                "0532 123 45 67",
                extra={"session_id": "s-1", "first_name": "Ayşe"},
            )
    finally:
        logger.removeFilter(flt)
    rec = caplog.records[-1]
    msg = rec.getMessage()
    assert "10000000146" not in msg and "0532 123 45 67" not in msg
    assert rec.session_id == "s-1"
    assert getattr(rec, "first_name", None) in (None, REDACTED)


def test_log_filter_handles_exception_text():
    flt = PiiLogFilter()
    try:
        raise ValueError("bad value ayse@example.com")
    except ValueError:
        import sys

        rec = logging.LogRecord("x", logging.ERROR, __file__, 1, "boom", None, sys.exc_info())
    assert flt.filter(rec)
    assert rec.exc_info is None
    assert "ayse@example.com" not in (rec.exc_text or "")
    assert "ValueError" in (rec.exc_text or "")


def test_sanitize_value_sequences_and_objects():
    from onvizit_obs.redaction import sanitize_value

    assert sanitize_value(["a", "b c"]) == ("a", REDACTED)
    assert sanitize_value({"x": 1}) == REDACTED
    assert sanitize_attributes(None) == {}


def test_log_filter_exc_text_and_bad_args():
    flt = PiiLogFilter()
    rec = logging.LogRecord("x", logging.ERROR, __file__, 1, "value %d", ("x",), None)
    rec.exc_text = "boom ayse@example.com"
    assert flt.filter(rec)
    assert "ayse@example.com" not in rec.exc_text
    assert rec.args is None
