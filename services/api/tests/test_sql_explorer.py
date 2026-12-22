"""The admin panel's read-only SQL explorer: the gate, the reader role, the masked views, the row limit, the
audit row, the roles, the saved queries and the history.

The planted values are the PHI canary's (tests/phi_canary.py): a synthetic TC number, a made-up name and a
made-up phrase; the phone number is made up too. Accounts are made up.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from contextlib import aclosing
from typing import Any

import asyncpg
import httpx
import pytest

from onvizit_api import eventstore, sql_explorer, sql_gate
from onvizit_api import previsit_store as store
from onvizit_api.sql_explorer_views import EXCLUDED, READONLY_ROLE, TREATMENTS, VIEWS
from tests.conftest import client_for
from tests.phi_canary import Canary, make_canary
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_admin_previsit import _content
from tests.test_local_auth import ORIGIN, Clock, _onprem_app, _rows, _session

PHONE = "0532 418 27 63"
DAY = dt.date(2026, 12, 19)
EXPLORER_LOGIN = "onvizit_explorer_login"
#: The explorer login's password on the test server only (made up; on a pod: random, in the secrets file).
EXPLORER_PASSWORD = "gezgin-deneme-parolasi"  # noqa: S105


async def _explorer_login(db: str) -> None:
    """What the installer does with its administrator connection (onvizit_ctl.localdb)."""
    from onvizit_ctl import localdb

    from tests.conftest import ADMIN_DSN

    conn = await asyncpg.connect(ADMIN_DSN)
    try:
        await localdb.ensure_explorer_roles(conn, db, EXPLORER_PASSWORD)
    finally:
        await conn.close()


def _explorer_dsn(raw_dsn: str) -> str:
    host = raw_dsn.split("@", 1)[1]
    return f"postgresql://{EXPLORER_LOGIN}:{EXPLORER_PASSWORD}@{host}"


# --- the gate, without a database --------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "select count(*) from previsit_record;",
        "SELECT 1;;  ",
        "WITH t(a) AS (SELECT 1) SELECT a FROM t",
        "WITH RECURSIVE n(i) AS (VALUES (1) UNION ALL SELECT i + 1 FROM n WHERE i < 3) SELECT * FROM n",
        "VALUES (1, 'a'), (2, 'b')",
        "TABLE audit_log",
        "(SELECT 1) UNION (SELECT 2)",
        "SELECT CAST(x AS numeric(10, 2)), x::varchar(8) FROM (VALUES (1)) AS v(x)",
        "SELECT department, count(*) FILTER (WHERE red) FROM previsit_record GROUP BY 1 ORDER BY 2 DESC",
        "SELECT date_trunc('day', created_at), pg_catalog.lower(status) FROM previsit_record",
        "SELECT key FROM runtime_settings ORDER BY key FETCH FIRST 3 ROWS ONLY",
        "SELECT 'DROP TABLE x; INSERT' AS words, $$ pg_sleep(1) $$ AS more",
        "SELECT 1 /* nested /* DELETE */ ; */ -- ; UPDATE\n",
        'SELECT "update" FROM (SELECT 1 AS "update") AS q',
        "SELECT e.key, e.value FROM runtime_settings r, LATERAL jsonb_each(jsonb_build_object('a', 1)) AS e",
        "SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms) FROM usage_event",
        "SELECT x FROM generate_series(1, 3) AS g(x) WHERE x IN (1, 2) AND EXISTS (SELECT 1)",
    ],
)
def test_the_gate_lets_one_read_statement_through(sql: str) -> None:
    out = sql_gate.check(sql)
    assert not out.rstrip().endswith(";")


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("INSERT INTO audit_log VALUES (1)", "not_a_query"),
        ("UPDATE previsit_record SET red = false", "not_a_query"),
        ("DELETE FROM previsit_record", "not_a_query"),
        ("DROP TABLE previsit_record", "not_a_query"),
        ("TRUNCATE audit_log", "not_a_query"),
        ("COPY previsit_record TO '/tmp/x'", "not_a_query"),
        ("ALTER ROLE onvizit_readonly SUPERUSER", "not_a_query"),
        ("GRANT ALL ON previsit_record TO PUBLIC", "not_a_query"),
        ("SET ROLE postgres", "not_a_query"),
        ("EXPLAIN ANALYZE SELECT 1", "not_a_query"),
        ("CALL something()", "not_a_query"),
        ("DO $$ BEGIN END $$", "not_a_query"),
        ("SELECT pg_sleep(30)", "function_not_allowed"),
        ("SELECT pg_catalog.pg_sleep(30)", "function_not_allowed"),
        ('SELECT "pg_sleep"(30)', "function_not_allowed"),
        ("SELECT PG_SLEEP (30)", "function_not_allowed"),
        ("SELECT set_config('role', 'postgres', true)", "function_not_allowed"),
        (
            "SELECT query_to_xml('select * from public.previsit_record', true, false, '')",
            "function_not_allowed",
        ),
        ("SELECT pg_read_file('/etc/passwd')", "function_not_allowed"),
        ("SELECT lo_import('/etc/passwd')", "function_not_allowed"),
        ("SELECT pg_advisory_lock(1)", "function_not_allowed"),
        ("SELECT nextval('audit_log_id_seq')", "function_not_allowed"),
        ("SELECT pg_terminate_backend(1)", "function_not_allowed"),
        ("SELECT explorer.ref('12345678901')", "function_not_allowed"),
        ("SELECT public.lower('a')", "function_not_allowed"),
        ("SELECT repeat('x', 1000000000)", "function_not_allowed"),
        ("SELECT 1 FROM previsit_record v(a)", "function_not_allowed"),
        ("SELECT 1; SELECT 2", "multiple_statements"),
        ("SELECT 1; DROP TABLE previsit_record", "multiple_statements"),
        ("SELECT 1 ; ; DELETE FROM audit_log", "multiple_statements"),
        ("WITH gone AS (DELETE FROM audit_log RETURNING *) SELECT * FROM gone", "forbidden_word"),
        ("WITH x AS (UPDATE previsit_record SET red = true RETURNING 1) SELECT 1", "forbidden_word"),
        ("SELECT * INTO copy_of_rows FROM previsit_record", "forbidden_word"),
        ("SELECT * FROM previsit_record FOR UPDATE", "forbidden_word"),
        ("SELECT * FROM previsit_record FOR KEY SHARE", "forbidden_word"),
        ("SELECT $1", "parameter"),
        ("SELECT U&'\\0041'", "unicode_escape"),
        ("SELECT 'open", "unterminated_string"),
        ("SELECT 1 /* open", "unterminated_comment"),
        ("SELECT (1", "unbalanced_parentheses"),
        ("SELECT 1) UNION (SELECT 2", "unbalanced_parentheses"),
        ("\\! rm -rf /", "backslash"),
        ("   ", "empty"),
        ("-- only a comment", "empty"),
        ("SELECT 1" + " " * sql_gate.MAX_SQL_CHARS, "too_long"),
    ],
)
def test_the_gate_refuses_everything_else(sql: str, reason: str) -> None:
    with pytest.raises(sql_gate.SqlRejected) as caught:
        sql_gate.check(sql)
    assert caught.value.reason == reason


def test_a_trailing_comment_cannot_swallow_the_wrapper() -> None:
    assert sql_gate.check("SELECT 1 -- note") == "SELECT 1"
    assert sql_gate.check("SELECT 1; -- note\n") == "SELECT 1"


def test_every_allowed_function_is_a_plain_name() -> None:
    assert all(re.fullmatch(r"[a-z_][a-z0-9_]*", f) for f in sql_gate.ALLOWED_FUNCTIONS)
    for risky in ("pg_sleep", "set_config", "dblink", "query_to_xml", "lo_import", "nextval", "pg_read_file"):
        assert risky not in sql_gate.ALLOWED_FUNCTIONS


# --- the views cover the schema ------------------------------------------------------------------------


async def _columns(dsn: str) -> dict[str, set[str]]:
    rows = await _rows(
        dsn,
        "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'",
    )
    out: dict[str, set[str]] = {}
    for r in rows:
        out.setdefault(r["table_name"], set()).add(r["column_name"])
    return out


@pytest.mark.integration
async def test_every_table_and_column_is_classified(raw_dsn: str) -> None:
    """A table or column a migration adds fails here until sql_explorer_views says what the view shows."""
    found = await _columns(raw_dsn)
    assert set(found) == set(VIEWS) | set(EXCLUDED)
    for table, columns in VIEWS.items():
        assert set(columns) == found[table], table
        assert set(columns.values()) <= set(TREATMENTS), table
    views = {
        r["viewname"]
        for r in await _rows(raw_dsn, "SELECT viewname FROM pg_views WHERE schemaname = 'explorer'")
    }
    assert views == set(VIEWS)


@pytest.mark.integration
async def test_the_reader_role_reads_the_views_and_nothing_else(raw_dsn: str) -> None:
    conn = await asyncpg.connect(raw_dsn)
    try:
        privileges = await conn.fetch(
            "SELECT table_schema, table_name, privilege_type FROM information_schema.role_table_grants"
            " WHERE grantee = $1",
            READONLY_ROLE,
        )
        assert privileges and {(p["table_schema"], p["privilege_type"]) for p in privileges} == {
            ("explorer", "SELECT")
        }
        attributes = await conn.fetchrow(
            "SELECT rolsuper, rolcanlogin, rolcreaterole, rolcreatedb, rolbypassrls FROM pg_roles"
            " WHERE rolname = $1",
            READONLY_ROLE,
        )
        assert not any(attributes.values())
        async with conn.transaction():
            await conn.execute(f"SET LOCAL ROLE {READONLY_ROLE}")
            for sql in ("SELECT * FROM public.previsit_record", "SELECT * FROM public.explorer_key"):
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    async with conn.transaction():
                        await conn.fetch(sql)
    finally:
        await conn.close()


# --- through the api ----------------------------------------------------------------------------------


async def _pod(app_factory, db_name: str, **overrides: Any):
    await _explorer_login(db_name)
    return _onprem_app(app_factory, sql_explorer_database_password=EXPLORER_PASSWORD, **overrides)


@pytest.fixture
async def pod(app_factory, db_name):
    yield await _pod(app_factory, db_name)
    _OPERATORS.clear()


_OPERATORS: dict[int, str] = {}


async def _signed_in(app, clock: Clock, *roles: str) -> tuple[httpx.AsyncClient, dict[str, str]]:
    """A new session of the app's operator (enrolled once per app), or with ``roles`` of a new account."""
    if id(app) not in _OPERATORS:
        c, _h, secret = await _operator(app, clock)
        await c.aclose()
        _OPERATORS[id(app)] = secret
    clock.forward(seconds=30)  # a new one-time code for each sign-in
    c, csrf = await _session(app, clock, _OPERATORS[id(app)])
    h = {"Origin": ORIGIN, "X-CSRF": csrf}
    if not roles:
        return c, h
    name = "hesap-" + uuid.uuid4().hex[:6]
    async with aclosing(c):
        one_time = (await _add(c, h, name, *roles)).json()["one_time_password"]
    secret = await _first_login(app, clock, name, one_time)
    other, csrf = await _session(app, clock, secret, name)
    return other, {"Origin": ORIGIN, "X-CSRF": csrf}


