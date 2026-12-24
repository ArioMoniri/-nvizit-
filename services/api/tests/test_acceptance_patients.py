"""Owner decision 99: acceptance test patients made in the admin panel. The booth's lookup answers their
T.C. number from the panel's table (never from the appointment service), the pre-visit row is marked as
test and left out of the records list, its counts and research. Identities are generated at run time; no
identity number is written here."""

from __future__ import annotations

import asyncio
import json
from contextlib import aclosing

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api.booth_service import ENGINE_RESEARCH_ASK
from onvizit_api.cli import admin_main
from tests.pod import TEXT_HASH, Pod
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_local_auth import ORIGIN, _onprem_app, _rows, _session
from tests.test_research_story import SCOPES, research_on

pytestmark = pytest.mark.integration
PATH = "/admin/v1/acceptance-patients"
GEN = IdentityGenerator(seed=9901)


def _patient(tc: str, label: str = "kabul-1", **changes: object) -> dict[str, object]:
    return {
        "label": label,
        "tc": tc,
        "first_name": "Test",
        "last_name": "Hasta",
        "sex": "F",
        "age_years": 44,
        "department_code": "dahiliye",
        "department_name": "Dahiliye",
        "doctor_name": "Test Hekim",
        "appointment_time": "10:30",
        **changes,
    }


async def test_the_operator_creates_changes_and_removes_test_patients(app_factory, raw_dsn, caplog):
    app, clock = _onprem_app(app_factory)
    tc = GEN.tc()
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.post(PATH, json=_patient(tc), headers=h)
        assert r.status_code == 201, r.text
        made = r.json()
        assert made["tc_masked"] == "*" * 7 + tc[-4:] and "tc" not in made
        assert made["appointment_id"] == "TEST-kabul-1" and made["appointment_time"] == "10:30"
        # "Göster" (on-site spec A): the whole number of one test identity, on request, never cached.
        shown = await c.post(f"{PATH}/{made['id']}/reveal", headers=h)
        assert shown.status_code == 200 and shown.json()["tc"] == tc
        assert shown.headers["cache-control"] == "no-store"
        # A number whose checksum fails is refused; so is a second row with the same label or number.
        bad = tc[:10] + str((int(tc[10]) + 1) % 10)
        r = await c.post(PATH, json=_patient(bad, "kabul-2"), headers=h)
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_field"
        assert (await c.post(PATH, json=_patient(tc, "kabul-2"), headers=h)).status_code == 409
        r = await c.put(f"{PATH}/{made['id']}", json={"department_code": "kardiyoloji"}, headers=h)
        assert r.status_code == 200 and r.json()["department_code"] == "kardiyoloji"
        listed = (await c.get(PATH)).json()["items"]
        assert [p["label"] for p in listed] == ["kabul-1"]
        one_time = (await _add(c, h, "kayit-t", "records_viewer")).json()["one_time_password"]
        assert (await c.delete(f"{PATH}/{made['id']}", headers=h)).status_code == 204
        assert (await c.get(PATH)).json()["items"] == []
    rows = await _rows(
        raw_dsn, "SELECT action, details::text AS d FROM audit_log WHERE action LIKE 'acceptance%'"
    )
    assert [r["action"] for r in rows] == [
        "acceptance_patient.created",
        "acceptance_patient.revealed",
        "acceptance_patient.updated",
        "acceptance_patient.deleted",
    ]
    # The number is in no audit row and no log line.
    assert all(tc not in r["d"] for r in rows) and tc not in caplog.text
    secret = await _first_login(app, clock, "kayit-t", one_time)
    viewer, csrf = await _session(app, clock, secret, "kayit-t")
    async with aclosing(viewer):
        assert (await viewer.get(PATH)).status_code == 403
        r = await viewer.post(PATH, json=_patient(GEN.tc()), headers={"Origin": ORIGIN, "X-CSRF": csrf})
        assert r.status_code == 403
        r = await viewer.post(f"{PATH}/{made['id']}/reveal", headers={"Origin": ORIGIN, "X-CSRF": csrf})
        assert r.status_code == 403


async def test_a_test_patient_is_looked_up_from_the_table_and_its_row_is_marked(pod_factory, capsys, raw_dsn):
    pod: Pod = pod_factory()
    await research_on(pod)
    # With research.allow_test_patients off (it defaults on since 2026-12-24), a test session is left out.
    await pod.execute(
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('research.allow_test_patients', 'false'::jsonb, 1, now(), 'test')"
    )
    pod.services.live._values = None
    tc = GEN.tc()
    await pod.execute(
        "INSERT INTO acceptance_patient (label, tc, first_name, last_name, sex, age_years, department_code,"
        " department_name, doctor_name, updated_by) VALUES ('kabul-1', $1, 'Test', 'Hasta', 'F', 44,"
        " 'dahiliye', 'Dahiliye', 'Test Hekim', 'test')",
        tc,
    )
    found = await pod.lookup(tc)
    (appointment,) = found["appointments"]
    r = await pod.session(found["lookup_id"])
    assert r.status_code in (200, 201), r.text
    sid = r.json()["session_id"]
    row = await pod.row(tc)
    assert row["is_test"] is True and row["appointment_id"] == "TEST-kabul-1"
    # Research is not offered to that test patient, even when ticked.
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": "kvkk-2026-01",
            "scopes": SCOPES,
            "text_sha256": dict.fromkeys(SCOPES, TEXT_HASH),
            "research_interest": True,
        },
    )
    assert r.status_code == 200, r.text
    (given,) = await pod.fetch("SELECT payload FROM events WHERE type = 'consent_given'")
    scopes = json.loads(given["payload"])["scopes"]
    assert ENGINE_RESEARCH_ASK not in scopes and "care" in scopes
    # ...and the booth is told not to show the research tick there (it would do nothing).
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/state")).json()["research_offered"] is False
    # The admin tool gives the identities to onvizitctl acceptance.
    url = pod.services.settings.database_url
    assert await asyncio.to_thread(admin_main, ["acceptance", "identities", "--database-url", url]) == 0
    assert f'"kabul-1": {{"tc": "{tc}"}}' in capsys.readouterr().out
    assert appointment is not None


