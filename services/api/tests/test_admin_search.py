"""The admin panel's global search (owner request 13) on PostgreSQL 16: Turkish folding, the role filter,
no search by T.C. number or name (a planted canary), the audit row of a patient-data search, the registry of
searchable sources against the panel's declaration and the indexes, and the latency on 50 000 rows.

Accounts are work aliases made up for the tests; the pre-visit rows, traces and reports are synthetic.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import statistics
import time
import uuid
from contextlib import aclosing
from pathlib import Path
from typing import Any

import asyncpg
import pytest
import sqlalchemy as sa
from sqlalchemy import text

from onvizit_api import search, traces
from onvizit_api import search_sources as reg
from tests.phi_canary import CanaryScan, make_canary
from tests.test_catalogue import pod, signed_in  # noqa: F401 - the fixture
from tests.test_local_auth import _onprem_app, _rows, client_for

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
DECLARED = ROOT / "apps" / "ops-web" / "src" / "search" / "searchSources.json"
CODES = ROOT / "knowledge" / "codes"
BASE = "/admin/v1/search"
TODAY = dt.date(2026, 12, 22)


def _groups(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {g["source"]: g for g in body["groups"]}


#: The headers of a state change per signed-in client (a search is a POST: the query is in no address).
HEADERS: dict[int, dict[str, str]] = {}


async def _login(app, clock, username: str, *roles: str):
    c, h = await signed_in(app, clock, username, *roles)
    HEADERS[id(c)] = h
    return c, h


async def _post(c, body: dict[str, Any]):
    return await c.post(BASE, json=body, headers=HEADERS[id(c)])


async def _search(c, q: str = "", **params: str) -> dict[str, Any]:
    r = await _post(c, {"q": q, **params})
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


async def _execute(dsn: str, sql: str, *args: Any) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(sql, *args)
    finally:
        await conn.close()


async def _record(dsn: str, **cols: Any) -> uuid.UUID:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetchval(
            "INSERT INTO previsit_record (tc, appointment_id, identifiers, visit_date, department,"
            " department_code, status, red, red_at, completion, session_id, patient_story, is_test)"
            " VALUES ($1, $2, $3::jsonb, $4, $5, $6, 'in_progress', $7, CASE WHEN $7 THEN now() END,"
            " $8, $9, $10, $11)"
            " RETURNING id",
            cols.get("tc", "10000000146"),
            cols.get("appointment_id", f"RV-{uuid.uuid4().hex[:10]}"),
            json.dumps(cols.get("identifiers", {})),
            cols.get("day", TODAY),
            cols.get("department", "Kardiyoloji"),
            cols.get("code", "kardiyoloji"),
            cols.get("red", False),
            cols.get("completion", "complete"),
            cols.get("session_id", uuid.uuid4()),
            cols.get("story"),
            # Migration 0035a: is_test is set when the row is made and never changes.
            cols.get("is_test", False),
        )
    finally:
        await conn.close()


async def _trace(dsn: str, day: dt.date = TODAY, **cols: Any) -> uuid.UUID:
    tid = cols.get("id", uuid.uuid4())
    await _execute(
        dsn,
        "INSERT INTO conversation_trace (id, started_on, department, red, closed)"
        " VALUES ($1, $2, $3, $4, true)",
        tid,
        day,
        cols.get("department", "kardiyoloji"),
        cols.get("red", False),
    )
    return tid


# --- folding --------------------------------------------------------------------------------------------


def test_the_python_twin_folds_as_sql_does(raw_dsn):
    samples = ["Göğüs AĞRISI", "İzmir Işık ılık", "Şeker ÇÖZÜM", "Âşık Îmân Ûmit", "tts.wire", "I20.9"]

    async def folded() -> list[str]:
        conn = await asyncpg.connect(raw_dsn)
        try:
            return [await conn.fetchval("SELECT onvizit_fold($1)", s) for s in samples]
        finally:
            await conn.close()

    import asyncio

    got = asyncio.run(folded())
    assert got == [reg.fold(s) for s in samples]
    assert got[:2] == ["gogus agrisi", "izmir isik ilik"]


def test_the_query_never_keeps_an_eleven_digit_number():
    q = search.parse("10000000146 sigara 2026-12-22 1a2b3c4d RV-12345")
    assert q.tc_refused and "10000000146" not in q.words and "10000000146" not in q.full
    assert q.days == (TODAY,) and q.appointments == ("1a2b3c4d", "RV-12345")
    assert q.ids == (("1a2b3c4d-0000-0000-0000-000000000000", "1a2b3c4d-ffff-ffff-ffff-ffffffffffff"),)
    assert search.parse("1000 0000 146").tc_refused  # eleven digits typed apart are refused too
    assert (
        search.parse("1000 146").tc_refused is False
        and search.parse("2026-12-22 1234567").tc_refused is False
    )
    assert search.parse("100-000-001-46").tc_refused
    assert search.parse("facade").ids == ()  # a word of hex letters is not an id


# --- questions and ICD codes, folded ---------------------------------------------------------------------


async def test_questions_and_codes_are_found_folded(pod):  # noqa: F811
    app, clock = pod
    svc = app.state.services
    index = search.index_of(app.state, svc)
    changed = await index.refresh()
    assert changed == {"question": True, "icd": True}
    assert await index.refresh() == {"question": False, "icd": False}  # same fingerprints: nothing redone
    state = {r["source"]: r for r in await _rows(_dsn(svc), "SELECT source, rows FROM search_source_state")}
    assert state["question"]["rows"] > 50 and state["icd"]["rows"] > 10_000  # the WHO ICD-11 list, built in
    c, _ = await _login(app, clock, "yazar-s", "content_author")
    async with aclosing(c):
        body = await _search(c, "sigara")
        questions = _groups(body)["question"]
        assert questions["count"] >= 1 and body["audited"] is False
        hit = questions["results"][0]
        assert "sigara" in reg.fold(hit["title"] + " " + hit["detail"])
        assert hit["href"].startswith("/sorular/?department=") and "&item=" in hit["href"]
        for typed in ("gogus", "GÖĞÜS", "göğüs agrisi"):
            found = _groups(await _search(c, typed))["question"]["results"]
            assert found and all("gogus" in reg.fold(r["title"] + r["detail"]) for r in found[:3]), typed
            assert any("Göğüs" in r["title"] or "Göğüs" in r["detail"] for r in found), typed
        migraine = _groups(await _search(c, "migren", type="icd"))["icd"]["results"]
        assert migraine[0]["title"].startswith("8A80") and migraine[0]["href"].startswith("/icd/")
        # The question's item id and its wording id find it too.
        item = hit["ref"].split(":", 1)[1]
        same = await _search(c, item, department=hit["department"])
        assert _groups(same)["question"]["results"][0]["ref"] == hit["ref"]  # its own id comes first
        # A department filter keeps that department's questions and leaves out what has no department.
        dept = hit["department"]
        narrowed = await _search(c, "sigara", department=dept)
        assert set(_groups(narrowed)) <= {"question", "form"}
        assert all(r["department"] == dept for r in _groups(narrowed)["question"]["results"])

        # An uploaded ICD-10 table: "ICD I20" names the angina code first.
        files = {name: (CODES / name).read_bytes() for name in ("icd10.tsv", "icd11.tsv")}
        async with svc.sessionmaker() as db, db.begin():
            assert await search.store(db, "icd", "test:codes", search.icd_docs(files))
        for typed in ("ICD I20", "i20", "icd i20"):
            codes = _groups(await _search(c, typed))["icd"]["results"]
            assert codes[0]["ref"] == "icd10:I20" and codes[0]["title"] == "I20 Angina pektoris", typed
        angina = _groups(await _search(c, "angina pektoris"))["icd"]["results"]
        assert {"icd10:I20", "icd10:I20.9"} <= {r["ref"] for r in angina}
        assert all("angina pektoris" in reg.fold(r["title"]) for r in angina)


def _dsn(svc: Any) -> str:
    url = svc.settings.database_url
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


# --- roles, patient keys and the audit row ----------------------------------------------------------------


async def test_each_role_sees_only_what_it_may_open_and_rows_only_by_their_keys(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    red = await _record(raw_dsn, red=True, completion="incomplete", appointment_id="RV-7781234")
    calm = await _record(raw_dsn, day=TODAY - dt.timedelta(days=3), code="dahiliye", department="Dahiliye")
    session = uuid.uuid4()
    by_session = await _record(raw_dsn, session_id=session)
    await _record(raw_dsn, appointment_id="RV-TEST-1", is_test=True)
    trace = await _trace(raw_dsn, red=True)
    await _execute(
        raw_dsn,
        # Migration 0029: the report's full time and its line's key are required.
        "INSERT INTO line_report (id, trace_id, reported_on, reported_at, category, department, item_id,"
        " live, language, line_key)"
        " VALUES ($1, $2, $3, now(), 'pronunciation', 'kardiyoloji', 'chest_pain', false, 'tr', $4)",
        uuid.uuid4(),
        trace,
        TODAY,
        traces.line_key("chest_pain", None, None, False, "tr"),
    )
    await _execute(
        raw_dsn,
        "INSERT INTO department_form_routes (service_code, service_name, department, updated_at, updated_by,"
        " service_id, form_code) VALUES ('KARD1', 'Kardiyoloji Polikliniği', 'kardiyoloji', now(), 'test',"
        " '4471', NULL)",
    )
    operator, _ = await _login(app, clock, "yonetici-s", "platform_operator")
    viewer, _ = await _login(app, clock, "kayit-s", "records_viewer")
    author, _ = await _login(app, clock, "yazar-s", "content_author")
    auditor, _ = await _login(app, clock, "denetci-s", "auditor")
    async with aclosing(operator), aclosing(viewer), aclosing(author), aclosing(auditor):
        prefix = str(red)[:8]
        # The records viewer finds a row by its id prefix, its session id and its appointment id.
        hits = _groups(await _search(viewer, prefix))
        assert [r["ref"] for r in hits["record"]["results"]] == [str(red)]
        row = hits["record"]["results"][0]
        assert row["clinical_severity"] == "red" and row["completion"] == "incomplete"
        assert row["href"] == f"/kayitlar/?id={red}" and set(hits) <= {"record", "audit"}
        assert "tc" not in json.dumps(row) and "10000000146" not in json.dumps(row)
        assert _groups(await _search(viewer, str(session)))["record"]["results"][0]["ref"] == str(by_session)
        assert _groups(await _search(viewer, "RV-7781234"))["record"]["count"] == 1
        assert "record" not in _groups(await _search(viewer, "RV-TEST-1"))  # a test patient's row stays apart
        # By day and filters, with nothing typed for the rows but the type.
        on_day = _groups(await _search(viewer, TODAY.strftime("%d.%m.%Y")))["record"]
        assert {r["ref"] for r in on_day["results"]} == {str(red), str(by_session)}
        reds = _groups(await _search(viewer, "", type="record", severity="red"))["record"]
        assert [r["ref"] for r in reds["results"]] == [str(red)]
        calm_rows = _groups(
            await _search(viewer, "", type="record", severity="non_red", department="dahiliye")
        )
        assert [r["ref"] for r in calm_rows["record"]["results"]] == [str(calm)]
        open_rows = _groups(await _search(viewer, "", type="record", completion="incomplete"))["record"]
        assert open_rows["count"] == 1
        earlier = await _search(viewer, "", type="record", to=(TODAY - dt.timedelta(days=1)).isoformat())
        assert [r["ref"] for r in _groups(earlier)["record"]["results"]] == [str(calm)]
        # A word alone never reaches the rows, even with a day beside it.
        assert "record" not in _groups(await _search(viewer, f"kardiyoloji {TODAY.isoformat()}"))
        # The viewer sees no trace, report, account or audit entry; the operator does.
        assert "trace" not in _groups(await _search(viewer, str(trace)[:8]))
        op = _groups(await _search(operator, str(trace)[:8]))
        assert op["trace"]["results"][0]["href"] == f"/izler/?id={trace}"
        assert op["line_report"]["count"] == 1  # found by its trace id
        assert op["trace"]["results"][0]["clinical_severity"] == "red"
        assert _groups(await _search(operator, "kayit-s"))["account"]["results"][0]["title"] == "kayit-s"
        # Role names in Turkish find the accounts that hold them.
        assert [r["title"] for r in _groups(await _search(auditor, "denetçi"))["account"]["results"]] == [
            "denetci-s"
        ]
        # The content author: forms, prompts, questions; never rows, traces, reports, accounts or audit.
        assert set(_groups(await _search(author, "kayit-s"))) == set()
        assert set(_groups(await _search(author, prefix))) == set()
        assert set(_groups(await _search(author, "", type="record", severity="red"))) == set()
        form = _groups(await _search(author, "4471"))["form"]["results"][0]
        assert form["title"] == "Kardiyoloji Polikliniği" and "medicalServiceId 4471" in form["detail"]
        assert form["href"] == "/formlar/?hl=form:KARD1"
        assert _groups(await _search(author, "kard1"))["form"]["count"] == 1
        assert _groups(await _search(author, "polikliniği"))["form"]["count"] == 1
        # The auditor reads the audit log; an entry links to its page only when the auditor may open it.
        logged = _groups(await _search(auditor, "admin.user_created"))["audit"]
        assert logged["count"] >= 4 and all(
            r["href"] is None or r["href"].startswith("/hesaplar/") for r in logged["results"]
        )
        assert "audit" not in _groups(await _search(viewer, "admin.user_created"))
        facets = (await viewer.get(f"{BASE}/facets")).json()
        assert "record" in facets["sources"] and "trace" not in facets["sources"]
        assert facets["patient_sources"] == ["record"]
        assert (await author.get(f"{BASE}/facets")).json()["patient_sources"] == []
        for bad in ({"type": "nope"}, {"from": "2026-13-01"}, {"severity": "yellow"}, {"completion": "x"}):
            r = await _post(viewer, {"q": "x", **bad})
            assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_filter", bad
        assert (await viewer.post(BASE, json={"q": "x"})).status_code == 403  # no CSRF value: refused
        assert (await _post(viewer, {"q": "x", "extra": 1})).status_code == 422
        async with client_for(app) as anonymous:  # no session: refused
            refused = await anonymous.post(BASE, json={"q": "x"}, headers=HEADERS[id(viewer)])
            assert refused.status_code == 401


async def test_a_search_that_reads_patient_data_is_one_audit_row_without_the_query(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    row = await _record(raw_dsn, appointment_id="RV-5550001")
    viewer, _ = await _login(app, clock, "kayit-a", "records_viewer")
    async with aclosing(viewer):
        before = await _rows(
            raw_dsn, "SELECT count(*) AS n FROM audit_log WHERE action = 'search.patient_data'"
        )
        assert before[0]["n"] == 0
        assert (await _search(viewer, "sigara"))["audited"] is False  # words reach no patient data
        body = await _search(viewer, "RV-5550001")
        assert body["audited"] is True and _groups(body)["record"]["results"][0]["ref"] == str(row)
    (entry,) = await _rows(
        raw_dsn,
        "SELECT stream, actor_realm, target_type, target_id, details FROM audit_log"
        " WHERE action = 'search.patient_data'",
    )
    details = json.loads(entry["details"]) if isinstance(entry["details"], str) else entry["details"]
    assert entry["stream"] == "data_access.v1" and entry["target_type"] == "admin_search"
    assert details["sources"] == ["record"] and details["found"] == {"record": 1}
    assert details["keys"] == {"ids": 0, "appointment_ids": 1, "days": 0} and details["roles"] == [
        "records_viewer"
    ]
    assert "RV-5550001" not in json.dumps(details)


async def test_no_search_by_tc_or_name_reaches_a_row_or_a_log(app_factory, raw_dsn, caplog):
    """A planted canary: its T.C. number, first and last name and phrase are in the row; typing any of them
    finds nothing, the number is refused, and none of the three is written anywhere by the search."""
    caplog.set_level(logging.DEBUG)
    canary = make_canary()
    await _record(
        raw_dsn,
        tc=canary.tc,
        identifiers={"patient": {"first_name": canary.first_name, "last_name": canary.last_name}},
        story=canary.phrase,
    )
    app, clock = _onprem_app(app_factory)
    operator, _ = await _login(app, clock, "yonetici-c", "platform_operator")
    async with aclosing(operator):
        spaced = " ".join(canary.tc[i : i + 3] for i in range(0, 11, 3))
        for typed in (canary.tc, f"tc {canary.tc}", f"{canary.tc[:3]}-{canary.tc[3:]}"):
            body = await _search(operator, typed)
            assert body["refused"] == "tc_not_searchable" and "record" not in _groups(body), typed
            assert body["audited"] is False
        for typed in (
            spaced,
            canary.first_name,
            canary.last_name,
            f"{canary.first_name} {canary.last_name}",
            canary.name_token,
            canary.phrase_token,
            canary.phrase,
        ):
            body = await _search(operator, typed, type="record")
            assert _groups(body) == {} and body["audited"] is False, canary.mask(typed)
            body = await _search(operator, typed)
            assert "record" not in _groups(body) and "trace" not in _groups(body)
    scan = CanaryScan(canary)
    conn = await asyncpg.connect(raw_dsn)
    try:
        await scan.database(conn)
    finally:
        await conn.close()
    assert ("previsit_record", "tc", "tc") in scan.allowed_hits  # the scan did read the planted row
    scan.text("log", "caplog", "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records))
    scan.assert_clean()


# --- the registry: declared by every page, indexed --------------------------------------------------------


def test_every_page_declares_its_searchable_sources_and_they_match_the_registry():
    declared = json.loads(DECLARED.read_text(encoding="utf-8"))
    sources = {s["id"]: s for s in declared["sources"]}
    assert set(sources) == set(reg.BY_ID)
    for sid, src in reg.BY_ID.items():
        d = sources[sid]
        assert d["where"] == src.where and sorted(d["roles"]) == sorted(src.roles), sid
        assert d["page"] == src.page and d["patient_data"] == src.patient_data, sid
        assert d["fields"] == list(src.fields) and d["filters"] == list(src.filters), sid
    pages = declared["pages"]
    assert set(pages) == set(reg.PAGE_ROLES)
    for page, entry in pages.items():
        assert sorted(entry["roles"]) == sorted(reg.PAGE_ROLES[page]), page
        assert "page" in entry["sources"], page  # every page is found by its own name
        assert entry["sources"] != ["page"] or entry.get("note"), (
            f"{page}: nothing searchable and no note why"
        )
        assert all(s in reg.BY_ID for s in entry["sources"]), page
    # Each source that opens a page is declared by that page.
    for src in reg.SOURCES:
        if src.page is not None:
            assert src.id in pages[src.page]["sources"], (src.id, src.page)


async def test_every_declared_field_has_an_index_and_the_queries_use_them(app_factory, raw_dsn, monkeypatch):
    app, clock = _onprem_app(app_factory)
    names = {
        r["indexname"]: r["indexdef"]
        for r in await _rows(raw_dsn, "SELECT indexname, indexdef FROM pg_indexes")
    }
    trigram = bool(await _rows(raw_dsn, "SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'"))
    for src in reg.SERVER_SOURCES:
        assert src.indexes, src.id
        for index in src.indexes:
            if index in reg.TRIGRAM_INDEXES and not trigram:
                continue
            assert index in names, (src.id, index)
        for field in src.fields:
            if src.table == "search_doc":
                continue  # the fields are in ``body``: test_the_indexed_documents_carry_every_declared_field
            in_expr = src.expr is not None and field in src.expr
            own = [i for i in src.indexes if i in names and re.search(rf"[(,] ?{field}\b", names[i])]
            assert in_expr or own, (src.id, field)
        assert all(f" ON public.{src.table} " in names[i] for i in src.indexes if i in names), src.id

    # With sequential scans off, every query a search runs is answered from one of its source's indexes.
    captured: list[tuple[str, list[Any], list[Any]]] = []
    real = search._run

    async def spy(ctx, table, sql, columns, order, exact=None, key=""):
        captured.append((table, list(sql.where), list(order)))
        return await real(ctx, table, sql, columns, order, exact, key)

    monkeypatch.setattr(search, "_run", spy)
    operator, _ = await _login(app, clock, "yonetici-x", "platform_operator")
    async with aclosing(operator):
        for typed, params in (
            ("kardiyoloji", {}),
            ("1a2b3c4d", {}),
            ("RV-1234567", {}),
            (TODAY.isoformat(), {}),
            ("", {"type": "record", "severity": "red"}),
            ("", {"type": "trace", "severity": "non_red"}),
        ):
            await _search(operator, typed, **params)
    by_table = {s.table: s for s in reg.SERVER_SOURCES}
    seen: set[str] = set()
    async with app.state.services.sessionmaker() as db, db.begin():
        await db.execute(text("SET LOCAL enable_seqscan = off"))
        conn = await db.connection()
        for table, where, order in captured:
            used: set[str] = set()
            probe = sa.select(sa.literal_column("1")).select_from(sa.table(table))
            probe = probe.where(*(where or [sa.true()]))
            for stmt in (probe, probe.order_by(*order).limit(25)):  # the filter's index, else the order's
                # The statement as the search sends it (its bound values and their casts), explained.
                compiled = stmt.compile(dialect=conn.dialect)
                args = tuple(compiled.params[k] for k in compiled.positiontup or ())
                plan = await conn.exec_driver_sql("EXPLAIN (FORMAT JSON) " + compiled.string, args)
                used |= set(_index_names(plan.scalar_one()))
            src = by_table[table]
            if table == "search_doc":
                wanted = {"search_doc_fts", "search_doc_trgm", "search_doc_source"}
            else:
                wanted = set(src.indexes)
            assert used & wanted, (table, where, used)
            seen.add(table)
    assert {s.table for s in reg.SERVER_SOURCES} - {"search_doc", "prompt_version", "media_job"} <= seen | {
        "department_form_routes"
    }


def _index_names(plan: Any) -> list[str]:
    out: list[str] = []
    if isinstance(plan, list):
        for p in plan:
            out += _index_names(p)
    elif isinstance(plan, dict):
        if "Index Name" in plan:
            out.append(plan["Index Name"])
        for v in plan.values():
            if isinstance(v, (list, dict)):
                out += _index_names(v)
    return out


def test_the_indexed_documents_carry_every_declared_field():
    files = {name: (CODES / name).read_bytes() for name in ("icd10.tsv", "icd11.tsv")}
    docs = {d.ref: d for d in search.icd_docs(files)}
    angina = docs["icd10:I20"]
    assert {"I20", "Angina pektoris", "Angina pectoris"} <= set(angina.body.split(" ")) | {
        "Angina pektoris",
        "Angina pectoris",
    }
    assert "Angina pektoris" in angina.body and "Angina pectoris" in angina.body
    assert docs["icd11:8A80"].title.startswith("8A80")


# --- latency --------------------------------------------------------------------------------------------


SEED = [
    # 30 000 index documents: questions and codes with Turkish words.
    """