async def _query(c: httpx.AsyncClient, h: dict[str, str], sql: str, **extra: Any) -> httpx.Response:
    return await c.post("/admin/v1/sql/query", json={"sql": sql, **extra}, headers=h)


async def _plant(app, canary: Canary) -> None:
    """The canary where the booth and the admin pages put such values: the pre-visit row (TC, name and
    phone in the identifiers, the phrase in the form and the story), its events, a lookup ticket and a test
    patient."""
    sm = app.state.services.sessionmaker
    session_id = uuid.uuid4()
    async with sm() as db, db.begin():
        binding = await store.create_or_bind(
            db,
            tc=canary.tc,
            appointment_id="RND-" + canary.tc[-4:],
            visit_date=DAY,
            session_id=session_id,
            identifiers={
                "patient": {"first_name": canary.first_name, "last_name": canary.last_name, "phone": PHONE}
            },
            department="Kardiyoloji",
            department_code="KARD",
            doctor="Dr. Hekim",
        )
        await eventstore.append(
            db,
            session_id,
            "session_started",
            {"language": "tr", "note": canary.phrase, **store.start_event_payload(binding)},
        )
    content = _content()
    content["frmnewcomplaint"]["complaintdefination"] = canary.phrase
    async with sm() as db, db.begin():
        await store.write(
            db,
            binding.previsit_id,
            session_id,
            content_json=content,
            html=f"<!doctype html><html><body><p>{canary.phrase}</p></body></html>",
            patient_story=canary.phrase,
            red=False,
        )
    conn = await asyncpg.connect(str(app.state.services.settings.database_url).replace("+asyncpg", ""))
    try:
        await conn.execute(
            "INSERT INTO lookup_ticket (id, kiosk_id, tc, result, created_at, expires_at)"
            " VALUES ($1, 'kiosk-1', $2, $3::jsonb, now(), now() + interval '10 minutes')",
            uuid.uuid4(),
            canary.tc,
            json.dumps({"first_name": canary.first_name, "last_name": canary.last_name, "phone": PHONE}),
        )
        await conn.execute(
            "INSERT INTO acceptance_patient (id, label, tc, first_name, last_name, sex, age_years,"
            " department_code, department_name, doctor_name, appointment_time, created_at, updated_at,"
            " updated_by) VALUES ($1, 'kabul-1', $2, $3, $4, 'F', 40, 'KARD', 'Kardiyoloji', 'Dr. Hekim',"
            " '09:30', now(), now(), 'yonetici-a')",
            uuid.uuid4(),
            canary.tc,
            canary.first_name,
            canary.last_name,
        )
    finally:
        await conn.close()