def test_the_admin_tool_adds_lists_and_removes_test_patients_with_the_tc_on_stdin(
    db_url, raw_dsn, capsys, monkeypatch
):
    """`onvizitctl acceptance-patient add|list|remove` (the shell, while the panel cannot be signed into):
    the T.C. number comes on standard input, must pass the checksum, and is never printed."""
    import io

    from onvizit_api import cli

    monkeypatch.setattr(cli, "_pack_name", lambda code: {"dahiliye": "Dahiliye"}.get(code))
    tc = GEN.tc()
    base = ["--database-url", db_url]

    def run(*argv: str, stdin: str = "") -> int:
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        return admin_main(["acceptance", *argv, *base])

    assert (
        run("add", "--label", "kabul-cli", "--department", "dahiliye", "--time", "09:15", stdin=tc + "\n")
        == 0
    )
    out = capsys.readouterr()
    assert f"added kabul-cli: *******{tc[-4:]}" in out.out and "TEST-kabul-cli" in out.out
    assert tc not in out.out + out.err
    # A wrong check digit is refused, test pod or not: no bypass.
    wrong = tc[:-1] + str((int(tc[-1]) + 1) % 10)
    assert run("add", "--label", "kabul-yanlis", "--department", "dahiliye", stdin=wrong + "\n") == 2
    assert "invalid_field (tc)" in capsys.readouterr().err
    assert run("add", "--label", "kabul-2", "--department", "yok-boyle", stdin=GEN.tc() + "\n") == 2
    assert "no question pack" in capsys.readouterr().err
    assert run("add", "--label", "kabul-3", "--department", "dahiliye", stdin=tc + "\n") == 2  # same T.C.
    assert "acceptance_patient_exists" in capsys.readouterr().err
    assert run("list") == 0
    listed = capsys.readouterr().out
    assert "kabul-cli" in listed and "dahiliye" in listed and "09:15" in listed and tc not in listed
    rows = asyncio.run(
        _rows(raw_dsn, "SELECT label, tc, department_name, appointment_time FROM acceptance_patient")
    )
    assert [(r["label"], r["tc"], r["department_name"]) for r in rows] == [("kabul-cli", tc, "Dahiliye")]
    assert run("remove", "--label", "kabul-cli") == 0 and run("remove", "--label", "kabul-cli") == 2
    capsys.readouterr()
    audit = asyncio.run(_rows(raw_dsn, "SELECT actor_realm, action, details::text AS d FROM audit_log"))
    assert [(a["actor_realm"], a["action"]) for a in audit] == [
        ("local-cli", "acceptance_patient.created"),
        ("local-cli", "acceptance_patient.deleted"),
    ]
    assert all(tc not in a["d"] for a in audit)


async def test_with_research_on_a_test_session_is_offered_research_by_default(pod_factory):
    """Owner 2026-12-24 (supersedes decision 99's exclusion): with research on, a test patient's session is
    offered
    research like a real one (the tick shows, the research question follows signing); its record is marked
    is_test."""
    pod: Pod = pod_factory()
    await research_on(pod)  # research.allow_test_patients is on by default
    tc = GEN.tc()
    await pod.execute(
        "INSERT INTO acceptance_patient (label, tc, first_name, last_name, sex, age_years, department_code,"
        " department_name, doctor_name, updated_by) VALUES ('kabul-b', $1, 'Test', 'Hasta', 'F', 44,"
        " 'dahiliye', 'Dahiliye', 'Test Hekim', 'test')",
        tc,
    )
    found = await pod.lookup(tc)
    sid = (await pod.session(found["lookup_id"])).json()["session_id"]
    assert (await pod.row(tc))["is_test"] is True
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/state")).json()["research_offered"] is True
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": "kvkk-2026-01",
            "scopes": SCOPES,
            "text_sha256": dict.fromkeys(SCOPES, TEXT_HASH),
            "research_interest": True,
        },
    )
    assert r.status_code == 200, r.text
    (given,) = await pod.fetch("SELECT payload FROM events WHERE type = 'consent_given'")
    assert ENGINE_RESEARCH_ASK in json.loads(given["payload"])["scopes"]
