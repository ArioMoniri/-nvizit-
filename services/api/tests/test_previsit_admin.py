"""The admin panel's check of what the booth wrote (owner decision 82; onprem-v1 section 12).

A finished interview on the pod, then the rows read through ``/admin/v1/previsit`` exactly as the
database holds them, with the checks the write path runs. Read only, audited, never the full TC or the
appointment id, and only for the operator, the records viewer and the auditor. Synthetic people only. The
list, filter, paging and reveal cases of the same routes are in test_admin_previsit.py.
"""

from __future__ import annotations

import json
from contextlib import aclosing
from pathlib import Path
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator, FormatChecker

from tests.conftest import client_for
from tests.pod import case
from tests.test_local_auth import NEW_PASSWORD, ORIGIN, Clock, _code, _login, _provision
from tests.test_previsit_flow import RED_ITEM, gen

pytestmark = pytest.mark.integration
URL = "/admin/v1/previsit"
SCHEMA = Path(__file__).resolve().parents[3] / "docs/contracts/schemas/admin-previsit-list.schema.json"


async def _admin(pod: Any, username: str, roles: tuple[str, ...]) -> httpx.AsyncClient:
    """An account through its first login, signed in (the clock of the test drives the one-time codes)."""
    auth = pod.services.local_auth
    clock = getattr(auth, "_test_clock", None)
    if clock is None:
        clock = auth.clock = auth.throttle.clock = auth._test_clock = Clock()
    one_time = await _provision(pod.app, username, roles)
    c = client_for(pod.app)
    r = await _login(c, username, one_time)
    assert r.status_code == 200, r.text
    h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
    secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
    r = await c.post(
        "/admin/v1/auth/first-login/complete",
        json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
        headers=h,
    )
    assert r.status_code == 200, r.text
    clock.forward(seconds=30)
    return c


async def _finished(pod_factory: Any) -> tuple[Any, Any, str]:
    from tests.pod import PodInference

    one = case(gen(), "dahiliye", age=58, sex="M")
    pod = pod_factory(one, inference=PodInference(texts="lane"))
    await pod.enable_icd()
    sid, state = await pod.interview(one.person.tc, answers={RED_ITEM: "yes"})
    assert state["screen"] == "story"
    story = (await pod.story(sid)).json()
    assert (await pod.decide(sid, story["story_sha256"])).status_code == 200
    await pod.settle()
    return pod, one, sid


def _ok(checks: list[dict[str, Any]]) -> dict[str, list[str]]:
    return {c["check"]: c["problems"] for c in checks if not c["ok"]}


async def test_the_operator_sees_the_row_as_written_with_its_checks(pod_factory) -> None:
    pod, one, _sid = await _finished(pod_factory)
    db_row = await pod.row(one.person.tc)
    c = await _admin(pod, "operator-a", ("platform_operator",))
    async with aclosing(c):
        r = await c.get(URL)
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        listed = r.json()
        checker = Draft202012Validator(
            json.loads(SCHEMA.read_text(encoding="utf-8")), format_checker=FormatChecker()
        )
        assert [e.message for e in checker.iter_errors(listed)] == []
        assert listed["total"] == 1 and len(listed["items"]) == 1
        summary = listed["items"][0]
        assert summary["id"] == str(db_row["id"])
        assert (summary["status"], summary["red"], summary["icd_present"]) == ("filled", True, True)
        assert summary["story_approved"] is True
        assert summary["revision"] == db_row["revision"]
        # The list holds no full identity, no appointment id and no text.
        for secret in (one.person.tc, one.person.first_name, one.person.last_name):
            assert secret not in r.text
        assert one.appointments[0].appointment_id not in r.text
        assert (await c.get(URL, params={"red": "false"})).json()["items"] == []
        assert len((await c.get(URL, params={"department": "dahiliye"})).json()["items"]) == 1
        assert (await c.get(URL, params={"day": "2001-01-01"})).json()["items"] == []

        r = await c.get(f"{URL}/{db_row['id']}")
        assert r.status_code == 200, r.text
        row = r.json()
        # Exactly what the database holds: the form JSON, the page, the story, red, the suggestions.
        assert row["content_json"] == json.loads(db_row["content_json"])
        assert row["html"] == db_row["html"] and row["patient_story"] == db_row["patient_story"]
        assert row["red"] is True and row["icd"]["status"] == "ok"
        assert row["icd"] == row["content_json"]["_onvizit"]["icd_suggestions"]
        assert row["patient_story_approved_at"] is not None
        assert {c["check"] for c in row["checks"]} == {"history", "form_json", "page", "red", "story", "icd"}
        assert _ok(row["checks"]) == {}
        # The revision list is newest first.
        assert [v["revision"] for v in row["revisions"]] == list(range(db_row["revision"], 0, -1))
        assert row["revisions"][-1]["change_kind"] == "initial"
        assert one.person.tc not in r.text and one.appointments[0].appointment_id not in r.text

        first = (await c.get(f"{URL}/{db_row['id']}/revisions/1")).json()
        stored = (await pod.revisions(one.person.tc))[0]
        assert first["content_json"] == json.loads(stored["content_json"]) and first["html"] == stored["html"]
        assert (await c.get(f"{URL}/{db_row['id']}/revisions/99")).status_code == 404
        unknown = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c"
        assert (await c.get(f"{URL}/{unknown}")).status_code == 404

    # Every read is an admin audit row with ids and counts only.
    audits = await pod.fetch(
        "SELECT action, target_id, details::text AS d FROM audit_log"
        " WHERE action LIKE 'previsit.%' ORDER BY id"
    )
    actions = [a["action"] for a in audits]
    assert actions.count("previsit.listed") == 4 and actions.count("previsit.opened") == 1
    assert actions.count("previsit.revision_opened") == 1
    assert all(one.person.tc not in a["d"] and one.person.last_name not in a["d"] for a in audits)


async def test_a_row_changed_outside_the_write_path_fails_its_checks(pod_factory) -> None:
    pod, one, _sid = await _finished(pod_factory)
    db_row = await pod.row(one.person.tc)
    await pod.execute(
        "UPDATE previsit_record SET content_json = jsonb_set(content_json, '{_onvizit,red,value}', 'false'),"
        " patient_story_approved_at = NULL WHERE id = $1",
        db_row["id"],
    )
    c = await _admin(pod, "operator-b", ("platform_operator",))
    async with aclosing(c):
        row = (await c.get(f"{URL}/{db_row['id']}")).json()
    failed = _ok(row["checks"])
    assert failed["history"] and failed["history"][0].endswith(":head")
    assert failed["red"] == ["red_column_differs"]
    assert "approval_differs" in failed["story"]
    assert failed["page"] == ["page_not_of_content"]  # the page names the content it was made from


async def test_only_a_signed_in_reader_reads_the_rows(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    async with client_for(pod.app) as c:
        assert (await c.get(URL)).status_code == 401
    author = await _admin(pod, "author-a", ("content_author",))
    async with aclosing(author):
        assert (await author.get(URL)).status_code == 403
    auditor = await _admin(pod, "auditor-a", ("auditor",))
    async with aclosing(auditor):
        r = await auditor.get(URL)
        assert r.status_code == 200 and r.json()["items"] == []


async def test_the_cloud_profile_has_no_row_check(app_factory) -> None:
    app = app_factory()
    async with client_for(app) as c:
        assert (await c.get(URL)).status_code == 404