async def _audit_rows(raw_dsn: str) -> list[dict[str, Any]]:
    rows = await _rows(
        raw_dsn,
        "SELECT actor_sub, action, target_type, details::text AS d, at FROM audit_log"
        " WHERE stream = 'data_access.v1' AND action = 'sql.query' ORDER BY id",
    )
    return [{**dict(r), "details": json.loads(r["d"])} for r in rows]


@pytest.mark.integration
async def test_no_canary_value_is_visible_in_any_view(pod) -> None:
    app, clock = pod
    canary = make_canary()
    await _plant(app, canary)
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        schema = (await c.get("/admin/v1/sql/schema")).json()
        names = [v["name"] for v in schema["views"]]
        assert set(names) == set(VIEWS)
        seen = []
        for name in names:
            r = await _query(c, h, f'SELECT * FROM "{name}"')  # noqa: S608 - the explorer's own view names
            assert r.status_code == 200, (name, r.text)
            seen.append(r.text)
        # Asking for the values themselves finds nothing either.
        r = await _query(
            c,
            h,
            f"SELECT count(*) FROM previsit_record WHERE tc_ref = '{canary.tc}'"  # noqa: S608 - test text
            f" OR doctor = '{canary.last_name}'",
        )
        assert r.json()["rows"] == [[0]]
        everything = "\n".join(seen)
        assert canary.kinds_in(everything) == set(), canary.mask(everything)[:2000]
        assert PHONE not in everything and PHONE.replace(" ", "") not in everything
        # Instead: one pseudonym for the same TC in both tables, initials, lengths.
        refs = (
            await _query(c, h, "SELECT tc_ref FROM previsit_record UNION SELECT tc_ref FROM lookup_ticket")
        ).json()
        assert len(refs["rows"]) == 1 and re.fullmatch(r"[0-9a-f]{16}", refs["rows"][0][0])
        test_patient = (
            await _query(c, h, "SELECT first_name_initial, last_name_initial, tc_ref FROM acceptance_patient")
        ).json()
        assert test_patient["rows"] == [["D", "K", refs["rows"][0][0]]]
        lengths = (
            await _query(c, h, "SELECT patient_story_chars, html_chars > 0 FROM previsit_record")
        ).json()
        assert lengths["rows"] == [[len(canary.phrase), True]]
        masked = {
            col["name"]: col
            for v in schema["views"]
            if v["name"] == "previsit_record"
            for col in v["columns"]
        }
        assert masked["tc_ref"]["masked"] and not masked["status"]["masked"]
        assert "tc" not in masked and "identifiers" not in masked and "html" not in masked


