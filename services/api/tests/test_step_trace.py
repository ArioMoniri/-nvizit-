"""The step tracer in the api: propagation booth -> api -> inference, the gatekeeper verifiers at the engine's
boundaries, the bounded ``step_spans`` table, the admin panel's "Hata kaynağı" and ``trace explain``, the PHI
canary through spans, and replays of three past site errors (made-up requests and identities, no patient
data) whose origin step the trace must name: a booth URL that 404s, ``engine_rejected_event
facts_extracted`` after a successful extraction, and the ``late_read`` SafeError."""

from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import aclosing
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
import httpx
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from onvizit_obs import SafeError, origin, steps, verifiers
from onvizit_obs.step_http import StepMiddleware
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import create_async_engine

from onvizit_api import step_spans, step_wiring
from onvizit_api.booth_service import BoothService, Loaded
from onvizit_api.models import Base
from tests.phi_canary import CanaryScan, make_canary
from tests.test_admin_accounts import _operator
from tests.test_local_auth import _onprem_app

pytestmark = pytest.mark.integration

BOOTH_TRACE = "0af7651916cd43dd8448eb211c80319c"


def booth(screen: str, span: str = "b7ad6b7169203331", trace: str = BOOTH_TRACE) -> dict[str, str]:
    """The headers the booth sends (apps/patient-web/src/lib/trace.ts)."""
    return {"traceparent": f"00-{trace}-{span}-01", "tracestate": f"onvizit=s:booth.{screen}"}


@pytest.fixture(autouse=True)
def fresh() -> None:
    steps.recorder().clear()


async def _kept(app: Any, trace_id: str) -> list[steps.SpanRecord]:
    await app.state.step_sink.flush()
    async with app.state.services.sessionmaker() as db:
        return await step_spans.trace_spans(db, trace_id)


# ── inference stand-in with the real tracer: a lane span and a model span, sent back in the header ─────