INSERT INTO search_doc (source, ref, code, title, detail, department, href, body)
SELECT CASE WHEN n % 3 = 0 THEN 'question' ELSE 'icd' END, 'seed:' || n, 'c' || n,
       'Göğüs ağrısı ' || n, 'Kardiyoloji', CASE WHEN n % 3 = 0 THEN 'kardiyoloji' END, '/icd/',
       (ARRAY['Göğüs ağrısı', 'Sigara içiyor musunuz', 'Baş ağrısı', 'Şeker hastalığı', 'Öksürük',
              'Çarpıntı', 'İshal', 'Ülser'])[1 + n % 8] || ' kod ' || to_hex(n) || ' satır ' || n
FROM generate_series(1, 30000) AS n
""",
    # 8 000 audit rows.
    """
INSERT INTO audit_log (stream, actor_sub, actor_realm, action, target_type, target_id, details, at,
                       prev_hash, hash)
SELECT 'admin_audit.v1', 'seed', 'ops',
       (ARRAY['setting.changed', 'admin.user_created', 'previsit.listed', 'icd.activated'])[1 + n % 4],
       (ARRAY['runtime_setting', 'admin_user', 'previsit', 'icd_table_version'])[1 + n % 4],
       md5(n::text), '{}'::jsonb, now() - (n || ' minutes')::interval, repeat('0', 64), repeat('0', 64)