@pytest.mark.integration
async def test_writes_and_side_effects_are_refused_and_audited(pod, raw_dsn) -> None:
    app, clock = pod
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        for sql, code in [
            ("INSERT INTO audit_log (stream) VALUES ('x')", "not_a_query"),
            ("UPDATE previsit_record SET red = true", "not_a_query"),
            ("DROP TABLE previsit_record", "not_a_query"),
            ("SELECT pg_sleep(5)", "function_not_allowed"),
            ("SELECT 1; DELETE FROM audit_log", "multiple_statements"),
        ]:
            r = await _query(c, h, sql)
            assert r.status_code == 422, r.text
            assert r.json()["status"] == "rejected" and r.json()["error"]["code"] == code
            assert r.json()["rows"] == []
        # A SELECT past the gate still reads only the views: the role decides.
        r = await _query(c, h, "SELECT * FROM public.previsit_record")
        assert r.status_code == 422 and r.json()["error"]["code"] == "permission_denied"
        r = await _query(c, h, "SELECT secret FROM public.explorer_key")
        assert r.status_code == 422 and r.json()["error"]["code"] == "permission_denied"
    audited = await _audit_rows(raw_dsn)
    assert [a["details"]["status"] for a in audited] == ["rejected"] * 5 + ["error"] * 2
    assert (
        audited[3]["details"]["sql"] == "SELECT pg_sleep(5)"
        and audited[3]["details"]["code"] == "function_not_allowed"
    )
    tables = await _columns(raw_dsn)
    assert "previsit_record" in tables  # nothing was dropped


