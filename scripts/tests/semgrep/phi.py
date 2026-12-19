"""Targets for .semgrep/phi.yml (``scripts/ci/semgrep_rule_tests.sh``). Never imported."""
# ruff: noqa

import logging

from opentelemetry import trace
from prometheus_client import Counter

log = logging.getLogger(__name__)
LOOKUPS = Counter("onvizit_lookups_total", "lookups", ["outcome"])


class LookupError_(Exception):
    pass


def logs(tc, row, body, session_id, lookup_id, story_text, followup_text, count):
    # ruleid: onvizit-python-log-identifier
    log.info("lookup tc=%s", tc)
    # ruleid: onvizit-python-log-identifier
    log.warning("lookup_failed", extra={"appointment_id": row.appointment})
    # ruleid: onvizit-python-log-identifier
    log.error("write_failed appointment=%s", row.appointment_id)
    # ruleid: onvizit-python-log-identifier
    log.info(f"story approved: {story_text}")
    # ruleid: onvizit-python-log-identifier
    log.debug(f"followup rejected: {row.followup_text}")
    # ruleid: onvizit-python-log-identifier
    log.info("context %s", body["previous_context"])
    # ruleid: onvizit-python-log-identifier
    log.info("ticket", identifiers=row.ids)
    # ruleid: onvizit-python-log-identifier
    log.exception("render_failed %s", row.html)

    # ok: onvizit-python-log-identifier
    log.info("lookup_done session_id=%s lookup_id=%s appointments=%d", session_id, lookup_id, count)
    # ok: onvizit-python-log-identifier
    log.info("story_approved", extra={"session_id": session_id, "revision": row.revision})
    # ok: onvizit-python-log-identifier
    log.warning("followup_rejected code=%s", row.reject_code)
    # ok: onvizit-python-log-identifier
    row.followups.append(followup_text)


def errors(tc, row, session_id):
    if row is None:
        # ruleid: onvizit-python-exception-identifier
        raise LookupError_(f"no appointment for {tc}")
    if row.locked:
        # ruleid: onvizit-python-exception-identifier
        raise LookupError_("row of {} is locked".format(row.id, tc))
    if row.other:
        # ruleid: onvizit-python-exception-identifier
        raise ValueError(f"session bound to {row.appointment_id}")
    if row.stale:
        # ruleid: onvizit-python-exception-identifier
        raise ValueError("bad tc %s" % tc)
    # ok: onvizit-python-exception-identifier
    raise LookupError_(f"session {session_id} is bound to another row")


def telemetry(tc, row):
    with trace.get_tracer(__name__).start_as_current_span("lookup") as span:
        # ruleid: onvizit-python-telemetry-identifier
        span.set_attribute("patient.tc", tc)
        # ruleid: onvizit-python-telemetry-identifier
        span.set_attributes({"appointment_id": row.appointment_id})
        # ok: onvizit-python-telemetry-identifier
        span.set_attribute("lookup_id", str(row.lookup_id))
    # ruleid: onvizit-python-telemetry-identifier
    LOOKUPS.labels(outcome="ok", appointment_id=row.appointment_id).inc()
    # ok: onvizit-python-telemetry-identifier
    LOOKUPS.labels(outcome="ok").inc()
