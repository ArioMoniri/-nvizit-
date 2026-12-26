"""The pod's ``onvizitctl health`` as admin panel alerts (onvizit_api.pod_health): kinds per check, the
order, only codes, numbers and notes passed on, the refresh through a stand-in command, the file kept
between restarts, staleness, and ``/admin/v1/telemetry/pod-health``."""

from __future__ import annotations

import datetime as dt
import json
import sys
from contextlib import aclosing
from pathlib import Path

import pytest

from onvizit_api import pod_health
from onvizit_api.pod_health import PodHealth
from tests.test_admin_previsit import _first_login
from tests.test_local_auth import _onprem_app, _provision, _session
from tests.test_settings_api import _operator

NOW = dt.datetime(2026, 12, 22, 12, 0, tzinfo=dt.UTC)


def _check(name: str, status: str, code: str, required: bool = False, **detail: object) -> dict:
    return {"name": name, "status": status, "required": required, "code": code, "ms": 1, "detail": detail}


REPORT = {
    "schema": "onvizit.health/1",
    "phase": "production",
    "status": "fail",
    "generated_at": "2026-12-22T11:50:00Z",
    "checks": [
        _check("process.api", "ok", "ready", True, port=8000),
        _check("disk", "warn", "low_space", free_percent=7),
        _check("backup", "warn", "stale", age_h=40.5, note="no good backup within the interval"),
        _check(
            "host_clock",
            "warn",
            "skew",
            skew_s=634,
            reference="endpoint.appointments",
            note="this machine's clock is 634 s behind endpoint.appointments",
        ),  # fmt: skip
        _check("certificate.stt", "warn", "expires_21d", days_left=18, spki_sha256="ab" * 32),
        _check("process.inference", "fail", "unreachable", True, port=8001),
        _check("database", "fail", "schema_differs", True, revision="0026_x", expected="0028_y"),
        _check("keys", "ok", "present", True),
    ],
}


def test_each_warning_or_failure_is_one_alert_failing_first() -> None:
    alerts = pod_health.alerts(REPORT)
    assert [(a["kind"], a["check"], a["status"]) for a in alerts] == [
        ("migration_pending", "database", "fail"),
        ("service_down", "process.inference", "fail"),
        ("backup", "backup", "warn"),
        ("certificate", "certificate.stt", "warn"),
        ("clock", "host_clock", "warn"),
        ("disk", "disk", "warn"),
    ]
    by = {a["check"]: a for a in alerts}
    assert by["database"]["expected"] == "0028_y" and by["host_clock"]["skew_s"] == 634
    assert by["disk"]["free_percent"] == 7 and by["certificate.stt"]["days_left"] == 18
    assert "spki_sha256" not in by["certificate.stt"] and "port" not in by["process.inference"]
    assert pod_health.kind_of(_check("database", "fail", "unreachable", True)) == "service_down"


async def test_the_refresh_runs_the_command_keeps_the_file_and_says_when_it_is_stale(tmp_path: Path) -> None:
    script = tmp_path / "health.py"
    script.write_text(f"import json; print(json.dumps({REPORT!r}))\n")
    path = tmp_path / "run" / "health.json"
    path.parent.mkdir()
    pod = PodHealth("bootstrap.toml", str(path))
    assert pod.view(NOW) == {"configured": True, "status": "unknown", "stale": True, "alerts": [],
                             "error": "pending"}  # fmt: skip
    pod.command = lambda: [sys.executable, str(script)]  # type: ignore[method-assign]
    assert await pod.refresh() is True
    view = pod.view(NOW)
    assert (view["status"], view["stale"], len(view["alerts"])) == ("fail", False, 6)
    assert json.loads(path.read_text())["generated_at"] == REPORT["generated_at"]
    again = PodHealth("bootstrap.toml", str(path))  # an api restart: the last report is there at once
    assert again.view(NOW)["alerts"] == view["alerts"]
    assert again.view(NOW + dt.timedelta(hours=1))["stale"] is True
    broken = PodHealth("bootstrap.toml", "")
    broken.command = lambda: [sys.executable, "-c", "print('not json')"]  # type: ignore[method-assign]
    assert await broken.refresh() is False and broken.last_error == "JSONDecodeError"
    assert PodHealth("", "").view() == {"configured": False, "alerts": []}