@pytest.mark.integration
async def test_the_database_refuses_a_write_that_got_past_the_gate(pod, monkeypatch) -> None:
    """The second layer on its own: with the gate switched off, the READ ONLY transaction and the role hold.
    (A role-switching function such as ``set_config('role', ...)`` is kept out by the gate's closed list.)"""
    app, _ = pod
    monkeypatch.setattr(sql_gate, "check", lambda sql: sql)
    engine = app.state.services.explorer_engine
    outcome = await sql_explorer.execute(
        engine, "SELECT 1 FROM (SELECT nextval('audit_log_id_seq')) AS q", limit=10, timeout_s=5
    )
    assert outcome.status == "error", outcome
    outcome = await sql_explorer.execute(
        engine, "WITH x AS (DELETE FROM explorer.audit_log RETURNING 1) SELECT 1", limit=10, timeout_s=5
    )
    assert outcome.status == "error"
    outcome = await sql_explorer.execute(
        engine, "SELECT count(*) FROM public.previsit_record", limit=10, timeout_s=5
    )
    assert outcome.code == "permission_denied"


@pytest.mark.integration
async def test_a_long_query_is_stopped_by_the_timeout(app_factory, db_name) -> None:
    app, clock = await _pod(app_factory, db_name, sql_explorer_timeout_s=0.5)
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        r = await _query(c, h, "SELECT count(*) FROM generate_series(1, 2000000000)")
        assert r.status_code == 422, r.text
        assert r.json()["status"] == "timeout"


