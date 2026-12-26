"""The admin panel's read-only view of the pre-visit rows: list, open, identity reveal.

People, TC numbers and appointments come from the synthetic generator; the phrases are made up.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from contextlib import aclosing
from pathlib import Path
from typing import Any

import httpx
import pytest
from onvizit_devtools.identities import IdentityGenerator, SyntheticCase

from onvizit_api import admin_previsit, eventstore
from onvizit_api import previsit_store as store
from onvizit_api.models import PrevisitRecord
from tests.conftest import client_for
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_local_auth import ORIGIN, Clock, _error, _onprem_app, _rows, _session

pytestmark = pytest.mark.integration
DAY = dt.date(2026, 12, 19)
PHRASE = "ozel-yakinma-ifadesi-kirmizi-balon"
STORY = "ozel-hikaye-ifadesi-mavi-fener"
SCHEMA = Path(__file__).resolve().parents[3] / "docs/contracts/schemas/previsit-content.schema.json"
ICD = {"status": "ok", "kind": "suggestion", "items": [{"code": "R07.4", "version": "10"}]}


def _content(*, red_rules: tuple[str, ...] = (), icd: dict[str, Any] | None = None) -> dict[str, Any]:
    sources = [{"kind": "rule", "rule_id": r, "at": "2026-12-19T09:00:00+00:00"} for r in red_rules]
    block: dict[str, Any] = {"red": {"value": bool(red_rules), "at": None, "sources": sources}}
    if icd is not None:
        block["icd_suggestions"] = icd
    return {
        "schema": "onvizit.previsit/1",
        "form_map_version": "muayene-1",
        "frmnewcomplaint": {"complaintdefination": PHRASE},
        "ExaminationNoteForm": {"633_LS": "1"},
        "other": {},
        "_onvizit": block,
    }


async def _row(
    app,
    case: SyntheticCase,
    appointment: int = 0,
    *,
    day: dt.date = DAY,
    write: bool = True,
    test: bool = False,
    department_code: str | None = None,
    **content: Any,
) -> uuid.UUID:
    """What the booth does: bind the row for an appointment and, with ``write``, store one revision."""
    sm = app.state.services.sessionmaker
    appt = case.appointments[appointment]
    session_id = uuid.uuid4()
    async with sm() as db, db.begin():
        binding = await store.create_or_bind(
            db,
            tc=case.person.tc,
            appointment_id=appt.appointment_id,
            visit_date=day,
            session_id=session_id,
            identifiers={
                "patient": {"first_name": case.person.first_name, "last_name": case.person.last_name}
            },
            department=appt.department_name,
            department_code=department_code or appt.department_code,
            doctor=appt.doctor_name,
            test=test,
        )
        await eventstore.append(
            db, session_id, "session_started", {"language": "tr", **store.start_event_payload(binding)}
        )
    if write:
        red = bool(content.get("red_rules"))
        async with sm() as db, db.begin():
            await store.write(
                db,
                binding.previsit_id,
                session_id,
                content_json=_content(**content),
                html=f"<!doctype html><html><body><p>{PHRASE}</p><script>1</script></body></html>",
                patient_story=STORY,
                red=red,
            )
    return binding.previsit_id


@pytest.fixture
def pod(app_factory):
    return _onprem_app(app_factory)


def _case(seed: int = 18) -> SyntheticCase:
    return IdentityGenerator(seed).case("multiple", on=DAY)


async def _viewer(
    app, clock: Clock
) -> tuple[httpx.AsyncClient, dict[str, str], httpx.AsyncClient, dict[str, str]]:
    """An operator and a records viewer, both signed in."""
    c, h, _ = await _operator(app, clock)
    one_time = (await _add(c, h, "kayit-a", "records_viewer")).json()["one_time_password"]
    secret = await _first_login(app, clock, "kayit-a", one_time)
    v, csrf = await _session(app, clock, secret, "kayit-a")
    return c, h, v, {"Origin": ORIGIN, "X-CSRF": csrf}


async def _audit(raw_dsn: str) -> list[tuple[str, str, dict[str, Any]]]:
    rows = await _rows(
        raw_dsn,
        "SELECT action, target_id, details::text AS d FROM audit_log "
        "WHERE stream = 'admin_audit.v1' AND action LIKE 'previsit.%' ORDER BY id",
    )
    return [(r["action"], r["target_id"], json.loads(r["d"])) for r in rows]


# --- pure helpers --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "content",
    [None, {}, {"_onvizit": None}, {"_onvizit": {"icd_suggestions": None, "red": "x"}}, [], "text", 7],
)
def test_content_is_read_defensively(content):
    assert admin_previsit.icd_block(content) is None
    assert admin_previsit.icd_present(content) is False
    assert admin_previsit.red_rule_ids(content) == []


def test_icd_and_red_rules_are_found_when_present():
    content = _content(red_rules=("rf_chest_pain", "rf_chest_pain", "rf_dyspnea"), icd=ICD)
    assert admin_previsit.icd_block(content) == ICD and admin_previsit.icd_present(content)
    assert admin_previsit.red_rule_ids(content) == ["rf_chest_pain", "rf_dyspnea"]
    assert (
        admin_previsit.icd_present({"_onvizit": {"icd_suggestions": {"status": "off", "items": []}}}) is False
    )
    assert admin_previsit.icd_present({"diagnosisPopup_TaniEkle": {"rows": [{"code": "x"}]}}) is True


def test_structure_names_missing_parts_and_never_a_value():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert sorted(admin_previsit.CONTENT_PARTS) == sorted(schema["required"])
    assert sorted(admin_previsit.ONVIZIT_BLOCKS) == sorted(schema["properties"]["_onvizit"]["required"])
    found = admin_previsit.structure(_content() | {"ek": PHRASE})
    assert found is not None and found["complete"] is False
    assert "diagnosisPopup_TaniEkle" in found["missing"] and "_onvizit.icd_suggestions" in found["missing"]
    assert found["unknown"] == ["ek"] and PHRASE not in json.dumps(found)
    assert admin_previsit.structure(None) is None
    whole = {p: {} for p in admin_previsit.CONTENT_PARTS} | {
        "_onvizit": {b: 1 for b in admin_previsit.ONVIZIT_BLOCKS}
    }
    assert admin_previsit.structure(whole) == {"complete": True, "missing": [], "unknown": []}


def test_mask_and_reveal_limiter():
    assert admin_previsit.mask_tc("12345678950") == "*********50"
    assert admin_previsit.mask_tc("7") == "*"
    clock = Clock()
    limiter = admin_previsit.RevealLimiter(clock, limit=2, window_s=60)
    assert limiter.take("a") == 0 and limiter.take("a") == 0
    assert limiter.take("a") > 0 and limiter.take("b") == 0
    clock.forward(seconds=61)
    assert limiter.take("a") == 0


# --- access --------------------------------------------------------------------------------------------


async def test_only_operators_records_viewers_and_auditors_reach_the_rows(pod):
    app, clock = pod
    row = await _row(app, _case())
    async with client_for(app) as anon:
        assert (await anon.get("/admin/v1/previsit")).status_code == 401
        assert (await anon.get(f"/admin/v1/previsit/{row}")).status_code == 401
    c, h, v, vh = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        one_time = (await _add(c, h, "yazar-a", "content_author")).json()["one_time_password"]
        secret = await _first_login(app, clock, "yazar-a", one_time)
        a, csrf = await _session(app, clock, secret, "yazar-a")
        async with aclosing(a):
            ah = {"Origin": ORIGIN, "X-CSRF": csrf}
            for r in (
                await a.get("/admin/v1/previsit"),
                await a.get(f"/admin/v1/previsit/{row}"),
                await a.get(f"/admin/v1/previsit/{row}/revisions/1"),
                await a.post(f"/admin/v1/previsit/{row}/reveal", headers=ah),
            ):
                assert (r.status_code, _error(r)) == (403, {"error": "forbidden"})
        one_time = (await _add(c, h, "denetci-a", "auditor")).json()["one_time_password"]
        secret = await _first_login(app, clock, "denetci-a", one_time)
        auditor, _csrf = await _session(app, clock, secret, "denetci-a")
        async with aclosing(auditor):
            assert (await auditor.get("/admin/v1/previsit")).status_code == 200
            assert (await auditor.get(f"/admin/v1/previsit/{row}")).status_code == 200
        for who in (c, v):
            assert (await who.get("/admin/v1/previsit")).status_code == 200
        # A records viewer sees the rows and nothing else of the panel's management.
        assert (await v.get("/admin/v1/accounts")).status_code == 403
        r = await v.put(
            "/admin/v1/settings/pen_sound.volume", json={"value": 0.2}, headers={**vh, "If-Match": "0"}
        )
        assert r.status_code == 403
        # The view is read-only: there is no way to change or remove a row, and no export.
        for method, path in (
            ("PUT", f"/admin/v1/previsit/{row}"),
            ("DELETE", f"/admin/v1/previsit/{row}"),
            ("POST", "/admin/v1/previsit"),
            ("GET", "/admin/v1/previsit/export"),
            ("GET", f"/admin/v1/previsit/{row}/download"),
        ):
            assert (await v.request(method, path, headers=vh)).status_code in (404, 405), path
        # The reveal is a state change for the checks: without the CSRF header it is refused.
        r = await v.post(f"/admin/v1/previsit/{row}/reveal", headers={"Origin": ORIGIN})
        assert (r.status_code, _error(r)) == (403, {"error": "csrf_failed"})


# --- list ----------------------------------------------------------------------------------------------


async def test_list_shows_columns_without_identity_or_content(pod, raw_dsn):
    app, clock = pod
    case = _case()
    red = await _row(app, case, 0, red_rules=("rf_chest_pain",), icd=ICD)
    plain = await _row(app, case, 1)
    empty = await _row(app, _case(19), 0, day=DAY - dt.timedelta(days=1), write=False)
    c, _, v, _ = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        r = await v.get("/admin/v1/previsit")
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        body = r.json()
        assert (body["total"], body["limit"], body["offset"]) == (3, 25, 0)
        items = {i["id"]: i for i in body["items"]}
        assert set(items) == {str(red), str(plain), str(empty)}
        assert [i["id"] for i in body["items"]][-1] == str(empty)  # newest visit first
        first = items[str(red)]
        assert set(first) == {
            "id", "visit_date", "department", "department_code", "status", "red", "clinicalSeverity",
            "revision", "updated_at",
            "story_approved", "icd_present", "completion_status", "tc_masked", "initials", "erased", "test",
        }  # fmt: skip
        assert first["test"] is False
        # Owner decision 221: a written row always has one of the three statuses; an empty row none.
        assert first["completion_status"] in ("complete", "ended_early", "abandoned")
        assert items[str(empty)]["completion_status"] is None
        assert (first["status"], first["red"], first["revision"], first["icd_present"]) == (
            "filled",
            True,
            1,
            True,
        )
        assert first["visit_date"] == DAY.isoformat() and first["story_approved"] is False
        assert first["tc_masked"] == "*" * 9 + case.person.tc[-2:]
        assert (
            first["initials"] == f"{case.person.first_name[0].upper()}. {case.person.last_name[0].upper()}."
        )
        assert (items[str(plain)]["red"], items[str(plain)]["icd_present"]) == (False, False)
        assert (items[str(empty)]["status"], items[str(empty)]["revision"]) == ("in_progress", 0)
        for needle in (case.person.tc, case.person.first_name, case.person.last_name, PHRASE, STORY):
            assert needle not in r.text
        assert {d["code"] for d in body["departments"]} == {
            a.department_code for a in (*case.appointments[:2], _case(19).appointments[0])
        }
    listed = [a for a in await _audit(raw_dsn) if a[0] == "previsit.listed"]
    assert len(listed) == 1 and listed[0][1] == "list"
    assert listed[0][2]["roles"] == ["records_viewer"] and listed[0][2]["shown"] == 3


async def test_list_filters_and_pages(pod):
    app, clock = pod
    case, other = _case(), _case(19)
    red = await _row(app, case, 0, red_rules=("rf_chest_pain",))
    await _row(app, case, 1)
    old = await _row(app, other, 0, day=DAY - dt.timedelta(days=3), write=False)
    c, _, v, _ = await _viewer(app, clock)

    async def ids(**params: Any) -> list[str]:
        r = await v.get("/admin/v1/previsit", params=params)
        assert r.status_code == 200, r.text
        return [i["id"] for i in r.json()["items"]]

    async with aclosing(c), aclosing(v):
        assert await ids(red="true") == [str(red)]
        assert str(red) not in await ids(red="false") and len(await ids(red="false")) == 2
        assert await ids(status="in_progress") == [str(old)]
        assert await ids(to=(DAY - dt.timedelta(days=1)).isoformat()) == [str(old)]
        assert str(old) not in await ids(**{"from": DAY.isoformat()})
        code = case.appointments[0].department_code
        assert str(red) in await ids(department=code)
        assert await ids(department="yok-boyle-bolum") == []
        page = await v.get("/admin/v1/previsit", params={"limit": 2, "offset": 2})
        assert (page.json()["total"], len(page.json()["items"])) == (3, 1)
        # Owner decision 99: an acceptance test patient's row is listed and counted only on its own. (Its
        # ``is_test`` is set when it is created and never changes: migration 0035a.)
        test_row = await _row(app, _case(20), 0, write=False, test=True, department_code="yalniz_test")
        assert str(test_row) not in await ids() and await ids(test="true") == [str(test_row)]
        r = await v.get("/admin/v1/previsit", params={"test": "true"})
        assert r.json()["total"] == 1 and r.json()["items"][0]["test"] is True
        row_codes = {d["code"] for d in (await v.get("/admin/v1/previsit")).json()["departments"]}
        assert "yalniz_test" not in row_codes
        bad_filters = (
            {"red": "evet"},
            {"status": "done"},
            {"from": "19.12.2026"},
            {"limit": "0"},
            {"limit": "101"},
            {"offset": "-1"},
            {"from": "2026-12-20", "to": "2026-12-19"},
        )
        for bad in bad_filters:
            r = await v.get("/admin/v1/previsit", params=bad)
            assert (r.status_code, _error(r)) == (422, {"error": "invalid_filter"}), bad


# --- open ----------------------------------------------------------------------------------------------


async def test_open_shows_the_latest_revision_and_the_revision_list(pod, raw_dsn):
    app, clock = pod
    case = _case()
    row = await _row(app, case, 0, red_rules=("rf_chest_pain",), icd=ICD)
    c, _, v, _ = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        r = await v.get(f"/admin/v1/previsit/{row}")
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        body = r.json()
        assert body["content_json"]["frmnewcomplaint"]["complaintdefination"] == PHRASE
        assert PHRASE in body["html"] and body["patient_story"] == STORY
        assert body["red_detail"]["value"] is True and body["red_detail"]["rule_ids"] == ["rf_chest_pain"]
        assert body["icd"] == ICD
        assert (
            body["structure"]["complete"] is False
            and "diagnosisPopup_TaniEkle" in body["structure"]["missing"]
        )
        (rev,) = body["revisions"]
        assert (rev["revision"], rev["change_kind"], rev["red"]) == (1, "initial", True)
        assert (
            rev["changed_parts"] == ["ExaminationNoteForm", "frmnewcomplaint"]
            and len(rev["content_sha256"]) == 64
        )
        assert "content_json" not in rev and "html" not in rev
        # Identity stays masked on the open row too.
        assert body["tc_masked"].endswith(case.person.tc[-2:])
        for needle in (case.person.tc, case.person.first_name, case.person.last_name):
            assert needle not in r.text
        for missing in ("00000000-0000-0000-0000-000000000000", "not-an-id"):
            r = await v.get(f"/admin/v1/previsit/{missing}")
            assert (r.status_code, _error(r)) == (404, {"error": "record_not_found"})
    opened = [a for a in await _audit(raw_dsn) if a[0] == "previsit.opened"]
    assert [(a[1], a[2]["roles"], a[2]["revision"]) for a in opened] == [(str(row), ["records_viewer"], 1)]


async def test_a_row_without_content_or_icd_block_opens_cleanly(pod):
    app, clock = pod
    bare = await _row(app, _case(), 0, write=False)
    no_icd = await _row(app, _case(), 1)
    c, _, v, _ = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        body = (await v.get(f"/admin/v1/previsit/{bare}")).json()
        assert (body["content_json"], body["html"], body["patient_story"], body["icd"]) == (
            None,
            None,
            None,
            None,
        )
        assert body["structure"] is None and body["revisions"] == []
        assert body["red_detail"] == {"value": False, "at": None, "rule_ids": []}
        body = (await v.get(f"/admin/v1/previsit/{no_icd}")).json()
        assert body["icd"] is None and body["icd_present"] is False


# --- reveal --------------------------------------------------------------------------------------------


async def test_identity_is_revealed_for_one_row_audited_and_limited(pod, raw_dsn):
    app, clock = pod
    case = _case()
    row = await _row(app, case, 0)
    other = await _row(app, _case(19), 0)
    c, _, v, vh = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        r = await v.post(f"/admin/v1/previsit/{row}/reveal", headers=vh)
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        assert r.json() == {
            "id": str(row),
            "tc": case.person.tc,
            "first_name": case.person.first_name,
            "last_name": case.person.last_name,
        }
        assert _case(19).person.tc not in r.text
        r = await v.post("/admin/v1/previsit/00000000-0000-0000-0000-000000000000/reveal", headers=vh)
        assert (r.status_code, _error(r)) == (404, {"error": "record_not_found"})
        for _ in range(admin_previsit.REVEAL_LIMIT - 2):
            assert (await v.post(f"/admin/v1/previsit/{other}/reveal", headers=vh)).status_code == 200
        r = await v.post(f"/admin/v1/previsit/{row}/reveal", headers=vh)
        assert (r.status_code, _error(r)) == (429, {"error": "too_many_reveals"})
        assert int(r.headers["retry-after"]) > 0
        assert case.person.tc not in r.text
        # The count is per account: the operator is not held back by the viewer's reveals.
        clock.forward(seconds=1)
    revealed = [a for a in await _audit(raw_dsn) if a[0] == "previsit.identity_revealed"]
    assert len(revealed) == admin_previsit.REVEAL_LIMIT - 1
    assert revealed[0][1] == str(row) and revealed[0][2] == {"roles": ["records_viewer"]}


async def test_nothing_of_a_row_reaches_the_audit_log_or_the_logs(pod, raw_dsn, caplog):
    app, clock = pod
    caplog.set_level(logging.DEBUG)
    case = _case()
    row = await _row(app, case, 0, red_rules=("rf_chest_pain",), icd=ICD)
    c, _, v, vh = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        await v.get("/admin/v1/previsit", params={"department": case.appointments[0].department_code})
        await v.get(f"/admin/v1/previsit/{row}")
        await v.post(f"/admin/v1/previsit/{row}/reveal", headers=vh)
    audit_text = json.dumps([list(a) for a in await _audit(raw_dsn)])
    for needle in (case.person.tc, case.person.first_name, case.person.last_name, PHRASE, STORY, "R07.4"):
        assert needle not in audit_text
        assert needle not in caplog.text
    # The view changed nothing in the rows.
    rows = await _rows(raw_dsn, "SELECT revision, status FROM previsit_record WHERE id = $1", row)
    assert [(r["revision"], r["status"]) for r in rows] == [(1, "filled")]


async def test_an_erased_row_shows_no_identity_and_cannot_be_revealed(pod, raw_dsn, tmp_path):
    from onvizit_api.storage import FilesystemStorage

    app, clock = pod
    case = _case()
    row = await _row(app, case, 0)
    async with app.state.services.sessionmaker() as db, db.begin():
        await store.erase_person(db, FilesystemStorage(tmp_path / "objects"), case.person.tc, actor="deneme")
    c, _, v, vh = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        (item,) = (await v.get("/admin/v1/previsit")).json()["items"]
        assert (item["erased"], item["tc_masked"], item["initials"]) == (True, "", "")
        r = await v.post(f"/admin/v1/previsit/{row}/reveal", headers=vh)
        assert (r.status_code, _error(r)) == (410, {"error": "record_erased"})


# --- reopen (one pre-visit per appointment) -------------------------------------------------------------


async def test_a_completed_previsit_is_reopened_by_an_operator_once_and_audited_with_who_and_why(
    pod, raw_dsn
):
    """A completed pre-visit blocks a new one at the booth; the operator or the clinical admin role lets
    the patient do it again. The audit row names the account, its roles and a closed reason code."""
    app, clock = pod
    row = await _row(app, _case())
    empty = await _row(app, _case(), appointment=1, write=False)
    c, h, v, vh = await _viewer(app, clock)
    async with aclosing(c), aclosing(v):
        url = f"/admin/v1/previsit/{row}/reopen"
        r = await v.post(url, json={"reason": "patient_request"}, headers=vh)
        assert (r.status_code, _error(r)) == (403, {"error": "forbidden"})  # a records viewer may not
        r = await c.post(url, json={"reason": "because I say so"}, headers=h)
        assert r.status_code == 422  # free text never reaches the audit log
        r = await c.post(f"/admin/v1/previsit/{empty}/reopen", json={"reason": "other"}, headers=h)
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_reopenable"
        r = await c.post(url, json={"reason": "patient_request"}, headers=h)
        assert r.status_code == 200 and r.json() == {
            "id": str(row),
            "reopened": True,
            "reason": "patient_request",
        }
        again = await c.post(url, json={"reason": "patient_request"}, headers=h)
        assert again.status_code == 409  # already reopened: one audit row
        one_time = (await _add(c, h, "klinik-a", "clinical_approver")).json()["one_time_password"]
        secret = await _first_login(app, clock, "klinik-a", one_time)
        k, csrf = await _session(app, clock, secret, "klinik-a")
        async with aclosing(k):
            other = await _row(app, _case(19))
            r = await k.post(
                f"/admin/v1/previsit/{other}/reopen",
                json={"reason": "clinical_request"},
                headers={"Origin": ORIGIN, "X-CSRF": csrf},
            )
            assert r.status_code == 200
    reopened = [(t, d) for a, t, d in await _audit(raw_dsn) if a == "previsit.reopened"]
    assert [t for t, _ in reopened] == [str(row), str(other)]
    first, second = (d for _, d in reopened)
    assert (first["reason"], first["roles"], first["revision"]) == (
        "patient_request",
        ["platform_operator"],
        1,
    )
    assert (second["reason"], second["roles"]) == ("clinical_request", ["clinical_approver"])
    who = await _rows(
        raw_dsn, "SELECT actor_sub FROM audit_log WHERE action = 'previsit.reopened' ORDER BY id"
    )
    assert len({r["actor_sub"] for r in who}) == 2 and all(r["actor_sub"] for r in who)
    async with app.state.services.sessionmaker() as db:
        assert await store.reopened(db, await db.get(PrevisitRecord, row)) is True
        assert await store.reopened(db, await db.get(PrevisitRecord, empty)) is False
