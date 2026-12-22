"""RB-06: the PHI canary gate (safety property N9, identifier containment).

A canary is three planted values: a TC-shaped number, a name token and a phrase. After a full visit
they may exist only in the columns named in :data:`tests.phi_canary.ALLOWED_COLUMNS` (the pre-visit
row, its revisions and the lookup ticket of docs/contracts/onprem-v1.md) and, for today's flow, in
:data:`tests.phi_canary.FLOW1_COLUMNS`. Anywhere else is a finding: logs, process output, metric text,
traces, error reports, usage rows, audit details, event payloads, URL paths, file names, model
requests and the PostgreSQL log.

The first half of this file proves the gate fails: one planted leak per surface. The second half runs
the visit and expects no finding.

Run: cd services/api && ONVIZIT_TEST_PG=... uv run pytest -q -o addopts="" tests/test_phi_canary.py
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest
from onvizit_obs.redaction import PiiLogFilter
from onvizit_obs.telemetry import filter_server_logs
from onvizit_protocols.normalise_tr import normalise_tr
from opentelemetry import trace
from prometheus_client import CollectorRegistry, Counter, generate_latest

from onvizit_api import booth_service
from onvizit_api.consent import HEALTH_DATA
from tests import flows, phi_canary
from tests.conftest import ADMIN_DSN, client_for
from tests.phi_canary import (
    ALLOWED_COLUMNS,
    FLOW1_COLUMNS,
    SCRUB_LIST_FIELDS,
    SURFACES,
    Canary,
    CanaryScan,
    Finding,
    capture_error_reports,
    capture_logs,
    capture_spans,
    contract_columns,
    create_contract_tables,
    find_pg_log,
    make_canary,
    plant_allowed_rows,
    read_pg_log_since,
    serve,
    write_pg_log_marker,
)

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
REQUIRE_PG_LOG = os.environ.get("ONVIZIT_CANARY_REQUIRE_PG_LOG", "") not in ("", "0")


@pytest.fixture
def canary() -> Canary:
    return make_canary()


def _one(scan: CanaryScan, surface: str, kind: str | None = None) -> Finding:
    hits = [f for f in scan.findings if f.surface == surface and (kind is None or f.kind == kind)]
    assert hits, f"the gate missed a planted leak on surface '{surface}'"
    return hits[0]


# --------------------------------------------------------------------------------------------------
# The canary itself
# --------------------------------------------------------------------------------------------------


def test_canary_values_are_synthetic_and_differ_between_runs() -> None:
    a, b = make_canary(), make_canary()
    assert a.tc != b.tc or a.name_token != b.name_token
    assert re.fullmatch(r"990\d{8}", a.tc), "the TC-shaped number comes from the devtools generator"
    assert a.first_name == "Deneme", "role words only, never a name that reads as a person's"
    assert a.name_token.casefold() in a.last_name.casefold()
    assert a.phrase_token in a.phrase
    assert make_canary(seed=7) == make_canary(seed=7)


def test_canary_tokens_are_kept_by_the_patient_text_normaliser() -> None:
    """The booth writes the patient's words in their standard form (story, staff quote, pre-visit row).
    A canary token that form changes would be written as another token and the scan would miss it, in
    its allowed places and in a leak. Seed 840524915 drew "dczvnzrvbbbd", written "dczvnzrvbbd" (a
    stretched letter shortened, ``collapse_repeats``), and failed the pod test on PR #275."""
    for seed in (840524915, *range(3000)):
        canary = make_canary(seed=seed)
        for token in (canary.name_token, canary.phrase_token):
            assert not re.search(r"(.)\1\1", token), (seed, token)
        assert canary.phrase_token in normalise_tr(canary.phrase, respell_organs=False), seed
        assert canary.phrase_token in normalise_tr(canary.phrase), seed
        assert canary.name_token in normalise_tr(canary.last_name), seed