def traced_inference(double: Any, *, schema_ok: bool = True) -> Any:
    """An ASGI app answering as the inference double does, traced like the speech service
    (services/inference/src/onvizit_inference/step_wiring.py: lane.<name>, adapter.model)."""

    async def app(scope: Any, receive: Any, send: Any) -> None:
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        headers = [(k.decode(), v.decode()) for k, v in scope["headers"]]
        request = httpx.Request(
            scope["method"], f"http://inference.test{scope['path']}", headers=headers, content=body
        )
        with steps.step("adapter.model", lane=scope["path"].rsplit("/", 1)[-1]):
            verifiers.output_schema(schema_ok, lane="extraction")
            resp = await double.handle(request)
        await send(
            {
                "type": "http.response.start",
                "status": resp.status_code,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": resp.content})

    def root(path: str) -> str | None:
        name = path.removeprefix("/internal/").split("/", 1)[0].replace("-", "_")
        return f"lane.{name}" if path.startswith("/internal/") and name.isidentifier() else None

    return StepMiddleware(app, root_step=root, collect=True, service="inference")


def wire_inference(services: Any, double: Any, **kw: Any) -> httpx.AsyncClient:
    """The api's inference client over the api's own step transport to the traced stand-in."""
    inner = httpx.ASGITransport(app=traced_inference(double, **kw))
    client = httpx.AsyncClient(transport=step_wiring.transport(inner, {"inference.test": "inference"}))
    services.inference._client = client
    return client


# ── propagation ─────────────────────────────────────────────────────────────────────────────────────


async def test_trace_propagation_booth_api_inference(pod_factory) -> None:
    from onvizit_devtools.identities import IdentityGenerator

    from tests.pod import case

    c = case(IdentityGenerator(seed=5320), "dahiliye")
    pod = pod_factory(c)
    wired = wire_inference(pod.services, pod.inference)
    pod.client.headers.update(booth("story"))
    try:
        lookup = await pod.lookup(c.person.tc)
        sid = (await pod.session(lookup["lookup_id"])).json()["session_id"]
        await pod.consent(sid)
        await pod.narrate(sid, "Üç gündür başım ağrıyor.")
    finally:
        await wired.aclose()
    spans = steps.recorder().trace(BOOTH_TRACE)
    by = {s.span_id: s for s in spans}
    routes = [s for s in spans if s.step == "api.route"]
    assert routes and all(r.parent_id == "b7ad6b7169203331" and r.service == "api" for r in routes)
    lanes = [s for s in spans if s.step.startswith("lane.") and s.service == "inference"]
    assert lanes, [s.step for s in spans]
    for lane in lanes:
        call = by[lane.parent_id or ""]
        assert call.step.startswith(("engine.", "call.")) and call.service == "api"
        assert by[call.parent_id or ""].step in (
            "api.route",
            "engine.story",
            "engine.frontier",
            "engine.planner",
            "engine.extraction",
            "engine.judge",
        )
        model = [s for s in spans if s.parent_id == lane.span_id]
        assert [m.step for m in model] == ["adapter.model"]
    assert any(s.step == "db.write" for s in spans) and any(s.step == "engine.projection" for s in spans)
    assert not [s for s in spans if s.failed], [(s.step, s.check, s.error_code) for s in spans if s.failed]
    assert await _kept(pod.app, BOOTH_TRACE) == [], "a trace where nothing failed is never written"


# ── replays of past site errors ─────────────────────────────────────────────────────────────────────


async def test_replay_booth_url_404_blames_the_booth_screen(app_factory) -> None:
    """Site error: a booth screen called an address the API does not have; the 404 surfaced at the api."""
    app, clock = _onprem_app(app_factory)
    c, _, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.post(f"/api/v1/booth/sessions/{uuid.uuid4()}/answerz", json={}, headers=booth("question"))
        assert r.status_code == 404
        kept = await _kept(app, BOOTH_TRACE)
        ex = origin.explain(BOOTH_TRACE, kept)
        assert ex.origin_step == "booth.question" and ex.origin is not None
        assert ex.origin.check == "openapi.route_known" and ex.origin.step == "api.route"
        assert [s.step for s in ex.chain] == ["booth.question", "api.route"]

        groups = (await c.get("/admin/v1/steps/groups")).json()
        group = next(g for g in groups["groups"] if g["origin_step"] == "booth.question")
        assert group["check"] == "openapi.route_known" and group["count"] == 1
        assert group["example_trace_id"] == BOOTH_TRACE and group["timeline"][0]["count"] == 1
        assert groups["checks"]["openapi.route_known"]
        one = (await c.get(f"/admin/v1/steps/traces/{BOOTH_TRACE}")).json()
        assert one["origin_step"] == "booth.question" and one["waterfall"][0]["origin"]
        assert (await c.get("/admin/v1/steps/traces/nothex")).status_code == 404
        assert (await c.get(f"/admin/v1/steps/traces/{'e' * 32}")).status_code == 404
        assert (await c.get("/admin/v1/steps/groups?days=x")).status_code == 422
    async with aclosing(
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://t")
    ) as anon:
        assert (await anon.get("/admin/v1/steps/groups")).status_code in (401, 403)


async def test_replay_facts_rejected_after_a_successful_extraction(app_factory) -> None:
    """Site error: ``engine_rejected_event facts_extracted`` though the extraction answered 200: the patient
    had moved on to the end check while the reply was read, so the engine refused facts of an old turn."""
    app_factory()  # the api's recorder and middleware
    scope = steps.enter_request(steps.Incoming(BOOTH_TRACE, "b7ad6b7169203331", "booth.question"))
    try:
        with steps.step("api.route"):
            with steps.step("engine.extraction", lane="extract"):
                pass  # the lane answered: nothing wrong there
            with pytest.raises(SafeError), step_wiring.write_step("facts_extracted"):
                rejected = [{"seq": 9, "reason": "final_check_started"}]
                step_wiring.check_append("facts_extracted", {"facts": [{}], "origin": "reply"}, rejected)
                raise SafeError("invalid_transition", "x", status_code=409)
    finally:
        steps.leave_request(scope)
    ex = origin.explain(BOOTH_TRACE, steps.recorder().trace(BOOTH_TRACE))
    assert ex.origin_step == "engine.extraction" and ex.origin is not None
    assert ex.origin.step == "engine.merge" and ex.origin.check == "extraction.turn_current"
    assert ex.origin.attrs["reason"] == "final_check_started"


async def test_replay_late_read_safe_error_starts_at_the_lane(pod_factory) -> None:
    """Site error: ``optional_step_failed step=late_read error=SafeError``. The SafeError surfaced in the
    late read; it began at the extraction lane, whose answer did not match its schema."""
    pod = pod_factory()
    wired = wire_inference(pod.services, pod.inference, schema_ok=False)
    svc = BoothService(pod.services)
    loaded = Loaded(uuid.uuid4(), [], None)

    async def late_read() -> None:
        await pod.services.inference.extract(uuid.uuid4(), "Başım ağrıyor.", "dahiliye", [], [])
        with step_wiring.write_step("facts_extracted"):
            step_wiring.check_append(
                "facts_extracted", {"facts": [{}], "origin": "late"}, [{"reason": "invalid_value"}]
            )
            raise SafeError("invalid_transition", "x", status_code=409)

    scope = steps.enter_request(steps.Incoming(BOOTH_TRACE, "b7ad6b7169203331", "booth.story"))
    try:
        with steps.step("api.route"):
            assert await svc.optional(None, loaded, "late_read", "fallback", late_read) == "fallback"
    finally:
        steps.leave_request(scope)
        await wired.aclose()
    spans = steps.recorder().trace(BOOTH_TRACE)
    ex = origin.explain(BOOTH_TRACE, spans)
    assert ex.origin_step == "adapter.model" and ex.origin is not None
    assert ex.origin.check == "lane.output_schema" and ex.origin.service == "inference"
    assert [s.step for s in ex.chain][:3] == ["api.route", "engine.story", "engine.extraction"]
    late = next(s for s in spans if s.step == "engine.story")
    merge = next(s for s in spans if s.step == "engine.merge")
    assert late.status == "error" and late.error_class == "SafeError" and not late.origin
    assert late.links == [merge.span_id], "the late read's error came from the merge"
    assert ex.origin.span_id in merge.links, "the merge's refusal links back to the lane's failed check"


# ── the verifiers at the boundaries ─────────────────────────────────────────────────────────────────


def test_check_append_and_projection() -> None:
    with steps.step("engine.merge") as merge:
        step_wiring.check_append("facts_extracted", {"facts": [{}, {}], "origin": "narrative"}, [])
    assert merge.check is None and merge.attrs["accepted"] == 2
    with steps.step("engine.merge") as bad:
        step_wiring.check_append("facts_extracted", {"facts": [{}]}, [{"seq": 1}])
    assert bad.check == "merge.accounted"
    with steps.step("db.write") as other:
        step_wiring.check_append("answer_recorded", {}, [{"reason": "invalid_value"}])
    assert other.check == "engine.event_accepted" and other.attrs["reason"] == "invalid_value"
    with steps.step("engine.projection") as proj:
        step_wiring.check_projection({"red": True})
        step_wiring.check_projection({"clinical_severity": "yellow"})
    assert proj.check == "projection.severity_binary"
    assert step_wiring.classify("appointments", httpx.Request("GET", "http://a/x")) == "adapter.appointments"
    assert step_wiring.classify("inference", httpx.Request("POST", "http://i/internal/note")) == "engine.note"
    assert step_wiring.classify("inference", httpx.Request("POST", "http://i/x")) == "call.inference"
    assert step_wiring.classify("tsa", httpx.Request("POST", "http://t/")) == "call.tsa"
    assert step_wiring.root_step("/healthz") is None and step_wiring.root_step("/api/v1/x") == "api.route"


# ── the PHI canary through spans ────────────────────────────────────────────────────────────────────


async def test_phi_canary_never_reaches_a_span(app_factory, raw_dsn) -> None:
    canary = make_canary()
    app, clock = _onprem_app(app_factory)
    c, _, _ = await _operator(app, clock)
    trace = uuid.uuid4().hex
    words = f"{canary.first_name} {canary.last_name} {canary.phrase}"
    async with aclosing(c):
        # The number in the address, the name and the words in a body the contract refuses and in tracestate.
        await c.get(f"/api/v1/booth/lookup/{canary.tc}", headers=booth("tc_entry", trace=trace))
        await c.post(
            "/api/v1/booth/lookup",
            json={"tc": canary.tc, "note": words},
            headers=booth("tc_entry", trace=trace),
        )
        await c.post(
            "/api/v1/booth/sessions",
            content=json.dumps({"x": words}),
            headers={
                **booth("consent", trace=trace),
                "tracestate": f"onvizit=s:{canary.tc},v={canary.last_name}",
            },
        )
        with pytest.raises(RuntimeError), steps.step("engine.story", reason=words, route=canary.tc):
            raise RuntimeError(f"{words} {canary.tc}")
        await app.state.step_sink.flush()
    scan = CanaryScan(canary)
    for record in steps.recorder().recent():
        scan.text("trace", f"step:{record.step}", json.dumps(record.as_dict(), ensure_ascii=False))
    scan.text("trace", "header", steps.encode_header(steps.recorder().recent()))
    conn = await asyncpg.connect(raw_dsn)
    try:
        kept = await conn.fetchval("SELECT count(*) FROM step_spans")
        assert kept >= 3, "the failed requests were written"
        await scan.database(conn)
    finally:
        await conn.close()
    scan.assert_clean()


# ── the table: migration, bounds, explain ───────────────────────────────────────────────────────────


def test_model_matches_the_migration(db_url) -> None:
    def only_ours(obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any) -> bool:
        table = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", None)
        return table == "step_spans"

    async def diff() -> list[Any]:
        engine = create_async_engine(db_url)
        try:
            async with engine.connect() as conn:
                return await conn.run_sync(
                    lambda c: compare_metadata(
                        MigrationContext.configure(c, opts={"include_object": only_ours}), Base.metadata
                    )
                )
        finally:
            await engine.dispose()

    assert step_spans.StepSpan.__table__ in Base.metadata.sorted_tables
    assert asyncio.run(diff()) == []


async def test_retention_keeps_the_table_bounded(app_factory, monkeypatch) -> None:
    app = app_factory(deployment="onprem", keycloak_admin_client_id="")
    old = datetime.now(UTC) - step_spans.RETENTION - timedelta(hours=1)
    monkeypatch.setattr(step_spans, "MAX_ROWS", 3)
    async with app.state.services.sessionmaker() as db, db.begin():
        for i in range(6):
            r = steps.SpanRecord(uuid.uuid4().hex, uuid.uuid4().hex[:16], None, "api", "db.write", 0.0)
            row = step_spans.to_row(r)
            row["started_at"] = old if i == 0 else datetime.now(UTC)
            db.add(step_spans.StepSpan(**row))
    async with app.state.services.sessionmaker() as db, db.begin():
        assert await step_spans.retention_round(db) == 3
        left = (await db.execute(select(func.count()).select_from(step_spans.StepSpan))).scalar_one()
    assert left == 3


async def test_trace_explain_command(app_factory, db_url, capsys) -> None:
    app, clock = _onprem_app(app_factory)
    c, _, _ = await _operator(app, clock)
    async with aclosing(c):
        await c.post("/api/v1/booth/nowhere", json={}, headers=booth("done"))
    await app.state.step_sink.flush()
    code = await asyncio.to_thread(step_spans.main, ["explain", BOOTH_TRACE, "--database-url", db_url])
    out = capsys.readouterr().out
    assert code == 3
    assert "origin: booth.done" in out and "first failing check: openapi.route_known" in out
    assert "chain: booth.done -> api.route" in out
    code = await asyncio.to_thread(
        step_spans.main, ["explain", f"00-{BOOTH_TRACE}-{'1' * 16}-01", "--json", "--database-url", db_url]
    )
    assert code == 3 and json.loads(capsys.readouterr().out)["check"] == "openapi.route_known"
    assert step_spans.main(["explain", "zz"]) == 2
    code = await asyncio.to_thread(step_spans.main, ["explain", "f" * 32, "--database-url", db_url])
    assert code == 1


async def test_sink_writes_only_failed_traces_and_what_follows(app_factory) -> None:
    app = app_factory(deployment="onprem", keycloak_admin_client_id="")
    sink: step_spans.DbSink = app.state.step_sink
    ok, failed = uuid.uuid4().hex, uuid.uuid4().hex
    for trace in (ok, failed):
        scope = steps.enter_request(steps.Incoming(trace, None, None))
        try:
            with steps.step("api.route"):
                with steps.step("db.write"):
                    pass
                if trace == failed:
                    with steps.step("engine.projection"):
                        verifiers.severity_binary("green")
                    with steps.step("db.write"):
                        pass
        finally:
            steps.leave_request(scope)
    assert await sink.flush() == 4
    assert await _kept(app, ok) == []
    kept = await _kept(app, failed)
    assert [s.step for s in kept] == ["db.write", "engine.projection", "db.write", "api.route"]
    sink(kept[0])
    assert await sink.flush() == 0, "a span seen twice is written once"