@pytest.mark.integration
async def test_rows_stop_at_the_limit_and_the_query_is_audited(app_factory, raw_dsn, db_name) -> None:
    app, clock = await _pod(app_factory, db_name, sql_explorer_row_limit=250)
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        r = await _query(c, h, "SELECT g AS n, g * 2 AS twice FROM generate_series(1, 5000) AS g ORDER BY g")
        body = r.json()
        assert r.status_code == 200, r.text
        assert body["row_count"] == 250 and body["truncated"] is True and body["row_limit"] == 250
        assert body["columns"] == [{"name": "n", "type": "int4"}, {"name": "twice", "type": "int4"}]
        assert body["rows"][0] == [1, 2] and body["rows"][-1] == [250, 500]
        # A query may ask for fewer, never for more.
        assert (await _query(c, h, "SELECT generate_series(1, 50)", limit=10)).json()["row_count"] == 10
        assert (await _query(c, h, "SELECT generate_series(1, 5000)", limit=9000)).json()["row_count"] == 250
        small = (await _query(c, h, "SELECT 1 AS one")).json()
        assert small["truncated"] is False and small["rows"] == [[1]]
        history = (await c.get("/admin/v1/sql/history")).json()["items"]
    audited = await _audit_rows(raw_dsn)
    assert len(audited) == 4
    first = audited[0]
    assert first["action"] == "sql.query" and first["target_type"] == "sql"
    assert first["details"]["sql"].startswith("SELECT g AS n")
    assert first["details"]["rows"] == 250 and first["details"]["truncated"] is True
    assert first["details"]["status"] == "ok" and first["details"]["roles"] == ["platform_operator"]
    assert isinstance(first["details"]["duration_ms"], int)
    assert first["actor_sub"] and first["at"] is not None
    assert [i["sql"] for i in history] == [a["details"]["sql"] for a in reversed(audited)]
    assert history[0]["rows"] == 1 and history[0]["status"] == "ok"


@pytest.mark.integration
async def test_only_the_operator_and_the_auditor_may_open_it(pod) -> None:
    app, clock = pod
    c, h = await _signed_in(app, clock, "auditor")
    async with aclosing(c):
        assert (await c.get("/admin/v1/sql/schema")).status_code == 200
        assert (await _query(c, h, "SELECT 1")).status_code == 200
    for roles in (("content_author",), ("records_viewer",), ("clinical_approver", "content_reviewer")):
        c, h = await _signed_in(app, clock, *roles)
        async with aclosing(c):
            for r in (
                await c.get("/admin/v1/sql/schema"),
                await _query(c, h, "SELECT 1"),
                await c.get("/admin/v1/sql/history"),
                await c.get("/admin/v1/sql/saved"),
            ):
                assert r.status_code == 403, (roles, r.text)
    async with client_for(app) as anonymous:
        assert (await anonymous.get("/admin/v1/sql/schema")).status_code == 401
        assert (
            await anonymous.post("/admin/v1/sql/query", json={"sql": "SELECT 1"}, headers={"Origin": ORIGIN})
        ).status_code == 401
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        # A state change without the panel's CSRF header is refused before anything runs.
        assert (
            await c.post("/admin/v1/sql/query", json={"sql": "SELECT 1"}, headers={"Origin": ORIGIN})
        ).status_code == 403