@pytest.mark.parametrize("kind", ["tc", "name", "phrase"])
def test_canary_is_found_in_changed_spellings(canary: Canary, kind: str) -> None:
    plain = {"tc": canary.tc, "name": canary.last_name, "phrase": canary.phrase}[kind]
    spellings = [
        plain,
        plain.upper(),
        f"prefix{plain}suffix",
        base64.b64encode(plain.encode()).decode(),
        plain.encode().hex(),
        json.dumps({"k": plain}),
    ]
    if kind == "tc":
        spellings += [" ".join([plain[:3], plain[3:6], plain[6:9], plain[9:]]), "-".join(plain)]
    for text in spellings:
        assert kind in canary.kinds_in(text), f"spelling {spellings.index(text)} of the {kind} canary"


def test_other_numbers_and_words_are_not_the_canary(canary: Canary) -> None:
    other = make_canary(seed=canary.seed + 1)
    other_number = str(int(canary.tc) + 1)
    text = f"session 0193d2c4 took {other_number} ms; {other.tc} {other.last_name} {other.phrase}"
    assert canary.kinds_in(text) == set()


#: The digit words the booth may hear a number in (sim review r30 T2).
_DIGIT_WORDS = ("sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz")


def test_the_canary_number_said_aloud_is_masked_in_stored_and_traced_text(canary: Canary) -> None:
    """Sim review r30 (T2): the TC-shaped canary as speech-to-text gives it (digit by digit, in groups, in
    number words) never stays in the patient text that is stored (``mask_contacts``: the story, replies,
    answers and the vault) or traced (``traces.deidentify``). Synthetic values only."""
    from onvizit_api import traces
    from onvizit_api.anonymise import mask_contacts

    tc = canary.tc
    said = [
        " ".join(tc),
        " ".join([tc[:3], tc[3:6], tc[6:9], tc[9:]]),
        " ".join(_DIGIT_WORDS[int(d)] for d in tc),
    ]
    for text in said:
        for masked in (mask_contacts(f"kimlik numaram {text}, öksürüğüm var"), traces.deidentify(text)):
            assert "tc" not in canary.kinds_in(masked), said.index(text)
            assert "[KİMLİK]" in masked
            assert not any(w in masked.split() for w in _DIGIT_WORDS[1:]), canary.mask(masked)
        assert "öksürüğüm var" in mask_contacts(f"kimlik numaram {text}, öksürüğüm var")


def test_a_finding_never_repeats_the_canary_value(canary: Canary) -> None:
    scan = CanaryScan(canary)
    scan.text("log", f"line about {canary.tc}", f"tc={canary.tc} name={canary.last_name}")
    assert len(scan.findings) == 2
    rendered = scan.render()
    assert canary.kinds_in(rendered) == set(), "the report itself must be safe to print in CI"
    with pytest.raises(AssertionError) as err:
        scan.assert_clean()
    assert canary.kinds_in(str(err.value)) == set()


# --------------------------------------------------------------------------------------------------
# The closed list of allowed places
# --------------------------------------------------------------------------------------------------


def test_allowed_places_are_the_contract_tables_and_nothing_else() -> None:
    ddl = contract_columns()
    assert {table for table, _ in ALLOWED_COLUMNS} == {
        "previsit_record",
        "previsit_revision",
        "lookup_ticket",
        "conversation_trace_event",
    }
    for (table, column), kinds in ALLOWED_COLUMNS.items():
        assert column in ddl[table], f"{table}.{column} is not a column of the contract"
        assert kinds and kinds <= {"tc", "name", "phrase"}
    tc_places = sorted(place for place, kinds in ALLOWED_COLUMNS.items() if "tc" in kinds)
    assert tc_places == [("lookup_ticket", "tc"), ("previsit_record", "tc")], (
        "the TC number lives in two columns; widening this list needs a contract change first"
    )
    assert FLOW1_COLUMNS == {}, "flow 1 seals what it keeps; no readable column is allowed for it"


def test_every_surface_of_the_issue_is_named() -> None:
    assert set(SURFACES) >= {
        "log",
        "process_output",
        "metric",
        "trace",
        "error_report",
        "usage_row",
        "audit_detail",
        "event_payload",
        "url_path",
        "file_name",
        "pg_log",
        "model_request",
        "database",
    }


# --------------------------------------------------------------------------------------------------
# A planted leak on each surface makes the gate fail
# --------------------------------------------------------------------------------------------------