FROM generate_series(1, 8000) AS n
""",
    # 6 000 pre-visit rows, 4 000 traces, 2 000 line reports.
    """
INSERT INTO previsit_record (tc, appointment_id, visit_date, department, department_code, status, red,
                             red_at, completion, session_id)
SELECT '1' || lpad(n::text, 10, '0'), 'RV-' || n, current_date - (n % 90), 'Kardiyoloji',
       (ARRAY['kardiyoloji', 'dahiliye', 'noroloji'])[1 + n % 3], 'in_progress', n % 17 = 0,
       CASE WHEN n % 17 = 0 THEN now() END,
       CASE WHEN n % 5 = 0 THEN 'incomplete' ELSE 'complete' END, gen_random_uuid()
FROM generate_series(1, 6000) AS n
""",
    """
INSERT INTO conversation_trace (id, started_on, department, red, closed)
SELECT gen_random_uuid(), current_date - (n % 90), (ARRAY['kardiyoloji', 'dahiliye'])[1 + n % 2],
       n % 13 = 0, true
FROM generate_series(1, 4000) AS n
""",
    """
INSERT INTO line_report (id, reported_on, reported_at, category, department, item_id, live, language,
                         line_key)
SELECT gen_random_uuid(), current_date - (n % 90), now() - (n % 90) * interval '1 day',
       (ARRAY['pronunciation', 'question', 'media'])[1 + n % 3],
       'kardiyoloji', 'item_' || n, false, 'tr', left(md5('item_' || n), 32)