@pytest.mark.integration
async def test_saved_queries_belong_to_their_account(pod, raw_dsn) -> None:
    app, clock = pod
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        made = await c.post(
            "/admin/v1/sql/saved", json={"name": "  Günlük  sayım ", "sql": "SELECT 1"}, headers=h
        )
        assert made.status_code == 201, made.text
        saved = made.json()
        assert saved["name"] == "Günlük sayım"
        clash = await c.post(
            "/admin/v1/sql/saved", json={"name": "Günlük sayım", "sql": "SELECT 2"}, headers=h
        )
        assert clash.status_code == 409
        changed = await c.put(
            f"/admin/v1/sql/saved/{saved['id']}", json={"name": "Günlük sayım", "sql": "SELECT 2"}, headers=h
        )
        assert changed.json()["sql"] == "SELECT 2"
        assert [s["name"] for s in (await c.get("/admin/v1/sql/saved")).json()["items"]] == ["Günlük sayım"]
    other, oh = await _signed_in(app, clock, "auditor")
    async with aclosing(other):
        assert (await other.get("/admin/v1/sql/saved")).json()["items"] == []
        assert (await other.delete(f"/admin/v1/sql/saved/{saved['id']}", headers=oh)).status_code == 404
        assert (await other.get("/admin/v1/sql/history")).json()["items"] == []
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        assert (await c.delete(f"/admin/v1/sql/saved/{saved['id']}", headers=h)).status_code == 204
        assert (await c.get("/admin/v1/sql/saved")).json()["items"] == []
    actions = [
        r["action"]
        for r in await _rows(
            raw_dsn, "SELECT action FROM audit_log WHERE action LIKE 'sql.saved%' ORDER BY id"
        )
    ]
    assert actions == ["sql.saved_query.created", "sql.saved_query.updated", "sql.saved_query.deleted"]