def test_planted_leak_in_a_log_line(canary: Canary) -> None:
    scan = CanaryScan(canary)
    with capture_logs() as records:
        logging.getLogger("onvizit_api.planted").warning("lookup_failed tc=%s", canary.tc)
        logging.getLogger("onvizit_api.planted").info("visit_saved", extra={"patient": canary.last_name})
    scan.logs(records)
    assert _one(scan, "log", "tc").where.startswith("onvizit_api.planted")
    _one(scan, "log", "name")
    with pytest.raises(AssertionError):
        scan.assert_clean()


def test_planted_leak_in_an_exception_printed_by_a_logger_with_its_own_handlers(canary: Canary) -> None:
    """A web server's error logger keeps its own handlers. Without the redacting filter on them the
    exception message is printed, and that is a log leak; with the filter it is not."""
    server_log = logging.getLogger("planted.server.error")
    server_log.propagate = False
    handler = logging.NullHandler()
    server_log.addHandler(handler)
    try:
        for filtered in (False, True):
            if filtered:
                handler.addFilter(PiiLogFilter())
            scan = CanaryScan(canary)
            with capture_logs() as records:
                try:
                    raise ValueError(f"no appointment for {canary.tc}")
                except ValueError:
                    server_log.exception("request_failed")
            scan.logs(records)
            assert bool(scan.findings) is not filtered
            if not filtered:
                assert _one(scan, "log", "tc").where == "planted.server.error: exception text"
    finally:
        server_log.removeHandler(handler)


def test_planted_leak_in_process_output(canary: Canary, capfd: pytest.CaptureFixture[str]) -> None:
    scan = CanaryScan(canary)
    print(f"debug {canary.phrase}")  # noqa: T201 - the planted leak
    out = capfd.readouterr()
    scan.process_output(out.out, out.err)
    _one(scan, "process_output", "phrase")


def test_planted_leak_in_metric_text(canary: Canary) -> None:
    registry = CollectorRegistry()
    Counter("onvizit_planted_total", "planted", ["who"], registry=registry).labels(who=canary.tc).inc()
    scan = CanaryScan(canary)
    scan.metrics(generate_latest(registry).decode())
    assert _one(scan, "metric", "tc").where == "onvizit_planted_total"


def test_planted_leak_in_a_trace(canary: Canary) -> None:
    scan = CanaryScan(canary)
    with capture_spans(redact=False) as spans:
        with trace.get_tracer("planted").start_as_current_span("lookup") as span:
            span.set_attribute("patient.surname", canary.last_name)
    scan.spans(spans)
    _one(scan, "trace", "name")


def test_planted_leak_in_an_error_report(canary: Canary) -> None:
    scan = CanaryScan(canary)
    with capture_error_reports(scrub=False) as reports:
        import sentry_sdk

        try:
            raise RuntimeError(f"row for {canary.tc} is locked")
        except RuntimeError as exc:
            sentry_sdk.capture_exception(exc)
    scan.error_reports(reports)
    _one(scan, "error_report", "tc")


def test_planted_leak_in_a_url_path(canary: Canary) -> None:
    scan = CanaryScan(canary)
    scan.urls([f"/api/v1/previsit/{canary.tc}/html", f"/api/v1/search?q={canary.last_name}"])
    _one(scan, "url_path", "tc")
    _one(scan, "url_path", "name")


def test_planted_leak_in_a_file_name(canary: Canary, tmp_path: Path) -> None:
    (tmp_path / "research" / "2026-12-19").mkdir(parents=True)
    (tmp_path / "research" / "2026-12-19" / f"{canary.tc}.wav").write_bytes(b"RIFF")
    (tmp_path / f"visit-{canary.last_name.lower()}").mkdir()
    scan = CanaryScan(canary)
    scan.file_names(tmp_path)
    assert _one(scan, "file_name", "tc").where == "research/2026-12-19/<tc>.wav"
    _one(scan, "file_name", "name")


def test_planted_leak_in_a_model_request(canary: Canary) -> None:
    scan = CanaryScan(canary)
    scan.model_requests([("/internal/extract", {"text": f"{canary.phrase} TC {canary.tc}"})])
    assert [f.kind for f in scan.findings] == ["tc"], "the patient's words go to the model, the TC never does"