FROM generate_series(1, 2000) AS n
""",
    "VACUUM ANALYZE",
]


async def test_a_search_answers_in_under_300_ms_on_50_000_rows(app_factory, raw_dsn):
    for statement in SEED:
        await _execute(raw_dsn, statement)
    (count,) = await _rows(
        raw_dsn,
        "SELECT (SELECT count(*) FROM search_doc) + (SELECT count(*) FROM audit_log)"
        " + (SELECT count(*) FROM previsit_record) + (SELECT count(*) FROM conversation_trace)"
        " + (SELECT count(*) FROM line_report) AS n",
    )
    assert count["n"] >= 50_000
    (some,) = await _rows(raw_dsn, "SELECT id FROM previsit_record ORDER BY id LIMIT 1 OFFSET 2500")
    app, clock = _onprem_app(app_factory)
    operator, _ = await _login(app, clock, "yonetici-p", "platform_operator")
    queries: list[tuple[str, dict[str, str]]] = [
        ("gogus", {}),
        ("sigara", {}),
        ("goğüs ağrısı", {}),
        ("seker hastaligi kod", {}),
        ("ulser", {}),
        ("admin.user", {}),
        ("RV-4242", {}),
        (str(some["id"])[:8], {}),
        (TODAY.isoformat(), {}),
        ("", {"type": "record", "severity": "red", "department": "dahiliye"}),
        ("carpinti", {"type": "question"}),
        ("x", {}),
    ]
    timings: dict[str, list[float]] = {}
    async with aclosing(operator):
        for typed, params in queries:  # once to warm the caches, as a pod in use is
            await _search(operator, typed, **params)
        for _ in range(3):
            for typed, params in queries:
                started = time.perf_counter()
                body = await _search(operator, typed, **params)
                timings.setdefault(typed or json.dumps(params), []).append(
                    (time.perf_counter() - started) * 1000
                )
                assert body["took_ms"] < 300, (typed, body["took_ms"])
        counted = _groups(await _search(operator, "gogus", type="question"))["question"]
        assert counted["count"] == 100 and counted["more"] is True and len(counted["results"]) == 25
    worst = max(max(v) for v in timings.values())
    p50 = statistics.median([t for v in timings.values() for t in v])
    print(f"\nadmin search on {count['n']} rows: median {p50:.1f} ms, worst {worst:.1f} ms")  # noqa: T201
    for typed, values in timings.items():
        print(f"  {typed[:40]:40} {max(values):6.1f} ms")  # noqa: T201
    assert worst < 300, timings