@pytest.mark.integration
async def test_without_the_reader_role_the_explorer_says_it_is_unavailable(pod, monkeypatch) -> None:
    app, clock = pod
    monkeypatch.setattr(sql_explorer, "READONLY_ROLE", "onvizit_role_that_is_not_there")
    c, h = await _signed_in(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/sql/schema")
        assert r.status_code == 503 and r.json()["error"]["code"] == "sql_explorer_unavailable"
        r = await _query(c, h, "SELECT 1")
        assert r.status_code == 503


@pytest.mark.integration
async def test_without_its_own_login_the_explorer_never_uses_the_main_pool(app_factory) -> None:
    app, clock = _onprem_app(app_factory)
    assert app.state.services.explorer_engine is None
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/sql/schema")
        assert r.status_code == 503 and r.json()["error"]["code"] == "sql_explorer_unavailable"
        assert (await _query(c, h, "SELECT 1")).status_code == 503


@pytest.mark.integration
async def test_the_explorer_login_cannot_reach_the_main_logins_privileges(pod, raw_dsn, monkeypatch) -> None:
    """Escapes from a role, sent straight to the explorer's pool (no gate): none reaches the main login."""
    app, _ = pod
    services = app.state.services
    main_login = (await _rows(raw_dsn, "SELECT current_user AS u"))[0]["u"]
    engine = services.explorer_engine
    assert engine is not None and engine is not services.db_engine
    async with engine.connect() as sa:
        pg = (await sa.get_raw_connection()).driver_connection
        assert await pg.fetchval("SELECT session_user") == EXPLORER_LOGIN
        assert await pg.fetchval("SELECT current_setting('default_transaction_read_only')") == "on"
        for escape in (
            f'SET ROLE "{main_login}"',
            "SET ROLE postgres",
            f"SELECT set_config('role', '{main_login}', false)",
            "SELECT set_config('session_authorization', 'postgres', false)",
            f'SET SESSION AUTHORIZATION "{main_login}"',
            "SET SESSION AUTHORIZATION postgres",
        ):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await pg.execute(escape)
            assert await pg.fetchval("SELECT current_user") == EXPLORER_LOGIN
        # RESET ROLE lands on the login itself, which reads nothing: not the tables, not even the views.
        await pg.execute(f"SET ROLE {READONLY_ROLE}")
        assert await pg.fetchval("SELECT count(*) FROM explorer.previsit_record") == 0
        await pg.execute("RESET ROLE")
        assert await pg.fetchval("SELECT current_user") == EXPLORER_LOGIN
        for sql in (
            "SELECT count(*) FROM public.previsit_record",
            "SELECT count(*) FROM explorer.previsit_record",
        ):
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await pg.fetchval(sql)
        with pytest.raises(asyncpg.ReadOnlySQLTransactionError):
            await pg.execute("CREATE TEMP TABLE t (x int)")
    # The same through the explorer with the gate switched off.
    monkeypatch.setattr(sql_gate, "check", lambda sql: sql)
    for sql in (
        f"SELECT set_config('role', '{main_login}', true)",
        "SELECT set_config('role', 'none', true),"
        " query_to_xml('SELECT count(*) FROM public.previsit_record', true, false, '')",
        "SELECT query_to_xml('SELECT count(*) FROM public.previsit_record', true, false, '')",
    ):
        outcome = await sql_explorer.execute(engine, sql, limit=10, timeout_s=5)
        assert outcome.status == "error" and outcome.code == "permission_denied", (sql, outcome)
    # And the login itself: NOINHERIT, no attribute, a member of the reader role and of nothing else.
    row = (
        await _rows(
            raw_dsn,
            "SELECT r.rolinherit, r.rolsuper, r.rolcreaterole, r.rolcreatedb, r.rolbypassrls,"
            " ARRAY(SELECT g.rolname FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid"
            " WHERE m.member = r.oid) AS member_of FROM pg_roles r WHERE r.rolname = $1",
            EXPLORER_LOGIN,
        )
    )[0]
    assert not any(row[k] for k in ("rolinherit", "rolsuper", "rolcreaterole", "rolcreatedb", "rolbypassrls"))
    assert list(row["member_of"]) == [READONLY_ROLE]


@pytest.mark.integration
async def test_a_login_that_may_not_make_roles_gets_the_role_from_the_dba_script() -> None:
    """Production shape on a database handed over with a plain login: the migration makes the schema and the
    views; scripts/sql/explorer_role.sql (run by an administrator, after the login was made) lets the
    explorer's login in. The main login never becomes a member of the reader role."""
    import asyncio
    from pathlib import Path

    from onvizit_api.db import upgrade_head
    from tests.conftest import ADMIN_DSN, _admin

    suffix = uuid.uuid4().hex[:10]
    role, db, pw = f"onvizit_sqlx_{suffix}", f"onvizit_sqlx_{suffix}", f"pw{suffix}"
    await _admin(f"CREATE ROLE {role} LOGIN NOCREATEROLE NOSUPERUSER PASSWORD '{pw}'")
    await _admin(f"CREATE DATABASE {db} OWNER {role}")
    host = ADMIN_DSN.split("@", 1)[1].rsplit("/", 1)[0]
    dsn = f"postgresql://{role}:{pw}@{host}/{db}"
    script = (Path(__file__).resolve().parents[3] / "scripts/sql/explorer_role.sql").read_text()
    try:
        await asyncio.to_thread(upgrade_head, dsn.replace("postgresql://", "postgresql+asyncpg://", 1))
        conn = await asyncpg.connect(dsn)
        try:
            assert await conn.fetchval("SELECT count(*) FROM pg_views WHERE schemaname = 'explorer'") == len(
                VIEWS
            )
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await conn.execute(f"SET ROLE {READONLY_ROLE}")
        finally:
            await conn.close()
        await _explorer_login("postgres")  # the login exists on the server (step 1 of the script's header)
        await _admin(f"REVOKE CONNECT ON DATABASE {db} FROM PUBLIC")
        admin = await asyncpg.connect(ADMIN_DSN.rsplit("/", 1)[0] + f"/{db}")
        try:
            await admin.execute(script)
            await admin.execute(script)  # safe to run again
        finally:
            await admin.close()
        conn = await asyncpg.connect(_explorer_dsn(dsn))
        try:
            async with conn.transaction():
                await conn.execute(f"SET LOCAL ROLE {READONLY_ROLE}")
                assert await conn.fetchval("SELECT count(*) FROM explorer.previsit_record") == 0
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    await conn.fetch("SELECT * FROM public.previsit_record")
        finally:
            await conn.close()
    finally:
        await _admin(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        await _admin(f"DROP ROLE IF EXISTS {role}")