@pytest.mark.parametrize(
    ("surface", "table", "column", "as_json", "insert"),
    [
        (
            "usage_row",
            "usage_event",
            "outcome",
            False,
            "INSERT INTO usage_event (line, outcome, at) VALUES ('tts', $1, now())",
        ),
        (
            "audit_detail",
            "audit_log",
            "details",
            True,
            "INSERT INTO audit_log"
            " (stream, actor_sub, actor_realm, action, target_type, target_id, details, at, prev_hash, hash)"
            " VALUES ('data_access.v1', 'kiosk-1', 'booth', 'data_access', 'lookup', 'l-1',"
            " $1::jsonb, now(), '', 'h')",
        ),
        (
            "event_payload",
            "events",
            "payload",
            True,
            "INSERT INTO events (session_id, seq, type, payload, at, prev_hash, hash)"
            " VALUES (gen_random_uuid(), 1, 'lookup_done', $1::jsonb, now(), '', 'h')",
        ),
    ],
)
async def test_planted_leak_in_a_row_outside_the_allowed_columns(
    canary: Canary, raw_dsn: str, surface: str, table: str, column: str, as_json: bool, insert: str
) -> None:
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute(insert, json.dumps({"tc": canary.tc}) if as_json else canary.tc)
        scan = CanaryScan(canary)
        await scan.database(conn)
    finally:
        await conn.close()
    hit = _one(scan, surface, "tc")
    assert hit.where == f"{table}.{column}"


async def test_planted_leak_in_the_wrong_column_of_the_previsit_row(canary: Canary, raw_dsn: str) -> None:
    conn = await asyncpg.connect(raw_dsn)
    try:
        await create_contract_tables(conn)
        await plant_allowed_rows(conn, canary)
        clean = CanaryScan(canary)
        await clean.database(conn)
        clean.assert_clean()  # the allowed columns hold all three and are not findings
        assert clean.allowed_hits >= {
            ("previsit_record", "tc", "tc"),
            ("previsit_record", "identifiers", "name"),
            ("previsit_record", "patient_story", "phrase"),
            ("previsit_revision", "content_json", "phrase"),
            ("lookup_ticket", "tc", "tc"),
        }, "the scan did read the planted rows"

        await conn.execute(
            "UPDATE previsit_record SET html = html || $1, doctor = $2", canary.tc, canary.last_name
        )
        scan = CanaryScan(canary)
        await scan.database(conn)
    finally:
        await conn.close()
    assert _one(scan, "database", "tc").where == "previsit_record.html", "the page never shows the TC"
    assert _one(scan, "database", "name").where == "previsit_record.doctor"


async def test_a_name_on_the_hover_card_is_a_finding(canary: Canary, raw_dsn: str) -> None:
    """Owner decision 118: the page carries no identity, so the name in it is a leak."""
    conn = await asyncpg.connect(raw_dsn)
    try:
        await create_contract_tables(conn)
        await plant_allowed_rows(conn, canary)
        await conn.execute("UPDATE previsit_record SET html = html || $1", canary.last_name)
        scan = CanaryScan(canary)
        await scan.database(conn)
    finally:
        await conn.close()
    assert _one(scan, "database", "name").where == "previsit_record.html"


async def test_planted_leak_in_a_new_table_is_a_finding_by_default(canary: Canary, raw_dsn: str) -> None:
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute("CREATE TABLE kiosk_cache (k text, v bytea)")
        await conn.execute("INSERT INTO kiosk_cache VALUES ('last', $1)", canary.tc.encode())
        scan = CanaryScan(canary)
        await scan.database(conn)
    finally:
        await conn.close()
    assert _one(scan, "database", "tc").where == "kiosk_cache.v"


async def test_planted_leak_in_the_postgresql_log(canary: Canary) -> None:
    log = await find_pg_log(ADMIN_DSN)
    if log is None:
        if REQUIRE_PG_LOG:
            pytest.fail("ONVIZIT_CANARY_REQUIRE_PG_LOG is set but no PostgreSQL log is readable")
        pytest.skip("no readable PostgreSQL log (set ONVIZIT_TEST_PG_LOG)")
    conn = await asyncpg.connect(ADMIN_DSN)
    try:
        start = log.stat().st_size
        with pytest.raises(asyncpg.PostgresError):
            # A statement with the number written into the SQL text: the server logs failed statements.
            await conn.execute(f"SELECT 1 FROM onvizit_canary_missing WHERE tc = '{canary.tc}'")  # noqa: S608
        marker = await write_pg_log_marker(conn)
    finally:
        await conn.close()
    scan = CanaryScan(canary)
    scan.pg_log(await read_pg_log_since(log, start, marker))
    _one(scan, "pg_log", "tc")