@pytest.mark.integration
async def test_the_panel_reads_the_alerts(app_factory, tmp_path: Path) -> None:
    path = tmp_path / "health.json"
    path.write_text(json.dumps(REPORT))
    app, clock = _onprem_app(app_factory, pod_bootstrap_file="b.toml", pod_health_file=str(path))
    c, _ = await _operator((app, clock))
    async with aclosing(c):
        r = await c.get("/admin/v1/telemetry/pod-health")
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        body = r.json()
        assert body["configured"] is True and body["status"] == "fail"
        assert {a["kind"] for a in body["alerts"]} >= {"migration_pending", "service_down", "clock", "backup"}
        c.cookies.clear()
        assert (await c.get("/admin/v1/telemetry/pod-health")).status_code == 401


@pytest.mark.integration
@pytest.mark.parametrize(
    ("role", "status"), [("auditor", 200), ("records_viewer", 403), ("content_author", 403)]
)
async def test_only_the_operator_and_the_auditor_see_the_pod_s_health(
    app_factory, tmp_path: Path, role, status
):
    """An operator's concern: the panel shows the banner to these roles only, and the API agrees."""
    path = tmp_path / "health.json"
    path.write_text(json.dumps(REPORT))
    app, clock = _onprem_app(app_factory, pod_bootstrap_file="b.toml", pod_health_file=str(path))
    one_time = await _provision(app, "kisi-a", (role,))
    secret = await _first_login(app, clock, "kisi-a", one_time)
    c, _ = await _session(app, clock, secret, "kisi-a")
    async with aclosing(c):
        r = await c.get("/admin/v1/telemetry/pod-health")
    assert r.status_code == status, r.text
    if status == 403:
        assert "alerts" not in r.text


def test_the_retention_rounds_are_listed_and_a_late_one_is_an_alert() -> None:
    report = {
        **REPORT,
        "checks": [
            _check(
                "retention.traces",
                "warn",
                "overdue",
                last_ok_at="2026-12-22T06:00:00Z",
                hours_since=6.0,
                interval_s=3600,
                outcome="ok",
                deleted=2,
                sealed=1,
                error="OSError",
            ),
            _check(
                "retention.research",
                "ok",
                "ran",
                last_ok_at="2026-12-22T11:00:00Z",
                hours_since=1.0,
                interval_s=21600,
                outcome="ok",
                deleted=0,
            ),
            _check("retention.session_clips", "fail", "never_ran", process="inference"),
        ],
    }
    alerts = pod_health.alerts(report)
    assert [(a["kind"], a["check"], a["status"]) for a in alerts] == [
        ("retention", "retention.session_clips", "fail"),
        ("retention", "retention.traces", "warn"),
    ]
    assert alerts[1]["hours_since"] == 6.0 and alerts[1]["last_ok_at"] == "2026-12-22T06:00:00Z"
    jobs = pod_health.jobs(report)
    assert [j["job"] for j in jobs] == ["research", "session_clips", "traces"]
    assert jobs[0] == {
        "job": "research",
        "status": "ok",
        "code": "ran",
        "last_ok_at": "2026-12-22T11:00:00Z",
        "hours_since": 1.0,
        "interval_s": 21600,
        "outcome": "ok",
        "deleted": 0,
    }
    assert "error" not in jobs[2] and "process" not in jobs[1]
    pod = PodHealth("bootstrap", "")  # the panel's view carries the jobs beside the alerts
    pod.report = {**report, "generated_at": "2026-12-22T11:50:00Z"}
    assert [j["job"] for j in pod.view(NOW)["jobs"]] == ["research", "session_clips", "traces"]