# --------------------------------------------------------------------------------------------------
# The visit: no finding on any surface
# --------------------------------------------------------------------------------------------------


async def test_a_full_visit_leaves_the_canary_only_in_the_allowed_places(
    canary: Canary,
    app_factory: Any,
    staff_headers: dict[str, str],
    raw_dsn: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    log = await find_pg_log(ADMIN_DSN)
    if log is None and REQUIRE_PG_LOG:
        pytest.fail("ONVIZIT_CANARY_REQUIRE_PG_LOG is set but no PostgreSQL log is readable")
    pg_start = log.stat().st_size if log is not None else 0

    scan = CanaryScan(canary)
    urls: list[str] = []
    outbound: list[str] = []

    async def record(request: httpx.Request) -> None:
        urls.append(request.url.raw_path.decode("ascii", "replace"))

    async def record_outbound(request: httpx.Request) -> None:
        outbound.append(str(request.url))

    with capture_logs() as records, capture_spans() as spans, capture_error_reports() as reports:
        app = app_factory()
        app.state.services.http.event_hooks["request"].append(record_outbound)
        async with client_for(app) as client:
            client.event_hooks["request"].append(record)

            # 1. Today's flow, end to end, with the canary as the patient's name, protocol number and words.
            sid = await flows.start(
                client,
                staff_headers,
                first_name=canary.first_name,
                last_name=canary.last_name,
                protocol_no=canary.tc,
            )
            await flows.give_consent(client, sid)
            r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
            assert r.status_code == 200, r.status_code
            r = await client.post(
                f"/api/v1/sessions/{sid}/narrative", json={"text": canary.phrase, "source": "typed"}
            )
            assert r.status_code == 200, r.status_code
            state = r.json()
            if state["screen"] == "confirm":
                decisions = [
                    {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
                ]
                r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
                state = r.json()
            answers = {**flows.GREEN_ANSWERS, "notes": canary.phrase}
            state = await flows.answer_all(client, sid, state, answers)
            assert state["screen"] == "summary"
            summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
            r = await client.post(
                f"/api/v1/sessions/{sid}/summary/approve",
                json={"section_ids": "all", "document_hash": summary["document_hash"]},
            )
            assert r.status_code == 200, r.status_code
            r = await client.post(
                f"/api/v1/sessions/{sid}/readback",
                files={"audio": ("r.webm", b"\x1aE\xdf\xa3" + b"0" * 100, "audio/webm")},
                data={
                    "document_hash": summary["document_hash"],
                    "duration_ms": "4200",
                    "transcript": summary["readback_text_tr"],
                },
            )
            assert r.status_code == 200, r.status_code
            r = await client.post(
                f"/api/v1/sessions/{sid}/signature",
                json={
                    "document_hash": summary["document_hash"],
                    "attestations": flows.ATTESTATIONS,
                    "signature_png_b64": flows.PNG,
                    "signed_at_client": "2026-12-10T10:05:00Z",
                },
            )
            assert r.status_code == 200, r.status_code

            # 2. Requests that are refused: the body that failed validation is not echoed anywhere.
            r = await client.post(
                "/api/v1/booth/sessions",
                json={
                    "first_name": canary.first_name,
                    "last_name": canary.last_name,
                    "protocol_no": canary.tc * 9,
                },
                headers=staff_headers,
            )
            assert r.status_code == 422
            r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"text": canary.phrase})
            assert r.status_code in (409, 422)

            # 3. An unexpected failure whose message carries all three values.
            boom = RuntimeError(f"row of {canary.tc} {canary.last_name}: {canary.phrase}")

            async def failing(*_: Any, **__: Any) -> Any:
                raise boom

            other = await flows.start(
                client, staff_headers, last_name=canary.last_name, protocol_no=canary.tc
            )
            monkeypatch.setattr(booth_service.BoothService, "give_consent", failing)
            # Starlette answers 500 and raises the error again for the server to log; the default test
            # transport would raise it here instead of returning the answer.
            quiet = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(
                transport=quiet, base_url="https://testserver", cookies=client.cookies
            ) as failing_client:
                failing_client.event_hooks["request"].append(record)
                r = await failing_client.post(
                    f"/api/v1/sessions/{other}/consent",
                    json={
                        "terms_version": "kvkk-2026-01",
                        "scopes": [HEALTH_DATA],
                        "text_sha256": {HEALTH_DATA: flows.TEXT_HASH},
                    },
                )
            assert r.status_code == 500
            assert canary.kinds_in(r.text) == set(), "the error body"
            monkeypatch.undo()

            scan.metrics((await client.get("/metrics")).text)

        # 4. The rebuild's row, revisions and lookup ticket, as the contract defines them.
        conn = await asyncpg.connect(raw_dsn)
        try:
            await create_contract_tables(conn)
            await plant_allowed_rows(conn, canary)
            await scan.database(conn)
            if log is not None:
                marker = await write_pg_log_marker(conn)
                scan.pg_log(await read_pg_log_since(log, pg_start, marker))
        finally:
            await conn.close()

    inference_calls = app.state.test_inference.calls
    out = capfd.readouterr()
    scan.process_output(out.out, out.err)
    scan.logs(records)
    scan.spans(spans)
    scan.error_reports(reports)
    scan.urls(urls + outbound)
    scan.file_names(tmp_path)
    scan.model_requests(inference_calls, scrub_list=SCRUB_LIST_FIELDS)

    assert reports, "the failure in step 3 produced an error report to scan"
    assert any(r.name.startswith("onvizit") for r in records), "service log lines were captured"
    assert len(urls) > 15
    assert any(tmp_path.rglob("*")), "the visit wrote files to scan"
    assert {("previsit_record", "tc", "tc"), ("lookup_ticket", "tc", "tc")} <= scan.allowed_hits
    assert any(canary.kinds_in(json.dumps(body, ensure_ascii=False)) for _, body in inference_calls), (
        "the visit did send the patient's words to the inference lanes"
    )
    scan.assert_clean()


@pytest.mark.parametrize("server_logs_filtered", [False, True], ids=["planted", "as_shipped"])
async def test_a_failure_served_by_the_real_web_server_is_not_printed(
    canary: Canary,
    app_factory: Any,
    staff_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    server_logs_filtered: bool,
) -> None:
    """The web server logs the error that the application raised again after answering 500, with its
    message, through handlers of its own. The services put the redacting filter on those handlers at
    start (``onvizit_obs.telemetry.filter_server_logs``); without it the message is printed (planted)."""
    boom = RuntimeError(f"duplicate key ({canary.tc}, {canary.last_name}): {canary.phrase}")

    async def failing(*_: Any, **__: Any) -> Any:
        raise boom

    monkeypatch.setattr(booth_service.BoothService, "start", failing)
    app = app_factory()
    scan = CanaryScan(canary)
    async with serve(app) as base_url:
        if server_logs_filtered:
            filter_server_logs()
        with capture_logs() as records:
            async with httpx.AsyncClient(base_url=base_url) as client:
                r = await client.post(
                    "/api/v1/booth/sessions",
                    json={
                        "first_name": canary.first_name,
                        "last_name": canary.last_name,
                        "protocol_no": canary.tc,
                        "language": "tr",
                    },
                    headers=staff_headers,
                )
                assert r.status_code == 500
                assert canary.kinds_in(r.text) == set()
                assert (await client.get("/healthz")).status_code == 200
    out = capfd.readouterr()
    scan.process_output(out.out, out.err)
    scan.logs(records)
    assert "/healthz" not in out.out + out.err, "the access log is off, as in every launch command"
    assert any(rec.name == "uvicorn.error" for rec in records), "the server did log the failure"
    if server_logs_filtered:
        scan.assert_clean()
    else:
        _one(scan, "process_output", "tc")
        _one(scan, "log", "name")


def test_library_has_no_canary_literal() -> None:
    """No TC-shaped number is written in the gate's own files (they are generated at run time)."""
    for path in (Path(phi_canary.__file__), Path(__file__)):
        assert not re.search(r"(?<!\d)[1-9]\d{10}(?!\d)", path.read_text(encoding="utf-8")), path.name
